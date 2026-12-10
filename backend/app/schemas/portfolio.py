from dataclasses import asdict
from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import Literal, NotRequired, Self, TypedDict

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.db.metal_bootstrap import METAL_ROSTER
from app.schemas.trades import Money
from app.services.metal_valuation import MetalValuationReason
from app.services.portfolio import PortfolioPriceStatus, PortfolioSnapshot
from app.services.stock_valuation import StockMark


class PortfolioClassAssets(TypedDict):
    stocks: Money | None
    crypto: Money | None
    bonds: NotRequired[Money | None]
    metals: NotRequired[Money | None]


class PortfolioClassAmounts(PortfolioClassAssets):
    cash: Money


class PortfolioClassAllocation(PortfolioClassAssets):
    cash: Money | None


class BondMarkOut(BaseModel):
    state: Literal["modeled", "principal_due", "unavailable"]
    reason: str | None
    source_id: str | None
    source_version: str | None
    observed_on: date | None
    valuation_date: date | None
    clean_per_100: Money | None
    accrued_per_100: Money | None
    dirty_per_100: Money | None


class MetalHoldingMarkOut(BaseModel):
    state: Literal["valued", "unavailable"]
    reason: MetalValuationReason | None
    price_date: date | None
    basis: Literal["utc_daily_composite_close"] | None
    source: Literal["worldspotrate"] | None
    attribution: str | None = Field(min_length=1, max_length=512)
    license_url: Literal["https://creativecommons.org/licenses/by/4.0/"] | None
    valid_until: AwareDatetime | None
    observation_id: str | None = Field(pattern=r"^[1-9][0-9]{0,18}$")
    review_revision: str | None = Field(pattern=r"^[1-9][0-9]{0,18}$")

    @model_validator(mode="after")
    def licensed_price_evidence(self) -> Self:
        evidence = (
            self.price_date,
            self.basis,
            self.source,
            self.attribution,
            self.license_url,
            self.valid_until,
            self.observation_id,
        )
        if self.state == "valued":
            if (
                self.reason is not None
                or any(item is None for item in evidence)
                or self.review_revision is None
                or self.valid_until is None
                or self.valid_until.utcoffset() != timedelta()
            ):
                raise ValueError("Invalid licensed metal price evidence")
        elif self.reason is None or any(item is not None for item in evidence):
            raise ValueError("Unexpected unavailable metal price evidence")
        if any(
            item is not None and int(item) > 9_223_372_036_854_775_807
            for item in (self.observation_id, self.review_revision)
        ):
            raise ValueError("Invalid licensed metal identity")
        return self


class PendingBondCashOut(BaseModel):
    issue_key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    name: str
    kind: Literal["coupon", "principal"]
    effective_on: date
    amount: Money = Field(gt=0)
    included_in_holding_value: bool


class HoldingOut(BaseModel):
    symbol: str
    name: str
    is_active: bool
    quantity: Money
    cost_basis: Money
    average_cost: Money | None
    asset_class: Literal["crypto", "stock", "bond", "metal"]
    coin_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    provider_asset_id: str | None
    stock_mark: StockMark | None
    issue_key: str | None = Field(
        default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,62}$", exclude_if=lambda value: value is None
    )
    bond_mark: BondMarkOut | None = Field(default=None, exclude_if=lambda value: value is None)
    metal_mark: MetalHoldingMarkOut | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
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

    @model_validator(mode="after")
    def metal_position(self) -> Self:
        mark = self.metal_mark
        if self.asset_class != "metal":
            if mark is not None:
                raise ValueError("Metal price evidence requires a metal holding")
            return self
        if (
            self.symbol not in METAL_ROSTER
            or self.quantity <= 0
            or self.quantity % Decimal("0.001") != 0
            or self.average_cost is None
            or any(
                field is not None
                for field in (
                    self.provider_asset_id,
                    self.stock_mark,
                    self.issue_key,
                    self.bond_mark,
                )
            )
        ):
            raise ValueError("Invalid metal holding")
        if mark is not None and mark.state == "valued":
            if (
                self.status != "fresh"
                or self.mid is None
                or self.mid <= 0
                or self.as_of is None
                or self.as_of.astimezone(UTC).date() != mark.price_date
                or self.age_seconds is None
                or self.current_value is None
                or self.unrealized_pl is None
            ):
                raise ValueError("Incomplete licensed metal holding")
        elif self.status != "unpriced" or any(
            field is not None
            for field in (
                self.mid,
                self.current_value,
                self.unrealized_pl,
                self.unrealized_pl_percent,
                self.allocation_percent,
                self.as_of,
                self.age_seconds,
            )
        ):
            raise ValueError("Invalid unpriced metal holding")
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
    class_values: PortfolioClassAmounts
    class_allocation_percent: PortfolioClassAllocation
    pending_bond_cash: list[PendingBondCashOut] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    valued_at: AwareDatetime
    prices_as_of: AwareDatetime | None
    fresh_seconds: int = Field(ge=0)
    stale_seconds: int = Field(ge=0)
    holdings: list[HoldingOut]

    @model_validator(mode="after")
    def current_metal_deadlines(self) -> Self:
        for holding in self.holdings:
            mark = holding.metal_mark
            if (
                mark is not None
                and mark.valid_until is not None
                and mark.valid_until <= self.valued_at
            ):
                raise ValueError("Expired licensed metal holding")
        return self

    @classmethod
    def from_value(cls, value: PortfolioSnapshot) -> Self:
        data = asdict(value)
        data.pop("metal_holdings")
        if not value.metal_aware:
            data["class_values"].pop("metals")
            data["class_allocation_percent"].pop("metals")
        if not value.bond_aware:
            data.pop("pending_bond_cash")
            data["class_values"].pop("bonds")
            data["class_allocation_percent"].pop("bonds")
        return cls.model_validate(data)
