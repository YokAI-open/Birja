"""Exact private daily observation wire types."""

from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.schemas.portfolios import PortfolioId
from app.schemas.trades import Money
from app.services.metal_valuation import MetalValuationReason


class PortfolioDailyMetalHolding(BaseModel):
    symbol: Literal["XAU", "XAG", "XPT"]
    quantity: Money = Field(gt=0)
    cost_basis: Money = Field(ge=0)
    current_value: Money | None
    unrealized_pl: Money | None
    unrealized_pl_percent: Money | None
    allocation_percent: Money | None
    unavailable_reason: MetalValuationReason | None


class PortfolioDailyPoint(BaseModel):
    utc_day: date
    captured_at: AwareDatetime
    total_value: Money | None
    valuation_complete: bool
    metal_holdings: list[PortfolioDailyMetalHolding] | None = Field(
        default=None, min_length=1, max_length=3, exclude_if=lambda value: value is None
    )


class PortfolioDailySeries(BaseModel):
    portfolio_id: PortfolioId
    points: list[PortfolioDailyPoint]


class PortfolioDailyHistory(BaseModel):
    start_day: date
    end_day: date
    portfolios: list[PortfolioDailySeries]
