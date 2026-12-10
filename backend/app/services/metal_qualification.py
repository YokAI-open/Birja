"""Pure quote and cash rules for qualifying precious-metal price feeds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import TypeGuard
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.trade_math import MAX_VALUE, Q8, q2

METAL_SYMBOLS = frozenset({"XAU", "XAG", "XPT"})
MINIMUM_QUANTITY = Decimal("0.001")
GRAMS_PER_TROY_OUNCE = Decimal("31.1034768")
INTRADAY_MAX_AGE_SECONDS = 900
WORLDSPOTRATE_DAILY_ENDPOINT = "https://worldspotrate.com/api/data/metals-daily.csv"
WORLDSPOTRATE_DAILY_BASIS = "utc_daily_composite_close"
REQUIRED_USES = frozenset(
    {
        "collection",
        "display",
        "simulated_execution",
        "valuation",
        "receipt_retention",
        "encrypted_backup_restore",
    }
)
REQUIRED_RECEIPT_FIELDS = frozenset({"symbol", "price", "observed_at", "price_basis"})
_DECIMAL_CONTEXT = Context(prec=64, rounding=ROUND_HALF_EVEN)
_GRAM_FACTOR = {"toz": Decimal(1), "g": GRAMS_PER_TROY_OUNCE}
_PRICE_KINDS = frozenset({"spot", "indicative_spot", "daily_reference"})
_INTRADAY_CLOCKS = frozenset({"source", "bundle", "conservative"})
_DAILY_PRECISIONS = frozenset({"timestamp", "date"})
_MICROSECOND = timedelta(microseconds=1)
_MICROSECONDS_PER_SECOND = timedelta(seconds=1) // _MICROSECOND


class MetalRefused(ValueError):
    """Stable reason for refusing a quote, policy, usage review or cash example."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class QuoteIdentity:
    symbol: str
    provider: str
    endpoint: str
    tier: str
    basis: str
    mode: str
    price_kind: str


@dataclass(frozen=True)
class MetalObservation:
    identity: QuoteIdentity
    currency: str
    unit: str
    direction: str
    observed_at: datetime
    retrieved_at: datetime
    bid: Decimal | None = None
    ask: Decimal | None = None
    reference: Decimal | None = None
    clock_basis: str = "source"
    computed_at: datetime | None = None
    stale: bool = False
    price_date: date | None = None
    published_at: datetime | None = None
    observation_precision: str = "timestamp"
    final: bool = False
    carried: bool = False


@dataclass(frozen=True)
class NormalizedQuote:
    """Prices are positive USD per troy ounce, before cash rounding."""

    observation: MetalObservation
    bid: Decimal
    ask: Decimal
    reference: Decimal | None


@dataclass(frozen=True)
class MinimumCash:
    quantity: Decimal
    buy_cash: Decimal
    sell_cash: Decimal
    affordable: bool


@dataclass(frozen=True)
class UsageReview:
    """Documented usage outcome for one exact source and quote representation."""

    identity: QuoteIdentity
    terms_url: str
    revision: str
    reviewed_at: datetime
    valid_until: datetime
    purposes: frozenset[str]
    attribution: str
    receipt_fields: frozenset[str]
    retention_conditions: str
    retirement_terms: str
    currency: str = "USD"
    unit: str = "toz"
    direction: str = "currency_per_unit"
    max_intraday_age_seconds: int | None = None


@dataclass(frozen=True)
class IntradayPolicy:
    identity: QuoteIdentity
    clock_reference: str
    clock_basis: str = "source"
    max_age_seconds: int = INTRADAY_MAX_AGE_SECONDS


@dataclass(frozen=True)
class DailyPolicy:
    """Publication and expiry rules for one original dated observation."""

    identity: QuoteIdentity
    price_date: date
    publication_zone: str
    publication_reference: str
    next_publication_at: datetime
    grace_seconds: int
    max_age_seconds: int
    observation_precision: str = "timestamp"


@dataclass(frozen=True)
class QualifiedQuote:
    quote: NormalizedQuote
    minimum: MinimumCash
    review: UsageReview
    policy: IntradayPolicy | DailyPolicy
    age: timedelta

    @property
    def clock_basis(self) -> str:
        return self.quote.observation.clock_basis


def _bounded_price(value: Decimal) -> bool:
    if not isinstance(value, Decimal) or not value.is_finite():
        return False
    parts = value.as_tuple()
    return len(parts.digits) <= 28 and -24 <= int(parts.exponent) <= 11 and 0 < value <= MAX_VALUE


def normalize_quote(observation: MetalObservation) -> NormalizedQuote:
    """Normalize exact reported prices without admitting the source or its clock."""
    if observation.identity.symbol not in METAL_SYMBOLS:
        raise MetalRefused("unsupported_symbol")
    if observation.identity.price_kind not in _PRICE_KINDS:
        raise MetalRefused("unsupported_price_kind")
    if observation.currency != "USD":
        raise MetalRefused("unsupported_currency")
    factor = _GRAM_FACTOR.get(observation.unit)
    if factor is None:
        raise MetalRefused("unsupported_unit")
    inverse = observation.direction == "unit_per_currency"
    if not inverse and observation.direction != "currency_per_unit":
        raise MetalRefused("unsupported_direction")

    bid, ask = observation.bid, observation.ask
    one_price = observation.reference is not None
    if one_price:
        if bid is not None or ask is not None:
            raise MetalRefused("invalid_quote_shape")
        bid = ask = observation.reference
    if bid is None or ask is None:
        raise MetalRefused("invalid_quote_shape")
    if not _bounded_price(bid) or not _bounded_price(ask):
        raise MetalRefused("invalid_price")
    if bid > ask:
        raise MetalRefused("crossed_quote")

    with localcontext(_DECIMAL_CONTEXT):
        if inverse:
            usd_bid, usd_ask = factor / ask, factor / bid
        else:
            usd_bid, usd_ask = bid * factor, ask * factor
    if usd_bid < Q8 or usd_ask > MAX_VALUE:
        raise MetalRefused("normalized_price_out_of_range")
    return NormalizedQuote(observation, usd_bid, usd_ask, usd_bid if one_price else None)


def minimum_cash(quote: NormalizedQuote, *, starting_cash: Decimal) -> MinimumCash:
    """Calculate the 0.001 oz buy debit and sell credit at zero added cost."""
    if not isinstance(starting_cash, Decimal) or not starting_cash.is_finite():
        raise MetalRefused("invalid_starting_cash")
    with localcontext(_DECIMAL_CONTEXT):
        if not 0 <= starting_cash <= MAX_VALUE or starting_cash != q2(starting_cash):
            raise MetalRefused("invalid_starting_cash")
        buy_cash = q2(MINIMUM_QUANTITY * quote.ask)
        sell_cash = q2(MINIMUM_QUANTITY * quote.bid)
    if sell_cash <= 0 or buy_cash <= 0:
        raise MetalRefused("zero_cent_minimum")
    if buy_cash > starting_cash:
        raise MetalRefused("minimum_unaffordable")
    return MinimumCash(MINIMUM_QUANTITY, buy_cash, sell_cash, True)


def _utc(value: datetime | None) -> TypeGuard[datetime]:
    return isinstance(value, datetime) and value.utcoffset() == timedelta(0)


def _document_url(value: str) -> bool:
    if not value or len(value) > 1024 or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None
    except ValueError:
        return False


def _intraday_limit(value: int) -> bool:
    return type(value) is int and 0 < value <= INTRADAY_MAX_AGE_SECONDS


def _verify_usage(observation: MetalObservation, review: UsageReview, as_of: datetime) -> None:
    if observation.identity != review.identity or (
        observation.currency,
        observation.unit,
        observation.direction,
    ) != (review.currency, review.unit, review.direction):
        raise MetalRefused("review_mismatch")
    if (
        not _document_url(observation.identity.endpoint)
        or not _document_url(review.terms_url)
        or not all(
            value.strip()
            for value in (
                observation.identity.provider,
                observation.identity.tier,
                observation.identity.basis,
                review.revision,
                review.retention_conditions,
                review.retirement_terms,
            )
        )
    ):
        raise MetalRefused("incomplete_review")
    if (
        not _utc(review.reviewed_at)
        or not _utc(review.valid_until)
        or not review.reviewed_at <= as_of < review.valid_until
    ):
        raise MetalRefused("review_expired")
    receipt_fields = REQUIRED_RECEIPT_FIELDS
    if observation.identity.mode == "daily":
        receipt_fields |= {"price_date"}
    if not review.purposes >= REQUIRED_USES or not review.receipt_fields >= receipt_fields:
        raise MetalRefused("review_usage_incomplete")


def _interval_us(elapsed: timedelta) -> int:
    return elapsed // _MICROSECOND


def _verify_intraday(
    observation: MetalObservation, review: UsageReview, policy: IntradayPolicy, age: timedelta
) -> None:
    if (
        observation.identity.price_kind == "daily_reference"
        or observation.price_date is not None
        or observation.published_at is not None
        or observation.observation_precision != "timestamp"
        or observation.final
        or observation.carried
    ):
        raise MetalRefused("observation_mode_mismatch")
    review_limit = review.max_intraday_age_seconds
    if (
        policy.clock_basis not in _INTRADAY_CLOCKS
        or not _document_url(policy.clock_reference)
        or not _intraday_limit(policy.max_age_seconds)
        or review_limit is not None
        and not _intraday_limit(review_limit)
    ):
        raise MetalRefused("invalid_intraday_policy")
    if observation.clock_basis != policy.clock_basis:
        raise MetalRefused("unverified_clock_basis")
    limit = min(policy.max_age_seconds, review_limit or INTRADAY_MAX_AGE_SECONDS)
    if age > timedelta(seconds=limit):
        raise MetalRefused("intraday_expired")


def _verify_daily(
    observation: MetalObservation, policy: DailyPolicy, as_of: datetime, age: timedelta
) -> None:
    if (
        type(policy.price_date) is not date
        or not _utc(policy.next_publication_at)
        or not _document_url(policy.publication_reference)
        or policy.observation_precision not in _DAILY_PRECISIONS
        or type(policy.grace_seconds) is not int
        or policy.grace_seconds < 0
        or type(policy.max_age_seconds) is not int
        or policy.max_age_seconds <= 0
    ):
        raise MetalRefused("invalid_daily_policy")
    try:
        zone = ZoneInfo(policy.publication_zone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise MetalRefused("invalid_daily_policy") from exc

    published_at = observation.published_at
    if (
        observation.identity.price_kind != "daily_reference"
        or observation.clock_basis != "daily_publication"
        or observation.observation_precision != policy.observation_precision
        or type(observation.price_date) is not date
        or observation.price_date != policy.price_date
        or observation.observed_at.astimezone(zone).date() != policy.price_date
        or observation.final is not True
        or observation.carried
        or not _utc(published_at)
        or not observation.observed_at <= published_at <= observation.retrieved_at
        or not published_at < policy.next_publication_at
    ):
        raise MetalRefused("invalid_daily_observation")

    identity = observation.identity
    if (
        identity.provider == "worldspotrate"
        and identity.endpoint == WORLDSPOTRATE_DAILY_ENDPOINT
        and identity.basis == WORLDSPOTRATE_DAILY_BASIS
        and (
            policy.publication_zone != "UTC"
            or policy.observation_precision != "date"
            or published_at.date() <= policy.price_date
        )
    ):
        raise MetalRefused("invalid_daily_observation")

    if policy.observation_precision == "date":
        midnight = datetime.combine(policy.price_date, time.min, tzinfo=zone)
        earliest = min(midnight.astimezone(UTC), midnight.replace(fold=1).astimezone(UTC))
        if observation.observed_at != earliest:
            raise MetalRefused("invalid_daily_observation")
    if _interval_us(age) >= policy.max_age_seconds * _MICROSECONDS_PER_SECOND:
        raise MetalRefused("daily_expired")
    grace = as_of - policy.next_publication_at
    if _interval_us(grace) >= policy.grace_seconds * _MICROSECONDS_PER_SECOND:
        raise MetalRefused("missed_daily_publication")


def qualify_observation(
    observation: MetalObservation,
    review: UsageReview,
    policy: IntradayPolicy | DailyPolicy,
    *,
    as_of: datetime,
    starting_cash: Decimal,
) -> QualifiedQuote:
    """Admit eligible evidence or raise a typed refusal with no admitted price."""
    expected_mode = "intraday" if isinstance(policy, IntradayPolicy) else "daily"
    if observation.identity != policy.identity or observation.identity.mode != expected_mode:
        raise MetalRefused("observation_mode_mismatch")
    if (
        not _utc(observation.observed_at)
        or not _utc(observation.retrieved_at)
        or not _utc(as_of)
        or not observation.observed_at <= observation.retrieved_at <= as_of
    ):
        raise MetalRefused("invalid_observation_clock")
    computed_at = observation.computed_at
    if computed_at is not None and (
        not _utc(computed_at)
        or not observation.observed_at <= computed_at <= observation.retrieved_at
    ):
        raise MetalRefused("invalid_observation_clock")
    if observation.stale is not False:
        raise MetalRefused("source_marked_stale")
    _verify_usage(observation, review, as_of)
    age = as_of - observation.observed_at
    if isinstance(policy, IntradayPolicy):
        _verify_intraday(observation, review, policy, age)
    else:
        _verify_daily(observation, policy, as_of, age)
    quote = normalize_quote(observation)
    return QualifiedQuote(
        quote, minimum_cash(quote, starting_cash=starting_cash), review, policy, age
    )
