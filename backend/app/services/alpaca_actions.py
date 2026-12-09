"""Bounded immutable Alpaca observations, never financial health or DB effects.

Caller owns a verified-TLS client with zero transport retries, private headers,
trust_env=False and no redirecting hooks. No credentials/environment are read.
Public protocol source identity and bounded fixtures are pinned in the tests.
"""

import asyncio
import copy
import hashlib
import inspect
import json
import math
import random
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, cast
from uuid import UUID

import httpx

from app.services.corporate_action_rules import NormalizedAction
from app.services.dividend_source_evidence import ReviewedDividend, featured_dividend_evidence
from app.services.stock_admission import ProductAdmission, evaluate_admission
from app.services.stock_catalog_actions import CatalogActionAuthority, matches_catalog_action_symbol
from app.services.stock_quote_rules import StockMapping, utc, verified_mapping
from app.services.stock_sessions import EXCHANGES, build_sessions

REST_URL = "https://data.alpaca.markets/v1/corporate-actions"
REPLAY_URL = "https://stream.data.alpaca.markets/v1beta1/events/corporate-actions"
_REPLAY_DISPATCHED = "birja.stock_actions.replay_dispatched"
_JITTER = random.SystemRandom().random
_TYPES = {
    "capital_gains_distributions": "capital_gains_distribution",
    "cash_dividends": "cash_dividend",
    "cash_mergers": "cash_merger",
    "forward_splits": "forward_split",
    "name_changes": "name_change",
    "partial_calls": "partial_call",
    "redemptions": "redemption",
    "reorganizations": "reorganization",
    "reverse_splits": "reverse_split",
    "rights_distributions": "rights_distribution",
    "spin_offs": "spin_off",
    "stock_and_cash_mergers": "stock_and_cash_merger",
    "stock_dividends": "stock_dividend",
    "stock_mergers": "stock_merger",
    "unit_splits": "unit_split",
    "worthless_removals": "worthless_removal",
}
_SYMBOL_FIELDS = (
    "symbol",
    "old_symbol",
    "new_symbol",
    "source_symbol",
    "alternate_symbol",
    "acquiree_symbol",
    "acquirer_symbol",
)
_ULID = re.compile(r"[0-7][0-9A-HJKMNP-TV-Z]{25}\Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)\Z")
ActionEvidence = ProductAdmission | tuple[CatalogActionAuthority, ...] | None
EvidenceLoader = Callable[[], ActionEvidence | Awaitable[ActionEvidence]]
LeaseCheck = Callable[[], bool | Awaitable[bool]]
Capability = Literal["rest", "replay"]


class ActionError(Exception):
    """Only fixed, non-provider text crosses this boundary."""


@dataclass(frozen=True)
class ActionObservation:
    action: NormalizedAction
    mutation: Literal["snapshot", "insert", "update", "delete"] = "snapshot"
    cursor: str | None = None
    source_at: datetime | None = None


@dataclass(frozen=True)
class ActionCoverage:
    kind: Literal["process_date", "known_id", "replay"]
    start: str
    end: str
    complete: bool
    reason: str


@dataclass(frozen=True)
class KnownIDContinuation:
    query_key: str
    token: str
    page_keys: tuple[str, ...]
    matches: tuple[tuple[str, str], ...]
    uncertain: tuple[str, ...]


@dataclass(frozen=True)
class ActionBatch:
    records: tuple[NormalizedAction, ...] = ()
    observations: tuple[ActionObservation, ...] = ()
    coverage: tuple[ActionCoverage, ...] = ()
    continuation: str | None = None
    complete: bool = False
    attempt_count: int = 0
    reason: str = "source_gap"
    uncertain_coin_ids: frozenset[int] = frozenset()
    known_continuation: KnownIDContinuation | None = None
    known_matches: tuple[tuple[str, str], ...] = ()
    continuation_at: datetime | None = None


@dataclass(frozen=True)
class ActionQuota:
    limit: int
    remaining: int
    resets_at: datetime


@dataclass
class ActionBudget:
    """Serial caller-owned cycle budget shared across discovery, IDs and replay."""

    max_attempts: int = 8
    max_pages: int = 20
    max_response_bytes: int = 262144
    max_total_bytes: int = 1048576
    total_seconds: float = 30
    attempt_seconds: float = 5
    max_mutations: int = 1024
    max_frame_bytes: int = 65536
    monotonic: Callable[[], float] = field(default=time.monotonic, repr=False)
    persistence_reserve_seconds: float = 0
    attempts: int = field(default=0, init=False)
    pages: int = field(default=0, init=False)
    total_bytes: int = field(default=0, init=False)
    mutations: int = field(default=0, init=False)
    observed_quota: ActionQuota | None = field(default=None, init=False)
    _started: float | None = field(default=None, init=False, repr=False)
    _last_attempt: float | None = field(default=None, init=False, repr=False)
    _busy: bool = field(default=False, init=False, repr=False)

    def remaining(self, *, persistence: bool = False) -> float:
        if self._started is None:
            self._started = self.monotonic()
        value = self.total_seconds - (self.monotonic() - self._started)
        if not persistence:
            value -= self.persistence_reserve_seconds
        if value <= 0:
            raise ActionError("cycle_budget")
        return value

    def validate(self) -> None:
        bounds = (
            (self.max_attempts, 8),
            (self.max_pages, 20),
            (self.max_response_bytes, 262144),
            (self.max_total_bytes, 1048576),
            (self.max_mutations, 1024),
            (self.max_frame_bytes, 65536),
        )
        if any(type(value) is not int or not 1 <= value <= limit for value, limit in bounds):
            raise ActionError("invalid_budget")
        if any(
            type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= limit
            for value, limit in ((self.total_seconds, 30), (self.attempt_seconds, 5))
        ):
            raise ActionError("invalid_budget")
        if not 0 <= self.persistence_reserve_seconds < self.total_seconds:
            raise ActionError("invalid_budget")

    def observe_quota(self, headers: httpx.Headers, now: datetime) -> None:
        values = tuple(
            headers.get(f"x-ratelimit-{name}", "") for name in ("limit", "remaining", "reset")
        )
        if not all(re.fullmatch(r"[0-9]{1,12}", value) for value in values):
            return
        limit, remaining, reset = map(int, values)
        if 1 <= limit <= 200 and 0 <= remaining < limit and 0 < reset - now.timestamp() <= 60:
            previous = self.observed_quota
            if previous is not None and now < previous.resets_at:
                # A cross-endpoint report cannot raise a stricter active limit.
                limit = min(limit, previous.limit)
                remaining = min(remaining, previous.remaining)
                reset = max(reset, int(previous.resets_at.timestamp()))
            self.observed_quota = ActionQuota(limit, remaining, datetime.fromtimestamp(reset, UTC))


async def _resolve[T](value: T | Awaitable[T]) -> T:
    return await value if inspect.isawaitable(value) else value


@dataclass
class _Context:
    http: httpx.AsyncClient
    mappings: Sequence[StockMapping]
    evidence: EvidenceLoader
    now: Callable[[], datetime]
    budget: ActionBudget
    lease: LeaseCheck
    sleep: Callable[[float], Awaitable[None]]
    account: str
    server: str
    capability: Capability
    catalog: tuple[CatalogActionAuthority, ...] = ()
    featured_calendar: ProductAdmission | None = None
    initial: ProductAdmission | None = None
    dividend_evidence: tuple[ReviewedDividend, ...] = ()
    uncertain_coin_ids: set[int] = field(default_factory=set)

    async def guard(self) -> tuple[int, int]:
        self.budget.remaining()
        if await _resolve(self.lease()) is not True:
            raise ActionError("lease")
        value = await _resolve(self.evidence())
        self.budget.remaining()
        if await _resolve(self.lease()) is not True:
            raise ActionError("lease")
        if self.catalog:
            if value != self.catalog:
                raise ActionError("admission_changed")
            at = self.now()
            policies = [
                authority.policy
                for authority in self.catalog
                if at < authority.valid_until and authority.policy is not None
            ]
            if len(policies) != len(self.catalog):
                raise ActionError("admission")
            return min(p.requests_per_minute for p in policies), min(
                p.max_response_bytes for p in policies
            )
        if not isinstance(value, ProductAdmission) or any(
            not evaluate_admission(
                value,
                "actions",
                purpose,
                self.now(),
                expected_generation=self.initial.generation if self.initial else None,
                account=self.account,
                server=self.server,
                feed="alpaca-corporate-actions",
                capability=self.capability,
            ).allowed
            for purpose in ("collection", "derived", "retention")
        ):
            raise ActionError("admission")
        if self.initial is None:
            self.initial = copy.deepcopy(value)
            self.dividend_evidence = featured_dividend_evidence(
                self.initial, at=self.now(), account=self.account, server=self.server
            )
        elif value != self.initial:
            raise ActionError("admission_changed")
        return cast(int, value.quota["requests_per_minute"]), cast(
            int, value.quota["max_response_bytes"]
        )


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate")
        result[key] = value
    return result


def _number(value: str) -> Decimal:
    if len(value) > 64:
        raise ValueError("number")
    number = Decimal(value)
    parts = number.as_tuple()
    if not number.is_finite() or len(parts.digits) > 28 or not -8 <= int(parts.exponent) <= 18:
        raise ValueError("number")
    return number


def _constant(value: str) -> None:
    raise ValueError("constant")


def _decode(raw: bytes) -> Any:
    depth, quoted, escaped = 0, False, False
    for char in raw:
        if quoted:
            if escaped:
                escaped = False
            elif char == 92:
                escaped = True
            elif char == 34:
                quoted = False
        elif char == 34:
            quoted = True
        elif char in (91, 123):
            depth += 1
            if depth > 8:
                raise ActionError("response_depth")
        elif char in (93, 125):
            depth -= 1
    try:
        return json.loads(
            raw,
            parse_int=_number,
            parse_float=_number,
            parse_constant=_constant,
            object_pairs_hook=_pairs,
        )
    except ValueError, ArithmeticError, RecursionError:
        raise ActionError("invalid_json") from None


def _day(value: Any) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        raise ActionError("invalid_date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ActionError("invalid_date") from None


def _stamp(value: Any) -> datetime:
    if not isinstance(value, str) or _STAMP.fullmatch(value) is None:
        raise ActionError("invalid_timestamp")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ActionError("invalid_timestamp") from None


def _uuid(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 36:
        raise ActionError("invalid_identity")
    try:
        if str(UUID(value)) != value:
            raise ValueError
    except ValueError:
        raise ActionError("invalid_identity") from None
    return value


def _rate(value: Any, *, replay: bool) -> Decimal | None:
    if value is None:
        return None
    try:
        if replay and not isinstance(value, str):
            raise ValueError
        result = _number(value) if replay and isinstance(value, str) else value
        if not isinstance(result, Decimal) or not 0 < result < Decimal("1e12"):
            raise ValueError
        return result
    except ValueError, ArithmeticError:
        raise ActionError("invalid_rate") from None


def _review_matches_wire(review: ReviewedDividend, entry: dict[str, Any]) -> bool:
    """Source identifiers provided by the review must be present in the wire record."""
    return all(
        expected is None or entry.get(key) == expected
        for key, expected in (("cusip", review.cusip), ("isin", review.isin))
    )


def _reviewed_terms(
    action: NormalizedAction, review: ReviewedDividend, valid_until: datetime
) -> NormalizedAction:
    facts = {
        "process_date": review.process_date,
        "ex_date": review.ex_date,
        "record_date": review.record_date,
        "payable_date": review.payable_date,
        "rate": review.rate,
        "currency": review.currency,
        "subtype": review.subtype,
        "foreign": review.foreign,
        "special": review.special,
        "due_bills": review.due_bills,
    }
    if any(getattr(action, key) not in (None, value) for key, value in facts.items()):
        return replace(action, identity_verified=False)
    return replace(
        action,
        process_date=review.process_date,
        ex_date=review.ex_date,
        record_date=review.record_date,
        payable_date=review.payable_date,
        rate=review.rate,
        currency=review.currency,
        subtype=review.subtype,
        foreign=review.foreign,
        special=review.special,
        due_bills=review.due_bills,
        dividend_evidence_ref=review.evidence_ref,
        dividend_evidence_digest=review.evidence_digest,
        dividend_evidence_valid_until=min(review.valid_until, valid_until),
    )


def _normalize(
    entry: Any,
    event_type: str,
    ctx: _Context,
    *,
    replay: bool = False,
    cancelled: bool = False,
    source_at: datetime | None = None,
) -> tuple[NormalizedAction, ...]:
    if not isinstance(entry, dict):
        raise ActionError("invalid_record")
    identity = _uuid(entry.get("id"))
    symbols: set[str] = set()
    for key in _SYMBOL_FIELDS:
        if key in entry:
            symbol = entry[key]
            if not isinstance(symbol, str) or not 0 < len(symbol) <= 32 or symbol != symbol.strip():
                raise ActionError("invalid_symbol")
            symbols.add(symbol)
    if not symbols:
        raise ActionError("invalid_symbol")
    currency = entry.get("currency")
    if currency is not None and (
        not isinstance(currency, str)
        or len(currency) > 3
        or (currency != "" and re.fullmatch(r"[A-Z]{3}", currency) is None)
    ):
        raise ActionError("invalid_currency")
    dates = {
        key: _day(entry.get(key))
        for key in (
            "process_date",
            "ex_date",
            "record_date",
            "payable_date",
            "effective_date",
            "due_bill_on_date",
            "due_bill_off_date",
            "due_bill_redemption_date",
        )
    }
    for flag in ("foreign", "special"):
        if flag in entry and type(entry[flag]) is not bool:
            raise ActionError("invalid_record")
    subtype = entry.get("sub_type")
    if (
        subtype is not None
        and subtype not in ("interest", "return_of_capital")
        and not (ctx.catalog and subtype == "ordinary")
    ):
        raise ActionError("invalid_subtype")
    rate = _rate(entry.get("rate"), replay=replay)
    new_rate = _rate(entry.get("new_rate"), replay=replay)
    old_rate = _rate(entry.get("old_rate"), replay=replay)
    result = []
    changed = event_type not in ("cash_dividend", "forward_split")
    catalog = {target.binding.coin_id: target for target in ctx.catalog}
    involved = [target for target in ctx.catalog if target.known_symbols & symbols]
    if len(involved) > 1 and not changed:
        ctx.uncertain_coin_ids.update(target.binding.coin_id for target in involved)
        return ()
    for mapping in ctx.mappings:
        target = catalog.get(mapping.coin_id)
        at = ctx.now()
        grant_expiry = (
            target.valid_until if target else ctx.initial.valid_until if ctx.initial else None
        )
        records = target.dividend_evidence if target else ctx.dividend_evidence
        review = (
            next(
                (
                    item
                    for item in records
                    if item.provider_event_id == identity and at < item.valid_until
                ),
                None,
            )
            if event_type == "cash_dividend"
            else None
        )
        review_identity = review is not None and (
            review.symbol in symbols
            and review.matches_listing(
                mapping.provider_asset_id,
                EXCHANGES.get(mapping.listing_exchange, ""),
                str(target.binding.catalog_id) if target else None,
                str(target.binding.listing_id) if target else None,
            )
            and _review_matches_wire(review, entry)
        )
        due_bills = (
            True
            if any(
                dates[key] is not None
                for key in ("due_bill_on_date", "due_bill_off_date", "due_bill_redemption_date")
            )
            else None
        )
        fixture = target is not None and target.is_fixture
        if (
            due_bills is None
            and type(entry.get("due_bills")) is bool
            and (
                entry["due_bills"]
                or fixture
                or target is not None
                and event_type != "cash_dividend"
            )
        ):
            due_bills = entry["due_bills"]
        if target is not None:
            matched = target.known_symbols & symbols
            if not matched:
                continue
            if any(
                not matches_catalog_action_symbol(
                    target,
                    symbol,
                    dates["process_date"],
                    at,
                    corroborated=bool(review_identity and review and (review.cusip or review.isin)),
                )
                for symbol in matched
            ):
                ctx.uncertain_coin_ids.add(mapping.coin_id)
                continue
        elif mapping.symbol not in symbols:
            continue
        action = NormalizedAction(
            identity,
            mapping.coin_id,
            mapping.symbol,
            event_type,
            dates["process_date"],
            at,
            source_event_at=source_at,
            currency=currency or None,
            rate=rate,
            new_rate=new_rate,
            old_rate=old_rate,
            ex_date=dates["ex_date"],
            record_date=dates["record_date"],
            payable_date=dates["payable_date"],
            subtype=subtype if fixture or subtype != "ordinary" else None,
            foreign=entry.get("foreign"),
            special=entry.get("special"),
            due_bills=due_bills,
            identity_verified=not changed,
            identity_changed=changed,
            cancelled=cancelled,
            units="pre_split" if target is not None and entry.get("units") == "pre_split" else None,
        )
        if review is not None and not review_identity:
            action = replace(action, identity_verified=False)
        elif review is not None and grant_expiry is not None:
            action = _reviewed_terms(action, review, grant_expiry)
        calendar = target.calendar if target else ctx.featured_calendar
        if (target is not None or event_type == "cash_dividend") and all(
            value is not None for value in (action.ex_date, action.record_date, action.payable_date)
        ):
            cutoff = next(
                (
                    row.opens_at
                    for row in build_sessions(at, calendar, account=ctx.account, server=ctx.server)
                    if row.exchange == mapping.listing_exchange
                    and row.session_date == action.ex_date
                ),
                None,
            )
            action = replace(
                action,
                dates_verified=cutoff is not None,
                economic_at=cutoff if event_type == "forward_split" else None,
            )
        result.append(action)
    return tuple(result)


def _token(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not 0 < len(value) <= 2048 or any(ord(c) < 32 for c in value):
        raise ActionError("invalid_cursor")
    return value


async def _pause(ctx: _Context, seconds: float) -> None:
    if seconds >= ctx.budget.remaining():
        raise ActionError("cycle_budget")
    if seconds > 0:
        await ctx.sleep(seconds)
    await ctx.guard()


async def _attempt(ctx: _Context) -> int:
    requests, _ = await ctx.guard()
    budget = ctx.budget
    observed = budget.observed_quota
    if observed is not None and ctx.now() < observed.resets_at:
        if observed.remaining <= 0:
            raise ActionError("provider_quota")
        requests = min(requests, observed.limit)
    if budget.attempts >= min(budget.max_attempts, requests):
        raise ActionError("attempt_budget")
    cadence = 60 / requests
    if budget._last_attempt is not None:
        await _pause(ctx, max(0, cadence - (budget.monotonic() - budget._last_attempt)))
    _, max_bytes = await ctx.guard()
    budget.attempts += 1
    budget._last_attempt = budget.monotonic()
    if observed is not None and ctx.now() < observed.resets_at:
        budget.observed_quota = replace(observed, remaining=observed.remaining - 1)
    return min(budget.max_response_bytes, max_bytes)


async def _response_bytes(ctx: _Context, response: httpx.Response, limit: int) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        await ctx.guard()
        ctx.budget.total_bytes += len(chunk)
        if len(body) + len(chunk) > limit:
            raise ActionError("response_limit")
        if ctx.budget.total_bytes > ctx.budget.max_total_bytes:
            raise ActionError("byte_budget")
        body.extend(chunk)
    await ctx.guard()
    return bytes(body)


async def _page_token_rejected(ctx: _Context, response: httpx.Response, limit: int) -> bool:
    # Provider documents a 400 with a parameter-specific message. Match only
    # the explicit token diagnosis, keeping unrelated 400s as ordinary errors.
    try:
        body = _decode(await _response_bytes(ctx, response, min(limit, 4096)))
    except ActionError as exc:
        if str(exc) in ("admission", "admission_changed", "lease", "cycle_budget", "byte_budget"):
            raise
        return False
    message = body.get("message") if isinstance(body, dict) else None
    return (
        isinstance(message, str)
        and re.fullmatch(r"(?:invalid|expired) page[_ ]token[.!]?", message, re.IGNORECASE)
        is not None
    )


async def _request(ctx: _Context, params: dict[str, str]) -> bytes:
    retry = False
    while True:
        limit = await _attempt(ctx)
        delay = 0.0
        remaining = ctx.budget.remaining()
        try:
            async with asyncio.timeout(min(remaining, ctx.budget.attempt_seconds)):
                async with ctx.http.stream(
                    "GET",
                    REST_URL,
                    params=params,
                    follow_redirects=False,
                    timeout=ctx.budget.attempt_seconds,
                    headers={"Accept-Encoding": "identity"},
                ) as response:
                    await ctx.guard()
                    ctx.budget.observe_quota(response.headers, ctx.now())
                    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                        raise ActionError("content_encoding")
                    if response.status_code in (429, 500, 502, 503, 504):
                        try:
                            delay = float(_number(response.headers.get("Retry-After", "1")))
                        except ValueError, ArithmeticError:
                            raise ActionError("retry_after") from None
                        if not 0 <= delay <= 5:
                            raise ActionError("retry_after")
                        if retry:
                            raise ActionError("http_retry_exhausted")
                    elif response.status_code != 200:
                        if (
                            response.status_code == 400
                            and "page_token" in params
                            and await _page_token_rejected(ctx, response, limit)
                        ):
                            raise ActionError("page_token_rejected")
                        raise ActionError("http_status")
                    else:
                        return await _response_bytes(ctx, response, limit)
        except httpx.TransportError:
            if retry:
                raise ActionError("transport") from None
            delay = 1
        except TimeoutError:
            raise ActionError(
                "cycle_budget" if remaining <= ctx.budget.attempt_seconds else "attempt_timeout"
            ) from None
        await _pause(ctx, max(1 + _JITTER(), delay))
        retry = True


def _context(
    http: httpx.AsyncClient,
    mappings: Sequence[StockMapping],
    evidence: EvidenceLoader,
    now: Callable[[], datetime],
    budget: ActionBudget,
    lease: LeaseCheck,
    sleep: Callable[[float], Awaitable[None]],
    account: str,
    server: str,
    capability: Capability,
    catalog: tuple[CatalogActionAuthority, ...] = (),
    featured_calendar: ProductAdmission | None = None,
) -> _Context:
    budget.validate()
    if budget._busy:
        raise ActionError("concurrent_budget")
    if (
        http.trust_env
        or "last-event-id" in http.headers
        or not utc(now())
        or not 1 <= len(mappings) <= 20
        or (not catalog and not all(verified_mapping(mapping, now()) for mapping in mappings))
        or len({mapping.symbol for mapping in mappings}) != len(mappings)
        or len({mapping.coin_id for mapping in mappings}) != len(mappings)
        or len({mapping.provider_asset_id for mapping in mappings}) != len(mappings)
    ):
        raise ActionError("invalid_request")
    if catalog and (
        len(catalog) > 8
        or {(m.coin_id, m.symbol, m.provider_asset_id, m.listing_exchange) for m in mappings}
        != {
            (a.binding.coin_id, a.ticker, a.binding.provider_asset_id, a.binding.listing_exchange)
            for a in catalog
        }
        or any(
            (a.binding.account, a.binding.server) != (account, server) or a.policy is None
            for a in catalog
        )
    ):
        raise ActionError("invalid_request")
    budget._busy = True
    return _Context(
        http,
        tuple(mappings),
        evidence,
        now,
        budget,
        lease,
        sleep,
        account,
        server,
        capability,
        catalog,
        featured_calendar,
    )


def _batch(
    rows: list[ActionObservation],
    coverage: tuple[ActionCoverage, ...],
    continuation: str | None,
    complete: bool,
    budget: ActionBudget,
    reason: str,
    uncertain_coin_ids: set[int] | None = None,
    known_continuation: KnownIDContinuation | None = None,
    known_matches: tuple[tuple[str, str], ...] = (),
) -> ActionBatch:
    return ActionBatch(
        tuple(row.action for row in rows),
        tuple(rows),
        coverage,
        continuation,
        complete,
        budget.attempts,
        reason,
        frozenset(uncertain_coin_ids or ()),
        known_continuation,
        known_matches,
    )


def _known_query_key(ctx: _Context, ids: Mapping[str, str], proof_scope: str) -> str:
    return hashlib.sha256(
        json.dumps(
            {
                "account": ctx.account,
                "server": ctx.server,
                "scope": proof_scope,
                "ids": sorted(ids.items()),
                "mappings": sorted(
                    (
                        m.coin_id,
                        m.symbol,
                        m.provider_asset_id,
                        m.listing_exchange,
                        m.provider_verified_at,
                    )
                    for m in ctx.mappings
                ),
                "authority": asdict(ctx.initial)
                if ctx.initial is not None
                else [asdict(row) for row in ctx.catalog],
                "calendar": asdict(ctx.featured_calendar) if ctx.featured_calendar else None,
            },
            default=lambda value: (
                sorted(value) if isinstance(value, (set, frozenset)) else str(value)
            ),
            sort_keys=True,
        ).encode()
    ).hexdigest()


def _cursor_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _known_coverage(matches: Mapping[str, str], uncertain: set[str]) -> tuple[ActionCoverage, ...]:
    return (
        *(
            ActionCoverage("known_id", identity, identity, True, "matched")
            for identity in sorted(matches)
        ),
        *(
            ActionCoverage("known_id", identity, identity, False, "identity_uncertain")
            for identity in sorted(uncertain)
        ),
    )


async def _rest(
    ctx: _Context,
    params: dict[str, str],
    coverage: ActionCoverage,
    ids: Mapping[str, str] | None = None,
    initial_token: str | None = None,
    known_resume: KnownIDContinuation | None = None,
    known_query_key: str = "",
) -> ActionBatch:
    rows: list[ActionObservation] = []
    token = known_resume.token if known_resume is not None else initial_token
    seen_tokens = (
        set(known_resume.page_keys)
        if known_resume is not None
        else ({_cursor_key(token)} if token is not None else set())
    )
    seen_ids: set[str] = set()
    matches = dict(known_resume.matches) if known_resume is not None else {}
    uncertain = set(known_resume.uncertain) if known_resume is not None else set()
    known_coins = {m.symbol: m.coin_id for m in ctx.mappings}
    try:
        async with asyncio.timeout(ctx.budget.remaining()):
            while True:
                if ctx.budget.pages >= ctx.budget.max_pages:
                    raise ActionError("page_budget")
                body = _decode(
                    await _request(ctx, params | ({"page_token": token} if token else {}))
                )
                if not isinstance(body, dict) or set(body) != {
                    "corporate_actions",
                    "next_page_token",
                }:
                    raise ActionError("invalid_body")
                groups = body["corporate_actions"]
                if not isinstance(groups, dict) or groups.keys() - _TYPES.keys():
                    raise ActionError("unknown_schema")
                page: list[ActionObservation] = []
                page_matches, page_uncertain = matches.copy(), uncertain.copy()
                count = 0
                for group, entries in groups.items():
                    if not isinstance(entries, list):
                        raise ActionError("invalid_body")
                    count += len(entries)
                    if count > 1000:
                        raise ActionError("record_limit")
                    for entry in entries:
                        normalized = _normalize(entry, _TYPES[group], ctx)
                        event_id = _uuid(entry.get("id"))
                        if ids is not None:
                            if event_id not in ids:
                                raise ActionError("unexpected_identity")
                            if event_id in page_uncertain:
                                continue
                            if not normalized or {row.symbol for row in normalized} != {
                                ids[event_id]
                            }:
                                page_uncertain.add(event_id)
                                page_matches.pop(event_id, None)
                                continue
                            signature = hashlib.sha256(
                                json.dumps((group, entry), sort_keys=True, default=str).encode()
                            ).hexdigest()
                            if event_id in page_matches:
                                if page_matches[event_id] == signature:
                                    continue
                                page_uncertain.add(event_id)
                                page_matches.pop(event_id)
                            else:
                                page_matches[event_id] = signature
                            page.extend(ActionObservation(row) for row in normalized)
                            continue
                        if event_id in seen_ids:
                            raise ActionError("duplicate_identity")
                        seen_ids.add(event_id)
                        if (
                            ctx.catalog
                            and not normalized
                            and any(
                                target.binding.coin_id in ctx.uncertain_coin_ids
                                and any(
                                    entry.get(key) in target.known_symbols for key in _SYMBOL_FIELDS
                                )
                                for target in ctx.catalog
                            )
                        ):
                            continue
                        if ctx.catalog and any(row.process_date is None for row in normalized):
                            ctx.uncertain_coin_ids.update(row.coin_id for row in normalized)
                            continue
                        if not normalized:
                            raise ActionError("unexpected_identity")
                        if any(
                            row.process_date is None
                            or not coverage.start <= row.process_date.isoformat() <= coverage.end
                            for row in normalized
                        ):
                            raise ActionError("outside_window")
                        page.extend(ActionObservation(row) for row in normalized)
                next_token = _token(body["next_page_token"])
                if next_token is not None:
                    next_key = _cursor_key(next_token)
                    if next_key in seen_tokens:
                        raise ActionError("cursor_loop")
                    if ids is not None and len(seen_tokens) >= 64:
                        raise ActionError("known_page_limit")
                    seen_tokens.add(next_key)
                await ctx.guard()
                ctx.budget.pages += 1
                rows.extend(page)
                matches, uncertain = page_matches, page_uncertain
                if ids is not None:
                    ctx.uncertain_coin_ids.update(known_coins[ids[id_]] for id_ in uncertain)
                token = next_token
                if token is None:
                    missing = tuple(
                        ActionCoverage(
                            "known_id", identity, identity, False, "missing_or_uncertain"
                        )
                        for identity in sorted(set(ids or {}) - matches.keys() - uncertain)
                    )
                    completed = ActionCoverage(
                        coverage.kind, coverage.start, coverage.end, True, "pages_exhausted"
                    )
                    return _batch(
                        rows,
                        (completed, *_known_coverage(matches, uncertain), *missing),
                        None,
                        not (missing or uncertain),
                        ctx.budget,
                        "missing_or_uncertain" if missing or uncertain else "pages_exhausted",
                        ctx.uncertain_coin_ids,
                        known_matches=tuple(sorted(matches.items())),
                    )
    except ActionError as exc:
        reason = str(exc)
    except TimeoutError:
        reason = "cycle_budget"
    if reason in ("admission", "admission_changed", "lease"):
        return _batch([], (coverage,), token if ids is None else None, False, ctx.budget, reason)
    continuation = (
        KnownIDContinuation(
            known_query_key,
            token,
            tuple(sorted(seen_tokens)),
            tuple(sorted(matches.items())),
            tuple(sorted(uncertain)),
        )
        if ids is not None and token is not None
        else None
    )
    return _batch(
        rows,
        (coverage, *_known_coverage(matches, uncertain)),
        token,
        False,
        ctx.budget,
        reason,
        ctx.uncertain_coin_ids,
        continuation,
        tuple(sorted(matches.items())),
    )


async def fetch_action_snapshot(
    http: httpx.AsyncClient,
    mappings: Sequence[StockMapping],
    evidence: EvidenceLoader,
    now: Callable[[], datetime],
    budget: ActionBudget,
    *,
    start: date,
    end: date,
    lease: LeaseCheck = lambda: True,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    account: str = "birja",
    server: str = "birja",
    page_token: str | None = None,
    catalog: tuple[CatalogActionAuthority, ...] = (),
    featured_calendar: ProductAdmission | None = None,
) -> ActionBatch:
    """Exhaust inclusive process-date pages; this does not prove financial health."""
    try:
        if type(start) is not date or type(end) is not date or not start <= end:
            raise ActionError("invalid_window")
        page_token = _token(page_token)
        if any(
            a.policy is None
            or not a.policy.history_start <= start <= end <= a.policy.future_through
            for a in catalog
        ):
            raise ActionError("unreviewed_window")
        ctx = _context(
            http,
            mappings,
            evidence,
            now,
            budget,
            lease,
            sleep,
            account,
            server,
            "rest",
            catalog,
            featured_calendar,
        )
    except ActionError as exc:
        return ActionBatch(attempt_count=budget.attempts, reason=str(exc))
    try:
        return await _rest(
            ctx,
            {
                "symbols": ",".join(
                    sorted(
                        {symbol for a in catalog if a.policy for symbol in a.policy.rest_symbols}
                        if catalog
                        else {mapping.symbol for mapping in mappings}
                    )
                ),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "region": "us",
                "data_quality": "all",
                "limit": "1000",
                "sort": "asc",
            },
            ActionCoverage("process_date", start.isoformat(), end.isoformat(), False, "source_gap"),
            initial_token=page_token,
        )
    finally:
        budget._busy = False


async def recheck_action_ids(
    http: httpx.AsyncClient,
    mappings: Sequence[StockMapping],
    evidence: EvidenceLoader,
    now: Callable[[], datetime],
    budget: ActionBudget,
    *,
    ids: Mapping[str, str],
    lease: LeaseCheck = lambda: True,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    account: str = "birja",
    server: str = "birja",
    catalog: tuple[CatalogActionAuthority, ...] = (),
    featured_calendar: ProductAdmission | None = None,
    resume: KnownIDContinuation | None = None,
    proof_scope: str = "",
) -> ActionBatch:
    """Known-ID absence is uncertain; never fabricate deletion/cancellation."""
    try:
        if not 1 <= len(ids) <= 1000:
            raise ActionError("invalid_ids")
        symbols = {mapping.symbol for mapping in mappings}
        for identity, symbol in ids.items():
            _uuid(identity)
            if symbol not in symbols:
                raise ActionError("invalid_ids")
        ctx = _context(
            http,
            mappings,
            evidence,
            now,
            budget,
            lease,
            sleep,
            account,
            server,
            "rest",
            catalog,
            featured_calendar,
        )
    except ActionError as exc:
        return ActionBatch(attempt_count=budget.attempts, reason=str(exc))
    try:
        await ctx.guard()
        key = _known_query_key(ctx, ids, proof_scope)
        if resume is not None:
            matches = dict(resume.matches)
            uncertain = set(resume.uncertain)
            if (
                resume.query_key != key
                or not _token(resume.token)
                or not 1 <= len(resume.page_keys) <= 64
                or _cursor_key(resume.token) not in resume.page_keys
                or len(matches) != len(resume.matches)
                or len(uncertain) != len(resume.uncertain)
                or matches.keys() & uncertain
                or (matches.keys() | uncertain) - ids.keys()
                or any(
                    not re.fullmatch(r"[a-f0-9]{64}", digest)
                    for digest in (*matches.values(), *resume.page_keys)
                )
            ):
                raise ActionError("known_cursor_mismatch")
        return await _rest(
            ctx,
            {"ids": ",".join(sorted(ids)), "limit": "1000"},
            ActionCoverage("known_id", "", "", False, "source_gap"),
            dict(ids),
            known_resume=resume,
            known_query_key=key,
        )
    except ActionError as exc:
        return ActionBatch(attempt_count=budget.attempts, reason=str(exc))
    finally:
        budget._busy = False


def _cursor(value: Any) -> str:
    if not isinstance(value, str) or _ULID.fullmatch(value) is None:
        raise ActionError("invalid_cursor")
    return value


def _ulid_millis(value: str) -> int:
    result = 0
    for character in value[:10]:
        result = result * 32 + "0123456789ABCDEFGHJKMNPQRSTVWXYZ".index(character)
    return result


def _utc_millis(at: datetime) -> int:
    return (at - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(milliseconds=1)


def _same_edge_millisecond(event_at: datetime, boundary: datetime, cursor: str) -> bool:
    return _utc_millis(event_at) == _utc_millis(boundary) == _ulid_millis(cursor)


def _mutation_frame(
    data: bytes,
    ctx: _Context,
    seen: dict[str, bytes],
    last: str | None,
    since: datetime | None,
    until: datetime | None,
    since_id: str | None,
    until_id: str | None,
) -> tuple[list[ActionObservation], str | None, datetime | None, bool]:
    entries = _decode(data)
    if isinstance(entries, dict) and entries:
        entries = [entries]
    if not isinstance(entries, list) or not entries:
        raise ActionError("invalid_frame")
    rows: list[ActionObservation] = []
    last_at = None
    terminal = False
    for entry in entries:
        ctx.budget.mutations += 1
        if ctx.budget.mutations > ctx.budget.max_mutations:
            raise ActionError("mutation_budget")
        if not isinstance(entry, dict) or set(entry) != {
            "event_id",
            "at",
            "action",
            "region",
            "event_type",
            "ca",
        }:
            raise ActionError("invalid_envelope")
        cursor = _cursor(entry["event_id"])
        event_at = _stamp(entry["at"])
        mutation = entry["action"]
        name = entry["event_type"]
        if (
            mutation not in ("insert", "update", "delete")
            or entry["region"] != "us"
            or not isinstance(name, str)
            or not name.endswith("_corporateaction_event")
            or event_at > ctx.now()
        ):
            raise ActionError("invalid_envelope")
        kind = name.removesuffix("_corporateaction_event")
        if kind == "equity_partial_call":
            kind = "partial_call"
        if kind not in _TYPES.values():
            raise ActionError("unknown_schema")
        if since_id is not None and (cursor < since_id or cursor > cast(str, until_id)):
            raise ActionError("outside_window")
        edge_extra = False
        if since is not None:
            end = cast(datetime, until)
            if event_at < since or event_at > end:
                boundary = since if event_at < since else end
                if since_id is not None or not _same_edge_millisecond(event_at, boundary, cursor):
                    raise ActionError("outside_window")
                # The provider includes the entire cursor millisecond at a
                # time boundary. Keep exact timestamp coverage and allow the
                # adjoining interval to process the extra event.
                edge_extra = True
            if since_id is not None and not _same_edge_millisecond(event_at, event_at, cursor):
                raise ActionError("invalid_envelope")
        # Digests are transient deduplication, never persisted provider payloads.
        digest = hashlib.sha256(json.dumps(entry, sort_keys=True, default=str).encode()).digest()
        if cursor in seen:
            if seen[cursor] != digest:
                raise ActionError("cursor_conflict")
            continue
        previous = next(reversed(seen), last)
        if previous is not None and cursor <= previous:
            raise ActionError("cursor_order")
        seen[cursor] = digest
        if edge_extra:
            continue
        actions = _normalize(
            entry["ca"], kind, ctx, replay=True, cancelled=mutation == "delete", source_at=event_at
        )
        rows.extend(ActionObservation(action, mutation, cursor, event_at) for action in actions)
        last = cursor
        last_at = event_at
        terminal = terminal or cursor == until_id
    return rows, last, last_at, terminal


async def _replay(
    ctx: _Context,
    params: dict[str, str],
    coverage: ActionCoverage,
    since: datetime | None,
    until: datetime | None,
    since_id: str | None,
    until_id: str | None,
) -> ActionBatch:
    rows: list[ActionObservation] = []
    last: str | None = None
    last_at: datetime | None = None
    seen: dict[str, bytes] = {}
    terminal = False
    request = ctx.http.build_request(
        "GET",
        REPLAY_URL,
        params=params,
        timeout=ctx.budget.attempt_seconds,
        headers={"Accept": "text/event-stream", "Accept-Encoding": "identity"},
    )

    async def mark_dispatched(candidate: httpx.Request) -> None:
        if candidate is request:
            candidate.extensions[_REPLAY_DISPATCHED] = True

    # HTTPX runs request hooks before handing the request to its transport.
    # Direct clients dispatch after the caller's request hooks. A guarded
    # transport can defer this marker until its own admission checks finish.
    ctx.http.event_hooks["request"].append(mark_dispatched)
    try:
        # Replay never reconnects automatically: validated partial frames/cursors
        # are returned as incomplete, for the durable consumer to reconcile.
        async with asyncio.timeout(ctx.budget.remaining()):
            limit = await _attempt(ctx)
            async with asyncio.timeout(min(ctx.budget.remaining(), ctx.budget.attempt_seconds)):
                async with aclosing(
                    await ctx.http.send(request, follow_redirects=False, stream=True)
                ) as response:
                    await ctx.guard()
                    ctx.budget.observe_quota(response.headers, ctx.now())
                    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                        raise ActionError("content_encoding")
                    if response.status_code != 200:
                        raise ActionError("replay_unavailable")
                    if (
                        response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                        != "text/event-stream"
                    ):
                        raise ActionError("content_type")
                    buffer = bytearray()
                    frame: list[bytes] = []
                    frame_size = 0
                    response_size = 0
                    async for chunk in response.aiter_bytes():
                        await ctx.guard()
                        response_size += len(chunk)
                        ctx.budget.total_bytes += len(chunk)
                        if response_size > limit:
                            raise ActionError("response_limit")
                        if ctx.budget.total_bytes > ctx.budget.max_total_bytes:
                            raise ActionError("byte_budget")
                        # Byte-by-byte framing bounds both lines and whole frames
                        # without buffering an arbitrary stream before decoding.
                        for byte in chunk:
                            frame_size += 1
                            if frame_size > ctx.budget.max_frame_bytes:
                                raise ActionError("frame_limit")
                            if byte != 10:
                                buffer.append(byte)
                                continue
                            line = bytes(buffer).removesuffix(b"\r")
                            buffer.clear()
                            if line:
                                frame.append(line)
                                continue
                            data: list[bytes] = []
                            for field in frame:
                                if field.startswith(b":"):
                                    continue
                                key, separator, value = field.partition(b":")
                                if not separator or key not in (b"data", b"id", b"event"):
                                    raise ActionError("invalid_framing")
                                if key == b"data":
                                    data.append(value.removeprefix(b" "))
                            if data:
                                page, next_cursor, next_at, reached = _mutation_frame(
                                    b"\n".join(data),
                                    ctx,
                                    seen,
                                    last,
                                    since,
                                    until,
                                    since_id,
                                    until_id,
                                )
                                rows.extend(page)
                                last = next_cursor
                                last_at = next_at or last_at
                                terminal = terminal or reached
                            frame.clear()
                            frame_size = 0
                        # Frame decoding is synchronous. Recheck the authority at the
                        # chunk boundary without reloading it for every frame.
                        await ctx.guard()
                    await ctx.guard()
                    if buffer or frame:
                        raise ActionError("truncated_frame")
                    if until_id is not None and not terminal:
                        raise ActionError("source_gap")
                    # Timestamp mode's normal protocol EOF is the documented
                    # inclusive historical until close, NOT an idle timeout.
                    completed = ActionCoverage(
                        "replay",
                        coverage.start,
                        coverage.end,
                        True,
                        "terminal_id" if until_id else "historical_until_close",
                    )
                    return replace(
                        _batch(
                            rows,
                            (completed,),
                            last,
                            True,
                            ctx.budget,
                            completed.reason,
                            ctx.uncertain_coin_ids,
                        ),
                        continuation_at=last_at,
                    )
    except ActionError as exc:
        reason = str(exc)
        if request.extensions.get(_REPLAY_DISPATCHED) and reason == "cycle_budget":
            reason = "replay_timeout"
    except httpx.TransportError:
        reason = "source_gap"
    except TimeoutError:
        reason = "replay_timeout" if request.extensions.get(_REPLAY_DISPATCHED) else "cycle_budget"
    finally:
        ctx.http.event_hooks["request"].remove(mark_dispatched)
    if reason in ("admission", "admission_changed", "lease"):
        rows.clear()
        last = None
    return replace(
        _batch(rows, (coverage,), last, False, ctx.budget, reason, ctx.uncertain_coin_ids),
        continuation_at=last_at if last is not None else None,
    )


async def replay_action_mutations(
    http: httpx.AsyncClient,
    mappings: Sequence[StockMapping],
    evidence: EvidenceLoader,
    now: Callable[[], datetime],
    budget: ActionBudget,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    since_id: str | None = None,
    until_id: str | None = None,
    id_time_bounds: tuple[datetime, datetime] | None = None,
    lease: LeaseCheck = lambda: True,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    account: str = "birja",
    server: str = "birja",
    catalog: tuple[CatalogActionAuthority, ...] = (),
    featured_calendar: ProductAdmission | None = None,
) -> ActionBatch:
    """One finite, separately admitted all-US historical replay; no live worker.

    ID mode requires the exact inclusive terminal emission. Timestamp mode
    requires normal HTTP EOF on the documented historical-until request and
    fully terminated frames. HTTP errors, truncation, idle timeout or missing
    terminal ID never prove coverage. ID continuations with a reviewed time
    range also check the source timestamp on every event. Local retained
    observations are curated.
    """
    try:
        window_start, window_end = id_time_bounds or (since, until)
        if catalog and (
            window_start is None
            or window_end is None
            or any(a.policy is None or window_start < a.policy.mutation_start for a in catalog)
        ):
            raise ActionError("unreviewed_window")
        if since_id is not None or until_id is not None:
            if since is not None or until is not None:
                raise ActionError("invalid_window")
            first, final = _cursor(since_id), _cursor(until_id)
            if id_time_bounds is not None and (
                not utc(window_start)
                or not utc(window_end)
                or not cast(datetime, window_start) <= cast(datetime, window_end) <= now()
                or not _utc_millis(cast(datetime, window_start))
                <= _ulid_millis(first)
                <= _ulid_millis(final)
                <= _utc_millis(cast(datetime, window_end))
            ):
                raise ActionError("invalid_window")
            if first > final or _ulid_millis(final) > _utc_millis(now()):
                raise ActionError("invalid_window")
            params = {
                "since_id": first,
                "until_id": final,
                "region": "us",
            }
        else:
            if (
                id_time_bounds is not None
                or not utc(since)
                or not utc(until)
                or not cast(datetime, since) <= cast(datetime, until) <= now()
            ):
                raise ActionError("invalid_window")
            first, final = cast(datetime, since).isoformat(), cast(datetime, until).isoformat()
            params = {"since": first, "until": final, "region": "us"}
        ctx = _context(
            http,
            mappings,
            evidence,
            now,
            budget,
            lease,
            sleep,
            account,
            server,
            "replay",
            catalog,
            featured_calendar,
        )
    except ActionError as exc:
        return ActionBatch(attempt_count=budget.attempts, reason=str(exc))
    try:
        return await _replay(
            ctx,
            params,
            ActionCoverage("replay", first, final, False, "source_gap"),
            window_start,
            window_end,
            since_id,
            until_id,
        )
    finally:
        budget._busy = False
