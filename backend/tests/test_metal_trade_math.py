from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.metal_trades import MetalTradeRequest
from app.services.metal_trade_math import project_metal_trade
from app.services.trade_math import TradeRefused


@pytest.mark.parametrize(
    ("price", "settled"), [("3832.465", "3.83"), ("46.9825", "0.05"), ("1390.015", "1.39")]
)
def test_daily_reference_round_trip(price, settled):
    amount = Decimal(settled)
    buy = project_metal_trade(
        side="buy",
        quantity=Decimal("0.001"),
        price=Decimal(price),
        cash=Decimal("10000"),
        held=Decimal(0),
        basis=Decimal(0),
    )
    assert (buy.cash_delta, buy.quantity_after, buy.basis_after) == (
        -amount,
        Decimal("0.001"),
        amount,
    )
    sale = project_metal_trade(
        side="sell",
        quantity=Decimal("0.001"),
        price=Decimal(price),
        cash=buy.cash_after,
        held=buy.quantity_after,
        basis=buy.basis_after,
    )
    assert (sale.cash_after, sale.cash_delta, sale.quantity_after, sale.basis_after) == (
        Decimal("10000"),
        amount,
        Decimal(0),
        Decimal(0),
    )


def test_partial_sale_removes_only_the_half_even_proportion_of_basis():
    sale = project_metal_trade(
        side="sell",
        quantity=Decimal("0.001"),
        price=Decimal("15"),
        cash=Decimal("100"),
        held=Decimal("0.002"),
        basis=Decimal("0.03"),
    )
    assert (sale.cash_delta, sale.quantity_after, sale.basis_after) == (
        Decimal("0.02"),
        Decimal("0.001"),
        Decimal("0.01"),
    )


@pytest.mark.parametrize(
    ("side", "quantity", "price", "cash", "held", "basis", "code"),
    [
        ("buy", "0.0001", "5", "1", "0", "0", "invalid_quantity"),
        ("buy", "0.001", "5", "1", "0", "0", "zero_cent"),
        ("buy", "0.001", "15", "0.01", "0", "0", "insufficient_cash"),
        ("sell", "0.002", "15", "0", "0.001", "0.01", "insufficient_quantity"),
        ("buy", "1", "1", "1", "999999999999.999", "0", "numeric_range"),
        ("sell", "0.001", "15", "999999999999.99", "0.001", "0.01", "numeric_range"),
        ("buy", "0.001", "15", "1", "0.001", "999999999999.99", "numeric_range"),
        ("buy", "1", "1.000000001", "1", "0", "0", "numeric_range"),
        ("buy", "1", "NaN", "1", "0", "0", "numeric_range"),
        ("buy", "999999999999.999", "999999999999.99999999", "1", "0", "0", "numeric_range"),
        ("buy", "1000000000000", "1", "1", "0", "0", "invalid_quantity"),
        ("buy", "1", "1", "1.001", "0", "0", "numeric_range"),
    ],
)
def test_projection_refuses_nonsettleable_orders(side, quantity, price, cash, held, basis, code):
    with pytest.raises(TradeRefused) as refused:
        project_metal_trade(
            side=side,
            quantity=Decimal(quantity),
            price=Decimal(price),
            cash=Decimal(cash),
            held=Decimal(held),
            basis=Decimal(basis),
        )
    assert refused.value.code == code


@pytest.mark.parametrize(
    "value", ["000.002", "2e-3", "0", "-1", "NaN", "0.00001", "0.001000001", 0.001, " 0.1"]
)
def test_order_requires_a_bounded_plain_quantity_string(value):
    with pytest.raises(ValidationError):
        MetalTradeRequest.model_validate({"side": "buy", "quantity": value})


def test_equivalent_quantity_strings_share_one_identity():
    minimal = MetalTradeRequest.model_validate({"side": "buy", "quantity": "0.001"})
    padded = MetalTradeRequest.model_validate({"side": "buy", "quantity": "0.00100000"})
    assert minimal == padded
    assert minimal.model_dump(mode="json") == {"side": "buy", "quantity": "0.001"}
