"""Use two durable UTC slots for the single qualified daily metal product."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import httpx
from pydantic import ValidationError
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.metal_bootstrap import METAL_ROSTER, METAL_SOURCE, MetalReviewScope, lock_metal_symbol
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.metal import MetalCollectionSlot, MetalObservation, MetalSourceReview
from app.models.price import Coin
from app.services.accounts import STARTING_CASH
from app.services.metal_daily import (
    QUOTE_AGE,
    REQUEST_SECONDS,
    WARN_BYTES,
    DailySourceError,
    completed_rows,
    daily_reference,
    daily_rows,
    fetch_daily_csv,
)
from app.services.metal_qualification import (
    REQUIRED_RECEIPT_FIELDS,
    REQUIRED_USES,
    MetalRefused,
    UsageReview,
    qualify_observation,
)
from app.tasks.scheduler import CycleResult

logger = logging.getLogger(__name__)
CHECK_INTERVAL_SECONDS = 15
_REQUEST_BUDGET = timedelta(seconds=REQUEST_SECONDS)
_FIRST = time(0, 15)
_RETRY = time(3, 55)
_STOP = time(4)
_REVIEW_WARNING = timedelta(days=3)
_DAY_LOCK_NAMESPACE = 1026033002


@dataclass(frozen=True, slots=True)
class CollectorClaim:
    source: str
    utc_day: date
    slot: int

    def matches(self, source: str, now: datetime) -> bool:
        return (
            self.source == source
            and self.utc_day == now.date()
            and self.slot == collection_slot_at(now)
        )


@dataclass(frozen=True, slots=True)
class InitialCollection:
    starts_at: datetime
    ends_at: datetime

    def contains(self, now: datetime) -> bool:
        day = self.starts_at.date()
        return (
            self.starts_at.utcoffset() == self.ends_at.utcoffset() == now.utcoffset() == timedelta()
            and datetime.combine(day, _STOP, UTC)
            <= self.starts_at
            <= now
            < self.ends_at
            <= datetime.combine(day + timedelta(days=1), time.min, UTC)
        )


@dataclass(frozen=True, slots=True)
class Reservation:
    day: date
    slot: int
    review_revision: int
    reserved_at: datetime
    deadline: datetime


def _utc_now() -> datetime:
    return datetime.now(UTC)


def collection_slot_at(now: datetime) -> int | None:
    if now.utcoffset() != timedelta() or not _FIRST <= now.time() < _STOP:
        return None
    return 1 if now.time() < _RETRY else 2


async def _current_review(db: AsyncSession) -> MetalSourceReview | None:
    result = await db.scalars(
        select(MetalSourceReview).order_by(MetalSourceReview.revision.desc()).limit(1)
    )
    return result.one_or_none()


def _scopes(review: MetalSourceReview | None, now: datetime) -> dict[str, MetalReviewScope] | None:
    if review is None or review.withdrawn or not review.reviewed_at <= now < review.valid_until:
        return None
    if review.scopes.keys() != METAL_ROSTER.keys():
        return None
    try:
        scopes = {
            symbol: MetalReviewScope.model_validate(value)
            for symbol, value in review.scopes.items()
        }
    except ValidationError:
        return None
    if any(
        not scope.purposes >= REQUIRED_USES
        or not scope.receipt_fields >= (REQUIRED_RECEIPT_FIELDS | {"price_date"})
        or not all(
            value.strip()
            for value in (scope.terms_revision, scope.retention_conditions, scope.retirement_terms)
        )
        for scope in scopes.values()
    ):
        return None
    return scopes


async def _coins(db: AsyncSession) -> dict[str, int]:
    result = await db.execute(
        select(Coin.symbol, Coin.id).where(
            Coin.asset_class == "metal", Coin.is_active.is_(True), Coin.symbol.in_(METAL_ROSTER)
        )
    )
    return {symbol: coin_id for symbol, coin_id in result}


async def _lock_collection_day(db: AsyncSession, day: date) -> None:
    await db.execute(
        text("SELECT pg_catalog.pg_advisory_xact_lock(:namespace,:day)"),
        {"namespace": _DAY_LOCK_NAMESPACE, "day": day.toordinal()},
    )


async def _reserve(
    db: AsyncSession, day: date, clock: Callable[[], datetime], expected: CollectorClaim | None
) -> Reservation | None:
    await require_schema(await db.connection(), consumer="metal")
    await _lock_collection_day(db, day)
    now = clock()
    slot = collection_slot_at(now)
    if now.date() != day or slot is None:
        return None
    prior = list(
        await db.scalars(select(MetalCollectionSlot).where(MetalCollectionSlot.utc_day == day))
    )
    if any(row.slot == slot or row.state == "reserved" and now < row.deadline for row in prior):
        return None
    review = await _current_review(db)
    if (
        review is None
        or _scopes(review, now) is None
        or (expected is not None and not expected.matches(review.source, now))
    ):
        return None
    coins = await _coins(db)
    if coins.keys() != METAL_ROSTER.keys():
        return None
    if slot == 2:
        admitted = await db.scalars(
            select(MetalObservation.coin_id).where(
                MetalObservation.coin_id.in_(coins.values()),
                MetalObservation.price_date == day - timedelta(days=1),
            )
        )
        if set(admitted) == set(coins.values()):
            return None
    if expected is not None:
        now = clock()
        if not expected.matches(review.source, now) or _scopes(review, now) is None:
            return None
    deadline = min(now + _REQUEST_BUDGET, review.valid_until, datetime.combine(day, _STOP, UTC))
    row_id = await db.scalar(
        insert(MetalCollectionSlot)
        .values(
            utc_day=day,
            slot=slot,
            review_revision=review.revision,
            reserved_at=now,
            deadline=deadline,
            state="reserved",
        )
        .on_conflict_do_nothing(
            index_elements=[MetalCollectionSlot.utc_day, MetalCollectionSlot.slot]
        )
        .returning(MetalCollectionSlot.slot)
    )
    if row_id is None:
        return None
    if review.valid_until - now <= _REVIEW_WARNING:
        logger.warning("metal source review nears expiry valid_until=%s", review.valid_until)
    return Reservation(day, slot, review.revision, now, deadline)


def _authority(
    review: MetalSourceReview | None, reserved: Reservation, now: datetime
) -> dict[str, MetalReviewScope] | None:
    if review is None or review.revision != reserved.review_revision:
        return None
    return _scopes(review, now)


def _same_reservation(persisted: MetalCollectionSlot | None, reserved: Reservation) -> bool:
    return (
        persisted is not None
        and persisted.state == "reserved"
        and persisted.review_revision == reserved.review_revision
        and persisted.reserved_at == reserved.reserved_at
        and persisted.deadline == reserved.deadline
    )


async def _record(
    db: AsyncSession,
    reserved: Reservation,
    *,
    finished_at: datetime,
    state: str,
    results: dict[str, str],
    byte_count: int | None,
) -> bool:
    recorded = await db.scalar(
        update(MetalCollectionSlot)
        .where(
            MetalCollectionSlot.utc_day == reserved.day,
            MetalCollectionSlot.slot == reserved.slot,
            MetalCollectionSlot.review_revision == reserved.review_revision,
            MetalCollectionSlot.state == "reserved",
        )
        .values(
            finished_at=max(finished_at, reserved.reserved_at),
            byte_count=byte_count,
            state=state,
            results=results,
        )
        .returning(MetalCollectionSlot.slot)
    )
    return recorded is not None


async def _publish(
    db: AsyncSession,
    reserved: Reservation,
    *,
    body: bytes,
    received_at: datetime,
    clock: Callable[[], datetime],
) -> CycleResult:
    # Parsing is bounded and finishes before taking any database locks.
    authored = completed_rows(daily_rows(body, runtime_bounds=True), received_at)
    for symbol in METAL_ROSTER:
        await lock_metal_symbol(db, symbol)
    persisted = await db.get(MetalCollectionSlot, (reserved.day, reserved.slot))
    if not _same_reservation(persisted, reserved):
        raise DailySourceError("reservation_unavailable", byte_count=len(body))
    review = await _current_review(db)
    coins = await _coins(db)
    latest = {
        row.coin_id: row
        for row in await db.scalars(
            select(MetalObservation)
            .where(MetalObservation.coin_id.in_(coins.values()))
            .distinct(MetalObservation.coin_id)
            .order_by(MetalObservation.coin_id, MetalObservation.price_date.desc())
        )
    }
    now = clock()
    scopes = _authority(review, reserved, now)
    if not reserved.reserved_at <= received_at <= now < reserved.deadline:
        raise DailySourceError("request_deadline_passed", byte_count=len(body))
    if review is None or scopes is None:
        raise DailySourceError("review_unavailable", byte_count=len(body))
    if authored is None:
        raise DailySourceError("daily_date_unavailable", byte_count=len(body))
    if coins.keys() != METAL_ROSTER.keys():
        raise DailySourceError("roster_unavailable", byte_count=len(body))

    results = await _publish_observations(
        db, review, scopes, coins, latest, authored, received_at, now
    )
    accepted = sum(value == "advanced" for value in results.values())
    rejected = sum(value not in {"advanced", "already_admitted"} for value in results.values())
    state = "failed" if rejected == len(METAL_ROSTER) else "complete"
    finished_at = clock()
    if not now <= finished_at < reserved.deadline:
        raise DailySourceError("request_deadline_passed", byte_count=len(body))
    recorded = await _record(
        db, reserved, finished_at=finished_at, state=state, results=results, byte_count=len(body)
    )
    if not recorded:
        raise DailySourceError("reservation_unavailable", byte_count=len(body))
    return CycleResult("source_error" if state == "failed" else "ok", accepted, rejected)


async def _publish_observations(
    db: AsyncSession,
    review: MetalSourceReview,
    scopes: dict[str, MetalReviewScope],
    coins: dict[str, int],
    latest: dict[int, MetalObservation],
    authored: tuple[date, dict[str, str], dict[str, str]],
    received_at: datetime,
    now: datetime,
) -> dict[str, str]:
    results: dict[str, str] = {}
    for symbol, coin_id in coins.items():
        old = latest.get(coin_id)
        day = authored[0]
        if old is not None and old.price_date >= day:
            results[symbol] = "already_admitted"
            continue
        try:
            observation, policy = daily_reference(
                *authored, symbol, received_at, exact_ledger_scale=True
            )
            scope = scopes[symbol]
            usage = UsageReview(
                observation.identity,
                review.terms_url,
                scope.terms_revision,
                review.reviewed_at,
                review.valid_until,
                scope.purposes,
                review.attribution,
                scope.receipt_fields,
                scope.retention_conditions,
                scope.retirement_terms,
            )
            qualified = qualify_observation(
                observation, usage, policy, as_of=now, starting_cash=STARTING_CASH
            )
            price = qualified.quote.bid
            if old is not None and old.price == price:
                raise DailySourceError("daily_carried_or_unverified")
        except (DailySourceError, MetalRefused) as exc:
            results[symbol] = exc.reason
            continue
        await db.execute(
            insert(MetalObservation).values(
                coin_id=coin_id,
                price_date=day,
                price=price,
                observed_at=observation.observed_at,
                published_at=received_at,
                next_publication_at=policy.next_publication_at,
                valid_until=observation.observed_at + QUOTE_AGE,
                review_revision=review.revision,
                source=review.source,
                basis=review.basis,
                terms_url=review.terms_url,
                license_url=review.license_url,
                attribution=review.attribution,
            )
        )
        results[symbol] = "advanced"
    return results


async def run_initial_metal_collection(
    db: AsyncSession,
    http: httpx.AsyncClient,
    window: InitialCollection,
    clock: Callable[[], datetime],
    *,
    review_revision: int,
) -> None:
    """Admit all three marks into a new ledger after the host records its attempt."""
    await require_schema(await db.connection(), consumer="metal")
    await _lock_collection_day(db, window.starts_at.date())
    for symbol in METAL_ROSTER:
        await lock_metal_symbol(db, symbol)
    if (
        await db.scalar(select(MetalObservation.id).limit(1)) is not None
        or await db.scalar(select(MetalCollectionSlot.slot).limit(1)) is not None
    ):
        raise DailySourceError("initial_collection_already_used")
    review = await _current_review(db)
    coins = await _coins(db)
    started_at = clock()
    if not window.contains(started_at):
        raise DailySourceError("initial_collection_window_unavailable")
    if (
        review is None
        or review.source != METAL_SOURCE
        or review.revision != review_revision
        or _scopes(review, started_at) is None
    ):
        raise DailySourceError("review_unavailable")
    if coins.keys() != METAL_ROSTER.keys():
        raise DailySourceError("roster_unavailable")
    deadline = min(started_at + _REQUEST_BUDGET, review.valid_until, window.ends_at)
    body = await fetch_daily_csv(http, budget_seconds=(deadline - started_at).total_seconds())
    received_at = clock()
    authored = completed_rows(daily_rows(body, runtime_bounds=True), received_at)
    checked_at = clock()
    if not started_at <= received_at <= checked_at < deadline:
        raise DailySourceError("request_deadline_passed")
    # The symbol locks also fence source review updates until this transaction ends.
    scopes = _scopes(review, checked_at)
    if scopes is None:
        raise DailySourceError("review_unavailable")
    if authored is None:
        raise DailySourceError("daily_date_unavailable")
    results = await _publish_observations(
        db, review, scopes, coins, {}, authored, received_at, checked_at
    )
    if set(results.values()) != {"advanced"}:
        raise DailySourceError("initial_collection_incomplete")
    if not checked_at <= clock() < deadline:
        raise DailySourceError("request_deadline_passed")


async def run_metal_cycle(
    *,
    sessionmaker: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    clock: Callable[[], datetime] = _utc_now,
    expected: CollectorClaim | None = None,
) -> CycleResult:
    """Reserve before I/O, publish atomically, and leave interrupted slots spent."""
    at = clock()
    if collection_slot_at(at) is None:
        return CycleResult("ok" if expected is None else "source_error")
    try:
        async with sessionmaker.begin() as db:
            reserved = await _reserve(db, at.date(), clock, expected)
    except SchemaAdmissionError as exc:
        logger.warning("metal daily schema refused reason=%s", exc.reason)
        return CycleResult("source_error")
    if reserved is None:
        return CycleResult("ok" if expected is None else "source_error")

    try:
        async with sessionmaker() as db:
            review = await _current_review(db)
            persisted = (
                await db.get(MetalCollectionSlot, (expected.utc_day, expected.slot))
                if expected is not None
                else None
            )
        dispatch_at = clock()
        if not reserved.reserved_at <= dispatch_at < reserved.deadline:
            raise DailySourceError("request_deadline_passed")
        if _authority(review, reserved, dispatch_at) is None:
            raise DailySourceError("review_unavailable")
        if expected is not None and (
            review is None
            or not expected.matches(review.source, dispatch_at)
            or not _same_reservation(persisted, reserved)
        ):
            raise DailySourceError("collection_claim_unavailable")
        body = await fetch_daily_csv(
            http, budget_seconds=(reserved.deadline - dispatch_at).total_seconds()
        )
        received_at = clock()
        if len(body) >= WARN_BYTES:
            logger.warning("metal daily response approaches byte cap bytes=%d", len(body))
        async with sessionmaker.begin() as db:
            result = await _publish(db, reserved, body=body, received_at=received_at, clock=clock)
        logger.info(
            "metal daily slot finished day=%s slot=%d bytes=%d advanced=%d refused=%d",
            reserved.day,
            reserved.slot,
            len(body),
            result.accepted,
            result.rejected,
        )
        return result
    except DailySourceError as exc:
        async with sessionmaker.begin() as db:
            await _record(
                db,
                reserved,
                finished_at=clock(),
                state="failed",
                results={"reason": exc.reason},
                byte_count=exc.byte_count,
            )
        logger.warning("metal daily slot refused slot=%d reason=%s", reserved.slot, exc.reason)
        return CycleResult("source_error", rejected=len(METAL_ROSTER))
