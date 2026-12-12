"""Project only the retained market facts permitted for display and execution."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.metal_bootstrap import METAL_ROSTER
from app.models.metal import MetalObservation, MetalSourceReview
from app.models.price import Coin
from app.services.metal_qualification import REQUIRED_RECEIPT_FIELDS, REQUIRED_USES

MetalAvailability = Literal[
    "ready", "publication_pending", "price_expired", "review_unavailable", "price_missing"
]


@dataclass(frozen=True, slots=True)
class MetalMarketState:
    symbol: str
    name: str
    state: MetalAvailability
    as_of: datetime
    valid_until: datetime | None
    mark: MetalObservation | None
    coin_id: int
    review_revision: int | None


def metal_clock() -> datetime:
    return datetime.now(UTC)


def _scope_values(review: MetalSourceReview, symbol: str, key: str) -> frozenset[str]:
    scope = review.scopes.get(symbol)
    if not isinstance(scope, dict):
        return frozenset()
    values = scope.get(key)
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        return frozenset()
    return frozenset(values)


def _state(
    coin: Coin,
    mark: MetalObservation | None,
    review: MetalSourceReview | None,
    original_review: MetalSourceReview | None,
    as_of: datetime,
) -> MetalMarketState:
    visible = (
        mark
        if review is not None
        and not review.withdrawn
        and original_review is not None
        and not original_review.withdrawn
        and "display" in _scope_values(original_review, coin.symbol, "purposes")
        else None
    )
    deadline = None
    active_revision = None
    availability: MetalAvailability
    if (
        review is None
        or review.withdrawn
        or not review.reviewed_at <= as_of < review.valid_until
        or not _scope_values(review, coin.symbol, "purposes") >= REQUIRED_USES
        or not _scope_values(review, coin.symbol, "receipt_fields")
        >= (REQUIRED_RECEIPT_FIELDS | {"price_date"})
    ):
        availability = "review_unavailable"
    else:
        active_revision = review.revision
        if visible is None:
            availability = "price_missing"
        elif as_of >= visible.valid_until:
            availability = "price_expired"
        else:
            deadline = min(visible.valid_until, review.valid_until)
            availability = (
                "publication_pending" if as_of >= visible.next_publication_at else "ready"
            )
    return MetalMarketState(
        coin.symbol, coin.name, availability, as_of, deadline, visible, coin.id, active_revision
    )


async def _market_states(
    db: AsyncSession, symbols: tuple[str, ...], as_of: datetime
) -> list[MetalMarketState]:
    # One PostgreSQL snapshot for each response keeps current authority and
    # the quote tied together even if collection commits during a read.
    review = aliased(
        MetalSourceReview,
        select(MetalSourceReview).order_by(MetalSourceReview.revision.desc()).limit(1).subquery(),
    )
    mark = aliased(
        MetalObservation,
        select(MetalObservation)
        .where(MetalObservation.coin_id == Coin.id, MetalObservation.published_at <= as_of)
        .order_by(MetalObservation.price_date.desc())
        .limit(1)
        .correlate(Coin)
        .lateral(),
    )
    original = aliased(MetalSourceReview)
    result = await db.execute(
        select(Coin, mark, review, original)
        .select_from(Coin)
        .outerjoin(mark, true())
        .outerjoin(review, true())
        .outerjoin(original, original.revision == mark.review_revision)
        .where(Coin.asset_class == "metal", Coin.is_active.is_(True), Coin.symbol.in_(symbols))
        .order_by(Coin.sort_order, Coin.id)
        .execution_options(populate_existing=True)
    )
    return [
        _state(coin, observation, current, admitted, as_of)
        for coin, observation, current, admitted in result
    ]


async def list_metal_markets(db: AsyncSession, *, as_of: datetime) -> list[MetalMarketState]:
    """Return all enrolled instruments in the approved discovery order."""
    if as_of.utcoffset() != timedelta():
        raise ValueError("Metal market clock must be UTC")
    return await _market_states(db, tuple(METAL_ROSTER), as_of)


async def load_metal_market(
    db: AsyncSession, symbol: str, *, as_of: datetime
) -> MetalMarketState | None:
    """Read one enrolled instrument, using no provider network requests."""
    if as_of.utcoffset() != timedelta():
        raise ValueError("Metal market clock must be UTC")
    if symbol not in METAL_ROSTER:
        return None
    states = await _market_states(db, (symbol,), as_of)
    return states[0] if states else None
