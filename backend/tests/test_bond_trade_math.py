from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.bond_trades import BondTradeRequest
from app.services.bond_qualification import BondPrice
from app.services.bond_trade_math import project_bond_trade
from app.services.trade_math import MAX_VALUE, Side, TradeRefused
from tests.test_bond_publish import bond_packet


@pytest.mark.parametrize(
    ("issue_key", "clean", "accrued", "dirty", "face", "clean_cash", "accrued_cash", "total"),
    [
        (
            "us-treasury-note-2029-10-15-4875",
            "99.95979370123456789",
            "0.6964285714285714285714285714",
            "100.6562222726631393185714286",
            "100",
            "99.96",
            "0.70",
            "100.66",
        ),
        (
            "northern-trust-note-2030-11-19-4150",
            "95.69712148",
            "0.19597222",
            "95.89309370",
            "2000",
            "1913.94",
            "3.92",
            "1917.86",
        ),
    ],
)
@pytest.mark.parametrize("side", ["buy", "sell"])
def test_projection_uses_exact_dirty_price_and_reconciles_cents(
    issue_key: str,
    clean: str,
    accrued: str,
    dirty: str,
    face: str,
    clean_cash: str,
    accrued_cash: str,
    total: str,
    side: Side,
) -> None:
    terms = bond_packet(issue_key).issue.terms
    price = BondPrice(
        "modeled",
        "treasury_cmt_ytm_v1",
        date(2026, 12, 6),
        Decimal(clean),
        Decimal(dirty),
        Decimal(accrued),
        Decimal(total),
    )
    n = Decimal(face)
    cash = Decimal("10000.00")
    held = Decimal(0) if side == "buy" else n
    basis = Decimal(0) if side == "buy" else Decimal("333.33")
    result = project_bond_trade(terms, price, side=side, face=n, cash=cash, held=held, basis=basis)
    assert result.amounts.clean_amount == Decimal(clean_cash)
    assert result.amounts.accrued_interest == Decimal(accrued_cash)
    assert (
        result.amounts.total
        == result.amounts.clean_amount + result.amounts.accrued_interest
        == Decimal(total)
    )
    assert result.cash_delta == (Decimal(total) if side == "sell" else -Decimal(total))
    assert result.cash_after == cash + result.cash_delta
    assert result.face_after == (Decimal(0) if side == "sell" else n)
    assert result.basis_after == (Decimal(0) if side == "sell" else Decimal(total))


def test_half_even_at_exact_cent_boundary_and_proportional_basis() -> None:
    terms = bond_packet("us-treasury-note-2029-10-15-4875").issue.terms
    price = BondPrice(
        "modeled",
        "treasury_cmt_ytm_v1",
        date(2026, 12, 6),
        Decimal("99.995"),
        Decimal("100.005"),
        Decimal("0.01"),
        Decimal("100"),
    )
    result = project_bond_trade(
        terms,
        price,
        side="sell",
        face=Decimal(100),
        cash=Decimal(200),
        held=Decimal(300),
        basis=Decimal("271.01"),
    )
    assert (result.amounts.clean_amount, result.amounts.accrued_interest, result.amounts.total) == (
        Decimal("100.00"),
        Decimal(0),
        Decimal("100.00"),
    )
    assert result.face_after == Decimal(200)
    assert result.basis_after == Decimal("180.67")


@pytest.mark.parametrize(
    ("side", "cash", "held", "face", "clean", "code"),
    [
        ("buy", "10000", "0", "2100", "100", "invalid_face"),
        ("buy", "10000", "0", "1000", "100", "invalid_face"),
        ("buy", "1999", "0", "2000", "100", "insufficient_cash"),
        ("sell", "10000", "2000", "3000", "100", "insufficient_face"),
        ("sell", "10000", "3000", "2000", "100", "invalid_remaining_face"),
        ("sell", str(MAX_VALUE), "2000", "2000", "100", "numeric_range"),
        ("buy", "10000", "0", "2000", "0.00000000001", "numeric_range"),
        ("buy", "10000", "0", "2000", "1000000000000000000", "numeric_range"),
        ("buy", "10000", "999999999000", "2000", "100", "numeric_range"),
    ],
)
def test_invalid_order_or_numeric_bounds(
    side: Side, cash: str, held: str, face: str, clean: str, code: str
) -> None:
    terms = bond_packet("northern-trust-note-2030-11-19-4150").issue.terms
    price = BondPrice(
        "modeled",
        "corporate_hqm_spot_v1",
        date(2026, 12, 6),
        Decimal(clean),
        Decimal(clean),
        Decimal(0),
        Decimal(clean) * 20,
    )
    with pytest.raises(TradeRefused) as refused:
        project_bond_trade(
            terms,
            price,
            side=side,
            face=Decimal(face),
            cash=Decimal(cash),
            held=Decimal(held),
            basis=Decimal(0),
        )
    assert refused.value.code == code


@pytest.mark.parametrize("face", [100, 100.0, "1e2", "100.01", "NaN", "000100", "1000000000000"])
def test_request_requires_bounded_whole_face_string(face: object) -> None:
    with pytest.raises(ValidationError):
        BondTradeRequest.model_validate({"side": "buy", "face": face})


def test_request_normalizes_equivalent_whole_face_strings() -> None:
    assert BondTradeRequest(side="buy", face="100.00000000").face == Decimal(100)
