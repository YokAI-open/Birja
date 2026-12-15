"""Finite source catch-up; observation completeness never repairs economic holds.

HTTP is outside financial gates. Each instrument commits observations and its
segment marker together; a separate all-or-nothing SQL publication checks every
instrument's epoch before extending the monitoring deadline.
"""

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Any, Literal, TypedDict, cast

import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import SchedulerSettings
from app.models.corporate_action import (
    StockActionEvent,
    StockActionRevision,
    StockActionSource,
    StockActionState,
    StockDividendEntitlement,
    StockOwnershipMovement,
)
from app.models.stock_catalog_finance import StockCatalogActionCoverage
from app.models.trade import Holding, Trade
from app.services.alpaca_actions import (
    ActionBatch,
    ActionBudget,
    ActionCoverage,
    ActionError,
    ActionEvidence,
    KnownIDContinuation,
    _cursor,
    _same_edge_millisecond,
    fetch_action_snapshot,
    recheck_action_ids,
    replay_action_mutations,
)
from app.services.corporate_actions import (
    _guard,
    apply_due_actions,
    derive_dividend_entitlements,
    persist_action_batch,
)
from app.services.dividend_source_evidence import featured_dividend_evidence
from app.services.stock_admission import ProductAdmission, evaluate_admission
from app.services.stock_catalog_action_demand import selected_catalog_actions
from app.services.stock_catalog_actions import (
    CatalogActionAuthority,
    catalog_action_candidates,
    load_catalog_action_authority,
    lock_catalog_action_scope,
)
from app.services.stock_ownership import acquire_stock_gate, assert_ownership_consistent
from app.services.stock_quote_rules import CURATED_SYMBOLS, StockMapping, verified_mapping
from app.services.stock_quotes import load_stock_catalog
from app.tasks.scheduler import CycleResult
from app.tasks.stock_scheduler import _RELEASE_LUA, _admissions, reserve_account_attempt

LOCK_KEY = "sim:stock:actions:lock"
WINDOW_KEY = "sim:stock:actions:window"
NEXT_COHORT_KEY = "sim:stock:actions:next-cohort"
CATALOG_OPENING_REPLAY = timedelta(minutes=5)
REPLAY_RESIZE_REASONS = frozenset(
    {"response_limit", "byte_budget", "mutation_budget", "replay_timeout"}
)
REPLAY_ANCHOR_LOOKBACK_HOURS = (1, 24)
REPLAY_DEFER_REASONS = frozenset(
    {"attempt_budget", "account_budget", "cycle_budget", "provider_quota"}
)
REPLAY_RETRY_REASONS = REPLAY_RESIZE_REASONS | {"source_gap", "replay_unavailable"}
CURSOR_REJECTIONS = frozenset({"page_token_rejected", "cursor_loop", "known_cursor_mismatch"})
PENDING_REASONS = REPLAY_RESIZE_REASONS | frozenset(
    {
        "attempt_budget",
        "account_budget",
        "cycle_budget",
        "provider_quota",
        "page_budget",
        "missing_or_uncertain",
    }
)
KNOWN_ID_LIMIT = 1000
KNOWN_ID_CHUNK = 32
logger = logging.getLogger(__name__)


class _Scope(TypedDict):
    account: str
    server: str


class _CollectionPolicy(TypedDict, total=False):
    source_only: bool


def _cycle_budget(settings: SchedulerSettings) -> ActionBudget:
    return ActionBudget(
        max_attempts=settings.stock_actions_max_attempts,
        total_seconds=settings.stock_actions_cycle_budget_seconds,
        max_response_bytes=settings.stock_actions_max_response_bytes,
        persistence_reserve_seconds=min(4, settings.stock_actions_cycle_budget_seconds / 3),
    )


def _allowed(
    evidence: dict[str, ProductAdmission], settings: SchedulerSettings, now: datetime
) -> bool:
    return all(
        evaluate_admission(
            evidence.get(product),
            product,
            purpose,
            now,
            account=settings.stock_data_account,
            server=settings.stock_data_server,
            feed="alpaca-corporate-actions" if product == "actions" else "iex",
            capability=cast(Literal["rest", "replay"] | None, capability),
        ).allowed
        for product, capability in (
            ("actions", "rest"),
            ("actions", "replay"),
            ("calendar", None),
            ("reference", None),
        )
        for purpose in ("collection", "derived", "retention")
    )


def _calendar_scope(calendar: ProductAdmission) -> dict[str, Any] | None:
    generation = calendar.calendar.get("operator_schedule_generation")
    if type(generation) is not int or not 1 <= generation <= calendar.generation:
        return None
    # The operator keeps this generation only after reviewing the unchanged
    # schedule. Exact, current admissions still guard requests and publication.
    return asdict(calendar) | {
        "generation": generation,
        "reviewed_at": None,
        "valid_from": None,
        "valid_until": None,
        "calendar": {
            field: calendar.calendar[field] for field in ("exchanges", "version", "sources")
        },
    }


def _featured_proof_key(
    authority: dict[str, ProductAdmission],
    mappings: list[StockMapping],
    scope: _Scope,
    baseline: datetime,
    segment_days: int,
) -> str:
    return sha256(
        json.dumps(
            {
                "authority": {
                    k: (_calendar_scope(v) or asdict(v)) if k == "calendar" else asdict(v)
                    for k, v in authority.items()
                    if k in ("actions", "calendar", "reference")
                },
                "scope": scope,
                "mappings": [asdict(m) for m in mappings],
                "baseline": baseline,
                "segment_days": segment_days,
            },
            default=str,
            sort_keys=True,
        ).encode()
    ).hexdigest()


async def _clock(db: AsyncSession) -> datetime:
    return cast(datetime, (await db.execute(select(func.clock_timestamp()))).scalar_one())


@dataclass(frozen=True)
class _KnownSource:
    key: int
    identity: str
    coin_id: int


@dataclass(frozen=True)
class _KnownSweep:
    key: str
    high_water: int
    sources: tuple[_KnownSource, ...]
    offset: int = 0
    continuation: KnownIDContinuation | None = None
    missing: tuple[int, ...] = ()
    uncertain: tuple[int, ...] = ()
    retried: bool = False
    stalled: bool = False
    gaps_recorded: bool = False
    retry_matches: tuple[tuple[str, str], ...] = ()

    @property
    def complete(self) -> bool:
        return self.offset == len(self.sources) and not self.stalled

    def as_progress(self) -> dict[str, Any]:
        data = {
            "key": self.key,
            "high_water": self.high_water,
            "count": len(self.sources),
            "offset": self.offset,
            "missing": list(self.missing),
            "uncertain": list(self.uncertain),
            "retried": self.retried,
            "stalled": self.stalled,
            "gaps_recorded": self.gaps_recorded,
            "retry_matches": [list(item) for item in self.retry_matches],
        }
        return {
            **data,
            "continuation": (
                json.loads(json.dumps(asdict(self.continuation)))
                if self.continuation is not None
                else None
            ),
        }


async def _known_sources(
    db: AsyncSession, coin_ids: list[int], high_water: int | None
) -> tuple[_KnownSource, ...]:
    statement = (
        select(StockActionSource.id, StockActionSource.provider_event_id, StockActionEvent.coin_id)
        .join(StockActionEvent, StockActionEvent.id == StockActionSource.event_id)
        .where(
            StockActionSource.provider == "alpaca",
            StockActionSource.product == "actions",
            StockActionEvent.coin_id.in_(coin_ids),
        )
        .order_by(StockActionSource.id)
        .limit(KNOWN_ID_LIMIT + 1)
    )
    if high_water is not None:
        statement = statement.where(StockActionSource.id <= high_water)
    sources = tuple(
        _KnownSource(key, event, coin) for key, event, coin in await db.execute(statement)
    )
    if len(sources) > KNOWN_ID_LIMIT:
        raise ActionError("known_id_budget")
    return sources


async def _load_known_sweep(
    db: AsyncSession,
    coin_ids: list[int],
    policy_key: str,
    target: datetime,
    saved: dict[str, Any] | None,
) -> _KnownSweep:
    high_water = saved.get("high_water") if saved is not None else None
    if saved is not None and (type(high_water) is not int or high_water < 0):
        raise ActionError("known_membership_changed")
    sources = await _known_sources(db, coin_ids, high_water)
    if high_water is None:
        high_water = sources[-1].key if sources else 0
    key = sha256(
        json.dumps(
            (
                policy_key,
                target.isoformat(),
                high_water,
                [(s.key, s.identity, s.coin_id) for s in sources],
            )
        ).encode()
    ).hexdigest()
    if saved is None:
        return _KnownSweep(key, high_water, sources)
    offset = saved.get("offset")
    if (
        saved.get("key") != key
        or saved.get("count") != len(sources)
        or type(offset) is not int
        or not 0 <= offset <= len(sources)
        or (offset != len(sources) and offset % KNOWN_ID_CHUNK)
    ):
        raise ActionError("known_membership_changed")
    try:
        data = saved.get("continuation")
        resume = (
            KnownIDContinuation(
                data["query_key"],
                data["token"],
                tuple(data["page_keys"]),
                tuple((identity, digest) for identity, digest in data["matches"]),
                tuple(data["uncertain"]),
            )
            if data is not None
            else None
        )
        missing, uncertain = tuple(saved["missing"]), tuple(saved["uncertain"])
        retry_matches = tuple(
            (identity, digest) for identity, digest in saved.get("retry_matches", [])
        )
        if (
            set(missing) - {s.key for s in sources[:offset]}
            or set(uncertain) - {s.key for s in sources[: offset + KNOWN_ID_CHUNK]}
            or len(missing) + len(uncertain) > KNOWN_ID_LIMIT
            or len(retry_matches) > KNOWN_ID_CHUNK
            or set(dict(retry_matches))
            - {source.identity for source in sources[offset : offset + KNOWN_ID_CHUNK]}
        ):
            raise ValueError("unbound source key")
    except AttributeError, KeyError, TypeError, ValueError:
        raise ActionError("known_membership_changed") from None
    return _KnownSweep(
        key,
        high_water,
        sources,
        offset,
        resume,
        missing,
        uncertain,
        saved.get("retried") is True,
        saved.get("stalled") is True,
        saved.get("gaps_recorded") is True,
        retry_matches,
    )


async def _load_catalog_known_sweep(
    db: AsyncSession,
    coin_ids: list[int],
    policy_key: str,
    target: datetime,
    saved: dict[str, Any] | None,
) -> _KnownSweep:
    saved_sweep = await _load_known_sweep(db, coin_ids, policy_key, target, saved)
    if saved is not None:
        # A replay can discover more IDs after the prior sweep began. A completed
        # sweep can only authorize publication if it includes those IDs as well.
        current = await _load_known_sweep(db, coin_ids, policy_key, target, None)
        if current.high_water != saved_sweep.high_water:
            return current
    return saved_sweep


async def _advance_known_sweep(
    sweep: _KnownSweep,
    names: dict[int, str],
    budget: ActionBudget,
    recheck: Callable[[dict[str, str], KnownIDContinuation | None, str], Awaitable[ActionBatch]],
) -> tuple[_KnownSweep, list[ActionBatch], str]:
    batches: list[ActionBatch] = []
    reason = "known_id_stalled" if sweep.stalled else "attempt_budget"
    while not sweep.complete and not sweep.stalled and budget.attempts < budget.max_attempts:
        chunk = sweep.sources[sweep.offset : sweep.offset + KNOWN_ID_CHUNK]
        source_keys = {source.identity: source.key for source in chunk}
        batch = await recheck(
            {source.identity: names[source.coin_id] for source in chunk},
            sweep.continuation,
            sweep.key,
        )
        reason = batch.reason
        newly_uncertain = {
            c.start
            for c in batch.coverage
            if c.reason == "identity_uncertain" and source_keys[c.start] not in sweep.uncertain
        }
        accepted = tuple(
            replace(c, reason="missing_or_uncertain") if c.start in newly_uncertain else c
            for c in batch.coverage
            if c.reason == "matched" or c.start in newly_uncertain
        )
        matched = dict(batch.known_matches)
        retry_matches = dict(sweep.retry_matches)
        observations = tuple(
            row
            for row in batch.observations
            if row.action.provider_event_id not in retry_matches
            or retry_matches[row.action.provider_event_id]
            != matched.get(row.action.provider_event_id)
        )
        if accepted or batch.uncertain_coin_ids:
            batches.append(
                replace(
                    batch,
                    coverage=accepted,
                    observations=observations,
                    records=tuple(row.action for row in observations),
                )
            )
        sweep = replace(
            sweep,
            uncertain=tuple(
                sorted({*sweep.uncertain, *(source_keys[id_] for id_ in newly_uncertain)})
            ),
        )
        if any(c.complete and not c.start and c.kind == "known_id" for c in batch.coverage):
            unseen = tuple(
                source_keys[c.start]
                for c in batch.coverage
                if c.reason == "missing_or_uncertain"
                and source_keys[c.start] not in sweep.uncertain
            )
            sweep = replace(
                sweep,
                offset=sweep.offset + len(chunk),
                continuation=None,
                missing=tuple(sorted((*sweep.missing, *unseen))),
                retried=False,
                retry_matches=(),
            )
        elif reason in CURSOR_REJECTIONS:
            sweep = replace(
                sweep,
                continuation=None,
                retried=True,
                stalled=sweep.retried,
                retry_matches=tuple(sorted((retry_matches | matched).items())),
            )
        else:
            sweep = replace(
                sweep,
                continuation=batch.known_continuation or sweep.continuation,
                retry_matches=tuple(
                    sorted(
                        (identity, digest)
                        for identity, digest in retry_matches.items()
                        if identity not in matched
                    )
                ),
            )
            break
    if sweep.complete and not sweep.gaps_recorded:
        missing = tuple(
            ActionCoverage(
                "known_id", source.identity, source.identity, False, "missing_or_uncertain"
            )
            for source in sweep.sources
            if source.key in sweep.missing
        )
        if missing:
            batches.append(ActionBatch(coverage=missing, reason="missing_or_uncertain"))
        sweep = replace(sweep, gaps_recorded=True)
    return sweep, batches, "known_id_stalled" if sweep.stalled else reason


def _action_fragment(
    batch: ActionBatch,
    coin_id: int,
    id_coins: dict[str, int],
) -> ActionBatch:
    observations = tuple(o for o in batch.observations if o.action.coin_id == coin_id)
    coverage = tuple(
        c for c in batch.coverage if c.start not in id_coins or id_coins[c.start] == coin_id
    )
    return replace(
        batch,
        observations=observations,
        records=tuple(o.action for o in observations),
        coverage=coverage,
    )


def _retained_terminal(
    progress: dict[str, Any], key: str, target: datetime, baseline: datetime
) -> dict[str, str] | None:
    if progress.get("policy_key") != key:
        return None
    return _terminal_witness(progress.get("replay_terminal"), target, baseline)


def _terminal_witness(
    witness: Any, target: datetime, baseline: datetime | None
) -> dict[str, str] | None:
    if (
        not isinstance(witness, dict)
        or witness.get("target") != target.isoformat()
        or witness.get("end") != target.isoformat()
        or witness.get("reason") != "historical_until_close"
    ):
        return None
    try:
        start = datetime.fromisoformat(witness["start"])
        terminal_start = datetime.fromisoformat(witness["terminal_start"])
        if (baseline is None or baseline <= start) and start <= terminal_start <= target:
            return witness
    except KeyError, TypeError, ValueError:
        pass
    return None


def _completed_frontier(
    state: StockActionState, policy_key: str, baseline: datetime, checked: datetime
) -> datetime | None:
    covered = state.covered_until
    proof = (state.staged_continuation or {}).get("last_completed")
    if (
        state.coverage_start == baseline
        and covered is not None
        and baseline <= covered <= checked
        and isinstance(proof, dict)
        and proof.get("policy_key") == policy_key
        and proof.get("start") == baseline.isoformat()
        and proof.get("end") == covered.isoformat()
        and _terminal_witness(proof.get("replay"), covered, baseline) is not None
    ):
        return covered
    return None


def _action_attempt(
    prior: dict[str, Any],
    checked: datetime,
    budget: ActionBudget,
    observations: int,
    reason: str,
    *,
    advanced: bool,
    completed: bool,
) -> dict[str, Any]:
    previous = prior.get("last_attempt", {})
    return {
        "started_at": previous.get("started_at", checked.isoformat()),
        "progress_at": checked.isoformat() if advanced else previous.get("progress_at"),
        "checked_at": checked.isoformat(),
        "attempts": budget.attempts,
        "observations": observations,
        "outcome": (
            "complete"
            if completed
            else "progress"
            if advanced
            else "stalled"
            if previous.get("reason") == reason
            else "pending"
        ),
        "reason": reason,
    }


def _completed_window(
    policy_key: str,
    baseline: datetime,
    target: datetime,
    checked: datetime,
    observations: int,
    sweep: _KnownSweep,
    replay: dict[str, str],
    calendar: ProductAdmission,
    segment_days: int,
) -> dict[str, Any]:
    return {
        "policy_key": policy_key,
        "start": baseline.isoformat(),
        "end": target.isoformat(),
        "checked_at": checked.isoformat(),
        "observations": observations,
        "quiet": observations == 0,
        "known_sweep_key": sweep.key,
        "known_count": len(sweep.sources),
        "calendar_generation": calendar.generation,
        "segment_days": segment_days,
        "replay": replay,
    }


def _shared_progress(stages: list[dict[str, Any]], policy_key: str) -> dict[str, Any]:
    fields = (
        "target_until",
        "next_date",
        "continuation",
        "rest_retried",
        "rest_stalled",
        "replay_frontier",
        "replay_at",
        "replay_end",
        "replay_terminal",
        "replay_cursor",
        "known_sweep",
        "calendar_review_generation",
        "observations",
        "blocked_coins",
    )
    first = stages[0]
    if all(
        stage.get("policy_key") == policy_key
        and all(stage.get(field) == first.get(field) for field in fields)
        for stage in stages
    ):
        return first
    return {}


def _calendar_changed(stage: dict[str, Any], calendar: ProductAdmission) -> bool:
    previous: object = stage.get("calendar_review_generation", calendar.generation)
    return previous != calendar.generation


def _restart_calendar_checks(
    stage: dict[str, Any], baseline: datetime, calendar: ProductAdmission
) -> dict[str, Any]:
    # Raw replay proves provider emissions. Re-read snapshots and known events
    # to interpret those emissions with the current reviewed calendar.
    return stage | {
        "calendar_review_generation": calendar.generation,
        "next_date": baseline.date().isoformat(),
        "continuation": None,
        "rest_retried": False,
        "rest_stalled": False,
        "known_sweep": None,
    }


def _rest_progress(
    batch: ActionBatch,
    start: date,
    end: date,
    retry: bool,
) -> tuple[date, str | None, bool, bool]:
    if batch.complete and not batch.uncertain_coin_ids:
        return end + timedelta(days=1), None, False, False
    if batch.reason in CURSOR_REJECTIONS:
        return start, None, True, retry
    return start, batch.continuation, retry, False


def _replay_progress(
    batch: ActionBatch,
    since: datetime,
    end: datetime,
    target: datetime,
    replay_start: datetime,
) -> tuple[datetime, datetime, dict[str, str] | None, str]:
    if batch.complete:
        witness = (
            {
                "start": replay_start.isoformat(),
                "end": end.isoformat(),
                "terminal_start": since.isoformat(),
                "target": target.isoformat(),
                "reason": batch.reason,
            }
            if end == target
            else None
        )
        # A dense interval can shrink to a single timestamp. After a verified
        # close, grow from that same inclusive boundary so the replay catches up.
        next_span = max((end - since) * 2, timedelta(microseconds=1))
        return end, end + min(target - end, next_span), witness, batch.reason
    if batch.reason in REPLAY_RESIZE_REASONS:
        next_end = since + (end - since) / 2
        return since, next_end, None, "replay_density_limit" if next_end <= since else batch.reason
    return since, end, None, batch.reason


@dataclass(frozen=True)
class _ReplayCursor:
    position: str
    at: datetime
    terminal: str | None = None
    terminal_at: datetime | None = None
    search: int = 0
    retried: bool = False

    def fields(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "at": self.at.isoformat(),
            "terminal": self.terminal,
            "terminal_at": self.terminal_at.isoformat() if self.terminal_at is not None else None,
            "search": self.search,
            "retried": self.retried,
        }


def _replay_cursor(value: Any, frontier: datetime, target: datetime) -> _ReplayCursor | None:
    if not isinstance(value, dict):
        return None
    try:
        position = _cursor(value["position"])
        at = datetime.fromisoformat(value["at"])
        terminal = value["terminal"]
        terminal_at = value["terminal_at"]
        search = value["search"]
        retried = value["retried"]
        if (
            not frontier <= at <= target
            or not _same_edge_millisecond(at, at, position)
            or type(search) is not int
            or not 0 <= search < len(REPLAY_ANCHOR_LOOKBACK_HOURS)
            or type(retried) is not bool
        ):
            return None
        if terminal is None and terminal_at is None:
            return _ReplayCursor(position, at, search=search, retried=retried)
        terminal = _cursor(terminal)
        terminal_at = datetime.fromisoformat(terminal_at)
        if (
            position <= terminal
            and at <= terminal_at <= target
            and _same_edge_millisecond(terminal_at, terminal_at, terminal)
        ):
            return _ReplayCursor(position, at, terminal, terminal_at, search, retried)
    except ActionError, KeyError, TypeError, ValueError:
        pass
    return None


class _ReplayBounds(TypedDict, total=False):
    since: datetime
    until: datetime
    since_id: str
    until_id: str
    id_time_bounds: tuple[datetime, datetime]


@dataclass(frozen=True)
class _ReplayStep:
    batch: ActionBatch | None
    frontier: datetime
    end: datetime
    terminal: dict[str, str] | None
    cursor: _ReplayCursor | None
    reason: str


def _accepted_replay_cursor(batch: ActionBatch) -> str | None:
    if (
        batch.continuation is not None
        and batch.continuation_at is not None
        and (batch.complete or batch.reason in REPLAY_RESIZE_REASONS)
        and _same_edge_millisecond(batch.continuation_at, batch.continuation_at, batch.continuation)
    ):
        return batch.continuation
    return None


def _retry_replay_cursor(cursor: _ReplayCursor, reason: str) -> _ReplayCursor | None:
    if reason in REPLAY_DEFER_REASONS:
        return cursor
    if reason in REPLAY_RETRY_REASONS and not cursor.retried:
        return replace(cursor, retried=True)
    return None


async def _replay_step(
    fetch: Callable[[_ReplayBounds], Awaitable[ActionBatch]],
    frontier: datetime,
    end: datetime,
    target: datetime,
    origin: datetime,
    cursor: _ReplayCursor | None,
    *,
    allow_cursor: bool,
) -> _ReplayStep:
    if cursor is None:
        batch = await fetch({"since": frontier, "until": end})
        start, next_end, terminal, reason = _replay_progress(batch, frontier, end, target, origin)
        position = _accepted_replay_cursor(batch)
        if allow_cursor and not batch.complete and position is not None:
            cursor = _ReplayCursor(position, cast(datetime, batch.continuation_at))
        return _ReplayStep(batch, start, next_end, terminal, cursor, reason)

    if cursor.terminal is None:
        lookback = timedelta(hours=REPLAY_ANCHOR_LOOKBACK_HOURS[cursor.search])
        since = max(frontier, target - lookback)
        if cursor.search == 0:
            # Start at the accepted cursor so a dense recent window does not
            # return the same first page when we look for a later terminal ID.
            since = max(since, cursor.at)
        discovery = await fetch({"since": since, "until": target})
        if discovery.complete and since == frontier:
            start, next_end, terminal, reason = _replay_progress(
                discovery, frontier, target, target, origin
            )
            return _ReplayStep(discovery, start, next_end, terminal, None, reason)
        anchor = _accepted_replay_cursor(discovery)
        anchor_at = discovery.continuation_at
        if (
            anchor is not None
            and anchor_at is not None
            and anchor > cursor.position
            and anchor_at >= cursor.at
        ):
            cursor = replace(cursor, terminal=anchor, terminal_at=anchor_at, retried=False)
        elif cursor.search + 1 < len(REPLAY_ANCHOR_LOOKBACK_HOURS) and discovery.complete:
            cursor = replace(cursor, search=cursor.search + 1, retried=False)
        else:
            cursor = _retry_replay_cursor(cursor, discovery.reason)
        # A tail probe only locates a real terminal event. Its observations
        # must be processed in order when the cursor reaches that event.
        return _ReplayStep(None, frontier, end, None, cursor, discovery.reason)

    batch = await fetch(
        {
            "since_id": cursor.position,
            "until_id": cursor.terminal,
            "id_time_bounds": (frontier, target),
        }
    )
    position = _accepted_replay_cursor(batch)
    position_at = batch.continuation_at
    if batch.complete:
        if position != cursor.terminal or position_at != cursor.terminal_at:
            return _ReplayStep(None, frontier, end, None, None, "source_gap")
        # Re-read the terminal millisecond inclusively before the final clean
        # timestamp EOF. Never publish a current window from a partial page.
        at = cast(datetime, position_at)
        tail = max(frontier, at.replace(microsecond=at.microsecond // 1000 * 1000))
        return _ReplayStep(batch, tail, target, None, None, batch.reason)
    if position is not None and position_at is not None and position > cursor.position:
        cursor = replace(cursor, position=position, at=position_at, retried=False)
    else:
        cursor = _retry_replay_cursor(cursor, batch.reason)
        if cursor is not None and not batch.uncertain_coin_ids:
            # The next attempt re-reads this part of the stream. Retain the
            # accepted position without creating a catalog-wide action hold.
            return _ReplayStep(None, frontier, end, None, cursor, batch.reason)
    return _ReplayStep(batch, frontier, end, None, cursor, batch.reason)


def _reserve_cap(budget: ActionBudget, checked: datetime, cap: int | None = None) -> int | None:
    observed = budget.observed_quota
    if observed is not None and checked < observed.resets_at:
        return observed.limit if cap is None else min(cap, observed.limit)
    return cap


async def _refresh(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    http: httpx.AsyncClient,
    settings: SchedulerSettings,
    token: str,
    now: Callable[[], datetime],
    budget: ActionBudget | None = None,
    *,
    source_only: bool = False,
) -> CycleResult:
    baseline = getattr(settings, "stock_actions_coverage_start", None)
    if not isinstance(baseline, datetime) or baseline.tzinfo != UTC:
        raise ActionError("coverage_policy")
    async with sessionmaker() as db:
        original = await _admissions(db)
        mappings = await load_stock_catalog(db)
        until = await _clock(db)
    if baseline > until or not _allowed(original, settings, until):
        raise ActionError("admission")
    if (
        {m.symbol for m in mappings} != CURATED_SYMBOLS
        or len(mappings) != 20
        or not all(verified_mapping(m, until) for m in mappings)
        or len({m.provider_asset_id for m in mappings}) != 20
    ):
        raise ActionError("mapping")
    scope: _Scope = {"account": settings.stock_data_account, "server": settings.stock_data_server}
    policy_key = _featured_proof_key(
        original, mappings, scope, baseline, settings.stock_actions_segment_days
    )
    budget = budget or _cycle_budget(settings)

    async def lease() -> bool:
        return await redis.get(LOCK_KEY) == token

    async def evidence() -> ProductAdmission | None:
        async with sessionmaker() as db:
            latest = await _admissions(db)
            current = await load_stock_catalog(db)
            checked = await _clock(db)
        if (
            latest != original
            or current != mappings
            or not _allowed(latest, settings, checked)
            or not _allowed(latest, settings, now())
        ):
            raise ActionError("admission_changed")
        return latest["actions"]

    async def guard() -> None:
        budget.remaining(persistence=True)
        await evidence()
        if not await lease():
            raise ActionError("lease")
        budget.remaining(persistence=True)

    # A matching healthy lease can run to its original deadline while evidence
    # is refreshed. Partial or failed reads never extend it.
    checkpoints: dict[int, tuple[int, dict[str, Any], datetime | None]] = {}
    replay_origins: list[datetime] = []
    for mapping in mappings:
        await guard()
        async with sessionmaker.begin() as db:
            await acquire_stock_gate(db, mapping.coin_id)
            state = await db.get(StockActionState, mapping.coin_id)
            if state is None:
                state = StockActionState(
                    coin_id=mapping.coin_id,
                    admission_generation=original["actions"].generation,
                    journal_start_at=baseline,
                    complete_from=baseline,
                )
                db.add(state)
                await db.flush()
            if (
                state.journal_start_at is None
                or state.complete_from is None
                or baseline > state.journal_start_at
            ):
                raise ActionError("journal_baseline")
            await assert_ownership_consistent(db, mapping.coin_id)
            stage = state.staged_continuation or {}
            if (
                state.admission_generation != original["actions"].generation
                or stage.get("policy_key") != policy_key
                or stage.get("state_epoch", state.epoch) != state.epoch
            ):
                stage = (
                    {"last_completed": stage["last_completed"]} if "last_completed" in stage else {}
                )
            checked = await _clock(db)
            calendar_changed = _calendar_changed(stage, original["calendar"])
            if calendar_changed:
                stage = _restart_calendar_checks(stage, baseline, original["calendar"])
            keep_lease = (
                not calendar_changed
                and stage.get("policy_key") == policy_key
                and state.health == "current"
                and state.covered_until is not None
                and state.valid_until is not None
                and checked < state.valid_until
                and (state.next_blocking_at is None or checked < state.next_blocking_at)
            )
            if not keep_lease:
                if state.health != "reconciling" or stage.get("state_epoch") != state.epoch:
                    state.epoch += 1
                state.health = "reconciling"
                state.valid_until = None
            state.admission_generation = original["actions"].generation
            checkpoints[mapping.coin_id] = (state.epoch, stage, state.covered_until)
            replay_origins.append(
                _completed_frontier(state, policy_key, baseline, checked) or baseline
            )
    stages = [stage for _, stage, _ in checkpoints.values()]
    shared = _shared_progress(stages, policy_key)
    prior = shared if shared.get("target_until") else {}
    if prior:
        until = datetime.fromisoformat(prior["target_until"])
    horizon = until.date() + timedelta(days=getattr(settings, "stock_actions_future_days", 90))
    start = min(
        date.fromisoformat(stage["next_date"]) if "next_date" in stage else baseline.date()
        for _, stage, _ in checkpoints.values()
    )
    segment_days = getattr(settings, "stock_actions_segment_days", 31)
    end = min(horizon, start + timedelta(days=segment_days - 1))
    symbol_by_id = {m.coin_id: m.symbol for m in mappings}
    coin_ids = list(symbol_by_id)
    page_token = prior.get("continuation") if prior.get("next_date") == start.isoformat() else None
    replay_start = min(replay_origins)
    since = datetime.fromisoformat(prior["replay_frontier"]) if prior else replay_start
    replay_end = datetime.fromisoformat(prior["replay_end"]) if prior else until
    terminal = _retained_terminal(prior, policy_key, until, replay_start)
    if since == until and terminal is None and prior.get("replay_terminal"):
        since = replay_start
    replay_cursor = (
        None if source_only else _replay_cursor(prior.get("replay_cursor"), since, until)
    )
    resume_by_id = replay_cursor is not None
    blocked = set(cast(list[int], prior.get("blocked_coins", [])))
    observations = int(prior.get("observations", 0))
    rest_retried = bool(prior.get("rest_retried"))
    rest_stalled = bool(prior.get("rest_stalled"))
    next_date, next_replay_end, frontier = start, replay_end, since
    reason = "rest_stalled" if rest_stalled else "source_gap"
    sweep: _KnownSweep | None = None
    batches: list[ActionBatch] = []
    id_coins: dict[str, int] = {}
    replay_attempted = False
    replay_advanced = False

    def progress() -> dict[str, Any]:
        return {
            "policy_key": policy_key,
            "calendar_review_generation": original["calendar"].generation,
            "target_until": until.isoformat(),
            "next_date": next_date.isoformat(),
            "segment_start": start.isoformat(),
            "segment_end": end.isoformat(),
            "until": until.isoformat(),
            "complete": next_date > horizon,
            "continuation": page_token,
            "rest_retried": rest_retried,
            "rest_stalled": rest_stalled,
            "replay_frontier": frontier.isoformat(),
            "replay_end": next_replay_end.isoformat(),
            "replay_terminal": terminal,
            "replay_cursor": replay_cursor.fields() if replay_cursor is not None else None,
            "known_sweep": sweep.as_progress() if sweep is not None else None,
            "observations": observations,
            "blocked_coins": sorted(blocked),
            "reason": reason,
        }

    async def save(stage_progress: dict[str, Any]) -> None:
        for mapping in mappings:
            await guard()
            async with sessionmaker.begin() as db:
                await acquire_stock_gate(db, mapping.coin_id)
                state = cast(StockActionState, await db.get(StockActionState, mapping.coin_id))
                epoch, staged, covered = checkpoints[mapping.coin_id]
                if state.epoch != epoch or state.covered_until != covered:
                    raise ActionError("publication_changed")
                for batch in batches:
                    fragment = _action_fragment(batch, mapping.coin_id, id_coins)
                    await persist_action_batch(
                        db,
                        fragment,
                        original["actions"],
                        known_sweep_key=sweep.key
                        if sweep is not None
                        and any(c.kind == "known_id" for c in fragment.coverage)
                        else None,
                        **scope,
                    )
                if mapping.coin_id in blocked:
                    state.health = "reconciling"
                    state.valid_until = None
                state.staged_continuation = {
                    **(
                        {"last_completed": staged["last_completed"]}
                        if "last_completed" in staged
                        else {}
                    ),
                    **stage_progress,
                    "state_epoch": state.epoch,
                }
                state.cursor = next(
                    (
                        o.cursor
                        for b in reversed(batches)
                        for o in reversed(b.observations)
                        if o.cursor
                    ),
                    next(
                        (
                            b.continuation
                            for b in reversed(batches)
                            if any(c.kind == "replay" for c in b.coverage)
                        ),
                        None,
                    )
                    or state.cursor,
                )
                await db.flush()
                checkpoints[mapping.coin_id] = (
                    state.epoch,
                    state.staged_continuation,
                    state.covered_until,
                )
                await guard()

    async def before_request(request: httpx.Request) -> None:
        budget.remaining()
        await guard()
        if not await reserve_account_attempt(
            redis, settings, original, cap=_reserve_cap(budget, now())
        ):
            raise ActionError("account_budget")
        await guard()
        budget.remaining()

    async def recheck(
        ids: dict[str, str], resume: KnownIDContinuation | None, key: str
    ) -> ActionBatch:
        return await recheck_action_ids(
            http,
            mappings,
            evidence,
            now,
            budget,
            ids=ids,
            resume=resume,
            proof_scope=key,
            lease=lease,
            featured_calendar=original["calendar"],
            **scope,
        )

    async def fetch_replay(bounds: _ReplayBounds) -> ActionBatch:
        return await replay_action_mutations(
            http,
            mappings,
            evidence,
            now,
            budget,
            lease=lease,
            featured_calendar=original["calendar"],
            **scope,
            **bounds,
        )

    async def replay_next(*, extra_slice: bool = False) -> None:
        nonlocal \
            replay_attempted, \
            replay_advanced, \
            frontier, \
            next_replay_end, \
            terminal, \
            reason, \
            observations, \
            replay_cursor
        if (
            terminal is not None
            or (replay_attempted and not extra_slice)
            or budget.attempts >= budget.max_attempts
        ):
            return
        replay_attempted = True
        step = await _replay_step(
            fetch_replay,
            frontier,
            next_replay_end,
            until,
            replay_start,
            replay_cursor,
            allow_cursor=not source_only,
        )
        replay_advanced = step.frontier > frontier or (
            step.cursor is not None
            and (
                replay_cursor is None
                or step.cursor.position > replay_cursor.position
                or (replay_cursor.terminal is None and step.cursor.terminal is not None)
            )
        )
        frontier, next_replay_end, terminal = step.frontier, step.end, step.terminal
        replay_cursor, reason = step.cursor, step.reason
        if step.batch is not None:
            batches.append(step.batch)
            blocked.update(step.batch.uncertain_coin_ids)
            observations += len(step.batch.observations)

    http.event_hooks["request"].append(before_request)
    try:
        while next_date <= horizon and not rest_stalled and budget.attempts < budget.max_attempts:
            end = min(horizon, next_date + timedelta(days=segment_days - 1))
            snapshot = await fetch_action_snapshot(
                http,
                mappings,
                evidence,
                now,
                budget,
                start=next_date,
                end=end,
                lease=lease,
                page_token=page_token,
                featured_calendar=original["calendar"],
                **scope,
            )
            batches.append(snapshot)
            reason = snapshot.reason
            blocked.update(snapshot.uncertain_coin_ids)
            observations += len(snapshot.observations)
            next_date, page_token, rest_retried, rest_stalled = _rest_progress(
                snapshot,
                next_date,
                end,
                rest_retried,
            )
            if not snapshot.complete or snapshot.uncertain_coin_ids:
                break
            await replay_next()
        if next_date > horizon:
            await replay_next()
            # Keep one full request and its persistence time for known IDs.
            while resume_by_id and replay_advanced and not blocked and terminal is None:
                quota = budget.observed_quota
                if (
                    budget.attempts + 1 >= budget.max_attempts
                    or budget.mutations >= budget.max_mutations
                    or budget.total_bytes >= budget.max_total_bytes
                    or (quota is not None and quota.resets_at > now() and quota.remaining <= 1)
                    or budget.remaining(persistence=True)
                    <= 2 * budget.attempt_seconds + budget.persistence_reserve_seconds
                ):
                    break
                await replay_next(extra_slice=True)
            if any(batch.observations for batch in batches):
                # Durable rows participate in the frozen scope; the same
                # transactions record the accepted discovery/replay progress.
                await save(progress())
                batches.clear()
            async with sessionmaker() as db:
                sweep = await _load_known_sweep(
                    db, coin_ids, policy_key, until, prior.get("known_sweep")
                )
            id_coins = {source.identity: source.coin_id for source in sweep.sources}
            sweep, known_batches, known_reason = await _advance_known_sweep(
                sweep,
                symbol_by_id,
                budget,
                recheck,
            )
            batches.extend(known_batches)
            observations += sum(len(batch.observations) for batch in known_batches)
            blocked.update(
                source.coin_id
                for source in sweep.sources
                if source.key in sweep.uncertain or (sweep.complete and source.key in sweep.missing)
            )
            if not sweep.complete:
                reason = known_reason
    except ActionError as exc:
        if str(exc) not in ("known_id_budget", "known_membership_changed"):
            raise
        reason = str(exc)
        if reason == "known_membership_changed":
            frontier = replay_start
            next_replay_end = until
            terminal = None
            replay_cursor = None
    finally:
        http.event_hooks["request"].remove(before_request)
    complete = terminal is not None and sweep is not None and sweep.complete and next_date > horizon
    if blocked:
        reason = "identity_or_known_id_gap"
    staged = progress()
    staged["last_attempt"] = _action_attempt(
        prior,
        now(),
        budget,
        observations,
        reason,
        advanced=(
            next_date > start
            or frontier > since
            or staged["replay_cursor"] != prior.get("replay_cursor")
            or page_token != prior.get("continuation")
            or staged["known_sweep"] != prior.get("known_sweep")
        ),
        completed=complete and not blocked,
    )
    await save(staged)
    if not complete or sweep is None or terminal is None:
        return CycleResult("source_error")
    await guard()
    # Lock in deterministic order before the final global health publication.
    async with sessionmaker.begin() as db:
        rows = list(
            (
                await db.execute(
                    select(StockActionState)
                    .where(StockActionState.coin_id.in_(checkpoints))
                    .order_by(StockActionState.coin_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        )
        latest = await _admissions(db)
        checked = await _clock(db)
        accepted = await _load_known_sweep(db, coin_ids, policy_key, until, sweep.as_progress())
        if (
            len(rows) != 20
            or latest != original
            or accepted != sweep
            or not _allowed(latest, settings, checked)
            or any(
                r.epoch != checkpoints[r.coin_id][0]
                or r.staged_continuation != checkpoints[r.coin_id][1]
                or r.covered_until != checkpoints[r.coin_id][2]
                for r in rows
            )
        ):
            raise ActionError("publication_changed")
        deadline = min(
            until
            + timedelta(seconds=getattr(settings, "stock_actions_health_max_age_seconds", 120)),
            *(
                cast(datetime, a.valid_until)
                for a in latest.values()
                if a.product in ("actions", "calendar", "reference")
            ),
            datetime.fromisoformat(original["calendar"].calendar["review_valid_until"]),
        )
        current_ids = set()
        reviewed = featured_dividend_evidence(latest["actions"], at=checked, **scope)
        for state in rows:
            row_progress = {
                **(state.staged_continuation or {}),
                "target_until": None,
                "replay_end": None,
            }
            if state.coin_id not in blocked:
                state.coverage_start = baseline
                state.covered_until = until
                symbol = symbol_by_id[state.coin_id]
                expires = min(
                    [deadline, *(item.valid_until for item in reviewed if item.symbol == symbol)]
                )
                current = checked < expires
                state.health = "current" if current else "reconciling"
                state.checked_at = checked if current else None
                state.valid_until = expires if current else None
                row_progress["last_completed"] = _completed_window(
                    policy_key,
                    baseline,
                    until,
                    checked,
                    observations,
                    sweep,
                    terminal,
                    original["calendar"],
                    settings.stock_actions_segment_days,
                )
                if current:
                    current_ids.add(state.coin_id)
            state.staged_continuation = row_progress
        await db.flush()
        if not current_ids:
            # Persist the completed historical frontier so the next cycle can
            # catch up without granting an order lease for stale evidence.
            await guard()
            return CycleResult("source_error")
        for mapping in mappings:
            if mapping.coin_id not in current_ids:
                continue
            state = next(row for row in rows if row.coin_id == mapping.coin_id)
            await _guard(
                db,
                mapping.coin_id,
                original["actions"],
                mapping,
                original["calendar"],
                require_monitor=True,
                expected_epoch=checkpoints[mapping.coin_id][0],
                expected_units=state.unit_epoch,
            )
        await guard()
    if not source_only:
        for mapping in mappings:
            if mapping.coin_id not in current_ids:
                continue
            await guard()
            async with sessionmaker.begin() as db:
                await apply_due_actions(db, mapping.coin_id, **scope)
                await _monitor_dividend_entitlements(db, mapping.coin_id, scope)
                await guard()
    return CycleResult("source_error" if blocked else "ok")


@dataclass(frozen=True)
class _CatalogCheckpoint:
    epoch: int
    stage: dict[str, Any]
    covered_until: datetime | None
    snapshot_through: date | None
    proof_key: str


def _catalog_proof_key(
    authority: CatalogActionAuthority, future_days: int, segment_days: int
) -> str:
    return sha256(
        json.dumps(
            [
                authority.binding.listing_id,
                authority.fingerprint,
                _calendar_scope(authority.calendar) or authority.calendar.generation,
                authority.ticker,
                authority.journal_origin.isoformat(),
                [
                    (alias.symbol, alias.through.isoformat(), alias.valid_until.isoformat())
                    for alias in authority.aliases
                ],
                sorted(authority.ambiguous_symbols),
                future_days,
                segment_days,
            ],
        ).encode()
    ).hexdigest()


def _catalog_cohort_key(proofs: list[tuple[int, str]]) -> str:
    return sha256(json.dumps(sorted(proofs)).encode()).hexdigest()


async def _start_empty_catalog_journal(
    db: AsyncSession, authority: CatalogActionAuthority, scope: _Scope
) -> CatalogActionAuthority:
    """Set a recent beginning for an unverified listing with no ownership history."""
    coin_id = authority.binding.coin_id
    await lock_catalog_action_scope(db)
    checked = await acquire_stock_gate(db, coin_id)
    if authority != await load_catalog_action_authority(
        db, coin_id, checked, allow_fixture=authority.is_fixture, **scope
    ):
        raise ActionError("admission_changed")
    state = await db.get(StockActionState, coin_id, populate_existing=True)
    coverage = await db.get(StockCatalogActionCoverage, coin_id, populate_existing=True)
    if (
        state is None
        or authority.journal_origin != authority.promoted_at
        or state.health == "current"
        or state.covered_until is not None
        or state.valid_until is not None
        or state.unit_epoch != 0
        or state.sequence != 0
        or state.quote_not_before is not None
        or state.next_blocking_at is not None
        or (state.staged_continuation or {}).get("last_completed") is not None
        or (
            coverage is not None
            and (
                coverage.covered_until is not None
                or coverage.valid_until is not None
                or (coverage.catalog_id, coverage.listing_id, coverage.admission_id)
                != (
                    authority.binding.catalog_id,
                    authority.binding.listing_id,
                    authority.admission_id,
                )
            )
        )
    ):
        return authority
    if await db.scalar(
        select(
            select(Trade.id).where(Trade.coin_id == coin_id).exists()
            | select(StockOwnershipMovement.id)
            .where(StockOwnershipMovement.coin_id == coin_id)
            .exists()
            | select(Holding.id)
            .where(Holding.coin_id == coin_id, or_(Holding.quantity != 0, Holding.cost_basis != 0))
            .exists()
            | select(StockDividendEntitlement.id)
            .join(StockActionEvent, StockActionEvent.id == StockDividendEntitlement.event_id)
            .where(StockActionEvent.coin_id == coin_id)
            .exists()
        )
    ):
        return authority
    # Retain overlap with the maximum quote age while avoiding a replay from
    # the date the listing was added, before any portfolio could own it.
    origin = max(authority.journal_origin, checked - CATALOG_OPENING_REPLAY)
    if origin == authority.journal_origin:
        return authority
    state.journal_start_at = state.complete_from = origin
    state.checked_at = state.coverage_start = state.cursor = None
    state.staged_continuation = {}
    if coverage is not None:
        coverage.journal_origin = origin
        coverage.observed_at = checked
        coverage.coverage_start = coverage.cursor = None
    await db.flush()
    updated = await load_catalog_action_authority(
        db, coin_id, checked, allow_fixture=authority.is_fixture, **scope
    )
    if updated is None or updated != replace(authority, journal_origin=origin):
        raise ActionError("admission_changed")
    return updated


async def _prepare_catalog_action(
    db: AsyncSession,
    authority: CatalogActionAuthority,
    scope: _Scope,
    proof_key: str,
    baseline: datetime,
) -> _CatalogCheckpoint:
    binding = authority.binding
    await lock_catalog_action_scope(db)
    await acquire_stock_gate(db, binding.coin_id)
    checked = await _clock(db)
    if authority != await load_catalog_action_authority(
        db,
        binding.coin_id,
        checked,
        allow_fixture=authority.is_fixture,
        **scope,
    ):
        raise ActionError("admission_changed")
    state = await db.get(StockActionState, binding.coin_id, populate_existing=True)
    if state is None:
        raise ActionError("journal_baseline")
    origin = authority.journal_origin
    if state.journal_start_at is None:
        has_book = await db.scalar(
            select(
                select(Holding.id)
                .where(Holding.coin_id == binding.coin_id, Holding.quantity > 0)
                .exists()
                | select(StockOwnershipMovement.id)
                .where(StockOwnershipMovement.coin_id == binding.coin_id)
                .exists()
            )
        )
        if has_book:
            raise ActionError("journal_baseline")
        state.journal_start_at = state.complete_from = origin
    if (
        state.journal_start_at != origin
        or state.complete_from is None
        or state.complete_from > origin
    ):
        raise ActionError("journal_baseline")
    await assert_ownership_consistent(db, binding.coin_id)
    coverage = await db.get(StockCatalogActionCoverage, binding.coin_id, populate_existing=True)
    same_version = coverage is not None and (
        coverage.catalog_id,
        coverage.admission_id,
        coverage.listing_id,
        coverage.journal_origin,
    ) == (binding.catalog_id, authority.admission_id, binding.listing_id, origin)
    stage = dict(state.staged_continuation or {})
    if not same_version or stage.get("state_epoch", state.epoch) != state.epoch:
        stage = {"last_completed": stage["last_completed"]} if "last_completed" in stage else {}
    calendar_changed = _calendar_changed(stage, authority.calendar)
    if calendar_changed:
        stage = _restart_calendar_checks(stage, baseline, authority.calendar)
    covered_until = None
    snapshot_through = None
    if (
        stage.get("completed_policy") == proof_key
        and coverage is not None
        and coverage.coverage_start == state.coverage_start == origin
        and coverage.covered_until == state.covered_until
        and state.covered_until is not None
        and origin <= state.covered_until <= checked
    ):
        covered_until = state.covered_until
        if not calendar_changed:
            snapshot_through = date.fromisoformat(stage["snapshot_through"])
    keep_lease = (
        not calendar_changed
        and covered_until is not None
        and coverage is not None
        and state.health == "current"
        and state.admission_generation == authority.admission_id
        and state.valid_until is not None
        and checked < state.valid_until <= authority.valid_until
        and (state.next_blocking_at is None or checked < state.next_blocking_at)
        and (state.checked_at, state.valid_until, state.cursor)
        == (coverage.observed_at, coverage.valid_until, coverage.cursor)
    )
    if coverage is None:
        coverage = StockCatalogActionCoverage(
            coin_id=binding.coin_id,
            catalog_id=binding.catalog_id,
            listing_id=binding.listing_id,
            admission_id=authority.admission_id,
            journal_origin=origin,
            observed_at=checked,
        )
        db.add(coverage)
    else:
        coverage.listing_id = binding.listing_id
        coverage.admission_id = authority.admission_id
        if not same_version:
            coverage.coverage_start = coverage.covered_until = None
            coverage.cursor = None
    if not keep_lease:
        if state.health != "reconciling" or not same_version:
            state.epoch += 1
        coverage.observed_at, coverage.valid_until = checked, None
        state.health, state.valid_until = "reconciling", None
    state.admission_generation = authority.admission_id
    state.staged_continuation = stage
    if not same_version:
        state.coverage_start = state.covered_until = None
        state.cursor = None
    return _CatalogCheckpoint(state.epoch, stage, covered_until, snapshot_through, proof_key)


@dataclass(frozen=True)
class _CatalogWindow:
    target: datetime
    start: date
    horizon: date
    replay_at: datetime
    replay_end: datetime
    token: str | None


def _catalog_window(
    stages: tuple[_CatalogCheckpoint, ...],
    baseline: datetime,
    at: datetime,
    key: str,
    settings: SchedulerSettings,
) -> _CatalogWindow:
    progress = _shared_progress([stage.stage for stage in stages], key)
    if progress.get("target_until"):
        target = datetime.fromisoformat(progress["target_until"])
        start = date.fromisoformat(progress["next_date"])
        replay_at = datetime.fromisoformat(progress["replay_at"])
        replay_end = datetime.fromisoformat(progress["replay_end"])
        token = progress.get("continuation")
    else:
        replay_at = min(p.covered_until or baseline for p in stages)
        start = min(
            p.snapshot_through + timedelta(days=1) if p.snapshot_through else baseline.date()
            for p in stages
        )
        target, replay_end, token = at, at, None
    horizon = target.date() + timedelta(days=settings.stock_actions_future_days)
    return _CatalogWindow(target, start, horizon, replay_at, replay_end, token)


async def _catalog_effects(
    db: AsyncSession,
    authority: CatalogActionAuthority,
    scope: _Scope,
) -> None:
    coin_id = authority.binding.coin_id
    await apply_due_actions(db, coin_id, catalog=authority, **scope)
    await _monitor_dividend_entitlements(db, coin_id, scope, catalog=authority)


async def _monitor_dividend_entitlements(
    db: AsyncSession,
    coin_id: int,
    scope: _Scope,
    *,
    catalog: CatalogActionAuthority | None = None,
) -> None:
    """Keep forecasts and unresolved terms in event history until a first cutoff is proved."""
    may_derive = or_(
        (StockActionRevision.classification == "supported_dividend")
        & (StockActionRevision.verified_cutoff <= func.clock_timestamp()),
        exists().where(StockDividendEntitlement.event_id == StockActionEvent.id),
    )
    events = (
        await db.execute(
            select(StockActionEvent.id, may_derive.label("entitlement_ready"))
            .join(
                StockActionRevision,
                StockActionRevision.id == StockActionEvent.current_revision_id,
            )
            .where(
                StockActionEvent.coin_id == coin_id,
                StockActionRevision.normalized_terms["event_type"].as_string() == "cash_dividend",
            )
            .order_by(StockActionEvent.id)
            .limit(1001)
        )
    ).all()
    if len(events) > 1000:
        raise ActionError("entitlement_budget")
    for event_id, ready in events:
        if ready:
            await derive_dividend_entitlements(db, event_id, catalog=catalog, **scope)


async def _publish_catalog_action_window(
    db: AsyncSession,
    authority: CatalogActionAuthority,
    stage: _CatalogCheckpoint,
    scope: _Scope,
    batches: list[ActionBatch],
    window: _CatalogWindow,
    progress: dict[str, Any],
    complete: bool,
    id_coins: dict[str, int],
    blocked: set[int],
    settings: SchedulerSettings,
    sweep: _KnownSweep | None = None,
    *,
    source_only: bool = False,
) -> None:
    coin_id = authority.binding.coin_id
    await lock_catalog_action_scope(db)
    await acquire_stock_gate(db, coin_id)
    checked = await _clock(db)
    current = await load_catalog_action_authority(
        db,
        coin_id,
        checked,
        allow_fixture=authority.is_fixture,
        **scope,
    )
    state = await db.get(StockActionState, coin_id, populate_existing=True)
    coverage = await db.get(StockCatalogActionCoverage, coin_id, populate_existing=True)
    if current != authority or state is None or coverage is None or state.epoch != stage.epoch:
        raise ActionError("publication_changed")

    for batch in batches:
        fragment = _action_fragment(batch, coin_id, id_coins)
        await persist_action_batch(
            db,
            fragment,
            None,
            catalog=authority,
            known_sweep_key=sweep.key
            if sweep is not None and any(c.kind == "known_id" for c in fragment.coverage)
            else None,
            **scope,
        )
    checked = await _clock(db)
    if (
        checked >= authority.valid_until
        or (
            await load_catalog_action_authority(
                db,
                coin_id,
                checked,
                allow_fixture=authority.is_fixture,
                **scope,
            )
        )
        != authority
    ):
        raise ActionError("publication_changed")
    previous_result = stage.stage.get("last_completed")
    staged = {
        **({"last_completed": previous_result} if previous_result is not None else {}),
        **progress,
        "state_epoch": state.epoch,
    }
    if coin_id in blocked:
        # Re-read the disputed interval rather than advancing beyond it.
        if state.health == "current":
            state.epoch += 1
        state.health = "reconciling"
        state.valid_until = coverage.valid_until = None
        state.cursor = coverage.cursor = None
        state.checked_at = coverage.observed_at = checked
        state.staged_continuation = {
            **staged,
            "reason": "identity_or_known_id_gap",
            "state_epoch": state.epoch,
            "target_until": None if complete else progress["target_until"],
        }
        state.coverage_start = coverage.coverage_start = None
        state.covered_until = coverage.covered_until = None
    elif complete and sweep is not None:
        origin = authority.journal_origin
        state.cursor = coverage.cursor = None
        state.checked_at = coverage.observed_at = checked
        state.coverage_start = coverage.coverage_start = origin
        state.covered_until = coverage.covered_until = window.target
        deadline = min(
            [
                authority.valid_until,
                window.target + timedelta(seconds=settings.stock_actions_health_max_age_seconds),
                *(review.valid_until for review in authority.dividend_evidence),
            ]
        )
        state.staged_continuation = {
            **staged,
            "target_until": None,
            "completed_policy": stage.proof_key,
            "snapshot_through": window.horizon.isoformat(),
            "last_completed": _completed_window(
                progress["policy_key"],
                origin,
                window.target,
                checked,
                progress["observations"],
                sweep,
                progress["replay_terminal"],
                authority.calendar,
                settings.stock_actions_segment_days,
            ),
        }
        state.health = "current" if checked < deadline else "reconciling"
        state.valid_until = coverage.valid_until = deadline if checked < deadline else None
        if state.valid_until is not None and not source_only:
            await db.flush()
            await _catalog_effects(db, authority, scope)
    else:
        state.staged_continuation = {
            **staged,
            **(
                {
                    "completed_policy": stage.proof_key,
                    "snapshot_through": stage.snapshot_through.isoformat(),
                }
                if stage.snapshot_through is not None
                else {}
            ),
        }
        if state.health != "current" or state.valid_until is None or checked >= state.valid_until:
            state.health = "reconciling"
            state.valid_until = coverage.valid_until = None
            state.cursor = coverage.cursor = progress["continuation"]
            state.checked_at = coverage.observed_at = checked


async def _refresh_catalog(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    http: httpx.AsyncClient,
    settings: SchedulerSettings,
    token: str,
    now: Callable[[], datetime],
    budget: ActionBudget,
    authorities: tuple[CatalogActionAuthority, ...],
    *,
    source_only: bool = False,
    reserve_featured: bool = False,
) -> CycleResult:
    scope: _Scope = {"account": settings.stock_data_account, "server": settings.stock_data_server}

    async def lease() -> bool:
        return await redis.get(LOCK_KEY) == token

    if not source_only:
        refreshed = []
        for authority in authorities:
            if (
                not authority.is_fixture
                and authority.policy is not None
                and authority.journal_origin == authority.promoted_at
                and authority.journal_origin < now() - CATALOG_OPENING_REPLAY
            ):
                budget.remaining(persistence=True)
                async with sessionmaker.begin() as db:
                    if not await lease():
                        raise ActionError("lease")
                    authority = await _start_empty_catalog_journal(db, authority, scope)
                    if not await lease():
                        raise ActionError("lease")
            refreshed.append(authority)
        authorities = tuple(refreshed)
    policies = [a.policy for a in authorities if a.policy is not None]
    if not policies:
        raise ActionError("admission")
    cap = min(p.requests_per_minute for p in policies)

    async def evidence() -> ActionEvidence:
        async with sessionmaker() as db:
            checked = await _clock(db)
            refreshed = tuple(
                [
                    await load_catalog_action_authority(
                        db,
                        a.binding.coin_id,
                        checked,
                        allow_fixture=a.is_fixture,
                        **scope,
                    )
                    for a in authorities
                ]
            )
        return authorities if refreshed == authorities else None

    async def guard() -> None:
        budget.remaining(persistence=True)
        if not await lease():
            raise ActionError("lease")
        if await evidence() is None:
            raise ActionError("admission_changed")
        budget.remaining(persistence=True)

    stages = []
    baseline = min(a.journal_origin for a in authorities)
    proof_keys = [
        _catalog_proof_key(
            authority, settings.stock_actions_future_days, settings.stock_actions_segment_days
        )
        for authority in authorities
    ]
    for authority, proof_key in zip(authorities, proof_keys, strict=True):
        await guard()
        async with sessionmaker.begin() as db:
            stages.append(await _prepare_catalog_action(db, authority, scope, proof_key, baseline))
    policy_key = _catalog_cohort_key(
        [(a.binding.coin_id, key) for a, key in zip(authorities, proof_keys, strict=True)]
    )
    async with sessionmaker() as db:
        at = await _clock(db)
    window = _catalog_window(tuple(stages), baseline, at, policy_key, settings)
    if any(window.horizon > p.future_through for p in policies):
        raise ActionError("unreviewed_window")
    names = {a.binding.coin_id: a.ticker for a in authorities}
    coin_ids = list(names)
    mappings = tuple(
        StockMapping(
            a.binding.coin_id,
            a.ticker,
            a.binding.provider_asset_id,
            a.journal_origin,
            a.binding.listing_exchange,
        )
        for a in authorities
    )

    async def before_request(request: httpx.Request) -> None:
        budget.remaining()
        await guard()
        async with sessionmaker() as db:
            grants = await _admissions(db)
        checked = now()
        if not await reserve_account_attempt(
            redis,
            settings,
            grants,
            at=checked,
            cap=_reserve_cap(budget, checked, cap),
        ):
            raise ActionError("account_budget")
        await guard()
        budget.remaining()

    async def recheck(
        ids: dict[str, str], resume: KnownIDContinuation | None, key: str
    ) -> ActionBatch:
        return await recheck_action_ids(
            http,
            mappings,
            evidence,
            now,
            budget,
            ids=ids,
            resume=resume,
            proof_scope=key,
            lease=lease,
            catalog=authorities,
            **scope,
        )

    shared = _shared_progress([stage.stage for stage in stages], policy_key)
    prior = shared if shared.get("target_until") else {}
    batches: list[ActionBatch] = []
    next_date, page_token = window.start, window.token
    replay_start = min(stage.covered_until or baseline for stage in stages)
    frontier, next_replay_end = window.replay_at, window.replay_end
    terminal = _retained_terminal(prior, policy_key, window.target, replay_start)
    if frontier == window.target and terminal is None and prior.get("replay_terminal"):
        frontier = replay_start
    replay_cursor = (
        None if source_only else _replay_cursor(prior.get("replay_cursor"), frontier, window.target)
    )
    blocked = set(cast(list[int], prior.get("blocked_coins", [])))
    observations = int(prior.get("observations", 0))
    rest_retried = bool(prior.get("rest_retried"))
    rest_stalled = bool(prior.get("rest_stalled"))
    reason = "rest_stalled" if rest_stalled else "source_gap"
    sweep: _KnownSweep | None = None
    id_coins: dict[str, int] = {}
    replay_attempted = False
    replay_advanced = False

    def progress() -> dict[str, Any]:
        return {
            "policy_key": policy_key,
            "calendar_review_generation": authorities[0].calendar.generation,
            "target_until": window.target.isoformat(),
            "next_date": next_date.isoformat(),
            "continuation": page_token,
            "rest_retried": rest_retried,
            "rest_stalled": rest_stalled,
            "replay_at": frontier.isoformat(),
            "replay_end": next_replay_end.isoformat(),
            "replay_terminal": terminal,
            "replay_cursor": replay_cursor.fields() if replay_cursor is not None else None,
            "known_sweep": sweep.as_progress() if sweep is not None else None,
            "observations": observations,
            "blocked_coins": sorted(blocked),
            "reason": reason,
        }

    async def fetch_replay(bounds: _ReplayBounds) -> ActionBatch:
        return await replay_action_mutations(
            http,
            mappings,
            evidence,
            now,
            budget,
            lease=lease,
            catalog=authorities,
            **scope,
            **bounds,
        )

    async def replay_next(*, extra_slice: bool = False) -> None:
        nonlocal \
            replay_attempted, \
            replay_advanced, \
            frontier, \
            next_replay_end, \
            terminal, \
            reason, \
            observations, \
            replay_cursor
        if (
            terminal is not None
            or (replay_attempted and not extra_slice)
            or budget.attempts >= budget.max_attempts
        ):
            return
        replay_attempted = True
        step = await _replay_step(
            fetch_replay,
            frontier,
            next_replay_end,
            window.target,
            replay_start,
            replay_cursor,
            allow_cursor=not source_only,
        )
        replay_advanced = step.frontier > frontier or (
            step.cursor is not None
            and (
                replay_cursor is None
                or step.cursor.position > replay_cursor.position
                or (replay_cursor.terminal is None and step.cursor.terminal is not None)
            )
        )
        frontier, next_replay_end, terminal = step.frontier, step.end, step.terminal
        replay_cursor, reason = step.cursor, step.reason
        if step.batch is not None:
            batches.append(step.batch)
            blocked.update(step.batch.uncertain_coin_ids)
            if not step.batch.complete and step.batch.reason not in PENDING_REASONS:
                blocked.update(names)
            observations += len(step.batch.observations)

    async def save(stage_progress: dict[str, Any], complete: bool) -> None:
        for index, authority in enumerate(authorities):
            # Ownership effects acquire one instrument gate per transaction.
            async with sessionmaker.begin() as db:
                if complete and sweep is not None:
                    # Check the whole sweep under the scope lock before each publication.
                    await lock_catalog_action_scope(db)
                    accepted = await _load_catalog_known_sweep(
                        db,
                        coin_ids,
                        policy_key,
                        window.target,
                        sweep.as_progress(),
                    )
                    if accepted != sweep:
                        raise ActionError("publication_changed")
                await guard()
                await _publish_catalog_action_window(
                    db,
                    authority,
                    stages[index],
                    scope,
                    batches,
                    window,
                    stage_progress,
                    complete,
                    id_coins,
                    blocked,
                    settings,
                    sweep=sweep,
                    source_only=source_only,
                )
                state = cast(
                    StockActionState, await db.get(StockActionState, authority.binding.coin_id)
                )
                checkpoint = replace(
                    stages[index],
                    epoch=state.epoch,
                    stage=state.staged_continuation or {},
                )
                await guard()
            stages[index] = checkpoint

    http.event_hooks["request"].append(before_request)
    try:
        if not prior.get("known_sweep"):
            async with sessionmaker() as db:
                await _known_sources(db, coin_ids, None)
        while (
            next_date <= window.horizon
            and not rest_stalled
            and budget.attempts < budget.max_attempts
        ):
            end = min(
                window.horizon, next_date + timedelta(days=settings.stock_actions_segment_days - 1)
            )
            snapshot = await fetch_action_snapshot(
                http,
                mappings,
                evidence,
                now,
                budget,
                start=next_date,
                end=end,
                lease=lease,
                page_token=page_token,
                catalog=authorities,
                **scope,
            )
            batches.append(snapshot)
            blocked.update(snapshot.uncertain_coin_ids)
            observations += len(snapshot.observations)
            reason = snapshot.reason
            next_date, page_token, rest_retried, rest_stalled = _rest_progress(
                snapshot,
                next_date,
                end,
                rest_retried,
            )
            if not snapshot.complete or snapshot.uncertain_coin_ids:
                if reason not in PENDING_REASONS | CURSOR_REJECTIONS:
                    blocked.update(names)
                break
            await replay_next()
        if next_date > window.horizon:
            await replay_next()
            # Keep one full request for the known-ID sweep, plus two full
            # attempts on the clock when the featured cohort is still due.
            reserved_attempts = 3 if reserve_featured else 1
            replay_headroom = budget.attempt_seconds * (reserved_attempts + 1)
            quota = budget.observed_quota
            if (
                not source_only
                and replay_advanced
                and not blocked
                and terminal is None
                and budget.attempts + 1 < budget.max_attempts
                and budget.mutations < budget.max_mutations
                and budget.total_bytes < budget.max_total_bytes
                and (
                    quota is None or quota.resets_at <= now() or quota.remaining > reserved_attempts
                )
                and budget.remaining(persistence=True)
                > replay_headroom + budget.persistence_reserve_seconds
            ):
                await replay_next(extra_slice=True)
            if any(batch.observations for batch in batches):
                await save(progress(), False)
                batches.clear()
            async with sessionmaker() as db:
                sweep = await _load_catalog_known_sweep(
                    db,
                    coin_ids,
                    policy_key,
                    window.target,
                    prior.get("known_sweep"),
                )
            id_coins = {source.identity: source.coin_id for source in sweep.sources}
            sweep, known_batches, known_reason = await _advance_known_sweep(
                sweep,
                names,
                budget,
                recheck,
            )
            batches.extend(known_batches)
            observations += sum(len(batch.observations) for batch in known_batches)
            blocked.update(
                source.coin_id
                for source in sweep.sources
                if source.key in sweep.uncertain or (sweep.complete and source.key in sweep.missing)
            )
            if not sweep.complete:
                reason = known_reason
    except ActionError as exc:
        if str(exc) not in ("known_id_budget", "known_membership_changed"):
            raise
        reason = str(exc)
        if reason == "known_membership_changed":
            frontier = replay_start
            next_replay_end = window.target
            terminal = None
            replay_cursor = None
    finally:
        http.event_hooks["request"].remove(before_request)

    complete = (
        terminal is not None and sweep is not None and sweep.complete and next_date > window.horizon
    )
    if blocked:
        reason = "identity_or_known_id_gap"
    staged = progress()
    staged["last_attempt"] = _action_attempt(
        prior,
        now(),
        budget,
        observations,
        reason,
        advanced=(
            next_date > window.start
            or frontier > window.replay_at
            or staged["replay_cursor"] != prior.get("replay_cursor")
            or page_token != window.token
            or staged["known_sweep"] != prior.get("known_sweep")
        ),
        completed=complete and not blocked,
    )
    await save(staged, complete)
    if not complete or blocked:
        return CycleResult("source_error")
    return CycleResult("ok", accepted=len(authorities))


async def run_stock_action_cycle(
    *,
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    http: httpx.AsyncClient,
    settings: SchedulerSettings,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    catalog_redis: Redis | None = None,
    source_only: bool = False,
    qualification_cohorts: frozenset[str] | None = None,
) -> CycleResult:
    if not getattr(settings, "stock_actions_enabled", False):
        return CycleResult("ok")
    if source_only and (settings.env != "test" or settings.stock_dividend_posting_enabled):
        return CycleResult("source_error")
    if qualification_cohorts is not None and (
        not source_only
        or not qualification_cohorts
        or qualification_cohorts - {"featured", "catalog"}
    ):
        return CycleResult("source_error")
    policy: _CollectionPolicy = {"source_only": True} if source_only else {}
    token = secrets.token_hex(16)
    try:
        if not await redis.set(LOCK_KEY, token, nx=True, px=45000):
            return CycleResult("locked")
    except RedisError:
        return CycleResult("lock_error")
    try:
        if not await redis.set(
            WINDOW_KEY,
            token,
            nx=True,
            px=getattr(settings, "stock_actions_poll_interval_seconds", 60) * 1000,
        ):
            return CycleResult("locked")
        async with asyncio.timeout(getattr(settings, "stock_actions_cycle_budget_seconds", 30)):
            budget = _cycle_budget(settings)
            budget.remaining(persistence=True)
            scope: _Scope = {
                "account": settings.stock_data_account,
                "server": settings.stock_data_server,
            }
            selected = (
                await selected_catalog_actions(catalog_redis, **scope)
                if catalog_redis is not None
                else None
            )
            async with sessionmaker() as db:
                at = await _clock(db)
                authorities = (
                    await catalog_action_candidates(
                        db,
                        at,
                        allow_fixture=settings.env == "test",
                        selected=selected,
                        max_age_seconds=settings.stock_actions_health_max_age_seconds,
                        **scope,
                    )
                    if qualification_cohorts is None or "catalog" in qualification_cohorts
                    else ()
                )
                legacy_approved = (
                    qualification_cohorts is None or "featured" in qualification_cohorts
                ) and _allowed(await _admissions(db), settings, at)
            if not authorities:
                if qualification_cohorts is not None and not legacy_approved:
                    return CycleResult("source_error")
                return await _refresh(
                    sessionmaker, redis, http, settings, token, now, budget, **policy
                )
            original_attempts = budget.max_attempts
            original_mutations = budget.max_mutations
            original_bytes = budget.max_total_bytes
            if legacy_approved and original_attempts == 1:
                if await redis.get(NEXT_COHORT_KEY) == "featured":
                    await redis.set(NEXT_COHORT_KEY, "catalog", ex=300)
                    return await _refresh(
                        sessionmaker, redis, http, settings, token, now, budget, **policy
                    )
                await redis.set(NEXT_COHORT_KEY, "featured", ex=300)
                return await _refresh_catalog(
                    sessionmaker,
                    redis,
                    http,
                    settings,
                    token,
                    now,
                    budget,
                    authorities,
                    **policy,
                )
            if legacy_approved and original_attempts > 1:
                budget.max_attempts = max(1, original_attempts // 2)
                # The provider streams US-wide events for both cohorts. A
                # catalog replay can spend its frame budget in one response.
                budget.max_mutations = max(1, original_mutations // 2)
                budget.max_total_bytes = max(1, original_bytes // 2)
            try:
                catalog_result = await _refresh_catalog(
                    sessionmaker,
                    redis,
                    http,
                    settings,
                    token,
                    now,
                    budget,
                    authorities,
                    reserve_featured=legacy_approved,
                    **policy,
                )
            except ActionError as exc:
                logger.warning("catalog action cycle incomplete: %s", str(exc))
                catalog_result = CycleResult("source_error")
            finally:
                budget.max_attempts = original_attempts
                budget.max_mutations = original_mutations
                budget.max_total_bytes = original_bytes
            if legacy_approved:
                legacy_result = await _refresh(
                    sessionmaker, redis, http, settings, token, now, budget, **policy
                )
                if legacy_result.status != "ok":
                    return legacy_result
            return catalog_result
    except Exception as exc:
        logger.warning(
            "action cycle failed: %s",
            str(exc) if isinstance(exc, ActionError) else type(exc).__name__,
        )
        return CycleResult("source_error")
    finally:
        try:
            await redis.eval(_RELEASE_LUA, 1, LOCK_KEY, token)
        except RedisError:
            logger.warning("action lock release failed")
