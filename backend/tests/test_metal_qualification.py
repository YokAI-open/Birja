"""Deterministic fixtures for the Metal Phase 32 pricing and eligibility rules."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, localcontext

import pytest

from app.services.accounts import STARTING_CASH
from app.services.metal_qualification import (
    REQUIRED_RECEIPT_FIELDS,
    REQUIRED_USES,
    DailyPolicy,
    IntradayPolicy,
    MetalObservation,
    MetalRefused,
    QuoteIdentity,
    UsageReview,
    minimum_cash,
    normalize_quote,
    qualify_observation,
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


@pytest.fixture
def review() -> UsageReview:
    return UsageReview(
        identity=IDENTITY,
        terms_url="https://example.test/terms",
        revision="synthetic-review-v1",
        reviewed_at=OBSERVED - timedelta(days=1),
        valid_until=OBSERVED + timedelta(days=8),
        purposes=REQUIRED_USES,
        attribution="Synthetic source",
        receipt_fields=REQUIRED_RECEIPT_FIELDS,
        retention_conditions="Synthetic license permits minimal receipt and private backups.",
        retirement_terms="Synthetic license permits replay of previously made receipts.",
    )


@pytest.fixture
def intraday() -> IntradayPolicy:
    return IntradayPolicy(identity=IDENTITY, clock_reference="https://example.test/clock")


@pytest.mark.parametrize("seconds", [0, 900])
def test_qualify_intraday_source_age_including_both_boundaries(
    observation: MetalObservation, review: UsageReview, intraday: IntradayPolicy, seconds: int
) -> None:
    as_of = OBSERVED + timedelta(seconds=seconds)
    result = qualify_observation(
        replace(observation, retrieved_at=as_of, computed_at=as_of),
        review,
        intraday,
        as_of=as_of,
        starting_cash=STARTING_CASH,
    )
    assert result.age == timedelta(seconds=seconds)
    assert result.quote.observation.observed_at == OBSERVED
    assert result.clock_basis == "source"
    assert result.minimum.buy_cash == Decimal("4.01")


def test_stale_reread_at_fractional_second_over_900_is_refused(
    observation: MetalObservation, review: UsageReview, intraday: IntradayPolicy
) -> None:
    as_of = OBSERVED + timedelta(seconds=900, microseconds=1)
    with pytest.raises(MetalRefused, match="intraday_expired"):
        qualify_observation(
            replace(observation, retrieved_at=as_of, computed_at=as_of),
            review,
            intraday,
            as_of=as_of,
            starting_cash=STARTING_CASH,
        )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"observed_at": OBSERVED + timedelta(microseconds=1)}, "invalid_observation_clock"),
        ({"retrieved_at": OBSERVED + timedelta(microseconds=1)}, "invalid_observation_clock"),
        ({"computed_at": OBSERVED + timedelta(microseconds=1)}, "invalid_observation_clock"),
        ({"computed_at": OBSERVED - timedelta(microseconds=1)}, "invalid_observation_clock"),
        ({"observed_at": OBSERVED.replace(tzinfo=None)}, "invalid_observation_clock"),
        (
            {"observed_at": OBSERVED.astimezone(timezone(timedelta(hours=1)))},
            "invalid_observation_clock",
        ),
        ({"stale": True}, "source_marked_stale"),
        ({"clock_basis": "bundle"}, "unverified_clock_basis"),
        ({"clock_basis": "http"}, "unverified_clock_basis"),
        ({"clock_basis": "computed"}, "unverified_clock_basis"),
        ({"price_date": OBSERVED.date(), "final": True}, "observation_mode_mismatch"),
    ],
)
def test_qualify_refuses_bad_intraday_clock(
    observation: MetalObservation,
    review: UsageReview,
    intraday: IntradayPolicy,
    changes: dict[str, object],
    reason: str,
) -> None:
    with pytest.raises(MetalRefused, match=reason):
        qualify_observation(
            replace(observation, **changes),
            review,
            intraday,
            as_of=OBSERVED,
            starting_cash=STARTING_CASH,
        )


def test_qualify_allows_only_a_bundle_clock_covered_by_policy_evidence(
    observation: MetalObservation, review: UsageReview, intraday: IntradayPolicy
) -> None:
    bundle = replace(observation, clock_basis="bundle")
    policy = replace(intraday, clock_basis="bundle", clock_reference="https://example.test/bundle")
    result = qualify_observation(
        bundle, review, policy, as_of=OBSERVED, starting_cash=STARTING_CASH
    )
    assert result.clock_basis == "bundle"
    with pytest.raises(MetalRefused, match="invalid_intraday_policy"):
        qualify_observation(
            bundle,
            review,
            replace(policy, clock_reference=""),
            as_of=OBSERVED,
            starting_cash=STARTING_CASH,
        )


@pytest.mark.parametrize("stricter_bound", ["policy", "review"])
def test_qualify_enforces_the_stricter_intraday_limit(
    observation: MetalObservation,
    review: UsageReview,
    intraday: IntradayPolicy,
    stricter_bound: str,
) -> None:
    if stricter_bound == "policy":
        intraday = replace(intraday, max_age_seconds=60)
    else:
        review = replace(review, max_intraday_age_seconds=60)
    with pytest.raises(MetalRefused, match="intraday_expired"):
        qualify_observation(
            observation,
            review,
            intraday,
            as_of=OBSERVED + timedelta(seconds=61),
            starting_cash=STARTING_CASH,
        )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"identity": replace(IDENTITY, endpoint="https://example.test/other")}, "review_mismatch"),
        ({"identity": replace(IDENTITY, tier="paid")}, "review_mismatch"),
        ({"identity": replace(IDENTITY, basis="other-basis")}, "review_mismatch"),
        ({"identity": replace(IDENTITY, symbol="XAG")}, "review_mismatch"),
        ({"direction": "unit_per_currency"}, "review_mismatch"),
        ({"valid_until": OBSERVED}, "review_expired"),
        ({"reviewed_at": OBSERVED + timedelta(seconds=1)}, "review_expired"),
        ({"revision": " "}, "incomplete_review"),
        ({"terms_url": "http://example.test/terms"}, "incomplete_review"),
        ({"retirement_terms": ""}, "incomplete_review"),
        ({"purposes": REQUIRED_USES - {"encrypted_backup_restore"}}, "review_usage_incomplete"),
        ({"receipt_fields": REQUIRED_RECEIPT_FIELDS - {"observed_at"}}, "review_usage_incomplete"),
    ],
)
def test_qualify_requires_matching_complete_current_usage_review(
    observation: MetalObservation,
    review: UsageReview,
    intraday: IntradayPolicy,
    changes: dict[str, object],
    reason: str,
) -> None:
    with pytest.raises(MetalRefused, match=reason):
        qualify_observation(
            observation,
            replace(review, **changes),
            intraday,
            as_of=OBSERVED,
            starting_cash=STARTING_CASH,
        )


DAILY_IDENTITY = replace(
    IDENTITY, endpoint="https://example.test/daily", mode="daily", price_kind="daily_reference"
)
FRIDAY = date(2026, 12, 11)
FRIDAY_CLOSE = datetime(2026, 12, 11, 20, tzinfo=UTC)
FRIDAY_PUBLISHED = FRIDAY_CLOSE + timedelta(minutes=5)
NEXT_PUBLICATION = datetime(2026, 12, 14, 20, 5, tzinfo=UTC)
WEEKEND = datetime(2026, 12, 13, 13, tzinfo=UTC)


@pytest.fixture
def daily_observation(observation: MetalObservation) -> MetalObservation:
    return replace(
        observation,
        identity=DAILY_IDENTITY,
        clock_basis="daily_publication",
        observed_at=FRIDAY_CLOSE,
        retrieved_at=FRIDAY_PUBLISHED,
        published_at=FRIDAY_PUBLISHED,
        price_date=FRIDAY,
        final=True,
        bid=None,
        ask=None,
        reference=Decimal("4000"),
    )


@pytest.fixture
def daily_policy() -> DailyPolicy:
    return DailyPolicy(
        identity=DAILY_IDENTITY,
        price_date=FRIDAY,
        publication_zone="America/New_York",
        publication_reference="https://example.test/daily-schedule",
        next_publication_at=NEXT_PUBLICATION,
        grace_seconds=900,
        max_age_seconds=4 * 24 * 3600,
    )


@pytest.fixture
def daily_review(review: UsageReview) -> UsageReview:
    return replace(
        review, identity=DAILY_IDENTITY, receipt_fields=REQUIRED_RECEIPT_FIELDS | {"price_date"}
    )


def test_qualify_daily_retains_the_original_friday_close_through_weekend(
    daily_observation: MetalObservation, daily_review: UsageReview, daily_policy: DailyPolicy
) -> None:
    result = qualify_observation(
        daily_observation,
        daily_review,
        daily_policy,
        as_of=WEEKEND,
        starting_cash=STARTING_CASH,
    )
    assert result.quote.observation.price_date == FRIDAY
    assert result.age == WEEKEND - FRIDAY_CLOSE
    assert result.minimum.buy_cash == result.minimum.sell_cash == Decimal("4.00")


def test_qualify_daily_uses_earliest_time_for_date_only_observation(
    daily_observation: MetalObservation, daily_review: UsageReview, daily_policy: DailyPolicy
) -> None:
    earliest = datetime(2026, 12, 11, 5, tzinfo=UTC)
    observation = replace(daily_observation, observation_precision="date", observed_at=earliest)
    policy = replace(daily_policy, observation_precision="date")
    result = qualify_observation(
        observation, daily_review, policy, as_of=WEEKEND, starting_cash=STARTING_CASH
    )
    assert result.age == WEEKEND - earliest
    with pytest.raises(MetalRefused, match="invalid_daily_observation"):
        qualify_observation(
            replace(observation, observed_at=FRIDAY_CLOSE),
            daily_review,
            policy,
            as_of=WEEKEND,
            starting_cash=STARTING_CASH,
        )


def test_qualify_daily_honors_publication_grace_and_absolute_age(
    daily_observation: MetalObservation, daily_review: UsageReview, daily_policy: DailyPolicy
) -> None:
    grace_deadline = NEXT_PUBLICATION + timedelta(seconds=daily_policy.grace_seconds)
    qualify_observation(
        daily_observation,
        daily_review,
        daily_policy,
        as_of=grace_deadline - timedelta(microseconds=1),
        starting_cash=STARTING_CASH,
    )
    with pytest.raises(MetalRefused, match="missed_daily_publication"):
        qualify_observation(
            daily_observation,
            daily_review,
            daily_policy,
            as_of=grace_deadline,
            starting_cash=STARTING_CASH,
        )
    short_policy = replace(daily_policy, max_age_seconds=48 * 3600)
    with pytest.raises(MetalRefused, match="daily_expired"):
        qualify_observation(
            daily_observation,
            daily_review,
            short_policy,
            as_of=FRIDAY_CLOSE + timedelta(days=2),
            starting_cash=STARTING_CASH,
        )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"carried": True}, "invalid_daily_observation"),
        ({"final": False}, "invalid_daily_observation"),
        ({"price_date": None}, "invalid_daily_observation"),
        ({"price_date": date(2026, 12, 13)}, "invalid_daily_observation"),
        ({"published_at": None}, "invalid_daily_observation"),
        ({"published_at": WEEKEND + timedelta(days=1)}, "invalid_daily_observation"),
        ({"observation_precision": "unknown"}, "invalid_daily_observation"),
        ({"clock_basis": "http"}, "invalid_daily_observation"),
        ({"identity": IDENTITY}, "observation_mode_mismatch"),
    ],
)
def test_qualify_daily_refuses_unproved_publication_and_reclassification(
    daily_observation: MetalObservation,
    daily_review: UsageReview,
    daily_policy: DailyPolicy,
    changes: dict[str, object],
    reason: str,
) -> None:
    with pytest.raises(MetalRefused, match=reason):
        qualify_observation(
            replace(daily_observation, **changes),
            daily_review,
            daily_policy,
            as_of=WEEKEND,
            starting_cash=STARTING_CASH,
        )


def test_qualify_daily_rejects_an_unresolved_schedule(
    daily_observation: MetalObservation, daily_review: UsageReview, daily_policy: DailyPolicy
) -> None:
    with pytest.raises(MetalRefused, match="invalid_daily_policy"):
        qualify_observation(
            daily_observation,
            daily_review,
            replace(daily_policy, publication_zone="Synthetic/Unknown"),
            as_of=WEEKEND,
            starting_cash=STARTING_CASH,
        )


def test_qualify_requires_retention_of_the_original_daily_date(
    daily_observation: MetalObservation, daily_review: UsageReview, daily_policy: DailyPolicy
) -> None:
    with pytest.raises(MetalRefused, match="review_usage_incomplete"):
        qualify_observation(
            daily_observation,
            replace(daily_review, receipt_fields=REQUIRED_RECEIPT_FIELDS),
            daily_policy,
            as_of=WEEKEND,
            starting_cash=STARTING_CASH,
        )
