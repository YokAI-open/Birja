from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PortfolioDailyValue(Base):
    __tablename__ = "portfolio_daily_values"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "utc_day", name="uq_portfolio_daily_values_portfolio_day"),
        ForeignKeyConstraint(
            ["portfolio_id", "user_id"],
            ["accounts.id", "accounts.user_id"],
            name="fk_portfolio_daily_values_owner",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "isfinite(captured_at) AND (captured_at AT TIME ZONE 'UTC')::date=utc_day"
            " AND (captured_at AT TIME ZONE 'UTC')::time>=TIME '22:00'",
            name="utc_capture",
        ),
        CheckConstraint(
            "starting_cash>=0 AND starting_cash<'Infinity'::numeric", name="starting_cash_valid"
        ),
        CheckConstraint("total_value>=0 AND total_value<'Infinity'::numeric", name="total_valid"),
        CheckConstraint("valuation_complete=(total_value IS NOT NULL)", name="completeness"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    utc_day: Mapped[date] = mapped_column(Date)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    starting_cash: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    total_value: Mapped[Decimal | None] = mapped_column(Numeric(48, 2))
    valuation_complete: Mapped[bool]


class PortfolioDailyMetalValue(Base):
    """Immutable metal component of an owned, forward-only daily snapshot."""

    __tablename__ = "portfolio_daily_metal_values"
    __table_args__ = (
        ForeignKeyConstraint(
            ["observation_id", "coin_id"],
            ["metal_observations.id", "metal_observations.coin_id"],
            name="fk_portfolio_daily_metal_values_observation",
            ondelete="RESTRICT",
        ),
        Index("ix_portfolio_daily_metal_values_observation", "observation_id", "coin_id"),
        Index("ix_portfolio_daily_metal_values_review", "valuation_review_revision"),
        CheckConstraint(
            "quantity>0 AND quantity<1e12 AND quantity=trunc(quantity,3)"
            " AND cost_basis>=0 AND cost_basis<1e12 AND cost_basis=trunc(cost_basis,2)",
            name="holding",
        ),
        CheckConstraint(
            "current_value>=0 AND current_value<1e24"
            " AND unrealized_pl>-1e24 AND unrealized_pl<1e24"
            " AND (unrealized_pl_percent IS NULL OR (unrealized_pl_percent>=-100"
            " AND unrealized_pl_percent<1e36))"
            " AND (allocation_percent IS NULL OR allocation_percent BETWEEN 0 AND 100)",
            name="amounts",
        ),
        CheckConstraint(
            "(unavailable_reason IS NULL AND observation_id IS NOT NULL"
            " AND valuation_review_revision IS NOT NULL AND current_value IS NOT NULL"
            " AND unrealized_pl IS NOT NULL AND ((cost_basis=0)=(unrealized_pl_percent IS NULL)))"
            " OR (unavailable_reason IS NOT NULL"
            " AND unavailable_reason IN ('price_missing','price_expired','review_unavailable')"
            " AND observation_id IS NULL AND valuation_review_revision IS NULL"
            " AND current_value IS NULL AND unrealized_pl IS NULL"
            " AND unrealized_pl_percent IS NULL AND allocation_percent IS NULL)",
            name="evidence",
        ),
    )

    daily_value_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "portfolio_daily_values.id",
            name="fk_portfolio_daily_metal_values_parent",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    coin_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("coins.id", name="fk_portfolio_daily_metal_values_coin", ondelete="RESTRICT"),
        primary_key=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cost_basis: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(26, 2))
    unrealized_pl: Mapped[Decimal | None] = mapped_column(Numeric(26, 2))
    unrealized_pl_percent: Mapped[Decimal | None] = mapped_column(Numeric(38, 2))
    allocation_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    observation_id: Mapped[int | None] = mapped_column(BigInteger)
    valuation_review_revision: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "metal_source_reviews.revision",
            name="fk_portfolio_daily_metal_values_review",
            ondelete="RESTRICT",
        ),
    )
    unavailable_reason: Mapped[str | None] = mapped_column(Text)
