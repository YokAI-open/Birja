from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal as D
from decimal import localcontext

from app.services.portfolio_math import PositionInput, calculate_portfolio
from app.services.trade_math import cost_basis_after


def position(quantity="0.00099501", basis="100", mid="100000", symbol="BTC"):
    return PositionInput(
        symbol,
        symbol,
        True,
        D(quantity),
        D(basis),
        None if mid is None else D(mid),
        None if mid is None else datetime(2026, 10, 29, tzinfo=UTC),
    )


def test_fee_inclusive_buy_uses_raw_value_and_normalizes_zero():
    p = calculate_portfolio(D("9900"), D("10000"), [position()])
    assert (p.total_value, p.total_pl, p.total_pl_percent) == (D("9999.50"), D("-0.50"), D("0.00"))
    assert str(p.total_pl_percent) == "0.00"
    h = p.holdings[0]
    assert h.current_value == D("99.50")
    assert h.average_cost == D("100501.50249746")
    assert h.unrealized_pl == D("-0.50")
    assert h.unrealized_pl_percent == D("-0.50")
    assert (p.cash_allocation_percent, h.allocation_percent) == (D("99.00"), D("1.00"))


def test_cash_only_and_liquidated_keep_actual_cash():
    for cash, pl in [("10000", "0"), ("9999", "-1")]:
        p = calculate_portfolio(D(cash), D("10000"), [])
        assert p.total_value == D(cash)
        assert p.total_pl == D(pl)
        assert p.holdings == ()
        assert p.cash_allocation_percent == D("100.00")


def test_missing_price_never_publishes_partial_totals_or_allocations():
    p = calculate_portfolio(D("5"), D("10"), [position(), position(mid=None, symbol="ETH")])
    assert p.valuation_complete is False
    assert p.total_value is p.total_pl is p.total_pl_percent is p.cash_allocation_percent is None
    assert p.holdings[0].current_value == D("99.50")
    assert p.holdings[1].current_value is p.holdings[1].unrealized_pl is None
    assert all(h.allocation_percent is None for h in p.holdings)


def test_zero_basis_start_and_total_have_explicit_null_percentages():
    p = calculate_portfolio(D("0"), D("0"), [position(quantity="1", basis="0", mid="2")])
    assert p.total_pl_percent is None
    assert p.holdings[0].average_cost == D("0")
    assert p.holdings[0].unrealized_pl_percent is None
    assert p.holdings[0].unrealized_pl == D("2")
    empty = calculate_portfolio(D("0"), D("0"), [])
    assert empty.cash_allocation_percent is None


def test_raw_intermediates_half_even_dust_and_large_derived_values():
    with localcontext() as ctx:
        ctx.prec = 6  # Calculator owns its precision independent of callers.
        p = calculate_portfolio(
            D("0"), D("1"), [position("999999999999.99999999", "1", "999999999999.99999999")]
        )
    assert p.total_value == D("999999999999999999980000.00")
    dust = calculate_portfolio(D("0"), D("1"), [position("0.00000001", "0.01", "0.00000001")])
    assert dust.holdings[0].average_cost == D("1000000.00000000")
    ties = calculate_portfolio(
        D("0"), D("1"), [position("1", "0", "0.125"), position("1", "0", "0.135", "ETH")]
    )
    assert [h.current_value for h in ties.holdings] == [D("0.12"), D("0.14")]
    assert ties.total_value == D("0.26")


def test_allocation_denominator_includes_cash():
    p = calculate_portfolio(D("9000"), D("10000"), [position("1", "1000", "1000")])
    assert p.cash_allocation_percent == D("90.00")
    assert p.holdings[0].allocation_percent == D("10.00")


def test_metal_values_share_the_exact_portfolio_denominator():
    metals = [
        replace(position("0.001", basis, mid, symbol), asset_class="metal")
        for symbol, basis, mid in (
            ("XAU", "3.83", "3900.005"),
            ("XAG", "0.05", "51.25"),
            ("XPT", "1.39", "1450.005"),
        )
    ]
    priced = calculate_portfolio(D("9994.73"), D("10000"), metals)
    assert (priced.total_value, priced.total_pl) == (D("10000.13"), D("0.13"))
    assert priced.class_values.metals == D("5.40")
    assert priced.class_allocation_percent.metals == D("0.05")
    assert [(p.symbol, p.unrealized_pl, p.unrealized_pl_percent) for p in priced.holdings] == [
        ("XAG", D("0.00"), D("2.50")),
        ("XAU", D("0.07"), D("1.83")),
        ("XPT", D("0.06"), D("4.32")),
    ]
    incomplete = calculate_portfolio(
        D("9994.73"), D("10000"), [metals[0], replace(metals[1], mid=None, as_of=None), metals[2]]
    )
    assert incomplete.known_value == D("10000.08") and incomplete.unvalued_holding_count == 1
    assert incomplete.total_pl is incomplete.total_value is incomplete.class_values.metals is None
    assert incomplete.class_allocation_percent.metals is None
    assert incomplete.holdings[0].cost_basis == D("0.05")
    assert incomplete.holdings[1].unrealized_pl == D("0.07")


def test_metal_half_even_tie_and_same_symbol_in_another_class():
    metal = replace(position("0.001", "0.01", "125", "XAU"), asset_class="metal", coin_id="2")
    crypto = replace(position("1", "1", "1.001", "XAU"), coin_id="1")
    p = calculate_portfolio(D("0"), D("1.01"), [metal, crypto])
    assert p.total_value == D("1.13")
    assert p.class_values.metals == D("0.12") and p.class_values.crypto == D("1.00")
    assert [holding.coin_id for holding in p.holdings] == ["1", "2"]


def test_full_bond_precision_survives_multiplication_and_portfolio_rounding():
    mid = "0.9900025" + "0" * 56 + "1"
    for price, expected in (("0.9900025", D("1980.00")), (mid, D("1980.01"))):
        holding = replace(position("2000", "2000", price, "NTRS"), asset_class="bond")
        valued = calculate_portfolio(D("8000"), D("10000"), [holding])
        assert valued.holdings[0].current_value == valued.class_values.bonds == expected
        assert valued.total_value == valued.known_value == D("8000") + expected


def test_raw_values_drive_total_returns_and_allocation_not_rounded_rows():
    p = calculate_portfolio(
        D("0.01"),
        D("0.02"),
        [position("1", "0.01", "0.014", "BTC"), position("1", "0.01", "0.014", "ETH")],
    )
    assert [h.current_value for h in p.holdings] == [D("0.01"), D("0.01")]
    assert p.total_value == D("0.04")  # Not the 0.03 sum of rounded rows and cash.
    assert p.total_pl == D("0.02")
    assert p.total_pl_percent == D("90.00")
    assert p.cash_allocation_percent == D("26.32")
    assert [h.allocation_percent for h in p.holdings] == [D("36.84"), D("36.84")]
    assert [h.unrealized_pl_percent for h in p.holdings] == [D("40.00"), D("40.00")]


def test_independently_rounded_allocations_have_no_invented_residual():
    for cash, mid, expected in [("1", "1", "33.33"), ("0.3334", "0.3333", "33.33")]:
        p = calculate_portfolio(
            D(cash),
            D("1"),
            [
                position("1", "0", mid, "BTC"),
                position("1", "0", mid, "ETH"),
            ],
        )
        assert [h.allocation_percent for h in p.holdings] == [D(expected), D(expected)]
        assert p.cash_allocation_percent == D("33.33" if cash == "1" else "33.34")
    # 33.335 + 33.335 + 33.33 rounds to 100.01, without correcting either tie.
    p = calculate_portfolio(
        D("0.33330"),
        D("1"),
        [
            position("1", "0", "0.33335", "BTC"),
            position("1", "0", "0.33335", "ETH"),
        ],
    )
    assert p.cash_allocation_percent == D("33.33")
    assert [h.allocation_percent for h in p.holdings] == [D("33.34"), D("33.34")]


def test_rounding_ties_and_negative_zero_are_explicit_response_boundaries():
    p = calculate_portfolio(
        D("0"),
        D("1"),
        [
            position("1", "0.13", "0.125", "BTC"),
            position("1", "0.14", "0.135", "ETH"),
        ],
    )
    assert [str(h.current_value) for h in p.holdings] == ["0.12", "0.14"]
    assert [str(h.unrealized_pl) for h in p.holdings] == ["0.00", "0.00"]
    assert [h.unrealized_pl_percent for h in p.holdings] == [D("-3.85"), D("-3.57")]


def test_wide_average_and_tiny_quantity_do_not_narrow_to_storage_precision():
    p = calculate_portfolio(
        D("0"),
        D("1"),
        [
            position("0.00000001", "999999999999.99999999", "999999999999.99999999"),
        ],
    )
    h = p.holdings[0]
    assert h.quantity == D("0.00000001")
    assert h.average_cost == D("99999999999999999999.00000000")
    assert h.current_value == D("10000.00")
    assert h.unrealized_pl == D("-999999990000.00")
    assert h.allocation_percent == D("100.00")


def test_real_partial_sale_can_leave_positive_quantity_with_zero_basis():
    basis = cost_basis_after(
        side="sell",
        held_before=D("2"),
        cost_basis=D("0.01"),
        quantity=D("1.5"),
        cash_delta=D("1.00"),
    )
    assert basis == D("0.00")
    p = calculate_portfolio(D("1"), D("1"), [position("0.5", str(basis), "2")])
    h = p.holdings[0]
    assert h.quantity == D("0.5")
    assert h.average_cost == D("0.00000000")
    assert h.current_value == h.unrealized_pl == D("1.00")
    assert h.unrealized_pl_percent is None


def test_rounded_zero_value_is_still_a_real_allocation_and_zero_cash_is_known():
    p = calculate_portfolio(D("0"), D("0"), [position("0.00000001", "0", "0.00000001")])
    assert p.total_value == D("0.00")
    assert p.holdings[0].current_value == D("0.00")
    assert p.cash_allocation_percent == D("0.00")
    assert p.holdings[0].allocation_percent == D("100.00")
    assert p.holdings[0].unrealized_pl_percent is p.total_pl_percent is None
    zero = calculate_portfolio(D("0"), D("1"), [])
    assert zero.total_value == D("0.00")
    assert zero.total_pl == D("-1.00")
    assert zero.total_pl_percent == D("-100.00")
    assert zero.cash_allocation_percent is None


def test_known_subtotal_and_class_values_are_explicit_when_incomplete():
    p = calculate_portfolio(
        D("5"), D("10"), [position("1", "2", "3"), position("1", "2", None, "ETH")]
    )
    assert p.known_value == D("8.00")
    assert p.unvalued_holding_count == 1
    assert p.class_values.cash == 5 and p.class_values.crypto is None and p.class_values.stocks == 0
    assert (
        p.class_allocation_percent.cash
        is p.class_allocation_percent.crypto
        is p.class_allocation_percent.stocks
        is None
    )
    assert p.total_value is None and all(h.allocation_percent is None for h in p.holdings)


def test_mixed_classes_stable_symbols_exact_mid_and_unsafe_unit_costs():
    from dataclasses import replace

    stock = replace(
        position("2", "204", "101", "AAPL"),
        asset_class="stock",
        coin_id="20",
        provider_asset_id="asset-aapl",
    )
    crypto = replace(position("1", "49", "50", "BTC"), coin_id="1")
    p = calculate_portfolio(D(100), D(10000), [crypto, stock])
    assert [h.symbol for h in p.holdings] == ["AAPL", "BTC"]
    assert p.known_value == p.total_value == 352 and p.unvalued_holding_count == 0
    assert (p.class_values.cash, p.class_values.stocks, p.class_values.crypto) == (100, 202, 50)
    assert p.class_allocation_percent.stocks == D("57.39")
    assert p.holdings[0].average_cost == 102 and p.holdings[0].unrealized_pl == -2
    incomplete = calculate_portfolio(
        D(100), D(10000), [crypto, replace(stock, mid=None, units_safe=False)]
    )
    assert incomplete.known_value == 150 and incomplete.class_values.stocks is None
    assert incomplete.class_values.crypto == 50 and incomplete.holdings[0].average_cost is None
    assert incomplete.holdings[0].cost_basis == 204 and incomplete.holdings[1].unrealized_pl == 1
    assert incomplete.total_value is incomplete.total_pl is incomplete.total_pl_percent is None
    assert all(h.allocation_percent is None for h in incomplete.holdings)
    assert (
        incomplete.class_allocation_percent.cash
        is incomplete.class_allocation_percent.stocks
        is incomplete.class_allocation_percent.crypto
        is None
    )
    exact = calculate_portfolio(
        D(0), D(1), [replace(stock, quantity=D("100000000000"), mid=D("1.000000005"))]
    )
    assert exact.total_value == D("100000000500.00")


def test_class_values_sum_raw_positions_and_dividend_cash_only_once():
    from dataclasses import replace

    positions = [
        replace(position("1", "0.01", "0.014", "AAPL"), asset_class="stock", coin_id="2"),
        replace(position("1", "0.01", "0.014", "MSFT"), asset_class="stock", coin_id="3"),
    ]
    p = calculate_portfolio(D("0.01"), D("0.02"), positions)
    assert p.class_values.stocks == D("0.03") and p.known_value == D("0.04")
    # A future dividend is already credited in Account.cash; the calculator
    # takes no entitlement/payment input that could add it again.
    before = calculate_portfolio(D(100), D(10000), positions)
    after = calculate_portfolio(D("100.50"), D(10000), positions)
    assert after.known_value - before.known_value == D("0.50")
    assert after.total_pl - before.total_pl == D("0.50")
    tied = [replace(positions[0], coin_id="10"), replace(positions[0], coin_id="2")]
    assert [h.coin_id for h in calculate_portfolio(D(0), D(0), tied).holdings] == ["2", "10"]


def test_large_mixed_aggregates_keep_64_digit_precision_and_nullable_zero_denominator():
    from dataclasses import replace

    with localcontext() as context:
        context.prec = 5
        positions = [
            replace(
                position("999999999999", "0.00000001", "999999999999.999999995", f"S{i:02d}"),
                asset_class="stock",
                coin_id=str(i + 1),
            )
            for i in range(35)
        ]
        p = calculate_portfolio(D("999999999999.99"), D("0.00000001"), positions)
    assert p.total_value == D("34999999999965999999824999.99")
    assert p.total_pl_percent is not None and p.total_pl_percent > D("1e35")
    zero = calculate_portfolio(D(0), D(0), [])
    assert zero.class_values.stocks == zero.class_values.crypto == 0
    assert (
        zero.class_allocation_percent.cash
        is zero.class_allocation_percent.stocks
        is zero.class_allocation_percent.crypto
        is None
    )


def test_uncertain_units_cannot_keep_a_supplied_price_or_timestamp():
    from dataclasses import replace

    unsafe = replace(
        position("2", "204", "101", "AAPL"), asset_class="stock", coin_id="20", units_safe=False
    )
    p = calculate_portfolio(D(9796), D(10000), [unsafe])
    assert p.total_value is None and p.known_value == 9796
    assert p.holdings[0].mid is p.holdings[0].as_of is p.holdings[0].average_cost is None
    assert p.holdings[0].cost_basis == 204 and p.class_values.stocks is None


def test_due_principal_replaces_face_mark_and_detached_coupon_counts_once():
    from dataclasses import replace

    from app.services.portfolio_math import PendingBondCash

    bond = replace(
        position("2000", "1918.15", "1", "NT"),
        asset_class="bond",
        coin_id="21",
    )
    due = date(2030, 11, 19)
    coupon = PendingBondCash("northern-2030", "Northern Trust", "coupon", due, D("41.50"))
    par = PendingBondCash("northern-2030", "Northern Trust", "principal", due, D("2000.00"), True)

    value = calculate_portfolio(D(8000), D(10000), [bond], pending_bond_cash=(coupon, par))
    assert value.total_value == value.known_value == D("10041.50")
    assert value.class_values.bonds == D("2041.50")
    assert value.class_allocation_percent.bonds == D("20.33")
    assert value.holdings[0].current_value == D("2000.00")
    assert value.holdings[0].average_cost == D("0.95907500")
    assert value.pending_bond_cash == (coupon, par)

    absent = calculate_portfolio(
        D(8000),
        D(10000),
        [replace(bond, mid=None, as_of=None)],
        pending_bond_cash=(coupon,),
    )
    assert absent.known_value == D("8041.50")
    assert absent.total_value is absent.class_values.bonds is None
    assert absent.unvalued_holding_count == absent.unvalued_bond_count == 1
