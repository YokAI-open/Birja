"""Exact troy-ounce pricing for both metal previews and settlement."""

import re
from dataclasses import dataclass
from decimal import Decimal, localcontext

from app.services.trade_math import MAX_VALUE, Q2, Q8, Side, TradeRefused, cost_basis_after, q2

OUNCE = Decimal("0.001")
_QUANTITY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?")


def _bounded(value: Decimal, quantum: Decimal) -> bool:
    return value.is_finite() and 0 <= value <= MAX_VALUE and value == value.quantize(quantum)


def _valid_quantity(value: Decimal) -> bool:
    return _bounded(value, OUNCE) and value > 0


def parse_metal_quantity(value: object) -> Decimal:
    if isinstance(value, str) and _QUANTITY.fullmatch(value) is not None:
        amount = Decimal(value)
        if _valid_quantity(amount):
            return amount.quantize(OUNCE)
    raise ValueError("Quantity must be a positive multiple of 0.001 troy ounce as decimal text.")


@dataclass(frozen=True, slots=True)
class MetalProjection:
    cash_before: Decimal
    cash_delta: Decimal
    cash_after: Decimal
    quantity_before: Decimal
    quantity_after: Decimal
    basis_before: Decimal
    basis_after: Decimal


def _numeric_range() -> TradeRefused:
    return TradeRefused("numeric_range", "The amounts cannot be recorded at supported precision.")


def project_metal_trade(
    *, side: Side, quantity: Decimal, price: Decimal, cash: Decimal, held: Decimal, basis: Decimal
) -> MetalProjection:
    # Multiplication stays exact for two values admitted at NUMERIC(20,8) precision.
    # Settle once at the cents boundary.
    with localcontext(prec=50):
        if not _valid_quantity(quantity):
            raise TradeRefused("invalid_quantity", "Enter a positive multiple of 0.001 troy ounce.")
        if not (
            _bounded(price, Q8)
            and price > 0
            and _bounded(cash, Q2)
            and _bounded(held, OUNCE)
            and _bounded(basis, Q2)
            and (held or basis == 0)
        ):
            raise _numeric_range()
        if side == "sell" and quantity > held:
            raise TradeRefused("insufficient_quantity", "This sale exceeds the ounces held.")

        settled = q2(quantity * price)
        if not settled:
            raise TradeRefused("zero_cent", "Enter enough ounces for at least one cent.")
        if settled > MAX_VALUE:
            raise _numeric_range()
        delta = -settled if side == "buy" else settled
        cash_after = cash + delta
        if cash_after < 0:
            raise TradeRefused("insufficient_cash", "This purchase exceeds available USD cash.")
        held_after = held + quantity if side == "buy" else held - quantity
        basis_after = cost_basis_after(
            side=side, cost_basis=basis, held_before=held, quantity=quantity, cash_delta=delta
        )
        if max(cash_after, held_after, basis_after) > MAX_VALUE:
            raise _numeric_range()
        return MetalProjection(
            q2(cash),
            delta,
            q2(cash_after),
            held.quantize(OUNCE),
            held_after.quantize(OUNCE),
            q2(basis),
            q2(basis_after),
        )
