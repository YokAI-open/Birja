"""Deterministic fixtures for the Metal Phase 32 pricing and eligibility rules."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pydantic_core import to_jsonable_python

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
from app.tasks import metal_qualification as qualification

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


_STANDARD_RAW = "https://standardbullion.com/api/v1/spot-prices"
_SYNTHETIC_CLOCK = "https://example.test/clock"
_SOURCE_DIGEST = "a" * 64


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(to_jsonable_python(value), sort_keys=True), encoding="utf-8")
    return path


def _usage(identity: QuoteIdentity, at: datetime) -> UsageReview:
    return UsageReview(
        identity=identity,
        terms_url="https://example.test/terms",
        revision="synthetic-v1",
        reviewed_at=at - timedelta(days=1),
        valid_until=at + timedelta(days=2),
        purposes=REQUIRED_USES,
        attribution="Synthetic test",
        receipt_fields=REQUIRED_RECEIPT_FIELDS | {"price_date"},
        retention_conditions="Synthetic exact receipt",
        retirement_terms="Synthetic ownership retained",
    )


def _candidate(observation: MetalObservation, policy: IntradayPolicy | DailyPolicy) -> dict:
    return {
        "observation": observation,
        "review": _usage(observation.identity, observation.observed_at),
        "policy": policy,
        "receipt_sha256": _SOURCE_DIGEST,
    }


def _replay_value(at: datetime) -> dict:
    ident = replace(IDENTITY, symbol="XAU")
    observation = MetalObservation(
        ident, "USD", "toz", "currency_per_unit", at, at, bid=Decimal("2000"), ask=Decimal("2010")
    )
    daily_ident = replace(ident, mode="daily", price_kind="daily_reference")
    daily_observation = replace(
        observation,
        identity=daily_ident,
        bid=None,
        ask=None,
        reference=Decimal("1995"),
        clock_basis="daily_publication",
        price_date=at.date(),
        published_at=at,
        final=True,
    )
    daily_policy = DailyPolicy(
        daily_ident, at.date(), "UTC", _SYNTHETIC_CLOCK, at + timedelta(days=1), 0, 86400
    )
    return {
        "schema_version": 1,
        "as_of": at,
        "source_receipts": [{"uri": ident.endpoint, "sha256": _SOURCE_DIGEST, "checked_at": at}],
        "metals": [
            {
                "symbol": "XAU",
                "intraday": _candidate(observation, IntradayPolicy(ident, _SYNTHETIC_CLOCK)),
                "daily": _candidate(daily_observation, daily_policy),
            },
            {
                "symbol": "XAG",
                "intraday": {"refusal": "missing_input"},
                "daily": {"refusal": "unproved_daily"},
            },
            {
                "symbol": "XPT",
                "intraday": {"refusal": "missing_input"},
                "daily": {"refusal": "unproved_daily"},
            },
        ],
    }


def test_replay_preserves_both_modes_and_prefers_intraday(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    packet = _write_json(tmp_path / "packet.json", _replay_value(OBSERVED))

    def forbid_network(*args: object, **kwargs: object) -> None:
        pytest.fail("replay tried to instantiate a network client")

    monkeypatch.setattr(qualification.httpx, "AsyncClient", forbid_network)
    result, output = qualification.replay(packet, OBSERVED)
    assert not result
    assert qualification.replay(packet, OBSERVED) == (result, output)
    assert output["input_sha256"] == sha256(packet.read_bytes()).hexdigest()
    metals = output["metals"]
    assert isinstance(metals, list)
    assert metals[0]["selected"] == "intraday"
    assert metals[0]["intraday"]["buy_cash"] == "2.01"
    assert metals[0]["daily"]["buy_cash"] == "2.00"
    assert metals[1]["intraday"] == {"refusal": "missing_input"}


def test_replay_admits_all_symbols_using_one_fixed_clock(tmp_path: Path) -> None:
    packet = _replay_value(OBSERVED)
    for row in packet["metals"][1:]:
        ident = replace(IDENTITY, symbol=row["symbol"])
        observation = MetalObservation(
            ident, "USD", "toz", "currency_per_unit", OBSERVED, OBSERVED, reference=Decimal("29.75")
        )
        row["intraday"] = _candidate(observation, IntradayPolicy(ident, _SYNTHETIC_CLOCK))
    source = _write_json(tmp_path / "packet.json", packet)
    assert qualification.replay(source, OBSERVED)[0]
    with pytest.raises(qualification.EvidenceError, match="as_of_mismatch"):
        qualification.replay(source, OBSERVED + timedelta(seconds=1))


def test_replay_falls_back_to_daily_only_when_intraday_is_refused(tmp_path: Path) -> None:
    observed = OBSERVED - timedelta(seconds=901)
    packet = _replay_value(OBSERVED)
    candidate = packet["metals"][0]["intraday"]
    candidate["observation"] = replace(candidate["observation"], observed_at=observed)
    source = _write_json(tmp_path / "packet.json", packet)
    _, report = qualification.replay(source, OBSERVED)
    metals = report["metals"]
    assert isinstance(metals, list)
    assert metals[0]["selected"] == "daily"
    assert metals[0]["intraday"] == {"refusal": "intraday_expired"}


@pytest.mark.parametrize(
    ("seconds_from_midnight", "zone", "precision", "expected"),
    [
        (-1, "UTC", "date", "invalid_daily_observation"),
        (0, "UTC", "date", None),
        (0, "Etc/UTC", "date", "invalid_daily_observation"),
        (0, "UTC", "timestamp", "invalid_daily_observation"),
    ],
)
def test_replay_worldspotrate_requires_an_ended_utc_price_date(
    tmp_path: Path, seconds_from_midnight: int, zone: str, precision: str, expected: str | None
) -> None:
    packet = _replay_value(OBSERVED)
    row = packet["metals"][0]
    base = row["daily"]["observation"]
    midnight = OBSERVED.replace(hour=0, minute=0)
    observed_at = midnight - timedelta(days=1)
    identity = replace(
        base.identity,
        provider="worldspotrate",
        endpoint="https://worldspotrate.com/api/data/metals-daily.csv",
        basis="utc_daily_composite_close",
    )
    observation = replace(
        base,
        identity=identity,
        observed_at=observed_at,
        price_date=observed_at.date(),
        published_at=midnight + timedelta(seconds=seconds_from_midnight),
        observation_precision=precision,
    )
    policy = replace(
        row["daily"]["policy"],
        identity=identity,
        price_date=observed_at.date(),
        publication_zone=zone,
        observation_precision=precision,
        max_age_seconds=52 * 3600,
    )
    row["intraday"] = {"refusal": "missing_input"}
    row["daily"] = _candidate(observation, policy)
    packet["source_receipts"][0]["uri"] = identity.endpoint
    _, report = qualification.replay(_write_json(tmp_path / "packet.json", packet), OBSERVED)
    metals = report["metals"]
    assert isinstance(metals, list)
    if expected:
        assert metals[0]["daily"] == {"refusal": expected}
        assert metals[0]["selected"] is None
    else:
        assert metals[0]["daily"]["price_date"] == observed_at.date()
        assert metals[0]["selected"] == "daily"


@pytest.mark.parametrize(
    "problem",
    [
        "duplicate_symbol",
        "missing_symbol",
        "missing_mode",
        "number_price",
        "duplicate_key",
        "nonfinite",
        "oversized",
    ],
)
def test_replay_refuses_malformed_packets(tmp_path: Path, problem: str) -> None:
    value = to_jsonable_python(_replay_value(OBSERVED))
    if problem == "duplicate_symbol":
        value["metals"][2]["symbol"] = "XAG"
    elif problem == "missing_symbol":
        value["metals"].pop()
    elif problem == "missing_mode":
        del value["metals"][2]["intraday"]
    elif problem == "number_price":
        value["metals"][0]["intraday"]["observation"]["ask"] = 2010
    source = _write_json(tmp_path / "packet.json", value)
    if problem == "duplicate_key":
        source.write_text('{"as_of":null,"as_of":null}', encoding="utf-8")
    elif problem == "nonfinite":
        source.write_text('{"as_of":NaN}', encoding="utf-8")
    elif problem == "oversized":
        source.write_bytes(b" " * (1024 * 1024 + 1))
    with pytest.raises(qualification.EvidenceError):
        qualification.replay(source, OBSERVED)


def _collection_review(
    base: Path, *, permits: bool = True, rounds: list[str] | None = None
) -> Path:
    now = datetime.now(UTC)
    return _write_json(
        base / "review.json",
        {
            "schema_version": 1,
            "campaign": "test-campaign",
            "rounds": rounds or ["first", "second"],
            "grants": [
                {
                    "route": "standard_raw",
                    "scope_reference": "https://standardbullion.com/market-data",
                    "revision": "synthetic-test",
                    "reviewed_at": now - timedelta(minutes=1),
                    "valid_until": now + timedelta(hours=1),
                    "purposes": ["collection"] if permits else [],
                }
            ],
        },
    )


def _reviewed_routes(base: Path, routes: dict[str, tuple[qualification.RouteId, ...]]) -> Path:
    review = _collection_review(base, rounds=list(routes))
    value = json.loads(review.read_bytes())
    template = value["grants"][0]
    value["grants"] = [
        {
            **template,
            "route": route,
            "rounds": [name],
            "scope_reference": qualification.ROUTES[route].url,
        }
        for name, named_routes in routes.items()
        for route in named_routes
    ]
    return _write_json(review, value)


def _raw_metals(at: datetime) -> dict[str, Any]:
    return {
        "prices": {
            symbol: {
                "bid": 31,
                "ask": 33,
                "symbol": symbol,
                "updatedAt": at.isoformat(),
                "provider": "example",
            }
            for symbol in ("XAU", "XAG", "XPT")
        }
    }


@respx.mock
async def test_collection_exact_route_idempotency_and_selective_retention(tmp_path: Path) -> None:
    route = respx.get(_STANDARD_RAW).mock(
        return_value=httpx.Response(200, json=_raw_metals(datetime.now(UTC)))
    )
    review = _collection_review(tmp_path)
    receipt = await qualification.collect(review, tmp_path / "rounds", "first")
    assert route.call_count == 1
    assert route.calls.last.request.headers["accept-encoding"] == "identity"
    assert "cookie" not in route.calls.last.request.headers
    assert "authorization" not in route.calls.last.request.headers
    assert "proxy-authorization" not in route.calls.last.request.headers
    attempt = receipt["attempts"][0]
    assert attempt["http_status"] == 200 and len(attempt["sha256"]) == 64
    assert attempt["metals"]["XAU"]["refusal"] == "receipt_retention_unreviewed"
    assert attempt["metals"]["XAU"]["upstream_reference"] == "example"
    assert "observed_at" not in attempt["metals"]["XAU"]
    assert "bid" not in json.dumps(receipt) and "ask" not in json.dumps(receipt)
    assert json.loads((tmp_path / "rounds" / "first.json").read_bytes()) == receipt
    with pytest.raises(qualification.EvidenceError, match="round_already_reserved"):
        await qualification.collect(review, tmp_path / "rounds", "first")
    with review.open("a", encoding="utf-8") as file:
        file.write("\n")
    with pytest.raises(qualification.EvidenceError, match="campaign_review_mismatch"):
        await qualification.collect(review, tmp_path / "rounds", "second")
    assert route.call_count == 1


@respx.mock
async def test_collection_refuses_unknown_and_unreviewed_scope_before_network(
    tmp_path: Path,
) -> None:
    route = respx.get(_STANDARD_RAW).mock(return_value=httpx.Response(200, json={}))
    review = _collection_review(tmp_path, permits=False)
    with pytest.raises(qualification.EvidenceError, match="collection_use_unreviewed"):
        await qualification.collect(review, tmp_path / "rounds", "first")
    value = json.loads(review.read_bytes())
    value["grants"][0]["route"] = "https://example.test/arbitrary"
    _write_json(review, value)
    with pytest.raises(qualification.EvidenceError, match="invalid_input"):
        await qualification.collect(review, tmp_path / "rounds", "first")
    assert route.call_count == 0


@respx.mock
@pytest.mark.parametrize(
    ("status", "headers", "content", "reason"),
    [
        (429, {}, b"", "provider_rate_limited"),
        (302, {"Location": "https://example.test/elsewhere"}, b"", "unexpected_redirect"),
        (200, {"Content-Type": "application/json"}, b" " * 65537, "response_too_large"),
        (200, {"Content-Type": "application/json"}, b'{"prices":1,"prices":2}', "invalid_response"),
        (200, {"Content-Type": "application/json"}, b'{"prices":NaN}', "invalid_response"),
    ],
)
async def test_collection_counts_refusals_without_retries(
    tmp_path: Path, status: int, headers: dict[str, str], content: bytes, reason: str
) -> None:
    route = respx.get(_STANDARD_RAW).mock(
        return_value=httpx.Response(status, content=content, headers=headers)
    )
    receipt = await qualification.collect(
        _collection_review(tmp_path), tmp_path / "rounds", "first"
    )
    assert route.call_count == 1
    assert receipt["attempts_reserved"] == 1
    assert receipt["attempts"][0]["result"] == reason


@respx.mock
async def test_collection_claims_campaign_before_awaiting_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    transport_calls = 0

    async def delayed(request: httpx.Request) -> httpx.Response:
        nonlocal transport_calls
        transport_calls += 1
        entered.set()
        await asyncio.sleep(10)
        return httpx.Response(200, json={})

    respx.get(_STANDARD_RAW).mock(side_effect=delayed)
    monkeypatch.setattr(qualification, "REQUEST_TIMEOUT", 0.1)
    monkeypatch.setattr(qualification, "MAX_ATTEMPTS", 1)
    review = _collection_review(tmp_path)
    first = asyncio.create_task(qualification.collect(review, tmp_path / "rounds", "first"))
    await asyncio.wait_for(entered.wait(), timeout=2)
    with pytest.raises(qualification.EvidenceError, match="campaign_active"):
        await qualification.collect(review, tmp_path / "rounds", "second")
    receipt = await first
    assert receipt["attempts"][0]["result"] == "request_timeout"
    with pytest.raises(qualification.EvidenceError, match="campaign_budget_exhausted"):
        await qualification.collect(review, tmp_path / "rounds", "second")
    assert transport_calls == 1


@respx.mock
async def test_collection_skips_grant_that_expires_after_round_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = datetime.now(UTC)
    expires = current + timedelta(seconds=1)

    class RoundClock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            assert tz is UTC
            return current

    async def finish_first_route(request: httpx.Request) -> httpx.Response:
        nonlocal current
        current = expires
        return httpx.Response(200, json={})

    active = respx.get(_STANDARD_RAW).mock(side_effect=finish_first_route)
    expired = respx.get(qualification.ROUTES["goldprice_spot"].url).mock(
        return_value=httpx.Response(200, json={})
    )
    review = _reviewed_routes(tmp_path, {"first": ("standard_raw", "goldprice_spot")})
    value = json.loads(review.read_bytes())
    value["grants"][1]["valid_until"] = expires.isoformat()
    _write_json(review, value)
    monkeypatch.setattr(qualification, "datetime", RoundClock)
    output = tmp_path / "rounds"
    receipt = await qualification.collect(review, output, "first")
    assert active.call_count == 1 and expired.call_count == 0
    assert receipt["attempts_reserved"] == 2 and receipt["attempts_dispatched"] == 1
    assert receipt["attempts"][1] == {
        "checked_at": expires.isoformat(),
        "result": "collection_grant_expired",
        "route": "goldprice_spot",
        "uri": qualification.ROUTES["goldprice_spot"].url,
    }
    assert json.loads((output / "first.reserved.json").read_bytes()) == {"attempts": 2}


@respx.mock
async def test_collection_skips_later_rate_limited_host_but_dispatches_other_host(
    tmp_path: Path,
) -> None:
    review = _reviewed_routes(
        tmp_path, {"first": ("standard_raw", "standard_bundle", "goldprice_spot", "standard_xau")}
    )
    route_ids = ("standard_raw", "standard_bundle", "goldprice_spot", "standard_xau")
    statuses = (429, 200, 200, 200)
    calls = [
        respx.get(qualification.ROUTES[route].url).mock(
            return_value=httpx.Response(status, json={})
        )
        for route, status in zip(route_ids, statuses, strict=True)
    ]
    output = tmp_path / "rounds"
    receipt = await qualification.collect(review, output, "first")
    assert [route.call_count for route in calls] == [1, 0, 1, 0]
    assert [row["result"] for row in receipt["attempts"]] == [
        "provider_rate_limited",
        "provider_rate_limit_skipped",
        "received",
        "provider_rate_limit_skipped",
    ]
    assert receipt["attempts_reserved"] == 4 and receipt["attempts_dispatched"] == 2
    assert json.loads((output / "first.reserved.json").read_bytes()) == {"attempts": 4}


@respx.mock
async def test_collection_shares_campaign_budget_across_all_seven_routes(tmp_path: Path) -> None:
    all_routes = tuple(qualification.ROUTES)
    routes = {"first": all_routes[:4], "second": all_routes[4:]}
    review = _reviewed_routes(tmp_path, routes)
    for route in qualification.ROUTES.values():
        respx.get(route.url).mock(return_value=httpx.Response(403))
    output = tmp_path / "rounds"
    first = await qualification.collect(review, output, "first")
    second = await qualification.collect(review, output, "second")
    assert first["attempts_reserved"] == 4 and first["attempts_dispatched"] == 4
    assert second["attempts_reserved"] == 7 and second["attempts_dispatched"] == 3
    assert first["review_sha256"] == second["review_sha256"]
    assert json.loads((output / "first.reserved.json").read_bytes()) == {"attempts": 4}
    assert json.loads((output / "second.reserved.json").read_bytes()) == {"attempts": 3}


@respx.mock
@pytest.mark.parametrize("problem", [None, "carry", "stale", "duplicate_date"])
async def test_daily_csv_retains_only_current_independently_final_reference(
    tmp_path: Path, problem: str | None
) -> None:
    url = "https://worldspotrate.com/api/data/metals-daily.csv"
    now = datetime.now(UTC)
    latest = now.date() - timedelta(days=2 if problem == "stale" else 1)
    previous = latest - timedelta(days=1)
    fields = [
        f"{metal}_{metric}"
        for metal in ("gold", "silver", "platinum")
        for metric in ("open", "high", "low", "close")
    ]
    header = "date," + ",".join(fields)
    prior = f"{previous}," + ",".join(("26", "33", "24", "30") * 3)
    close = "30" if problem == "carry" else "35"
    final = f"{latest}," + ",".join(("28", "37", "27", close) * 3)
    rows = (header, final, prior, final) if problem == "duplicate_date" else (header, final, prior)
    route = respx.get(url).mock(
        return_value=httpx.Response(200, text="\n".join(rows), headers={"Content-Type": "text/csv"})
    )
    review = _collection_review(tmp_path)
    value = json.loads(review.read_bytes())
    grant = value["grants"][0]
    grant["route"] = "worldspotrate_daily"
    grant["scope_reference"] = "https://worldspotrate.com/data/"
    grant["receipt_reviews"] = [
        _usage(
            QuoteIdentity(
                symbol,
                "worldspotrate",
                url,
                "keyless",
                "utc_daily_composite_close",
                "daily",
                "daily_reference",
            ),
            now,
        )
        for symbol in ("XAU", "XAG", "XPT")
    ]
    _write_json(review, value)
    receipt = await qualification.collect(review, tmp_path / "rounds", "first")
    assert route.call_count == 1
    attempt = receipt["attempts"][0]
    if problem == "duplicate_date":
        assert attempt["result"] == "invalid_daily_rows"
        return
    facts = attempt["metals"]["XAU"]
    if problem is not None:
        assert facts == {
            "refusal": "daily_carried_or_unverified"
            if problem == "carry"
            else "daily_date_unavailable"
        }
        return
    assert facts["observation"]["price_date"] == latest.isoformat()
    assert facts["observation"]["reference"] == "35"
    assert facts["observation"]["published_at"] == facts["observation"]["retrieved_at"]
    assert facts["policy"]["publication_zone"] == "UTC"
    assert facts["policy"]["grace_seconds"] == 14400
