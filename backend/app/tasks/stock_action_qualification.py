"""Verify exact private stock-action coverage on an owned disposable stack."""

import argparse
import asyncio
import fcntl
import json
import os
import stat
import tempfile
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from math import ceil
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import SchedulerSettings
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.corporate_action import (
    StockActionEvent,
    StockActionRevision,
    StockActionSource,
    StockActionState,
)
from app.models.stock_catalog_finance import StockCatalogActionCoverage, StockCatalogInstrument
from app.models.user import User
from app.services.access_list import read_allowed_emails
from app.services.alpaca_actions import (
    _REPLAY_DISPATCHED,
    REPLAY_URL,
    REST_URL,
    ActionBudget,
    ActionError,
    ActionEvidence,
    ActionQuota,
    fetch_action_snapshot,
    recheck_action_ids,
)
from app.services.corporate_action_rules import classify_action
from app.services.corporate_actions import ActionHeld, _launch_proof
from app.services.stock_admission import ProductAdmission, evaluate_admission
from app.services.stock_catalog_action_demand import (
    record_catalog_action_interest,
    selected_catalog_actions,
)
from app.services.stock_catalog_actions import (
    CatalogActionAuthority,
    catalog_action_candidates,
    load_catalog_action_authority,
)
from app.services.stock_quote_rules import CURATED_SYMBOLS, StockMapping, verified_mapping
from app.services.stock_quotes import load_stock_catalog
from app.tasks.stock_actions import (
    KNOWN_ID_CHUNK,
    LOCK_KEY,
    WINDOW_KEY,
    _allowed,
    _catalog_cohort_key,
    _catalog_proof_key,
    _completed_frontier,
    _cycle_budget,
    _featured_proof_key,
    _known_sources,
    _load_known_sweep,
    _retained_terminal,
    _Scope,
    _shared_progress,
    run_stock_action_cycle,
)
from app.tasks.stock_scheduler import _admissions, account_request_ceiling, reserve_account_attempt

Scope = Literal["featured", "catalog"]
Reference = Annotated[str, Field(min_length=1, max_length=128)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
_FINANCIAL_SNAPSHOT = text("""
    SELECT jsonb_build_array(
        (SELECT jsonb_agg(a ORDER BY a.id) FROM public.accounts a),
        (SELECT jsonb_agg(h ORDER BY h.id) FROM public.holdings h),
        (SELECT jsonb_agg(t ORDER BY t.id) FROM public.trades t),
        (SELECT jsonb_agg(e ORDER BY e.id) FROM public.stock_dividend_entitlements e),
        (SELECT jsonb_agg(p ORDER BY p.id) FROM public.stock_dividend_payments p),
        (SELECT jsonb_agg(d ORDER BY d.id) FROM public.stock_dividend_decisions d),
        (SELECT jsonb_agg(s ORDER BY s.id) FROM public.stock_split_applications s),
        (SELECT jsonb_agg(m ORDER BY m.id) FROM public.stock_ownership_movements m)
    )::text
""")
MAX_MANIFEST_BYTES = 65536
SYNTHETIC_OWNER = "phase26-qualification@example.com"


class EventProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    symbol: Annotated[str, Field(min_length=1, max_length=14)]
    event_id: UUID


class CatalogProbe(EventProbe):
    catalog_id: Annotated[int, Field(gt=0, lt=2**63)]
    listing_id: Annotated[int, Field(gt=0, lt=2**63)]


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["fixture", "live"]
    campaign_id: UUID
    started_at: AwareDatetime
    deadline: AwareDatetime
    postgres_identity: Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]
    redis_identity: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    account: Reference
    server: Reference
    private_destination: Reference
    source_digest: Digest
    available_requests_per_minute: Annotated[int, Field(ge=1, le=200)]
    max_attempts: Annotated[int, Field(ge=1, le=24)]
    max_replay_attempts: Annotated[int, Field(ge=0, le=4)]
    pagination_retry_reserve: Annotated[int, Field(ge=0, le=8)]
    replay: bool
    featured: EventProbe
    catalog: CatalogProbe
    probe_start: date
    probe_end: date


class _ProbeOptions(_Scope):
    catalog: tuple[CatalogActionAuthority, ...]
    featured_calendar: ProductAdmission


@dataclass(frozen=True)
class _Authority:
    grants: dict[str, ProductAdmission]
    featured: tuple[StockMapping, ...]
    catalog: CatalogActionAuthority
    clock: datetime

    @property
    def digest(self) -> str:
        return _digest(
            {
                "grants": {
                    key: asdict(self.grants[key]) for key in ("actions", "calendar", "reference")
                },
                "featured": [asdict(mapping) for mapping in self.featured],
                "catalog": asdict(self.catalog),
            }
        )


def _digest(value: Any) -> str:
    return sha256(
        json.dumps(
            value,
            sort_keys=True,
            default=lambda item: sorted(item) if isinstance(item, (set, frozenset)) else str(item),
        ).encode()
    ).hexdigest()


def _protected_read(path: Path) -> bytes:
    directory = path.parent.stat()
    if directory.st_uid != os.geteuid() or directory.st_mode & 0o022:
        raise ActionError("private_file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_size > MAX_MANIFEST_BYTES
        ):
            raise ActionError("private_file")
        return stream.read(MAX_MANIFEST_BYTES + 1)


def _save(path: Path, receipt: dict[str, Any]) -> None:
    # Persist a charge before sending. Exclusively owned files stay private
    # across process restart and malformed evidence is refused on resume.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(json.dumps(receipt, sort_keys=True).encode())
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(pending, path)
            directory = os.open(path.parent, os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            pending.unlink(missing_ok=True)


@contextmanager
def _campaign_lock(path: Path) -> Iterator[None]:
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise ActionError("private_file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def _target(settings: SchedulerSettings, manifest: Manifest, now: datetime) -> None:
    db = make_url(settings.database_url)
    redis = urlsplit(settings.redis_url)
    origin = settings.stock_actions_coverage_start
    if (
        settings.env != "test"
        or settings.stock_dividend_posting_enabled
        or not settings.stock_actions_enabled
        or (db.drivername, db.host, db.port, db.database, db.username)
        != ("postgresql+asyncpg", "127.0.0.1", 55432, "birja_test", "birja_test")
        or db.query
        or (redis.scheme, redis.hostname, redis.port, redis.path)
        != ("redis", "127.0.0.1", 56379, "/0")
        or redis.query
        or redis.fragment
        or settings.catalog_cache_url != settings.redis_url
        or (manifest.account, manifest.server)
        != (settings.stock_data_account, settings.stock_data_server)
        or not settings.stock_data_owner_id
        or settings.stock_data_owner_email != SYNTHETIC_OWNER
    ):
        raise ActionError("isolated_target")
    if (
        origin is None
        or not manifest.started_at <= now < manifest.deadline
        or manifest.deadline - manifest.started_at > timedelta(minutes=15)
        or not origin.date() <= manifest.probe_start <= manifest.probe_end <= now.date()
        or (manifest.probe_end - manifest.probe_start).days > 31
        or manifest.featured.symbol not in CURATED_SYMBOLS
        or manifest.catalog.symbol in CURATED_SYMBOLS
        or manifest.featured.event_id == manifest.catalog.event_id
    ):
        raise ActionError("campaign_scope")


def _campaign_seconds(manifest: Manifest) -> float:
    remaining = (manifest.deadline - datetime.now(UTC)).total_seconds()
    if remaining <= 0:
        raise ActionError("campaign_deadline")
    return remaining


async def _authority(
    db: AsyncSession,
    settings: SchedulerSettings,
    catalog_id: int,
    listing_id: int,
    *,
    allow_fixture: bool,
) -> _Authority:
    checked = cast(datetime, await db.scalar(text("SELECT clock_timestamp()")))
    grants = await _admissions(db)
    featured = tuple(await load_stock_catalog(db))
    binding = await db.get(StockCatalogInstrument, catalog_id)
    if (
        binding is None
        or binding.listing_id != listing_id
        or {mapping.symbol for mapping in featured} != CURATED_SYMBOLS
        or not all(verified_mapping(mapping, checked) for mapping in featured)
        or len({mapping.provider_asset_id for mapping in featured}) != 20
        or not all(key in grants for key in ("actions", "reference", "calendar"))
    ):
        raise ActionError("source_scope")
    catalog = await load_catalog_action_authority(
        db,
        binding.coin_id,
        checked,
        account=settings.stock_data_account,
        server=settings.stock_data_server,
        allow_fixture=allow_fixture,
    )
    if catalog is None:
        raise ActionError("source_scope")
    return _Authority(grants, featured, catalog, checked)


async def source_digest(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: SchedulerSettings,
    catalog_id: int,
    listing_id: int,
) -> str:
    """Bind the protected manifest to one reviewed disposable source state."""
    async with sessionmaker() as db:
        return (await _authority(db, settings, catalog_id, listing_id, allow_fixture=True)).digest


async def _inspection(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    settings: SchedulerSettings,
    manifest: Manifest,
) -> tuple[_Authority, str]:
    scope: _Scope = {"account": manifest.account, "server": manifest.server}
    if (
        (await redis.info("server")).get("run_id") != manifest.redis_identity
        or await redis.get(LOCK_KEY) is not None
        or (await asyncio.to_thread(read_allowed_emails, settings.auth_allowed_emails_file))
        != {SYNTHETIC_OWNER}
        or set(await selected_catalog_actions(redis, **scope))
        - {(manifest.catalog.catalog_id, manifest.catalog.listing_id)}
    ):
        raise ActionError("fixture_identity")
    async with sessionmaker.begin() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        identity = (
            await db.execute(
                text("""
            SELECT current_database(), session_user, system_identifier::text
            FROM pg_control_system()
        """)
            )
        ).one()
        connection = await db.connection()
        if (
            tuple(identity) != ("birja_test", "birja_test", manifest.postgres_identity)
            or await require_schema(connection, consumer="portfolio_daily") != "0028"
        ):
            raise ActionError("fixture_identity")
        owners = (await db.execute(select(User.id, User.email).limit(2))).all()
        if [tuple(row) for row in owners] != [
            (settings.stock_data_owner_id, settings.stock_data_owner_email)
        ]:
            raise ActionError("fixture_identity")
        authority = await _authority(
            db,
            settings,
            manifest.catalog.catalog_id,
            manifest.catalog.listing_id,
            allow_fixture=manifest.mode == "fixture",
        )
        action_grant = authority.grants["actions"]
        catalog = authority.catalog
        paper_evidence = (action_grant.evidence_ref or "").lower()
        if (
            authority.digest != manifest.source_digest
            or catalog.ticker != manifest.catalog.symbol
            or catalog.valid_until <= manifest.deadline
            or any(
                row.valid_until is None or row.valid_until <= manifest.deadline
                for key, row in authority.grants.items()
                if key in ("actions", "reference", "calendar")
            )
            or (
                manifest.mode == "live"
                and (
                    catalog.is_fixture
                    or any(word in paper_evidence for word in ("fixture", "synthetic", "test-only"))
                )
            )
            or not all(
                evaluate_admission(
                    action_grant,
                    "actions",
                    purpose,
                    authority.clock,
                    **scope,
                    feed="alpaca-corporate-actions",
                    capability="rest",
                ).allowed
                for purpose in ("collection", "derived", "retention")
            )
            or (
                manifest.replay
                and (
                    catalog.policy is None
                    or not _allowed(authority.grants, settings, authority.clock)
                )
            )
        ):
            raise ActionError("source_scope")
        if manifest.replay:
            candidates = await catalog_action_candidates(
                db,
                authority.clock,
                **scope,
                allow_fixture=manifest.mode == "fixture",
                selected=((manifest.catalog.catalog_id, manifest.catalog.listing_id),),
            )
            if candidates != (catalog,):
                raise ActionError("catalog_scope")
        financial = await db.scalar(_FINANCIAL_SNAPSHOT)
    return authority, _digest(financial)


@dataclass(frozen=True)
class _ResumeEstimate:
    target: datetime
    next_date: date
    remaining_ids: int | None
    replay_attempts: int


async def _resume_estimate(
    db: AsyncSession,
    states: dict[int, StockActionState],
    coins: list[int],
    scope: Scope,
    generation: int,
    policy_key: str,
    origin: datetime,
    authority: _Authority,
    settings: SchedulerSettings,
) -> _ResumeEstimate | None:
    if len(states) != len(coins):
        return None
    stages = []
    for state in states.values():
        stage = state.staged_continuation or {}
        if (
            state.admission_generation != generation
            or stage.get("state_epoch", state.epoch) != state.epoch
        ):
            return None
        stages.append(stage)
    if scope == "catalog":
        binding = authority.catalog.binding
        coverage = await db.get(StockCatalogActionCoverage, binding.coin_id)
        if coverage is None or (
            coverage.catalog_id,
            coverage.listing_id,
            coverage.admission_id,
            coverage.journal_origin,
        ) != (binding.catalog_id, binding.listing_id, generation, origin):
            return None

    previous = _shared_progress(stages, policy_key)
    if not previous.get("target_until") or previous.get("rest_stalled"):
        return None
    replay_origin = min(
        _completed_frontier(state, policy_key, origin, authority.clock) or origin
        for state in states.values()
    )
    try:
        target = datetime.fromisoformat(previous["target_until"])
        next_date = date.fromisoformat(previous["next_date"])
        frontier = datetime.fromisoformat(
            previous["replay_frontier" if scope == "featured" else "replay_at"]
        )
        replay_end = datetime.fromisoformat(previous["replay_end"])
        horizon = target.date() + timedelta(days=settings.stock_actions_future_days)
        if not (
            replay_origin <= frontier <= replay_end <= target <= authority.clock
            and origin.date() <= next_date <= horizon + timedelta(days=1)
        ):
            return None
    except KeyError, TypeError, ValueError:
        return None
    saved = previous.get("known_sweep")
    remaining_ids = None
    if saved is not None:
        if next_date <= horizon or not isinstance(saved, dict):
            return None
        try:
            sweep = await _load_known_sweep(db, coins, policy_key, target, saved)
        except ActionError as exc:
            if str(exc) != "known_membership_changed":
                raise
            return None
        if sweep.stalled:
            return None
        remaining_ids = len(sweep.sources) - sweep.offset
    replay_complete = (
        frontier == target == replay_end
        and _retained_terminal(previous, policy_key, target, replay_origin) is not None
    )
    if replay_complete:
        replay_attempts = 0
    elif replay_end > frontier:
        # A successful bounded interval leaves the same interval width for the next replay.
        replay_attempts = ceil((target - frontier) / (replay_end - frontier))
    else:
        replay_attempts = 1
    return _ResumeEstimate(target, next_date, remaining_ids, replay_attempts)


async def _progress(
    sessionmaker: async_sessionmaker[AsyncSession],
    authority: _Authority,
    manifest: Manifest,
    settings: SchedulerSettings,
) -> tuple[dict[Scope, datetime], dict[Scope, _ResumeEstimate | None], dict[Scope, int]]:
    featured = next(
        mapping for mapping in authority.featured if mapping.symbol == manifest.featured.symbol
    )
    scope: _Scope = {"account": manifest.account, "server": manifest.server}
    baseline = cast(datetime, settings.stock_actions_coverage_start)
    catalog = authority.catalog
    representatives: dict[Scope, tuple[int, str, int, datetime, str]] = {
        "featured": (
            featured.coin_id,
            str(manifest.featured.event_id),
            authority.grants["actions"].generation,
            baseline,
            _featured_proof_key(
                authority.grants,
                list(authority.featured),
                scope,
                baseline,
                settings.stock_actions_segment_days,
            ),
        ),
        "catalog": (
            catalog.binding.coin_id,
            str(manifest.catalog.event_id),
            catalog.admission_id,
            catalog.journal_origin,
            _catalog_cohort_key(
                [
                    (
                        catalog.binding.coin_id,
                        _catalog_proof_key(
                            catalog,
                            settings.stock_actions_future_days,
                            settings.stock_actions_segment_days,
                        ),
                    )
                ]
            ),
        ),
    }
    done: dict[Scope, datetime] = {}
    stages: dict[Scope, _ResumeEstimate | None] = {}
    counts: dict[Scope, int] = {}
    async with sessionmaker() as db:
        for key, (coin_id, event_id, generation, origin, policy_key) in representatives.items():
            coins = (
                [mapping.coin_id for mapping in authority.featured]
                if key == "featured"
                else [coin_id]
            )
            states = {
                row.coin_id: row
                for row in await db.scalars(
                    select(StockActionState).where(StockActionState.coin_id.in_(coins))
                )
            }
            stages[key] = await _resume_estimate(
                db, states, coins, key, generation, policy_key, origin, authority, settings
            )
            counts[key] = len(await _known_sources(db, coins, None))
            state = states.get(coin_id)
            if (
                state is None
                or state.admission_generation != generation
                or (frontier := _completed_frontier(state, policy_key, origin, authority.clock))
                is None
                or state.checked_at is None
                or not manifest.started_at <= frontier <= state.checked_at < manifest.deadline
            ):
                continue
            event = await db.scalar(
                select(StockActionEvent.id)
                .join(
                    StockActionRevision,
                    StockActionEvent.current_revision_id == StockActionRevision.id,
                )
                .join(StockActionSource, StockActionSource.id == StockActionRevision.source_id)
                .where(
                    StockActionEvent.coin_id == coin_id,
                    StockActionSource.provider == "alpaca",
                    StockActionSource.product == "actions",
                    StockActionSource.provider_event_id == event_id,
                )
            )
            if event is None:
                continue
            try:
                proof = await _launch_proof(
                    db, event, catalog=catalog if key == "catalog" else None, **scope
                )
            except ActionHeld:
                continue
            if proof is not None and proof[0].scope_key == policy_key:
                done[key] = proof[0].effective_expiry
    return done, stages, counts


def _collector_cycles(
    targets: dict[Scope, list[tuple[int, int]]],
    cycle_cap: int,
    max_attempts: int,
    remaining_attempts: int,
) -> tuple[int, dict[Scope, int]]:
    cycles = 0
    qualifying_starts: dict[Scope, int] = {}
    order: tuple[Scope, ...] = ("catalog", "featured")
    single_next: Scope = "catalog"
    while targets:
        cycles += 1
        # _collect caps the scheduler's allocation by the current ledger.
        allocation = min(max_attempts, remaining_attempts)
        available = min(cycle_cap, allocation)
        catalog_cap = max(1, allocation // 2) if len(targets) == 2 else available
        cohorts = order
        if allocation == 1 and len(targets) == 2:
            cohorts = (single_next,)
            single_next = "featured" if single_next == "catalog" else "catalog"
        for cohort in cohorts:
            if cohort not in targets:
                continue
            queue = targets[cohort]
            remaining, replays = queue[0]
            slots = min(available, catalog_cap) if cohort == "catalog" else available
            if len(queue) == 1 and (slots or not remaining):
                qualifying_starts.setdefault(cohort, cycles)
            replayed = min(1, replays, slots)
            used = min(remaining - replays + replayed, slots)
            available -= used
            remaining_attempts -= used
            if used < remaining:
                queue[0] = (remaining - used, replays - replayed)
            else:
                # The next target can start on another cycle after publication.
                queue.pop(0)
                if not queue:
                    del targets[cohort]
    return cycles, qualifying_starts


def _feasibility(
    settings: SchedulerSettings,
    manifest: Manifest,
    authority: _Authority,
    owner: dict[str, Any],
    complete: dict[Scope, datetime],
    stages: dict[Scope, _ResumeEstimate | None],
    known: dict[Scope, int],
) -> dict[str, Any]:
    policy = authority.catalog.policy
    rate = min(
        manifest.available_requests_per_minute,
        account_request_ceiling(settings, authority.grants, authority.clock),
        policy.requests_per_minute
        if policy is not None
        else settings.stock_account_requests_per_minute,
    )
    phases = ("featured", "catalog") if policy is not None else ("featured",)
    probes = sum(
        f"{cohort}_{stage}" not in owner["probes"]
        for cohort in phases
        for stage in ("discovery", "known")
    )
    segments: dict[Scope, int] = {}
    chunk_counts: dict[Scope, int] = {}
    replay_by_cohort: dict[Scope, int] = {}
    older_work: dict[Scope, tuple[int, int]] = {}
    for cohort in cast(tuple[Scope, ...], phases):
        if not manifest.replay or cohort in complete:
            continue
        previous = stages[cohort]
        baseline = (
            cast(datetime, settings.stock_actions_coverage_start)
            if cohort == "featured"
            else authority.catalog.journal_origin
        )
        target = previous.target if previous is not None else authority.clock
        end = target.date() + timedelta(days=settings.stock_actions_future_days)
        older_target = previous is not None and target < manifest.started_at
        qualifying_end = (
            authority.clock.date() + timedelta(days=settings.stock_actions_future_days)
            if older_target
            else end
        )
        if (
            cohort == "catalog"
            and policy is not None
            and (
                not policy.history_start <= baseline.date()
                or qualifying_end > policy.future_through
            )
        ):
            raise ActionError("coverage_window")
        start = previous.next_date if previous is not None else baseline.date()
        segments[cohort] = ceil(
            max(0, (end - start).days + 1) / settings.stock_actions_segment_days
        )
        remaining_ids = (
            previous.remaining_ids
            if previous is not None and previous.remaining_ids is not None
            else max(1, known[cohort])
        )
        chunk_counts[cohort] = ceil(remaining_ids / KNOWN_ID_CHUNK)
        replay_by_cohort[cohort] = previous.replay_attempts if previous is not None else 1
        if older_target:
            # The collector publishes the old target first. The next cycle
            # extends that proof and rechecks the IDs under the new target.
            older_work[cohort] = (
                segments[cohort] + chunk_counts[cohort] + replay_by_cohort[cohort],
                replay_by_cohort[cohort],
            )
            segments[cohort] += ceil(
                (qualifying_end - end).days / settings.stock_actions_segment_days
            )
            chunk_counts[cohort] += ceil(max(1, known[cohort]) / KNOWN_ID_CHUNK)
            replay_by_cohort[cohort] += 1
    replay = sum(replay_by_cohort.values())
    minimum = probes + sum(segments.values()) + sum(chunk_counts.values()) + replay
    consumed = len(owner["attempts"])
    used_replay = sum(attempt["kind"] == "replay" for attempt in owner["attempts"])
    if consumed + minimum + manifest.pagination_retry_reserve > manifest.max_attempts:
        raise ActionError("attempt_headroom")
    if used_replay + replay > manifest.max_replay_attempts:
        raise ActionError("replay_headroom")
    budget = _cycle_budget(settings)
    io_seconds = budget.total_seconds - budget.persistence_reserve_seconds
    cycle_cap = min(
        settings.stock_actions_max_attempts,
        max(1, int(1 + rate * io_seconds / 60)),
    )
    targets = {}
    for cohort, replays in replay_by_cohort.items():
        attempts = segments[cohort] + chunk_counts[cohort] + replays
        older = older_work.get(cohort)
        targets[cohort] = (
            [(attempts, replays)]
            if older is None
            else [older, (attempts - older[0], replays - older[1])]
        )
    cycles, qualifying_starts = _collector_cycles(
        targets,
        cycle_cap,
        settings.stock_actions_max_attempts,
        manifest.max_attempts - consumed - probes,
    )
    poll = settings.stock_actions_poll_interval_seconds
    wait = max(0, cycles - 1) * poll
    if (
        minimum
        and authority.clock + timedelta(seconds=wait + minimum * 60 / rate) >= manifest.deadline
    ):
        raise ActionError("time_headroom")
    earliest_completion = authority.clock + timedelta(seconds=wait)
    if any(earliest_completion >= expiry for expiry in complete.values()):
        raise ActionError("coverage_time_headroom")
    max_age = timedelta(seconds=settings.stock_actions_health_max_age_seconds)
    for cohort, cycle in qualifying_starts.items():
        previous = stages[cohort]
        target = (
            previous.target
            if previous is not None and previous.target >= manifest.started_at
            else authority.clock + timedelta(seconds=(cycle - 1) * poll)
        )
        # Both proofs must still be current when the final cycle publishes.
        if earliest_completion >= target + max_age:
            raise ActionError("coverage_time_headroom")
    return {
        "status": "ready",
        "minimum_attempts": minimum,
        "rest_segments": segments,
        "known_chunks": chunk_counts,
        "required_replay_attempts": replay,
        "estimated_cycles": cycles,
        "admitted_limit": rate,
    }


@dataclass
class _Campaign:
    manifest: Manifest
    authority: _Authority
    path: Path
    owner: dict[str, Any]
    latest: Callable[[], Awaitable[_Authority]]
    database: async_sessionmaker[AsyncSession]
    settings: SchedulerSettings
    stage: str = "collector"
    cycle: int = 0

    def save(self) -> None:
        _save(self.path, self.owner)

    def attempts(self) -> int:
        return len(self.owner["attempts"])

    def active_quota(self, checked: datetime) -> ActionQuota | None:
        observed = self.owner.get("observed_quota")
        if not observed or checked.timestamp() >= observed["reset"]:
            return None
        return ActionQuota(
            observed["limit"],
            observed["remaining"],
            datetime.fromtimestamp(observed["reset"], UTC),
        )

    def note_quota(self, quota: ActionQuota | None) -> None:
        if quota is not None:
            self.owner["observed_quota"] = {
                "limit": quota.limit,
                "remaining": quota.remaining,
                "reset": int(quota.resets_at.timestamp()),
            }


async def _admitted_request(
    campaign: _Campaign,
    latest: _Authority,
    params: httpx.QueryParams,
    *,
    replay: bool,
) -> None:
    manifest = campaign.manifest
    phase = campaign.stage
    baseline = cast(datetime, campaign.settings.stock_actions_coverage_start)
    if replay:
        since = datetime.fromisoformat(params["since"])
        until = datetime.fromisoformat(params["until"])
        if not min(baseline, latest.catalog.journal_origin) <= since <= until <= latest.clock:
            raise ActionError("egress_scope")
        return
    if "ids" in params:
        requested = set(params["ids"].split(","))
        if (
            set(params) - {"ids", "limit", "page_token"}
            or not 1 <= len(requested) <= KNOWN_ID_CHUNK
            or any(str(UUID(value)) != value for value in requested)
        ):
            raise ActionError("egress_scope")
        if phase != "collector":
            target = manifest.catalog if phase.startswith("catalog") else manifest.featured
            allowed = {str(target.event_id)}
        else:
            coins = [
                latest.catalog.binding.coin_id,
                *(mapping.coin_id for mapping in latest.featured),
            ]
            async with campaign.database() as db:
                allowed = set(
                    await db.scalars(
                        select(StockActionSource.provider_event_id)
                        .join(StockActionEvent, StockActionEvent.id == StockActionSource.event_id)
                        .where(
                            StockActionSource.provider == "alpaca",
                            StockActionSource.product == "actions",
                            StockActionEvent.coin_id.in_(coins),
                            StockActionSource.provider_event_id.in_(requested),
                        )
                    )
                )
        if requested != allowed:
            raise ActionError("egress_scope")
        return
    symbols = set(params.get("symbols", "").split(","))
    catalog = latest.catalog.policy
    allowed_catalog = set(catalog.rest_symbols) if catalog is not None else set()
    if phase == "collector":
        in_scope = symbols in (CURATED_SYMBOLS, allowed_catalog)
        first = (
            baseline.date() if symbols == CURATED_SYMBOLS else latest.catalog.journal_origin.date()
        )
        last = latest.clock.date() + timedelta(days=campaign.settings.stock_actions_future_days)
    else:
        in_scope = (
            symbols == allowed_catalog
            if phase.startswith("catalog")
            else symbols == {manifest.featured.symbol}
        )
        first, last = manifest.probe_start, manifest.probe_end
    if (
        set(params)
        - {"symbols", "start", "end", "region", "data_quality", "limit", "sort", "page_token"}
        or not symbols
        or not in_scope
        or params.get("region") != "us"
        or params.get("data_quality") != "all"
        or not first
        <= date.fromisoformat(params["start"])
        <= date.fromisoformat(params["end"])
        <= last
    ):
        raise ActionError("egress_scope")


class _QualifiedTransport(httpx.AsyncBaseTransport):
    def __init__(self, campaign: _Campaign, upstream: httpx.AsyncBaseTransport):
        self.campaign = campaign
        self.upstream = upstream

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        campaign = self.campaign
        manifest = campaign.manifest
        # Build the actual destination from the request and compare the entire
        # scheme, hostname and route. Query parameters stay in the private client.
        destination = str(request.url.copy_with(query=None))
        params = request.url.params
        replay = destination == REPLAY_URL
        if replay:
            request.extensions[_REPLAY_DISPATCHED] = False
        if (
            request.method != "GET"
            or destination not in (REST_URL, REPLAY_URL)
            or request.url.userinfo
            or (
                replay
                and (
                    not manifest.replay
                    or set(params) != {"region", "since", "until"}
                    or params["region"] != "us"
                )
            )
            or len(params.multi_items()) != len(params)
        ):
            raise ActionError("egress_scope")
        latest = await campaign.latest()
        _campaign_seconds(manifest)
        if latest.digest != manifest.source_digest:
            raise ActionError("campaign_scope")
        await _admitted_request(campaign, latest, params, replay=replay)
        observed = campaign.active_quota(latest.clock)
        if observed is not None:
            if observed.remaining <= 0:
                raise ActionError("provider_quota")
            campaign.note_quota(replace(observed, remaining=observed.remaining - 1))
        attempts = campaign.owner["attempts"]
        if (
            len(attempts) >= manifest.max_attempts
            or sum(row["cycle"] == campaign.cycle for row in attempts) >= 8
            or (
                replay
                and sum(row["kind"] == "replay" for row in attempts) >= manifest.max_replay_attempts
            )
        ):
            raise ActionError("campaign_budget")
        attempts.append(
            {
                "stage": campaign.stage,
                "cycle": campaign.cycle,
                "kind": "replay" if replay else "rest",
                "at": datetime.now(UTC).isoformat(),
            }
        )
        campaign.save()
        _campaign_seconds(manifest)
        if replay:
            request.extensions[_REPLAY_DISPATCHED] = True
        result = await self.upstream.handle_async_request(request)
        budget = ActionBudget()
        budget.observed_quota = campaign.active_quota(latest.clock)
        budget.observe_quota(result.headers, latest.clock)
        campaign.note_quota(budget.observed_quota)
        campaign.save()
        return result

    async def aclose(self) -> None:
        await self.upstream.aclose()


async def _direct_probes(
    campaign: _Campaign,
    http: httpx.AsyncClient,
    redis: Redis,
    settings: SchedulerSettings,
) -> None:
    manifest = campaign.manifest
    authority = campaign.authority
    catalog = authority.catalog
    scope: _Scope = {"account": manifest.account, "server": manifest.server}
    for cohort, probe in (("featured", manifest.featured), ("catalog", manifest.catalog)):
        if cohort == "catalog" and catalog.policy is None:
            # The normal catalog collector requires both capabilities. A
            # separately admitted featured REST path can still be measured.
            continue
        authorities = (catalog,) if cohort == "catalog" else ()
        mapping = (
            StockMapping(
                catalog.binding.coin_id,
                catalog.ticker,
                catalog.binding.provider_asset_id,
                catalog.journal_origin,
                catalog.binding.listing_exchange,
            )
            if authorities
            else next(row for row in authority.featured if row.symbol == probe.symbol)
        )
        identity = str(probe.event_id)

        async def evidence(catalog_path: bool = bool(authorities)) -> ActionEvidence:
            active = await campaign.latest()
            return (active.catalog,) if catalog_path else active.grants["actions"]

        async def reserve(_request: httpx.Request) -> None:
            active = await campaign.latest()
            headroom = manifest.available_requests_per_minute
            observed = campaign.owner.get("observed_quota", {})
            if observed.get("reset", 0) > active.clock.timestamp():
                headroom = min(headroom, observed.get("limit", headroom))
                if observed.get("remaining") == 0:
                    raise ActionError("provider_quota")
            if not await reserve_account_attempt(
                redis, settings, active.grants, at=active.clock, cap=headroom
            ):
                raise ActionError("account_budget")

        for operation in ("discovery", "known"):
            stage = f"{cohort}_{operation}"
            if stage in campaign.owner["probes"]:
                continue
            campaign.stage = stage
            campaign.cycle += 1
            budget = ActionBudget(max_attempts=min(8, manifest.max_attempts - campaign.attempts()))
            http.event_hooks["request"].append(reserve)
            try:
                options: _ProbeOptions = {
                    **scope,
                    "catalog": authorities,
                    "featured_calendar": authority.grants["calendar"],
                }
                if operation == "discovery":
                    batch = await fetch_action_snapshot(
                        http,
                        [mapping],
                        evidence,
                        lambda: datetime.now(UTC),
                        budget,
                        start=manifest.probe_start,
                        end=manifest.probe_end,
                        **options,
                    )
                else:
                    batch = await recheck_action_ids(
                        http,
                        [mapping],
                        evidence,
                        lambda: datetime.now(UTC),
                        budget,
                        ids={identity: mapping.symbol},
                        proof_scope=manifest.source_digest,
                        **options,
                    )
            finally:
                http.event_hooks["request"].remove(reserve)
            matched = any(
                row.provider_event_id == identity
                and row.coin_id == mapping.coin_id
                and classify_action(
                    row, catalog_symbol=mapping.symbol if authorities else None
                ).kind
                == "supported_dividend"
                for row in batch.records
            )
            if not batch.complete or not matched:
                raise ActionError(
                    "probe_pending" if not batch.complete else "event_evidence_pending"
                )
            campaign.owner["probes"][stage] = batch.reason
            campaign.save()


async def _collect(
    campaign: _Campaign,
    http: httpx.AsyncClient,
    redis: Redis,
    settings: SchedulerSettings,
    sessionmaker: async_sessionmaker[AsyncSession],
    sleep: Callable[[float], Awaitable[None]],
) -> set[Scope]:
    manifest = campaign.manifest
    required: set[Scope] = {"featured", "catalog"}
    completed, _, _ = await _progress(sessionmaker, await campaign.latest(), manifest, settings)
    if not manifest.replay:
        return set(completed)
    while completed.keys() != required and campaign.attempts() < manifest.max_attempts:
        active = await campaign.latest()
        wait_ms = await redis.pttl(WINDOW_KEY)
        if wait_ms > 0:
            if active.clock + timedelta(milliseconds=wait_ms) >= manifest.deadline:
                break
            await sleep(wait_ms / 1000)
        if datetime.now(UTC) >= manifest.deadline:
            break
        await record_catalog_action_interest(
            redis,
            account=manifest.account,
            server=manifest.server,
            catalog_id=manifest.catalog.catalog_id,
            listing_id=manifest.catalog.listing_id,
        )
        selected = await selected_catalog_actions(
            redis, account=manifest.account, server=manifest.server
        )
        if selected != ((manifest.catalog.catalog_id, manifest.catalog.listing_id),):
            raise ActionError("catalog_scope")
        campaign.stage = "collector"
        campaign.cycle += 1
        campaign.owner["cycles"] += 1
        campaign.save()
        before = campaign.attempts()
        remaining = manifest.max_attempts - before
        active_rate = min(
            settings.stock_account_requests_per_minute, manifest.available_requests_per_minute
        )
        result = await run_stock_action_cycle(
            sessionmaker=sessionmaker,
            redis=redis,
            catalog_redis=redis,
            http=http,
            settings=settings.model_copy(
                update={
                    "stock_actions_max_attempts": min(
                        remaining, settings.stock_actions_max_attempts
                    ),
                    "stock_account_requests_per_minute": active_rate,
                }
            ),
            source_only=True,
            qualification_cohorts=frozenset(required - completed.keys()),
        )
        completed, _, _ = await _progress(sessionmaker, await campaign.latest(), manifest, settings)
        if before == campaign.attempts() and (
            result.status != "ok" or completed.keys() != required
        ):
            break
    return set(completed)


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--manifest", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--run", action="store_true")
    return parser.parse_args(argv)


async def run_command(
    argv: list[str] | None,
    *,
    settings: SchedulerSettings | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    redis: Redis | None = None,
    upstream: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, Any]:
    args = _arguments(argv)
    engine = None
    owned_redis = redis is None
    campaign: _Campaign | None = None
    try:
        manifest = Manifest.model_validate_json(_protected_read(args.manifest))
        settings = settings or SchedulerSettings()
        _target(settings, manifest, datetime.now(UTC))
        if sessionmaker is None:
            engine = create_async_engine(settings.database_url)
            sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        if redis is None:
            redis = Redis.from_url(settings.redis_url, decode_responses=True)
        database, cache, configuration = sessionmaker, redis, settings

        async def latest() -> _Authority:
            if (
                await asyncio.to_thread(read_allowed_emails, configuration.auth_allowed_emails_file)
            ) != {SYNTHETIC_OWNER}:
                raise ActionError("fixture_identity")
            async with database() as db:
                current = await _authority(
                    db,
                    configuration,
                    manifest.catalog.catalog_id,
                    manifest.catalog.listing_id,
                    allow_fixture=manifest.mode == "fixture",
                )
            if current.digest != manifest.source_digest:
                raise ActionError("source_scope")
            return current

        path = args.manifest.with_name(f".stock-actions-{manifest.campaign_id}.json")
        lock = _campaign_lock(path.with_suffix(".lock")) if args.run else nullcontext()
        with lock:
            manifest_hash = _digest(manifest.model_dump(mode="json"))
            try:
                owner = json.loads(_protected_read(path))
            except FileNotFoundError:
                owner = {"manifest": manifest_hash, "attempts": [], "probes": {}, "cycles": 0}
            if (
                owner.get("manifest") != manifest_hash
                or len(owner["attempts"]) > manifest.max_attempts
            ):
                raise ActionError("campaign_receipt")
            authority, financial = await _inspection(database, cache, configuration, manifest)
            if owner.get("financial", financial) != financial:
                raise ActionError("financial_state_changed")
            done, stages, counts = await _progress(database, authority, manifest, configuration)
            campaign = _Campaign(manifest, authority, path, owner, latest, database, configuration)
            if owner.get("result") and not args.check_only:
                _campaign_seconds(manifest)
                if manifest.replay and done.keys() == {"featured", "catalog"}:
                    return cast(dict[str, Any], owner["result"])
                return {
                    **_receipt(campaign),
                    "status": "pending",
                    "reason": "coverage_pending",
                    "cohorts": sorted(done),
                    "financial_noop": True,
                }
            feasible = _feasibility(configuration, manifest, authority, owner, done, stages, counts)
            if args.check_only:
                return feasible
            if (upstream is None) == (manifest.mode == "fixture"):
                raise ActionError("qualification_transport")
            transport = upstream or httpx.AsyncHTTPTransport(
                verify=True, retries=0, trust_env=False
            )
            campaign.cycle = max((row["cycle"] for row in owner["attempts"]), default=0)
            owner["financial"] = financial
            campaign.save()
            key, secret = configuration.alpaca_api_key, configuration.alpaca_secret_key
            if key is None or secret is None:
                raise ActionError("source_credentials")
            # One deadline encloses the request headers, streamed body, and
            # final proof. The transport durably charges each attempt first.
            async with asyncio.timeout(_campaign_seconds(manifest)):
                async with httpx.AsyncClient(
                    transport=_QualifiedTransport(campaign, transport),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=5,
                    headers={
                        "APCA-API-KEY-ID": key.get_secret_value(),
                        "APCA-API-SECRET-KEY": secret.get_secret_value(),
                    },
                ) as http:
                    await _direct_probes(campaign, http, cache, configuration)
                    await _collect(campaign, http, cache, configuration, database, sleep)
                authority, after = await _inspection(database, cache, configuration, manifest)
                if after != financial:
                    raise ActionError("financial_state_changed")
                done, _, _ = await _progress(database, authority, manifest, configuration)
            _campaign_seconds(manifest)
            complete = manifest.replay and done.keys() == {"featured", "catalog"}
            result = {
                **_receipt(campaign),
                "status": "complete" if complete else "pending",
                "reason": "verified"
                if complete
                else "coverage_pending"
                if manifest.replay
                else "replay_not_requested",
                "cohorts": sorted(done),
                "financial_noop": True,
            }
            if complete:
                owner["result"] = result
                campaign.save()
            return result
    except ActionError as exc:
        return {**_receipt(campaign), "status": "pending", "reason": str(exc)}
    except TimeoutError:
        return {**_receipt(campaign), "status": "pending", "reason": "campaign_deadline"}
    except SchemaAdmissionError:
        return {**_receipt(campaign), "status": "refused", "reason": "fixture_schema"}
    except OSError, ValidationError, SQLAlchemyError, ValueError, KeyError, TypeError:
        return {**_receipt(campaign), "status": "refused", "reason": "qualification_input"}
    finally:
        if owned_redis and redis is not None:
            await redis.aclose()
        if engine is not None:
            await engine.dispose()


def _receipt(campaign: _Campaign | None) -> dict[str, Any]:
    if campaign is None:
        return {"attempts": 0, "replay_attempts": 0}
    attempts = campaign.owner["attempts"]
    cycles = {row["cycle"] for row in attempts}
    stages = {row["stage"] for row in attempts}
    return {
        "attempts": len(attempts),
        "replay_attempts": sum(row["kind"] == "replay" for row in attempts),
        "max_cycle_attempts": max(
            (sum(row["cycle"] == cycle for row in attempts) for cycle in cycles), default=0
        ),
        "attempts_by_stage": {
            stage: sum(row["stage"] == stage for row in attempts) for stage in sorted(stages)
        },
        "cycles": campaign.owner["cycles"],
        "probes": dict(campaign.owner["probes"]),
        "observed_quota": campaign.owner.get("observed_quota", {}),
    }


def main() -> int:
    receipt = asyncio.run(run_command(None))
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["status"] in ("ready", "complete") else 1


if __name__ == "__main__":
    raise SystemExit(main())
