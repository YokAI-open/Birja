from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import SchedulerSettings
from app.db.portfolio_bootstrap import CURRENT_PORTFOLIO_REVISION
from app.tasks import metal_readiness
from app.tasks.metal_readiness import ReadinessRefused, collect_initial, collect_once, read_status
from app.tasks.metal_scheduler import CollectorClaim, InitialCollection, run_metal_cycle
from tests.test_metal_daily import CLOSES, DAY, RECEIVED, daily_body, stream_response
from tests.test_metal_scheduler import ControlledClock, MetalDatastores
from tests.test_metal_scheduler import metal_db as metal_db


async def _publish(metal_db: MetalDatastores, *, closes: tuple[str, ...] = CLOSES) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: stream_response(daily_body(closes=closes)))
    ) as provider:
        await run_metal_cycle(
            sessionmaker=metal_db.scheduler, http=provider, clock=ControlledClock()
        )


async def test_readiness_uses_original_admitted_marks_through_publication_grace(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db)
    clock = ControlledClock(RECEIVED + timedelta(hours=24))

    report = await read_status(metal_db.scheduler, collection_enabled=True, clock=clock)

    assert report.ready
    assert report.schema_revision == CURRENT_PORTFOLIO_REVISION
    assert report.checked_at == clock.now
    assert report.trade_valid_until == datetime(2026, 12, 11, 4, tzinfo=UTC)
    assert report.review is not None
    assert report.review.source == "worldspotrate"
    assert report.review.revision == 1 and len(report.review.digest) == 64
    assert report.collection.current_slot == 1 and report.collection.can_advance
    assert report.collection.next_slot_at == clock.now
    assert [(slot.utc_day, slot.slot, slot.state) for slot in report.collection.slots] == [
        (RECEIVED.date(), 1, "complete")
    ]
    assert [row.symbol for row in report.markets] == ["XAU", "XAG", "XPT"]
    for row, expected in zip(report.markets, CLOSES, strict=True):
        assert row.eligible and row.state == "publication_pending"
        assert row.mark is not None and row.mark.price_date == DAY
        assert Decimal(row.mark.price) == Decimal(expected)
        assert row.mark.published_at == RECEIVED and row.mark.quote_id.isdigit()
    assert len(await metal_db.slots()) == 1

    clock.now = report.trade_valid_until
    expired = await read_status(metal_db.scheduler, collection_enabled=True, clock=clock)
    assert not expired.ready and expired.trade_valid_until is None
    assert all(not row.eligible and row.state == "price_expired" for row in expired.markets)


async def test_partial_publication_reports_each_market_and_retries_only_in_slot(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db, closes=("3829", *CLOSES[1:]))

    report = await read_status(metal_db.scheduler, collection_enabled=True, clock=ControlledClock())

    assert not report.ready and report.collection.can_advance
    assert report.collection.current_slot == 1
    assert report.collection.next_slot_at == RECEIVED + timedelta(hours=3, minutes=40)
    assert report.collection.next_slot == 2
    assert [(row.symbol, row.eligible, row.state) for row in report.markets] == [
        ("XAU", False, "price_missing"),
        ("XAG", True, "ready"),
        ("XPT", True, "ready"),
    ]
    assert report.collection.slots[0].results == {
        "XAU": "daily_carried_or_unverified",
        "XAG": "advanced",
        "XPT": "advanced",
    }


async def test_readiness_refuses_withdrawn_authority_disabled_flag_and_wrong_role(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    await _publish(metal_db)

    disabled = await read_status(
        metal_db.scheduler, collection_enabled=False, clock=ControlledClock()
    )
    assert not disabled.ready and disabled.trade_valid_until is not None
    assert not disabled.collection.can_advance
    assert "collection_disabled" in disabled.refusals

    await metal_db.review(2, withdrawn=True)
    held = await read_status(metal_db.scheduler, collection_enabled=True, clock=ControlledClock())
    assert not held.ready and not held.collection.can_advance
    assert "review_unavailable" in held.refusals
    assert all(row.mark is None and not row.eligible for row in held.markets)

    with pytest.raises(ReadinessRefused, match="scheduler_role_required"):
        await read_status(
            async_sessionmaker(metal_db.owner), collection_enabled=True, clock=ControlledClock()
        )


@pytest.mark.parametrize(
    ("before", "after", "claimed_slot", "crossed_after_checks"),
    [
        (
            RECEIVED.replace(hour=3, minute=54, second=59),
            RECEIVED.replace(hour=3, minute=55),
            1,
            False,
        ),
        (
            RECEIVED.replace(hour=3, minute=54, second=59),
            RECEIVED.replace(hour=3, minute=55),
            1,
            True,
        ),
        (
            RECEIVED.replace(hour=3, minute=59, second=59),
            RECEIVED + timedelta(days=1),
            2,
            False,
        ),
    ],
)
async def test_protected_claim_refuses_rollover_under_reservation_lock(
    metal_db: MetalDatastores,
    before: datetime,
    after: datetime,
    claimed_slot: int,
    crossed_after_checks: bool,
) -> None:
    await metal_db.review(1)
    moments = iter((before, before, after) if crossed_after_checks else (before, after))
    expected = CollectorClaim("worldspotrate", before.date(), claimed_slot)

    def denied(_: httpx.Request) -> httpx.Response:
        pytest.fail("A crossed protected claim cannot dispatch HTTP")

    async with httpx.AsyncClient(transport=httpx.MockTransport(denied)) as provider:
        result = await run_metal_cycle(
            sessionmaker=metal_db.scheduler,
            http=provider,
            expected=expected,
            clock=lambda: next(moments),
        )
    assert result.status == "source_error"
    assert await metal_db.slots() == []


async def test_protected_claim_rechecks_slot_after_commit_and_before_http(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    before = RECEIVED.replace(hour=3, minute=54, second=59)
    after = before + timedelta(seconds=1)
    moments = iter((before, before, before, after, after))

    def denied(_: httpx.Request) -> httpx.Response:
        pytest.fail("A protected claim cannot send after its UTC slot")

    async with httpx.AsyncClient(transport=httpx.MockTransport(denied)) as provider:
        refused = await run_metal_cycle(
            sessionmaker=metal_db.scheduler,
            http=provider,
            expected=CollectorClaim("worldspotrate", before.date(), 1),
            clock=lambda: next(moments),
        )
    assert refused.status == "source_error"
    (spent,) = await metal_db.slots()
    assert (spent.slot, spent.state, spent.results) == (
        1,
        "failed",
        {"reason": "collection_claim_unavailable"},
    )

    via_retry = ControlledClock(after)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: stream_response(daily_body()))
    ) as provider:
        accepted = await run_metal_cycle(
            sessionmaker=metal_db.scheduler,
            http=provider,
            expected=CollectorClaim("worldspotrate", after.date(), 2),
            clock=via_retry,
        )
    assert accepted.status == "ok" and accepted.accepted == 3
    assert [(row.slot, row.state) for row in await metal_db.slots()] == [
        (1, "failed"),
        (2, "complete"),
    ]


async def test_one_shot_spends_exactly_the_admitted_slot_and_stops_before_transport(
    metal_db: MetalDatastores, monkeypatch: pytest.MonkeyPatch
) -> None:
    await metal_db.review(1)
    clock = ControlledClock()
    claim = CollectorClaim("worldspotrate", clock.now.date(), 1)
    calls = 0

    def fixture_client() -> httpx.AsyncClient:
        nonlocal calls
        calls += 1
        return httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: stream_response(daily_body()))
        )

    monkeypatch.setattr(metal_readiness, "new_daily_client", fixture_client)
    for denied, enabled in (
        (CollectorClaim("wrong_source", clock.now.date(), 1), True),
        (claim, False),
    ):
        with pytest.raises(ReadinessRefused, match="collection_slot_unavailable"):
            await collect_once(metal_db.scheduler, denied, collection_enabled=enabled, clock=clock)
    assert calls == 0
    assert await metal_db.slots() == []
    with pytest.raises(ReadinessRefused, match="scheduler_role_required"):
        await collect_once(
            async_sessionmaker(metal_db.owner), claim, collection_enabled=True, clock=clock
        )
    assert calls == 0

    report, success = await collect_once(
        metal_db.scheduler, claim, collection_enabled=True, clock=clock
    )
    assert success and report.ready and calls == 1
    assert [(row.slot, row.state) for row in report.collection.slots] == [(1, "complete")]
    with pytest.raises(ReadinessRefused, match="collection_slot_unavailable"):
        await collect_once(metal_db.scheduler, claim, collection_enabled=True, clock=clock)
    assert calls == 1


@pytest.mark.parametrize("outcome", ["complete", "carried", "expired"])
async def test_initial_daytime_collection_is_bounded_and_atomic(
    metal_db: MetalDatastores, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    await metal_db.review(1)
    start = RECEIVED.replace(hour=10, minute=0)
    window = InitialCollection(start, start + timedelta(minutes=45))
    clock = ControlledClock(start)
    calls = 0

    def transport(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if outcome == "expired":
            clock.now = window.ends_at
        closes = ("3829", *CLOSES[1:]) if outcome == "carried" else CLOSES
        return stream_response(daily_body(closes=closes))

    monkeypatch.setattr(
        metal_readiness,
        "new_daily_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport)),
    )
    for denied, enabled in (
        (InitialCollection(start + timedelta(seconds=1), window.ends_at), True),
        (InitialCollection(start - timedelta(days=1), window.ends_at), True),
        (window, False),
    ):
        with pytest.raises(ReadinessRefused, match="initial_collection_unavailable"):
            await collect_initial(
                metal_db.scheduler, denied, collection_enabled=enabled, clock=clock
            )
    assert calls == 0
    if outcome == "complete":
        report = await collect_initial(
            metal_db.scheduler, window, collection_enabled=True, clock=clock
        )
        assert report.ready and not report.collection.slots
        assert report.collection.next_slot_at == RECEIVED + timedelta(days=1)
        assert all(
            market.eligible and market.mark and market.mark.price_date == DAY
            for market in report.markets
        )
        with pytest.raises(ReadinessRefused, match="initial_collection_unavailable"):
            await collect_initial(metal_db.scheduler, window, collection_enabled=True, clock=clock)
        assert set(await metal_db.marks()) == {"XAU", "XAG", "XPT"}
    else:
        with pytest.raises(
            ReadinessRefused,
            match=(
                "initial_collection_incomplete"
                if outcome == "carried"
                else "request_deadline_passed"
            ),
        ):
            await collect_initial(metal_db.scheduler, window, collection_enabled=True, clock=clock)
        assert await metal_db.marks() == {}
    assert calls == 1
    assert await metal_db.slots() == []
    if outcome == "complete":
        clock.now = RECEIVED + timedelta(days=1)
        next_day = DAY + timedelta(days=1)
        next_prices = ("3833", "47", "1391")
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: stream_response(daily_body(day=next_day, closes=next_prices))
            )
        ) as provider:
            result = await run_metal_cycle(
                sessionmaker=metal_db.scheduler, http=provider, clock=clock
            )
        assert result.accepted == 3
        assert {mark.price_date for mark in (await metal_db.marks()).values()} == {next_day}
        (slot,) = await metal_db.slots()
        assert slot.utc_day == clock.now.date() and slot.slot == 1 and slot.state == "complete"


@pytest.mark.parametrize(("value", "enabled"), [(None, False), ("false", False), ("true", True)])
def test_effective_scheduler_settings_keep_collection_default_off(
    monkeypatch: pytest.MonkeyPatch, value: str | None, enabled: bool
) -> None:
    if value is None:
        monkeypatch.delenv("METAL_COLLECTION_ENABLED", raising=False)
    else:
        monkeypatch.setenv("METAL_COLLECTION_ENABLED", value)
    assert SchedulerSettings().metal_collection_enabled is enabled
