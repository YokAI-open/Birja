"""Deterministic fixtures for the Metal Phase 32 pricing and eligibility rules."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, localcontext

import pytest

from app.services.accounts import STARTING_CASH
from app.services.metal_qualification import (
    MetalObservation,
    MetalRefused,
    QuoteIdentity,
    minimum_cash,
    normalize_quote,
)

OBSERVED = datetime(2026, 12, 10, 13, tzinfo=UTC)
IDENTITY = QuoteIdentity(
    symbol="XAU",
    provider="synthetic",
    endpoint="https://example.test/spot",
    tier="free",
    basis="synthetic_spot",
    mode="intraday",
    price_kind="spot",
)


@pytest.fixture
def observation() -> MetalObservation:
    return MetalObservation(
        identity=IDENTITY,
        currency="USD",
        unit="toz",
        direction="currency_per_unit",
        observed_at=OBSERVED,
        retrieved_at=OBSERVED,
        bid=Decimal("3995"),
        ask=Decimal("4005.01"),
    )


@pytest.mark.parametrize(
    ("symbol", "bid", "ask", "sell", "buy"),
    [
        ("XAU", "3995", "4005.01", "4.00", "4.01"),
        ("XAG", "25", "35", "0.02", "0.04"),
        ("XPT", "1495", "1504.99", "1.50", "1.50"),
    ],
)
def test_minimum_cash_at_ask_and_bid(
    observation: MetalObservation, symbol: str, bid: str, ask: str, sell: str, buy: str
) -> None:
    observed = replace(
        observation,
        identity=replace(IDENTITY, symbol=symbol),
        bid=Decimal(bid),
        ask=Decimal(ask),
    )
    quote = normalize_quote(observed)
    with localcontext() as ctx:
        ctx.prec = 7
        cash = minimum_cash(quote, starting_cash=STARTING_CASH)
    assert (quote.bid, quote.ask, quote.reference) == (Decimal(bid), Decimal(ask), None)
    assert (cash.quantity, cash.buy_cash, cash.sell_cash, cash.affordable) == (
        Decimal("0.001"),
        Decimal(buy),
        Decimal(sell),
        True,
    )


@pytest.mark.parametrize(
    ("unit", "direction", "bid", "ask", "expect_bid", "expect_ask"),
    [
        ("g", "currency_per_unit", "1", "2", "31.1034768", "62.2069536"),
        ("toz", "unit_per_currency", "0.25", "0.5", "2", "4"),
        ("g", "unit_per_currency", "0.25", "0.5", "62.2069536", "124.4139072"),
    ],
)
def test_normalize_units_and_reciprocal_sides(
    observation: MetalObservation,
    unit: str,
    direction: str,
    bid: str,
    ask: str,
    expect_bid: str,
    expect_ask: str,
) -> None:
    quote = normalize_quote(
        replace(observation, unit=unit, direction=direction, bid=Decimal(bid), ask=Decimal(ask))
    )
    assert (quote.bid, quote.ask) == (Decimal(expect_bid), Decimal(expect_ask))


def test_normalize_reference_uses_the_same_price_on_both_sides(
    observation: MetalObservation,
) -> None:
    quote = normalize_quote(replace(observation, bid=None, ask=None, reference=Decimal("4005")))
    assert quote.reference == Decimal("4005")
    cash = minimum_cash(quote, starting_cash=STARTING_CASH)
    assert cash.buy_cash == cash.sell_cash == Decimal("4.00")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"identity": replace(IDENTITY, symbol="XPD")}, "unsupported_symbol"),
        ({"identity": replace(IDENTITY, price_kind="raw_futures")}, "unsupported_price_kind"),
        ({"currency": "EUR"}, "unsupported_currency"),
        ({"unit": "oz"}, "unsupported_unit"),
        ({"direction": "unspecified"}, "unsupported_direction"),
        ({"reference": Decimal("1")}, "invalid_quote_shape"),
        ({"ask": None}, "invalid_quote_shape"),
        ({"bid": None, "ask": None}, "invalid_quote_shape"),
        ({"bid": Decimal("4006")}, "crossed_quote"),
        ({"ask": Decimal("NaN")}, "invalid_price"),
        ({"ask": Decimal("Infinity")}, "invalid_price"),
        ({"bid": Decimal("0")}, "invalid_price"),
        ({"bid": Decimal("-1")}, "invalid_price"),
        ({"ask": Decimal("1000000000000")}, "invalid_price"),
        ({"bid": Decimal("1e-25")}, "invalid_price"),
        (
            {"bid": Decimal("999999999999"), "ask": Decimal("999999999999"), "unit": "g"},
            "normalized_price_out_of_range",
        ),
    ],
)
def test_normalize_rejects_bad_shapes_and_values(
    observation: MetalObservation, changes: dict[str, object], reason: str
) -> None:
    with pytest.raises(MetalRefused) as refused:
        normalize_quote(replace(observation, **changes))
    assert refused.value.reason == reason


@pytest.mark.parametrize(
    ("price", "reason"),
    [("10000005.01", "minimum_unaffordable"), ("5", "zero_cent_minimum")],
)
def test_minimum_cash_rejects_rounded_zero_and_unaffordable_order(
    observation: MetalObservation, price: str, reason: str
) -> None:
    quote = normalize_quote(replace(observation, bid=None, ask=None, reference=Decimal(price)))
    with pytest.raises(MetalRefused) as refused:
        minimum_cash(quote, starting_cash=STARTING_CASH)
    assert refused.value.reason == reason


def test_minimum_cash_admits_the_cent_exact_starting_balance(observation: MetalObservation) -> None:
    quote = normalize_quote(replace(observation, bid=None, ask=None, reference=Decimal("10000005")))
    assert minimum_cash(quote, starting_cash=STARTING_CASH).buy_cash == STARTING_CASH
