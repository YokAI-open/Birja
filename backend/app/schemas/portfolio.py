from dataclasses import asdict
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.schemas.trades import Money
from app.services.portfolio import PortfolioPriceStatus, PortfolioSnapshot
from app.services.portfolio_math import ClassAllocation, ClassValues
from app.services.stock_valuation import StockMark


class HoldingOut(BaseModel):
    symbol: str
    name: str
    is_active: bool
    quantity: Money
    cost_basis: Money
    average_cost: Money | None
    asset_class: Literal["crypto", "stock"]
    coin_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    provider_asset_id: str | None
    stock_mark: StockMark | None
    mid: Money | None
    current_value: Money | None
    unrealized_pl: Money | None
    unrealized_pl_percent: Money | None
    allocation_percent: Money | None
    as_of: AwareDatetime | None
    age_seconds: int | None = Field(ge=0)
    status: PortfolioPriceStatus
    catalog_id: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]{0,18}$",
        exclude_if=lambda value: value is None,
    )
    listing_exchange: Literal["NYSE", "NASDAQ"] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def catalog_identity(self) -> Self:
        if self.catalog_id is None:
            if self.listing_exchange is not None:
                raise ValueError("Listing exchange requires a catalog identity")
        elif self.asset_class != "stock" or int(self.catalog_id) > 9223372036854775807:
            raise ValueError("Invalid catalog holding identity")
        return self


class PortfolioOut(BaseModel):
    portfolio_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    name: str
    cash: Money
    starting_cash: Money
    total_value: Money | None
    total_pl: Money | None
    total_pl_percent: Money | None
    cash_allocation_percent: Money | None
    valuation_complete: bool
    known_value: Money
    unvalued_holding_count: int = Field(ge=0)
    unvalued_bond_count: int = Field(default=0, ge=0, exclude_if=lambda value: value == 0)
    class_values: ClassValues
    class_allocation_percent: ClassAllocation
    valued_at: AwareDatetime
    prices_as_of: AwareDatetime | None
    fresh_seconds: int = Field(ge=0)
    stale_seconds: int = Field(ge=0)
    holdings: list[HoldingOut]

    @classmethod
    def from_value(cls, value: PortfolioSnapshot) -> Self:
        return cls.model_validate(asdict(value))
