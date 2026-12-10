"""Licensed marks for current and captured owned portfolio statements."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.db.metal_bootstrap import METAL_ATTRIBUTION, METAL_LICENSE_URL, METAL_TERMS_URL
from app.models.metal import MetalObservation, MetalSourceReview
from app.services.metal_qualification import WORLDSPOTRATE_DAILY_BASIS, WORLDSPOTRATE_DAILY_ENDPOINT
from app.services.metal_valuation import value_metal_holding

OBSERVED = datetime(2026, 12, 9, tzinfo=UTC)
PUBLISHED = OBSERVED + timedelta(days=1, minutes=15)
VALUED = PUBLISHED + timedelta(hours=22)
QUOTE_DEADLINE = OBSERVED + timedelta(hours=52)


def review(
    revision=1,
    *,
    deadline=QUOTE_DEADLINE + timedelta(days=1),
    reviewed_at=OBSERVED,
    withdrawn=False,
    purposes=("display", "valuation"),
):
    return MetalSourceReview(
        revision=revision,
        digest="0" * 64,
        source="worldspotrate",
        endpoint=WORLDSPOTRATE_DAILY_ENDPOINT,
        basis=WORLDSPOTRATE_DAILY_BASIS,
        terms_url=METAL_TERMS_URL,
        license_url=METAL_LICENSE_URL,
        attribution=METAL_ATTRIBUTION,
        reviewed_at=reviewed_at,
        valid_until=deadline,
        withdrawn=withdrawn,
        scopes={symbol: {"purposes": list(purposes)} for symbol in ("XAU", "XAG", "XPT")},
    )


def observation(*, coin_id=19, price="3900.005", observation_id=4):
    return MetalObservation(
        id=observation_id,
        coin_id=coin_id,
        review_revision=1,
        price_date=OBSERVED.date(),
        observed_at=OBSERVED,
        published_at=PUBLISHED,
        next_publication_at=OBSERVED + timedelta(days=2),
        valid_until=QUOTE_DEADLINE,
        price=Decimal(price),
        source="worldspotrate",
        basis=WORLDSPOTRATE_DAILY_BASIS,
        terms_url=METAL_TERMS_URL,
        license_url=METAL_LICENSE_URL,
        attribution=METAL_ATTRIBUTION,
    )


def value(*, original, current, mark, at=VALUED, active=True):
    return value_metal_holding(
        coin_id=19,
        symbol="XAU",
        is_active=active,
        observation=mark,
        original_review=original,
        current_review=current,
        captured_at=VALUED,
        valued_at=at,
    )


@pytest.mark.parametrize("deadline", [QUOTE_DEADLINE, VALUED + timedelta(minutes=5)])
def test_qualified_daily_mark_has_original_identity_and_earliest_deadline(deadline):
    original = review(deadline=VALUED)
    current = review(2, deadline=deadline)
    valued = value(original=original, current=current, mark=observation())
    assert valued.mid == Decimal("3900.005") and valued.as_of == OBSERVED
    mark = valued.mark
    assert mark.state == "valued" and mark.reason is None and mark.price_date == OBSERVED.date()
    assert mark.valid_until == deadline
    assert (mark.observation_id, mark.review_revision) == ("4", "2")
    assert (mark.source, mark.basis, mark.attribution, mark.license_url) == (
        "worldspotrate",
        WORLDSPOTRATE_DAILY_BASIS,
        METAL_ATTRIBUTION,
        METAL_LICENSE_URL,
    )


@pytest.mark.parametrize(
    "current",
    [
        None,
        review(2, withdrawn=True),
        review(2, purposes=("display",)),
        review(2, purposes=("valuation",)),
        review(2, deadline=VALUED),
        review(2, reviewed_at=VALUED + timedelta(microseconds=1)),
    ],
)
def test_current_review_refusal_preserves_new_authority_identity(current):
    refused = value(original=review(), current=current, mark=observation())
    assert refused.mid is refused.as_of is None
    assert refused.mark.state == "unavailable" and refused.mark.reason == "review_unavailable"
    assert refused.mark.review_revision == (str(current.revision) if current else None)
    assert (
        refused.mark.observation_id is refused.mark.valid_until is refused.mark.price_date is None
    )


@pytest.mark.parametrize(
    "original",
    [None, review(2), review(withdrawn=True), review(purposes=("display",))],
)
def test_current_review_cannot_grandfather_unlicensed_original(original):
    refused = value(original=original, current=review(2), mark=observation())
    assert refused.mid is None and refused.mark.review_revision == "2"
    assert refused.mark.reason == "review_unavailable"


def test_quote_deadline_is_exclusive_after_financial_capture():
    refused = value(original=review(), current=review(2), mark=observation(), at=QUOTE_DEADLINE)
    assert refused.mid is refused.as_of is None
    assert refused.mark.reason == "price_expired"


@pytest.mark.parametrize("active, coin_id", [(False, 19), (True, 20)])
def test_inactive_or_different_coin_cannot_supply_a_price(active, coin_id):
    refused = value(
        original=review(), current=review(2), mark=observation(coin_id=coin_id), active=active
    )
    assert refused.mark.reason == "price_missing" and refused.mid is None


def test_a_mark_not_in_the_financial_snapshot_remains_missing():
    future = observation()
    future.published_at = VALUED + timedelta(microseconds=1)
    for mark in (None, future):
        refused = value(
            original=review(), current=review(2), mark=mark, at=VALUED + timedelta(seconds=1)
        )
        assert refused.mid is None and refused.mark.reason == "price_missing"
