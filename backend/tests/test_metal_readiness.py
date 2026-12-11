from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.tasks.metal_readiness import ReadinessRefused, read_status
from app.tasks.metal_scheduler import run_metal_cycle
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
    assert report.schema_revision == "0033"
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
