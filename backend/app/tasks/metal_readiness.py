"""Private operations checks for the installed daily metal collector."""

import argparse
import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import SchedulerSettings, get_scheduler_settings
from app.db.connection import database_connect_args
from app.db.metal_bootstrap import METAL_ROSTER, METAL_SOURCE
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.metal import MetalCollectionSlot, MetalObservation, MetalSourceReview
from app.schemas.metals import MetalMarkOut
from app.services.metal_daily import DailySourceError, new_daily_client
from app.services.metal_markets import MetalMarketState, list_metal_markets
from app.services.metal_trading import executable_mark
from app.services.trade_math import TradeRefused
from app.tasks.metal_scheduler import (
    _FIRST,
    _RETRY,
    _STOP,
    CollectorClaim,
    InitialCollection,
    _current_review,
    _scopes,
    _utc_now,
    collection_slot_at,
    run_initial_metal_collection,
    run_metal_cycle,
)

_SCHEDULER_ROLE = "birja_scheduler"


class ReadinessRefused(RuntimeError):
    """Keep operator errors finite and independent of connection details."""


class ReviewStatus(BaseModel):
    source: str
    revision: int
    digest: str
    reviewed_at: datetime
    valid_until: datetime
    withdrawn: bool


class MarketStatus(BaseModel):
    symbol: str
    state: str
    eligible: bool
    trade_valid_until: datetime | None = None
    mark: MetalMarkOut | None = None
    observation_review_revision: int | None = None


class SlotStatus(BaseModel):
    utc_day: date
    slot: int
    review_revision: int
    state: str
    reserved_at: datetime
    deadline: datetime
    finished_at: datetime | None
    results: dict[str, object] | None


class CollectionStatus(BaseModel):
    current_slot: int | None
    can_advance: bool
    next_slot_at: datetime | None
    next_slot: int | None
    slots: list[SlotStatus]


class MetalReadiness(BaseModel):
    schema_revision: str
    checked_at: datetime
    collection_enabled: bool
    ready: bool
    refusals: list[str]
    review: ReviewStatus | None
    markets: list[MarketStatus]
    trade_valid_until: datetime | None
    collection: CollectionStatus


async def _require_scheduler(db: AsyncSession) -> None:
    if await db.scalar(text("SELECT current_user")) != _SCHEDULER_ROLE:
        raise ReadinessRefused("scheduler_role_required")


def _market_status(symbol: str, market: MetalMarketState | None) -> MarketStatus:
    if market is None:
        return MarketStatus(symbol=symbol, state="roster_unavailable", eligible=False)
    try:
        _, deadline = executable_mark(market)
    except TradeRefused:
        deadline = None
    return MarketStatus(
        symbol=symbol,
        state=market.state,
        eligible=deadline is not None,
        trade_valid_until=deadline,
        mark=MetalMarkOut.from_observation(market.mark) if market.mark is not None else None,
        observation_review_revision=market.mark.review_revision
        if market.mark is not None
        else None,
    )


def _review_status(review: MetalSourceReview | None) -> ReviewStatus | None:
    if review is None:
        return None
    return ReviewStatus.model_validate(review, from_attributes=True)


def _next_slot(
    now: datetime,
    review_deadline: datetime,
    slots: list[MetalCollectionSlot],
    *,
    full_day: bool,
) -> tuple[datetime | None, int | None]:
    day = now.date()
    today = [row for row in slots if row.utc_day == day]
    taken = {row.slot for row in today}
    in_flight = max((row.deadline for row in today if row.state == "reserved"), default=now)
    earliest = max(now, in_flight)
    windows = (
        (1, datetime.combine(day, _FIRST, UTC), datetime.combine(day, _RETRY, UTC)),
        (2, datetime.combine(day, _RETRY, UTC), datetime.combine(day, _STOP, UTC)),
    )
    for slot, starts_at, ends_at in windows:
        available_at = max(earliest, starts_at)
        if (
            slot not in taken
            and (slot != 2 or not full_day)
            and available_at < min(ends_at, review_deadline)
        ):
            return available_at, slot
    tomorrow = datetime.combine(day + timedelta(days=1), _FIRST, UTC)
    return (tomorrow, 1) if tomorrow < review_deadline else (None, None)


async def read_status(
    sessions: async_sessionmaker[AsyncSession],
    *,
    collection_enabled: bool,
    clock: Callable[[], datetime] = _utc_now,
) -> MetalReadiness:
    """Measure admission, prices and durable progress without provider work."""
    async with sessions.begin() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        await _require_scheduler(db)
        revision = await require_schema(await db.connection(), consumer="metal_daily")
        now = clock()
        if now.utcoffset() != timedelta():
            raise ReadinessRefused("utc_clock_required")
        review = await _current_review(db)
        states = {row.symbol: row for row in await list_metal_markets(db, as_of=now)}
        market_status = [_market_status(symbol, states.get(symbol)) for symbol in METAL_ROSTER]
        completed_day = now.date() - timedelta(days=1)
        slots = list(
            await db.scalars(
                select(MetalCollectionSlot)
                .where(MetalCollectionSlot.utc_day.between(completed_day, now.date()))
                .order_by(MetalCollectionSlot.utc_day, MetalCollectionSlot.slot)
            )
        )
        complete_roster = states.keys() == METAL_ROSTER.keys()
        complete_day = False
        if complete_roster:
            coin_ids = {row.coin_id for row in states.values()}
            admitted = set(
                await db.scalars(
                    select(MetalObservation.coin_id).where(
                        MetalObservation.coin_id.in_(coin_ids),
                        MetalObservation.price_date == completed_day,
                    )
                )
            )
            complete_day = admitted == coin_ids

        refusals = []
        if not collection_enabled:
            refusals.append("collection_disabled")
        review_admitted = review is not None and _scopes(review, now) is not None
        if not review_admitted:
            refusals.append("review_unavailable")
        if not complete_roster:
            refusals.append("roster_unavailable")
        trading_deadlines = [
            row.trade_valid_until for row in market_status if row.trade_valid_until is not None
        ]
        trade_valid_until = (
            min(trading_deadlines) if len(trading_deadlines) == len(METAL_ROSTER) else None
        )
        if trade_valid_until is None:
            refusals.append("market_unavailable")
        next_at, next_slot = None, None
        if collection_enabled and complete_roster and review is not None and review_admitted:
            next_at, next_slot = _next_slot(now, review.valid_until, slots, full_day=complete_day)
            if next_at is None:
                refusals.append("collection_window_unavailable")
        return MetalReadiness(
            schema_revision=revision,
            checked_at=now,
            collection_enabled=collection_enabled,
            ready=not refusals,
            refusals=refusals,
            review=_review_status(review),
            markets=market_status,
            trade_valid_until=trade_valid_until,
            collection=CollectionStatus(
                current_slot=collection_slot_at(now),
                can_advance=next_at is not None,
                next_slot_at=next_at,
                next_slot=next_slot,
                slots=[SlotStatus.model_validate(slot, from_attributes=True) for slot in slots],
            ),
        )


def _validate_connection(settings: SchedulerSettings) -> None:
    if settings.env == "prod" and make_url(settings.database_url).username != _SCHEDULER_ROLE:
        raise ReadinessRefused("scheduler_role_required")


async def collect_once(
    sessions: async_sessionmaker[AsyncSession],
    claim: CollectorClaim,
    *,
    collection_enabled: bool,
    clock: Callable[[], datetime] = _utc_now,
) -> tuple[MetalReadiness, bool]:
    """Run only the existing collection cycle after a protected host claim."""
    before = await read_status(sessions, collection_enabled=collection_enabled, clock=clock)
    if (
        before.review is None
        or not claim.matches(before.review.source, before.checked_at)
        or before.collection.next_slot_at != before.checked_at
        or before.collection.next_slot != claim.slot
    ):
        raise ReadinessRefused("collection_slot_unavailable")

    async with new_daily_client() as provider:
        result = await run_metal_cycle(
            sessionmaker=sessions, http=provider, clock=clock, expected=claim
        )
    after = await read_status(sessions, collection_enabled=collection_enabled, clock=clock)
    completed = result.status == "ok" and any(
        slot.utc_day == claim.utc_day
        and slot.slot == claim.slot
        and slot.state == "complete"
        and slot.reserved_at >= before.checked_at
        for slot in after.collection.slots
    )
    return after, completed


async def collect_initial(
    sessions: async_sessionmaker[AsyncSession],
    window: InitialCollection,
    *,
    collection_enabled: bool,
    clock: Callable[[], datetime] = _utc_now,
) -> MetalReadiness:
    before = await read_status(sessions, collection_enabled=collection_enabled, clock=clock)
    if (
        not window.contains(before.checked_at)
        or before.refusals != ["market_unavailable"]
        or before.review is None
        or before.review.source != METAL_SOURCE
        or before.collection.slots
        or any(market.mark is not None for market in before.markets)
    ):
        raise ReadinessRefused("initial_collection_unavailable")
    try:
        async with new_daily_client() as provider, sessions.begin() as db:
            await run_initial_metal_collection(
                db, provider, window, clock, review_revision=before.review.revision
            )
    except DailySourceError as exc:
        raise ReadinessRefused(exc.reason) from None
    return await read_status(sessions, collection_enabled=collection_enabled, clock=clock)


async def _run(claim: CollectorClaim | None, initial: InitialCollection | None = None) -> int:
    settings = get_scheduler_settings()
    _validate_connection(settings)
    if (claim is not None or initial is not None) and settings.env != "prod":
        raise ReadinessRefused("production_scheduler_required")
    engine = create_async_engine(
        settings.database_url, connect_args=database_connect_args(settings)
    )
    try:
        sessions = async_sessionmaker(engine)
        enabled = settings.metal_collection_enabled
        collected = True
        if initial is not None:
            status = await collect_initial(sessions, initial, collection_enabled=enabled)
        elif claim is not None:
            status, collected = await collect_once(sessions, claim, collection_enabled=enabled)
        else:
            status = await read_status(sessions, collection_enabled=enabled)
    finally:
        await engine.dispose()
    payload = status.model_dump(mode="json")
    if claim is not None:
        payload["claimed_collection_completed"] = collected
    if initial is not None:
        payload["initial_collection_completed"] = True
    print(json.dumps(payload))
    return 0 if status.ready and collected else 1


def _utc_day(value: str) -> date:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD") from None
    if day.isoformat() != value:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD")
    return day


def _utc_datetime(value: str) -> datetime:
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected an ISO 8601 UTC timestamp") from None
    if at.utcoffset() != timedelta():
        raise argparse.ArgumentTypeError("expected an ISO 8601 UTC timestamp")
    return at


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--collect-once", action="store_true")
    mode.add_argument("--collect-initial", action="store_true")
    parser.add_argument("--expected-source", choices=(METAL_SOURCE,))
    parser.add_argument("--expected-utc-day", type=_utc_day)
    parser.add_argument("--expected-slot", type=int, choices=(1, 2))
    parser.add_argument("--maintenance-start", type=_utc_datetime)
    parser.add_argument("--maintenance-end", type=_utc_datetime)
    args = parser.parse_args()
    expected = (args.expected_source, args.expected_utc_day, args.expected_slot)
    claim = None
    if args.collect_once:
        if not all(value is not None for value in expected):
            parser.error("--collect-once requires the expected source, UTC day and slot")
        claim = CollectorClaim(*expected)
    elif any(value is not None for value in expected):
        parser.error("claim arguments require --collect-once")
    initial = None
    if args.collect_initial:
        if args.maintenance_start is None or args.maintenance_end is None:
            parser.error("--collect-initial requires a UTC maintenance start and end")
        initial = InitialCollection(args.maintenance_start, args.maintenance_end)
    elif args.maintenance_start is not None or args.maintenance_end is not None:
        parser.error("maintenance arguments require --collect-initial")
    try:
        result = asyncio.run(_run(claim, initial))
    except (ReadinessRefused, SchemaAdmissionError) as exc:
        print(json.dumps({"ready": False, "refusals": [str(exc)]}))
        result = 1
    except OSError, SQLAlchemyError, ValueError:
        print(json.dumps({"ready": False, "refusals": ["readiness_unavailable"]}))
        result = 1
    raise SystemExit(result)


if __name__ == "__main__":
    main()
