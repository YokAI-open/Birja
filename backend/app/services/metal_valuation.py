"""Value owned positions using the daily metal reference and its authority."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Context, Decimal
from typing import Literal

from app.models.metal import MetalObservation, MetalSourceReview
from app.services.metal_markets import _scope_values
from app.services.trade_math import Q8

MetalValuationReason = Literal["price_missing", "price_expired", "review_unavailable"]
_VALUATION_USES = frozenset({"display", "valuation"})


@dataclass(frozen=True, slots=True)
class MetalHoldingMark:
    state: Literal["valued", "unavailable"]
    reason: MetalValuationReason | None = None
    price_date: date | None = None
    basis: str | None = None
    source: str | None = None
    attribution: str | None = None
    license_url: str | None = None
    valid_until: datetime | None = None
    observation_id: str | None = None
    review_revision: str | None = None


@dataclass(frozen=True, slots=True)
class MetalValuation:
    mid: Decimal | None
    as_of: datetime | None
    mark: MetalHoldingMark


@dataclass(frozen=True, slots=True)
class MetalCaptureDetail:
    coin_id: int
    quantity: Decimal
    cost_basis: Decimal
    current_value: Decimal | None
    unrealized_pl: Decimal | None
    unrealized_pl_percent: Decimal | None
    allocation_percent: Decimal | None
    observation_id: int | None
    valuation_review_revision: int | None
    unavailable_reason: MetalValuationReason | None


def _permits_valuation(review: MetalSourceReview, symbol: str) -> bool:
    return not review.withdrawn and _scope_values(review, symbol, "purposes") >= _VALUATION_USES


def value_metal_holding(
    *,
    coin_id: int,
    symbol: str,
    is_active: bool,
    observation: MetalObservation | None,
    original_review: MetalSourceReview | None,
    current_review: MetalSourceReview | None,
    captured_at: datetime,
    valued_at: datetime,
) -> MetalValuation:
    """Use the observation seen with the holdings, under final review authority."""
    revision = str(current_review.revision) if current_review is not None else None

    def unavailable(reason: MetalValuationReason) -> MetalValuation:
        return MetalValuation(
            None, None, MetalHoldingMark("unavailable", reason=reason, review_revision=revision)
        )

    if (
        current_review is None
        or not current_review.reviewed_at <= valued_at < current_review.valid_until
        or not _permits_valuation(current_review, symbol)
    ):
        return unavailable("review_unavailable")
    if (
        not is_active
        or observation is None
        or observation.coin_id != coin_id
        or observation.published_at > captured_at
    ):
        return unavailable("price_missing")
    # The observation FK and insert guard bind the licensed source identity to
    # its original review. Renewal cannot confer a missing original purpose.
    if (
        original_review is None
        or original_review.revision != observation.review_revision
        or not _permits_valuation(original_review, symbol)
    ):
        return unavailable("review_unavailable")
    if observation.valid_until <= valued_at:
        return unavailable("price_expired")
    # The database admits prices exactly representable at scale eight but can
    # preserve extra trailing zeros. Use the fixed wire scale for the projection.
    price = observation.price.quantize(Q8, context=Context(prec=20))
    return MetalValuation(
        price,
        observation.observed_at.astimezone(UTC),
        MetalHoldingMark(
            "valued",
            price_date=observation.price_date,
            basis=observation.basis,
            source=observation.source,
            attribution=observation.attribution,
            license_url=observation.license_url,
            valid_until=min(observation.valid_until, current_review.valid_until).astimezone(UTC),
            observation_id=str(observation.id),
            review_revision=revision,
        ),
    )
