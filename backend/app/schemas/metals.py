"""The exact private metal price and availability wire format."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models.metal import MetalObservation
from app.services.metal_markets import MetalAvailability, MetalMarketState


class MetalMarkOut(BaseModel):
    quote_id: str
    price: str
    price_date: date
    observed_at: datetime
    published_at: datetime
    source: Literal["worldspotrate"] = "worldspotrate"
    mode: Literal["daily_reference"] = "daily_reference"
    basis: Literal["utc_daily_composite_close"] = "utc_daily_composite_close"

    @classmethod
    def from_observation(cls, mark: MetalObservation) -> MetalMarkOut:
        return cls(
            quote_id=str(mark.id),
            price=format(mark.price, "f"),
            price_date=mark.price_date,
            observed_at=mark.observed_at,
            published_at=mark.published_at,
        )


class MetalMarketOut(BaseModel):
    symbol: str
    name: str
    state: MetalAvailability
    as_of: datetime
    valid_until: datetime | None
    mark: MetalMarkOut | None

    @classmethod
    def from_state(cls, state: MetalMarketState) -> MetalMarketOut:
        return cls(
            symbol=state.symbol,
            name=state.name,
            state=state.state,
            as_of=state.as_of,
            valid_until=state.valid_until,
            mark=MetalMarkOut.from_observation(state.mark) if state.mark is not None else None,
        )


class MetalMarketListOut(BaseModel):
    items: list[MetalMarketOut]
