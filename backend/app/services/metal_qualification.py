"""Pure quote and cash rules for qualifying precious-metal price feeds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from app.services.trade_math import MAX_VALUE, Q8, q2

METAL_SYMBOLS = frozenset({"XAU", "XAG", "XPT"})
MINIMUM_QUANTITY = Decimal("0.001")
GRAMS_PER_TROY_OUNCE = Decimal("31.1034768")
_DECIMAL_CONTEXT = Context(prec=64, rounding=ROUND_HALF_EVEN)
_GRAM_FACTOR = {"toz": Decimal(1), "g": GRAMS_PER_TROY_OUNCE}
_PRICE_KINDS = frozenset({"spot", "indicative_spot", "daily_reference"})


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
