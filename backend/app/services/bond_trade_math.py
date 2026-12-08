"""Project validated bond lots into the shared cash and holding ledger."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from app.services.bond_qualification import BondPrice, IssueTerms
from app.services.trade_math import MAX_VALUE, Side, TradeRefused, cost_basis_after, q2, q8

_PAR = Decimal(100)
# The qualification model has 64 digits. Multiplying by a twelve-digit face
# must not round the product before the ledger's single cents boundary.
_PROJECTION_PRECISION = 100


@dataclass(frozen=True, slots=True)
class BondAmounts:
    clean_amount: Decimal
    accrued_interest: Decimal
    total: Decimal


def bond_amounts(clean_per_100: Decimal, dirty_per_100: Decimal, face: Decimal) -> BondAmounts:
    """Use the same cents breakdown in a preview and a stored receipt."""
    with localcontext(prec=_PROJECTION_PRECISION):
        clean = q2(clean_per_100 * face / _PAR)
        total = q2(dirty_per_100 * face / _PAR)
        return BondAmounts(clean, total - clean, total)


@dataclass(frozen=True, slots=True)
class BondProjection:
    amounts: BondAmounts
    cash_delta: Decimal
    cash_before: Decimal
    cash_after: Decimal
    face_before: Decimal
    face_after: Decimal
    basis_before: Decimal
    basis_after: Decimal
    mid_price: Decimal
    exec_price: Decimal


def _numeric_range() -> TradeRefused:
    return TradeRefused("numeric_range", "The amounts cannot be recorded at supported precision.")


def project_bond_trade(
    terms: IssueTerms,
    price: BondPrice,
    *,
    side: Side,
    face: Decimal,
    cash: Decimal,
    held: Decimal,
    basis: Decimal,
) -> BondProjection:
    if not terms.valid_face(face):
        raise TradeRefused("invalid_face", "Enter a valid bond face amount.")
    if side == "sell" and face > held:
        raise TradeRefused("insufficient_face", "This sale exceeds the face value held.")
    face_after = held + face if side == "buy" else held - face
    if side == "sell" and face_after and not terms.valid_face(face_after):
        raise TradeRefused("invalid_remaining_face", "Sell all or leave a valid remaining lot.")

    with localcontext(prec=_PROJECTION_PRECISION):
        if not 0 < price.clean_per_100 <= price.dirty_per_100 < MAX_VALUE * _PAR:
            raise _numeric_range()
        mid = q8(price.clean_per_100 / _PAR)
        execution = q8(price.dirty_per_100 / _PAR)
        amounts = bond_amounts(price.clean_per_100, price.dirty_per_100, face)
        if mid <= 0 or execution > MAX_VALUE or not 0 < amounts.total <= MAX_VALUE:
            raise _numeric_range()
        delta = -amounts.total if side == "buy" else amounts.total
        cash_after = cash + delta
        if cash_after < 0:
            raise TradeRefused("insufficient_cash", "This purchase exceeds available USD cash.")
        basis_after = cost_basis_after(
            side=side, cost_basis=basis, held_before=held, quantity=face, cash_delta=delta
        )
        if max(cash_after, face_after, basis_after) > MAX_VALUE:
            raise _numeric_range()
        return BondProjection(
            amounts, delta, cash, cash_after, held, face_after, basis, basis_after, mid, execution
        )
