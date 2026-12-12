"""Strict full-tuple cursor and exact event wire contracts."""

import base64
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.event_history import (
    BondEventHistoryFilters,
    EventHistoryFilters,
    EventHistoryItem,
    EventHistoryPage,
    MetalEventHistoryFilters,
)
from app.services import history
from app.services.event_history import (
    EventHistoryCursor,
    InvalidCursor,
    decode_cursor,
    encode_cursor,
)


def test_mixed_cursor_roundtrip_preserves_all_order_columns():
    value = EventHistoryCursor(
        datetime(2026, 11, 12, 15, 1, 2, 123456, UTC), 4, 9223372036854775807, portfolio_id=1
    )
    assert decode_cursor(encode_cursor(value), expected_portfolio_id=1) == value


@pytest.mark.parametrize("portfolio_id", [True, "1", None])
def test_mixed_encoder_cannot_coerce_a_portfolio_identity(portfolio_id):
    with pytest.raises(InvalidCursor):
        encode_cursor(EventHistoryCursor(datetime(2026, 11, 12, tzinfo=UTC), 4, 1, portfolio_id))


STAMP = "2026-11-12T15:01:02.123456Z"
VALID = {
    "v": 3,
    "portfolio_id": "1",
    "recorded_at": STAMP,
    "kind_rank": 4,
    "source_id": "9223372036854775807",
}


def token(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_default_filters_keep_the_existing_v3_bytes():
    boundary = EventHistoryCursor(datetime.fromisoformat(STAMP), 4, int(VALID["source_id"]), 1)
    assert encode_cursor(boundary) == token(VALID)
    assert decode_cursor(token(VALID), expected_portfolio_id=1) == boundary


@pytest.mark.parametrize(
    "filters",
    [
        EventHistoryFilters(activity="buy"),
        EventHistoryFilters(asset="crypto"),
        EventHistoryFilters(activity="dividend", asset="stock"),
    ],
)
def test_filtered_v4_roundtrip_carries_both_query_filters(filters):
    boundary = EventHistoryCursor(
        datetime.fromisoformat(STAMP), 4, int(VALID["source_id"]), 1, filters
    )
    encoded = encode_cursor(boundary)
    assert encoded == token({**VALID, "v": 4, "activity": filters.activity, "asset": filters.asset})
    assert decode_cursor(encoded, expected_portfolio_id=1, expected_filters=filters) == boundary
    with pytest.raises(InvalidCursor):
        decode_cursor(encoded, expected_portfolio_id=2, expected_filters=filters)
    with pytest.raises(InvalidCursor):
        decode_cursor(encoded, expected_portfolio_id=1)
    with pytest.raises(InvalidCursor):
        decode_cursor(token(VALID), expected_portfolio_id=1, expected_filters=filters)


@pytest.mark.parametrize(
    "changes",
    [
        {"v": 3},
        {"activity": "sell"},
        {"asset": "stock"},
        {"activity": "all", "asset": "all"},
        {"asset": "fund"},
        {"activity": " BUY "},
    ],
)
def test_filtered_cursor_refuses_different_or_unrecognized_scope(changes):
    cursor = token({**VALID, "v": 4, "activity": "buy", "asset": "crypto", **changes})
    with pytest.raises(InvalidCursor):
        decode_cursor(
            cursor,
            expected_portfolio_id=1,
            expected_filters=EventHistoryFilters(activity="buy", asset="crypto"),
        )


@pytest.mark.parametrize(
    "values",
    [{"activity": "BUY"}, {"asset": ""}, {"asset": 1}, {"activity": None}, {"other": "all"}],
)
def test_filters_accept_only_exact_contract_tokens(values):
    with pytest.raises(ValidationError):
        EventHistoryFilters.model_validate(values)


@pytest.mark.parametrize(
    "value",
    [
        None,
        1,
        "",
        "x" * 513,
        "!",
        "e30=",
        "e31",
        "a",
        token(b"\xff"),
        token(b"{"),
        token([]),
        token(None),
        token({}),
        token(b'"text"'),
        token(json.dumps(VALID).encode()),
        token({**VALID, "other": 1}),
        token(
            b'{"v":3,"v":3,"portfolio_id":"1","recorded_at":"2026-11-12T15:01:02.123456Z","kind_rank":4,"source_id":"1"}'
        ),
        *[token({**VALID, "v": v}) for v in (True, 1, 2, "3", 3.0, None)],
        *[
            token({**VALID, "portfolio_id": v})
            for v in (None, True, 1, "0", "01", "2", "9223372036854775808")
        ],
        *[
            token({**VALID, "recorded_at": v})
            for v in (
                None,
                1,
                "bad",
                "2026-02-30T15:01:02.123456Z",
                STAMP[:-1],
                "2026-11-12T15:01:02Z",
                "2026-11-12T15:01:02.123456+00:00",
            )
        ],
        *[token({**VALID, "kind_rank": v}) for v in (None, True, "4", 4.0, 0, 5)],
        *[
            token({**VALID, "source_id": v})
            for v in (None, True, 1, "0", "-1", "01", "+1", "1e2", "1.0", "9223372036854775808")
        ],
        history.encode_cursor(
            history.HistoryCursor(datetime(2026, 11, 12, tzinfo=UTC), 1, portfolio_id=1)
        ),
    ],
)
def test_mixed_cursor_rejects_malformed_or_legacy(value):
    with pytest.raises(InvalidCursor):
        decode_cursor(value, expected_portfolio_id=1)


@pytest.mark.parametrize("rank", [1, 2, 3, 4])
def test_cursor_all_ranks_timezone_and_legacy_unchanged(rank):
    dt = datetime(2026, 11, 12, 18, 1, 2, 123456, timezone(timedelta(hours=3)))
    value = EventHistoryCursor(dt, rank, 1, portfolio_id=1)
    assert decode_cursor(encode_cursor(value), expected_portfolio_id=1) == value
    legacy = history.HistoryCursor(dt, 1, portfolio_id=1)
    assert history.decode_cursor(history.encode_cursor(legacy), expected_portfolio_id=1) == legacy
    with pytest.raises(history.InvalidCursor):
        history.decode_cursor(encode_cursor(value), expected_portfolio_id=1)


@pytest.mark.parametrize(
    "stamp,rank,identifier",
    [
        (datetime(2026, 11, 12), 4, 1),
        (datetime(2026, 11, 12, tzinfo=UTC), 4, True),
        (datetime(2026, 11, 12, tzinfo=UTC), 0, 1),
        (datetime(2026, 11, 12, tzinfo=UTC), 4, 0),
    ],
)
def test_mixed_encoder_rejects_invalid_tuple(stamp, rank, identifier):
    with pytest.raises(InvalidCursor):
        encode_cursor(EventHistoryCursor(stamp, rank, identifier, portfolio_id=1))


@pytest.mark.parametrize(
    "rank,activity,asset",
    [
        (5, "all", "all"),
        (5, "buy", "bond"),
        (5, "sell", "all"),
        (6, "coupon", "all"),
        (7, "principal", "bond"),
        (7, "all", "bond"),
    ],
)
def test_bond_cursor_ranks_keep_the_explicit_filter_and_portfolio(rank, activity, asset):
    filters = BondEventHistoryFilters(activity=activity, asset=asset)
    boundary = EventHistoryCursor(datetime.fromisoformat(STAMP), rank, 9, 1, filters)
    encoded = encode_cursor(boundary, include_bonds=True)
    expected = {**VALID, "v": 5, "source_id": "9", "kind_rank": rank}
    if filters.filtered:
        expected.update(activity=activity, asset=asset)
    assert encoded == token(expected)
    assert (
        decode_cursor(
            encoded, expected_portfolio_id=1, expected_filters=filters, include_bonds=True
        )
        == boundary
    )
    with pytest.raises(InvalidCursor):
        decode_cursor(encoded, expected_portfolio_id=1, expected_filters=filters)
    with pytest.raises(InvalidCursor):
        decode_cursor(
            encoded, expected_portfolio_id=2, expected_filters=filters, include_bonds=True
        )
    with pytest.raises(InvalidCursor):
        decode_cursor(
            token({**expected, "v": 4 if filters.filtered else 3}),
            expected_portfolio_id=1,
            expected_filters=filters,
            include_bonds=True,
        )


@pytest.mark.parametrize(
    "rank,activity,asset",
    [
        (4, "all", "bond"),
        (3, "coupon", "all"),
        (5, "dividend", "bond"),
        (5, "all", "stock"),
        (6, "principal", "all"),
        (6, "coupon", "crypto"),
        (7, "buy", "bond"),
        (8, "all", "all"),
    ],
)
def test_bond_cursor_rejects_a_rank_outside_its_lane(rank, activity, asset):
    filters = BondEventHistoryFilters(activity=activity, asset=asset)
    with pytest.raises(InvalidCursor):
        encode_cursor(
            EventHistoryCursor(datetime.fromisoformat(STAMP), rank, 9, 1, filters),
            include_bonds=True,
        )


@pytest.mark.parametrize("activity", ["all", "buy", "sell"])
@pytest.mark.parametrize("asset", ["all", "metal"])
def test_metal_cursor_keeps_its_rank_version_and_exact_scope(activity, asset):
    filters = MetalEventHistoryFilters(activity=activity, asset=asset)
    boundary = EventHistoryCursor(datetime.fromisoformat(STAMP), 8, 9, 1, filters)
    expected = {**VALID, "v": 6, "kind_rank": 8, "source_id": "9"}
    if filters.filtered:
        expected.update(activity=activity, asset=asset)
    encoded = encode_cursor(boundary, include_bonds=True, include_metals=True)
    assert encoded == token(expected)
    assert (
        decode_cursor(
            encoded, expected_portfolio_id=1, expected_filters=filters, include_metals=True
        )
        == boundary
    )
    with pytest.raises(InvalidCursor):
        decode_cursor(encoded, expected_portfolio_id=1, expected_filters=filters)
    with pytest.raises(InvalidCursor):
        decode_cursor(
            encoded, expected_portfolio_id=2, expected_filters=filters, include_metals=True
        )
    with pytest.raises(InvalidCursor):
        decode_cursor(
            encoded,
            expected_portfolio_id=1,
            expected_filters=MetalEventHistoryFilters(asset="bond"),
            include_bonds=True,
            include_metals=True,
        )
    with pytest.raises(InvalidCursor):
        decode_cursor(
            token({**expected, "v": 5}),
            expected_portfolio_id=1,
            expected_filters=filters,
            include_metals=True,
        )


@pytest.mark.parametrize(
    "rank,activity,asset",
    [
        (4, "buy", "metal"),
        (5, "all", "metal"),
        (8, "dividend", "metal"),
        (8, "split", "all"),
        (8, "coupon", "all"),
        (8, "buy", "stock"),
    ],
)
def test_metal_admission_never_repurposes_an_old_rank_or_filter(rank, activity, asset):
    filters = MetalEventHistoryFilters(activity=activity, asset=asset)
    with pytest.raises(InvalidCursor):
        encode_cursor(
            EventHistoryCursor(datetime.fromisoformat(STAMP), rank, 9, 1, filters),
            include_bonds=True,
            include_metals=True,
        )


@pytest.mark.parametrize(
    "version,rank,filters",
    [
        (3, 4, MetalEventHistoryFilters()),
        (4, 4, MetalEventHistoryFilters(activity="buy", asset="crypto")),
        (5, 5, MetalEventHistoryFilters()),
        (5, 6, MetalEventHistoryFilters(activity="coupon", asset="bond")),
        (5, 7, MetalEventHistoryFilters(activity="principal")),
    ],
)
def test_admitting_metal_keeps_existing_cursor_bytes(version, rank, filters):
    boundary = EventHistoryCursor(datetime.fromisoformat(STAMP), rank, 9, 1, filters)
    expected = {**VALID, "v": version, "kind_rank": rank, "source_id": "9"}
    if filters.filtered:
        expected.update(activity=filters.activity, asset=filters.asset)
    encoded = encode_cursor(boundary, include_bonds=True, include_metals=True)
    assert encoded == token(expected)
    assert (
        decode_cursor(
            encoded,
            expected_portfolio_id=1,
            expected_filters=filters,
            include_bonds=True,
            include_metals=True,
        )
        == boundary
    )


METAL_TRADE = dict(
    kind="metal_trade",
    id="metal_trade:1",
    recorded_at=STAMP,
    symbol="XAU",
    name="Gold",
    cash_delta="-4.00",
    asset_type="metal",
    side="buy",
    quantity="0.001",
    filled_at=STAMP,
    mark={
        "quote_id": "1",
        "price": "4000.00000",
        "price_date": "2026-11-11",
        "observed_at": "2026-11-11T00:00:00Z",
        "published_at": "2026-11-12T02:00:00Z",
        "source": "worldspotrate",
        "mode": "daily_reference",
        "basis": "utc_daily_composite_close",
    },
)


def test_metal_history_wire_matches_the_original_mark_and_execution():
    event = TypeAdapter(EventHistoryItem).validate_python(METAL_TRADE)
    assert event.model_dump(mode="json") == METAL_TRADE


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": "BTC"},
        {"name": "Silver"},
        {"quantity": "0.000"},
        {"quantity": "0.0010"},
        {"cash_delta": "4.00"},
        {"cash_delta": "-4.01"},
        {"cash_delta": "-4.0"},
        {"filled_at": "2026-11-12T15:00:02.123456Z"},
        {"mark": {**METAL_TRADE["mark"], "price": "0"}},
        {"mark": {**METAL_TRADE["mark"], "quote_id": "0"}},
        {"mark": {**METAL_TRADE["mark"], "price_date": "2026-11-10"}},
        {"mark": {**METAL_TRADE["mark"], "observed_at": "2026-11-11T00:00:00"}},
        {"mark": {**METAL_TRADE["mark"], "published_at": "2026-11-13T02:00:00Z"}},
    ],
)
def test_metal_history_wire_rejects_inconsistent_retained_facts(changes):
    with pytest.raises(ValidationError):
        TypeAdapter(EventHistoryItem).validate_python({**METAL_TRADE, **changes})


TERMS = dict(
    eligible_quantity="2",
    rate=".5",
    cutoff=STAMP,
    ex_date="2026-11-01",
    record_date=None,
    payable_date="2026-11-12",
)
TERMS["rate"] = "0.5"
BASE = dict(
    recorded_at=STAMP, symbol="AAPL", name="Saved Apple", cash_delta="0.00", asset_type="stock"
)
DIVIDEND = dict(
    BASE,
    kind="dividend",
    id="dividend:1",
    payment_reference="dividend:1",
    credited_amount="1.00",
    credited_at=STAMP,
    **TERMS,
)
DIVIDEND["cash_delta"] = "1.00"
TRADE = dict(
    BASE,
    kind="trade",
    id="trade:1",
    side="buy",
    quantity="2",
    exec_price="10.1",
    fee="0",
    filled_at=STAMP,
    source="alpaca",
    feed="iex",
    quote_at=STAMP,
)
TRADE["cash_delta"] = "-20.20"
SPLIT = dict(
    BASE,
    kind="split",
    id="split:1",
    ratio_new="3",
    ratio_old="2",
    quantity_before="2",
    quantity_after="3",
    cost_basis_before="20.20",
    cost_basis_after="20.20",
    effective_at=STAMP,
)
CORRECTION = dict(
    BASE,
    kind="dividend_correction",
    id="dividend_correction:1",
    payment_reference="dividend:1",
    decision_reference="dividend_correction:1",
    outcome="applied",
    reason="target_applied",
    desired_total="1.50",
    cumulative_applied_before="1.00",
    proposed_delta="0.50",
    applied_delta="0.50",
    terms=dict(TERMS, rate="0.75"),
    original=DIVIDEND,
)
CORRECTION["cash_delta"] = "0.50"
ADAPTER = TypeAdapter(EventHistoryItem)

BOND_BASE = dict(
    recorded_at=STAMP,
    effective_on="2026-11-12",
    symbol="BONDNTRS1",
    name="Example issuer",
    asset_type="bond",
    issue_key="example-bond",
    face="2000.00000000",
)
BOND_PRICE = dict(
    price_kind="modeled",
    model_version="corporate_hqm_spot_v1",
    source_id="treasury_hqm_eom",
    source_version="reviewed-v1",
    observed_on="2026-11-10",
    clean_per_100="98.4999999999999999999999999999",
    accrued_per_100="0.0000000000000000000000000001",
    dirty_per_100="98.50",
)
BOND_TRADE = dict(
    BOND_BASE,
    kind="bond_trade",
    id="bond_trade:12",
    cash_delta="-1970.00",
    side="buy",
    filled_at=STAMP,
    price=BOND_PRICE,
)
BOND_COUPON = dict(
    BOND_BASE, kind="coupon", id="coupon:12", coupon_percent="4.150", cash_delta="41.50"
)
BOND_PRINCIPAL = dict(
    BOND_BASE, kind="principal", id="principal:13", retired_cost_basis="1970.00", cash_delta="2000"
)


@pytest.mark.parametrize(
    "item",
    [
        TRADE,
        DIVIDEND,
        SPLIT,
        CORRECTION,
        BOND_TRADE,
        dict(BOND_TRADE, side="sell", cash_delta="1970.00"),
        BOND_COUPON,
        BOND_PRINCIPAL,
        dict(TRADE, asset_type="crypto", source=None, feed=None, quote_at=None, quantity="0.01"),
        dict(TRADE, side="sell", cash_delta="0"),
        dict(
            CORRECTION,
            outcome="held_uncertain",
            reason="terms_unverified",
            desired_total=None,
            proposed_delta=None,
            terms=None,
            applied_delta="0",
            cash_delta="0",
        ),
        dict(
            CORRECTION,
            outcome="held_unaffordable",
            reason="insufficient_cash",
            desired_total="0.50",
            proposed_delta="-0.50",
            applied_delta="0",
            cash_delta="0",
            terms=dict(TERMS, rate="0.25"),
        ),
        dict(
            CORRECTION,
            outcome="verified_no_change",
            reason="target_unchanged",
            desired_total="1.00",
            proposed_delta="0",
            applied_delta="0",
            cash_delta="0",
            terms=TERMS,
        ),
    ],
)
def test_exact_event_schema_accepts_every_kind_outcome(item):
    assert ADAPTER.validate_python(item).model_dump(mode="json") == item
    page = EventHistoryPage(items=[ADAPTER.validate_python(item)], next_cursor=None)
    assert page.model_dump(mode="json")["items"] == [item]


@pytest.mark.parametrize(
    "item,changes",
    [
        *[
            (DIVIDEND, {"rate": v})
            for v in (
                1,
                "NaN",
                "Infinity",
                "1e2",
                "+1",
                "01",
                "-0",
                "0.123456789",
                "1000000000000",
                "-1",
            )
        ],
        (DIVIDEND, {"rate": "0.001"}),
        (DIVIDEND, {"eligible_quantity": "1.5"}),
        (DIVIDEND, {"cash_delta": "0.001"}),
        (DIVIDEND, {"name": " "}),
        (DIVIDEND, {"name": "evil\nname"}),
        (DIVIDEND, {"id": "dividend:01"}),
        (DIVIDEND, {"id": "dividend:9223372036854775808"}),
        (DIVIDEND, {"ex_date": "2026-02-30"}),
        (DIVIDEND, {"ex_date": "20261101"}),
        (DIVIDEND, {"recorded_at": STAMP[:-1]}),
        (DIVIDEND, {"recorded_at": "2026-02-30T00:00:00.000000Z"}),
        (DIVIDEND, {"payment_reference": "dividend:2"}),
        (DIVIDEND, {"cash_delta": "2"}),
        (DIVIDEND, {"credited_at": "2026-11-13T00:00:00.000000Z"}),
        (DIVIDEND, {"extra": True}),
        (TRADE, {"quantity": "0"}),
        (TRADE, {"exec_price": "0"}),
        (TRADE, {"filled_at": "2026-11-13T00:00:00.000000Z"}),
        (TRADE, {"cash_delta": "0"}),
        (TRADE, {"side": "sell", "cash_delta": "-1"}),
        (TRADE, {"quantity": "1.5"}),
        (TRADE, {"source": None}),
        (TRADE, {"feed": None}),
        (TRADE, {"quote_at": None}),
        (TRADE, {"quote_at": "2026-11-13T00:00:00.000000Z"}),
        (TRADE, {"fee": "1"}),
        (TRADE, {"asset_type": "crypto"}),
        (TRADE, {"asset_type": "crypto", "source": None}),
        (TRADE, {"asset_type": "crypto", "source": None, "feed": None}),
        (BOND_TRADE, {"issue_key": "Example Bond"}),
        (BOND_TRADE, {"issue_key": "a" * 64}),
        (BOND_TRADE, {"face": "0"}),
        (BOND_TRADE, {"face": "1.5"}),
        (BOND_TRADE, {"filled_at": "2026-11-12T15:02:00.000000Z"}),
        (BOND_TRADE, {"effective_on": "2026-11-11"}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, observed_on="2026-11-13")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, clean_per_100="0")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, dirty_per_100="0")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, dirty_per_100="98.51")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, clean_per_100="9e1")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, accrued_per_100="-0.01")}),
        (BOND_TRADE, {"price": dict(BOND_PRICE, model_version="unknown")}),
        (
            BOND_TRADE,
            {
                "price": dict(
                    BOND_PRICE, clean_per_100="0.0001", accrued_per_100="0", dirty_per_100="0.0001"
                )
            },
        ),
        (BOND_TRADE, {"side": "sell"}),
        (BOND_TRADE, {"cash_delta": "-1969.99"}),
        (BOND_TRADE, {"catalog_id": "1"}),
        (BOND_COUPON, {"coupon_percent": "0"}),
        (BOND_COUPON, {"coupon_percent": "100"}),
        (BOND_COUPON, {"coupon_percent": "0.000001", "cash_delta": "0"}),
        (BOND_COUPON, {"cash_delta": "41.49"}),
        (BOND_COUPON, {"effective_on": "2026-11-13"}),
        (BOND_COUPON, {"effective_on": "2026-02-30"}),
        (BOND_PRINCIPAL, {"cash_delta": "1999"}),
        (BOND_PRINCIPAL, {"retired_cost_basis": "-1"}),
        (SPLIT, {"ratio_old": "0"}),
        (SPLIT, {"ratio_new": "2"}),
        (SPLIT, {"quantity_before": "0"}),
        (SPLIT, {"quantity_after": "4"}),
        (SPLIT, {"cash_delta": "1"}),
        (SPLIT, {"cost_basis_after": "1"}),
        (SPLIT, {"effective_at": "2026-11-13T00:00:00.000000Z"}),
        (CORRECTION, {"payment_reference": "dividend:2"}),
        (CORRECTION, {"decision_reference": "dividend_correction:2"}),
        (CORRECTION, {"recorded_at": "2026-11-11T00:00:00.000000Z"}),
        (CORRECTION, {"reason": "target_unchanged"}),
        (CORRECTION, {"cash_delta": "1"}),
        (CORRECTION, {"outcome": "held_uncertain", "reason": "terms_unverified"}),
        (CORRECTION, {"desired_total": None}),
        (CORRECTION, {"proposed_delta": None}),
        (CORRECTION, {"terms": None}),
        (CORRECTION, {"desired_total": "2"}),
        (CORRECTION, {"proposed_delta": "0"}),
        (CORRECTION, {"applied_delta": "0", "cash_delta": "0"}),
        (CORRECTION, {"applied_delta": "1", "cash_delta": "1"}),
        (CORRECTION, {"outcome": "held_unaffordable", "reason": "insufficient_cash"}),
        (
            CORRECTION,
            {
                "outcome": "held_unaffordable",
                "reason": "insufficient_cash",
                "applied_delta": "0",
                "cash_delta": "0",
            },
        ),
        (
            CORRECTION,
            {
                "outcome": "verified_no_change",
                "reason": "target_unchanged",
                "applied_delta": "0",
                "cash_delta": "0",
            },
        ),
    ],
)
def test_exact_event_schema_rejects_malformed_values(item, changes):
    with pytest.raises(ValidationError):
        ADAPTER.validate_python({**item, **changes})
