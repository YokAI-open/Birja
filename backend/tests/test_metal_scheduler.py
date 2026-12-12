from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.metal_bootstrap import (
    METAL_ROSTER,
    MetalReviewInput,
    MetalReviewScope,
    apply_metal_source_review,
    enroll_metal_roster,
)
from app.models.metal import MetalCollectionSlot, MetalObservation
from app.models.price import Coin
from app.services.metal_qualification import REQUIRED_RECEIPT_FIELDS, REQUIRED_USES
from app.tasks.metal_scheduler import run_metal_cycle
from tests.test_metal_daily import CLOSES, DAY, RECEIVED, daily_body, stream_response
from tests.test_migrations import test_migration_url


@dataclass
class ControlledClock:
    now: datetime = RECEIVED

    def __call__(self) -> datetime:
        return self.now


@dataclass
class MetalDatastores:
    owner: AsyncEngine
    migrator: AsyncEngine
    scheduler: async_sessionmaker[AsyncSession]

    async def review(
        self, revision: int, *, valid_until: datetime | None = None, withdrawn: bool = False
    ) -> None:
        scope = MetalReviewScope(
            terms_revision="Isolated CC BY 4.0 reference",
            purposes=REQUIRED_USES,
            receipt_fields=REQUIRED_RECEIPT_FIELDS | {"price_date"},
            retention_conditions="Retain source credit",
            retirement_terms="Preserve admitted evidence",
        )
        packet = MetalReviewInput(
            revision=revision,
            source="worldspotrate",
            endpoint="https://worldspotrate.com/api/data/metals-daily.csv",
            basis="utc_daily_composite_close",
            terms_url="https://worldspotrate.com/data/",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            reviewed_at=RECEIVED - timedelta(days=1),
            valid_until=valid_until or RECEIVED + timedelta(days=30),
            withdrawn=withdrawn,
            scopes=dict.fromkeys(METAL_ROSTER, scope),
        )
        async with self.migrator.begin() as conn:
            await apply_metal_source_review(conn, packet, now=RECEIVED)

    async def slots(self) -> list[MetalCollectionSlot]:
        async with async_sessionmaker(self.owner)() as db:
            return list(
                await db.scalars(
                    select(MetalCollectionSlot).order_by(
                        MetalCollectionSlot.utc_day, MetalCollectionSlot.slot
                    )
                )
            )

    async def marks(self) -> dict[str, MetalObservation]:
        async with async_sessionmaker(self.owner)() as db:
            rows = await db.execute(
                select(Coin.symbol, MetalObservation)
                .join(MetalObservation, MetalObservation.coin_id == Coin.id)
                .order_by(MetalObservation.price_date)
            )
            return {symbol: mark for symbol, mark in rows}


@pytest_asyncio.fixture
async def metal_db(engine: AsyncEngine, migrated: None) -> AsyncIterator[MetalDatastores]:
    async def clear() -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE portfolio_daily_metal_values, metal_collection_slots, "
                    "metal_fill_facts, "
                    "metal_observations, metal_source_reviews"
                )
            )

    await clear()
    migrator = create_async_engine(test_migration_url())
    scheduler = create_async_engine(engine.url)

    @event.listens_for(scheduler.sync_engine, "begin")
    def assume_scheduler(conn: object) -> None:
        from sqlalchemy.engine import Connection

        assert isinstance(conn, Connection)
        conn.exec_driver_sql("SET LOCAL ROLE birja_scheduler")

    try:
        async with migrator.begin() as conn:
            await enroll_metal_roster(conn)
        sessions = async_sessionmaker(scheduler)
        async with sessions() as db:
            assert await db.scalar(text("SELECT current_user")) == "birja_scheduler"
        yield MetalDatastores(engine, migrator, sessions)
    finally:
        await scheduler.dispose()
        await migrator.dispose()
        await clear()


@pytest.mark.parametrize("offset", [-1, 225])
async def test_cycle_does_not_dispatch_outside_daily_window(
    metal_db: MetalDatastores, offset: int
) -> None:
    await metal_db.review(1)
    clock = ControlledClock(RECEIVED + timedelta(minutes=offset))

    def denied(_: httpx.Request) -> httpx.Response:
        pytest.fail("No source collection outside the approved UTC slots")

    async with httpx.AsyncClient(transport=httpx.MockTransport(denied)) as http:
        assert (
            await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        ).accepted == 0
    assert await metal_db.slots() == []


async def test_daily_budget_survives_overlap_and_restart_with_partial_publication(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    clock = ControlledClock()
    began = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def first(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        began.set()
        await release.wait()
        return stream_response(daily_body(closes=("3829", *CLOSES[1:])))

    async with httpx.AsyncClient(transport=httpx.MockTransport(first)) as http:
        work = asyncio.create_task(
            run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        )
        try:
            await asyncio.wait_for(began.wait(), timeout=6)
            (reserved,) = await metal_db.slots()
            assert (reserved.slot, reserved.state) == (1, "reserved")
            competing = await run_metal_cycle(
                sessionmaker=metal_db.scheduler, http=http, clock=clock
            )
            assert competing.accepted == 0
            assert calls == 1
        finally:
            release.set()
            first_result = await work
        assert (first_result.accepted, first_result.rejected) == (2, 1)

    clock.now += timedelta(hours=3, minutes=40)

    def retry(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return stream_response(daily_body(closes=(CLOSES[0], "47.1", "1401")))

    async with httpx.AsyncClient(transport=httpx.MockTransport(retry)) as http:
        retry_result = await run_metal_cycle(
            sessionmaker=metal_db.scheduler, http=http, clock=clock
        )
        assert (retry_result.accepted, retry_result.rejected) == (1, 0)
        await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)

    assert calls == 2
    first_slot, second_slot = await metal_db.slots()
    assert first_slot.results == {
        "XAU": "daily_carried_or_unverified",
        "XAG": "advanced",
        "XPT": "advanced",
    }
    assert second_slot.results == {
        "XAU": "advanced",
        "XAG": "already_admitted",
        "XPT": "already_admitted",
    }
    marks = await metal_db.marks()
    assert {mark.price_date for mark in marks.values()} == {DAY}
    assert all(
        mark.valid_until == mark.observed_at + timedelta(hours=52) for mark in marks.values()
    )
    assert [marks[symbol].price for symbol in METAL_ROSTER] == list(map(Decimal, CLOSES))
    assert marks["XAG"].published_at == RECEIVED


async def test_missed_first_slot_uses_only_retry_and_keeps_old_deadline(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    clock = ControlledClock(RECEIVED + timedelta(hours=3, minutes=40))
    calls = 0

    def publish(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return stream_response(daily_body())

    async with httpx.AsyncClient(transport=httpx.MockTransport(publish)) as http:
        assert (
            await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        ).accepted == 3
        await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        clock.now += timedelta(days=1)
        assert (
            await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        ).accepted == 0
    assert calls == 2
    original, stale = await metal_db.slots()
    assert (original.slot, stale.slot) == (2, 2)
    assert stale.results == {"reason": "daily_date_unavailable"}
    assert {mark.valid_until for mark in (await metal_db.marks()).values()} == {
        RECEIVED + timedelta(hours=27, minutes=45)
    }


@pytest.mark.parametrize("change", ["deadline", "expired_review", "withdrawn", "replacement"])
async def test_late_or_unreviewed_result_cannot_create_an_observation(
    metal_db: MetalDatastores, change: str
) -> None:
    clock = ControlledClock()
    expires = clock.now + timedelta(seconds=2) if change == "expired_review" else None
    await metal_db.review(1, valid_until=expires)

    async def response(_: httpx.Request) -> httpx.Response:
        if change == "deadline":
            clock.now += timedelta(seconds=5)
        elif expires is not None:
            clock.now = expires
        else:
            await metal_db.review(2, withdrawn=change == "withdrawn")
        return stream_response(daily_body())

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as http:
        result = await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        assert (result.status, result.accepted, result.rejected) == ("source_error", 0, 3)
    assert await metal_db.marks() == {}
    (slot,) = await metal_db.slots()
    assert slot.state == "failed"
    expected = (
        "request_deadline_passed"
        if change in {"deadline", "expired_review"}
        else "review_unavailable"
    )
    assert slot.results == {"reason": expected}


async def test_cancelled_reservation_is_spent_and_retry_after_failed_request_is_allowed(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    clock = ControlledClock()
    started = asyncio.Event()
    calls = 0

    async def stalled(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("Cancelled request resumed")

    async with httpx.AsyncClient(transport=httpx.MockTransport(stalled)) as http:
        task = asyncio.create_task(
            run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=6)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        clock.now += timedelta(seconds=5)
        await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
    (abandoned,) = await metal_db.slots()
    assert abandoned.state == "reserved"
    assert abandoned.finished_at is None

    def rate_limited(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429)

    clock.now = RECEIVED + timedelta(hours=3, minutes=40)
    async with httpx.AsyncClient(transport=httpx.MockTransport(rate_limited)) as http:
        result = await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        assert result.status == "source_error"
    assert calls == 2
    assert (await metal_db.slots())[1].results == {"reason": "provider_rate_limited"}


async def test_retry_window_does_not_overlap_a_late_first_request(
    metal_db: MetalDatastores,
) -> None:
    await metal_db.review(1)
    clock = ControlledClock(RECEIVED + timedelta(hours=3, minutes=39, seconds=59))
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def response(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await release.wait()
            return httpx.Response(429)
        return stream_response(daily_body())

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as http:
        task = asyncio.create_task(
            run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=6)
            clock.now += timedelta(seconds=1)
            await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
            assert calls == 1
            assert len(await metal_db.slots()) == 1
        finally:
            release.set()
            assert (await task).status == "source_error"
        result = await run_metal_cycle(sessionmaker=metal_db.scheduler, http=http, clock=clock)
        assert result.accepted == 3
    assert calls == 2


@pytest.mark.parametrize("enabled,raises", [(False, False), (True, False), (True, True)])
async def test_scheduler_main_wires_and_closes_the_configured_metal_loop(
    monkeypatch, enabled, raises
):
    from app.core.config import SchedulerSettings
    from app.services import metal_daily
    from app.tasks import metal_scheduler, scheduler

    monkeypatch.setenv("METAL_COLLECTION_ENABLED", str(enabled).lower())
    settings = SchedulerSettings()
    assert settings.metal_collection_enabled is enabled
    monkeypatch.setattr(scheduler, "get_scheduler_settings", lambda: settings)
    observed = []
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: httpx.Response(200)))

    async def record_cycle(*, sessionmaker, http):
        assert http is client
        if raises:
            raise RuntimeError("synthetic controlled worker error")
        return scheduler.CycleResult("ok", accepted=3)

    async def run_one(*, cycle, interval, stop, heartbeat=scheduler.HEARTBEAT_PATH):
        if cycle.__name__ == "metal_cycle":
            assert heartbeat is None
            assert interval == metal_scheduler.CHECK_INTERVAL_SECONDS
            observed.append(await cycle())

    monkeypatch.setattr(metal_daily, "new_daily_client", lambda: client)
    monkeypatch.setattr(metal_scheduler, "run_metal_cycle", record_cycle)
    monkeypatch.setattr(scheduler, "run", run_one)
    try:
        await scheduler.amain(asyncio.Event())
        expected = scheduler.CycleResult(
            "source_error" if raises else "ok", accepted=0 if raises else 3
        )
        assert observed == ([expected] if enabled else [])
        assert client.is_closed is enabled
    finally:
        await client.aclose()
