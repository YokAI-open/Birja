"""Licensed daily observations, durable collection slots and retained trade evidence."""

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
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MetalSourceReview(Base):
    """Append-only versions. The greatest revision controls new observations."""

    __tablename__ = "metal_source_reviews"
    __table_args__ = (
        CheckConstraint("revision > 0 AND digest ~ '^[0-9a-f]{64}$'", name="revision"),
        CheckConstraint(
            "source = 'worldspotrate' AND endpoint = 'https://worldspotrate.com/api/data/metals-daily.csv'"
            " AND basis = 'utc_daily_composite_close' AND terms_url = 'https://worldspotrate.com/data/'"
            " AND license_url = 'https://creativecommons.org/licenses/by/4.0/'"
            " AND length(btrim(attribution)) BETWEEN 1 AND 512",
            name="exact_source",
        ),
        CheckConstraint(
            "isfinite(reviewed_at) AND isfinite(valid_until) AND reviewed_at < valid_until",
            name="validity",
        ),
        CheckConstraint(
            "jsonb_typeof(scopes) = 'object' AND scopes ?& ARRAY['XAU','XAG','XPT']"
            " AND pg_column_size(scopes) <= 8192",
            name="scopes",
        ),
    )

    revision: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    digest: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    endpoint: Mapped[str] = mapped_column(Text)
    basis: Mapped[str] = mapped_column(Text)
    terms_url: Mapped[str] = mapped_column(Text)
    license_url: Mapped[str] = mapped_column(Text)
    attribution: Mapped[str] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    withdrawn: Mapped[bool]
    scopes: Mapped[dict[str, object]] = mapped_column(JSONB)


class MetalObservation(Base):
    __tablename__ = "metal_observations"
    __table_args__ = (
        UniqueConstraint("id", "coin_id", name="uq_metal_observations_id_coin"),
        UniqueConstraint("coin_id", "price_date", name="uq_metal_observations_coin_date"),
        Index("ix_metal_observations_review", "review_revision"),
        CheckConstraint(
            "price > 0 AND price < 1e12 AND price = trunc(price, 8)", name="exact_price"
        ),
        CheckConstraint(
            "isfinite(price_date) AND isfinite(observed_at) AND isfinite(published_at)"
            " AND observed_at = (price_date::timestamp AT TIME ZONE 'UTC')"
            " AND (published_at AT TIME ZONE 'UTC')::date = price_date + 1"
            " AND next_publication_at = ((price_date + 2)::timestamp AT TIME ZONE 'UTC')"
            " AND valid_until = observed_at + INTERVAL '52 hours'",
            name="calendar",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    coin_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("coins.id"))
    price_date: Mapped[date] = mapped_column(Date)
    # Unconstrained storage type lets the CHECK refuse excess digits before
    # PostgreSQL can round them to the shared trade price precision.
    price: Mapped[Decimal] = mapped_column(Numeric)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_publication_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    review_revision: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("metal_source_reviews.revision", name="fk_metal_observations_review")
    )
    source: Mapped[str] = mapped_column(Text)
    basis: Mapped[str] = mapped_column(Text)
    terms_url: Mapped[str] = mapped_column(Text)
    license_url: Mapped[str] = mapped_column(Text)
    attribution: Mapped[str] = mapped_column(Text)


class MetalCollectionSlot(Base):
    __tablename__ = "metal_collection_slots"
    __table_args__ = (
        Index("ix_metal_collection_slots_review", "review_revision"),
        CheckConstraint(
            "isfinite(utc_day) AND isfinite(reserved_at) AND isfinite(deadline)"
            " AND (reserved_at AT TIME ZONE 'UTC')::date = utc_day"
            " AND CASE slot"
            "    WHEN 1 THEN (reserved_at AT TIME ZONE 'UTC')::time >= TIME '00:15'"
            "            AND (reserved_at AT TIME ZONE 'UTC')::time < TIME '03:55'"
            "    WHEN 2 THEN (reserved_at AT TIME ZONE 'UTC')::time >= TIME '03:55'"
            "            AND (reserved_at AT TIME ZONE 'UTC')::time < TIME '04:00' ELSE false END"
            " AND deadline > reserved_at AND deadline <= reserved_at + INTERVAL '5 seconds'"
            " AND deadline <= ((utc_day + TIME '04:00') AT TIME ZONE 'UTC')",
            name="window",
        ),
        CheckConstraint(
            "(state = 'reserved' AND finished_at IS NULL"
            " AND byte_count IS NULL AND results IS NULL)"
            " OR (state IN ('complete','failed') AND finished_at IS NOT NULL"
            "     AND isfinite(finished_at) AND finished_at >= reserved_at"
            "     AND (byte_count IS NULL OR byte_count BETWEEN 0 AND 2097153)"
            "     AND results IS NOT NULL AND jsonb_typeof(results) = 'object'"
            "     AND pg_column_size(results) <= 2048)",
            name="state",
        ),
    )

    utc_day: Mapped[date] = mapped_column(Date, primary_key=True)
    slot: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    review_revision: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("metal_source_reviews.revision", name="fk_metal_collection_slots_review"),
    )
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text)
    byte_count: Mapped[int | None] = mapped_column(Integer)
    results: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))


class MetalFillFacts(Base):
    __tablename__ = "metal_fill_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["trade_id", "portfolio_id", "coin_id", "user_id"],
            ["trades.id", "trades.portfolio_id", "trades.coin_id", "trades.user_id"],
            name="fk_metal_fill_facts_trade_identity",
        ),
        ForeignKeyConstraint(
            ["observation_id", "coin_id"],
            ["metal_observations.id", "metal_observations.coin_id"],
            name="fk_metal_fill_facts_observation_coin",
        ),
        Index("ix_metal_fill_facts_observation_coin", "observation_id", "coin_id"),
        CheckConstraint("confirmation_digest ~ '^[0-9a-f]{64}$'", name="digest"),
        CheckConstraint(
            "cash_before >= 0 AND cash_before < 1e12 AND cash_before = trunc(cash_before, 2)"
            " AND cash_after >= 0 AND cash_after < 1e12 AND cash_after = trunc(cash_after, 2)",
            name="cash",
        ),
        CheckConstraint(
            "quantity_before >= 0 AND quantity_before < 1e12"
            " AND quantity_before = trunc(quantity_before, 3)"
            " AND quantity_after >= 0 AND quantity_after < 1e12"
            " AND quantity_after = trunc(quantity_after, 3)",
            name="quantity",
        ),
        CheckConstraint(
            "basis_before >= 0 AND basis_before < 1e12 AND basis_before = trunc(basis_before, 2)"
            " AND basis_after >= 0 AND basis_after < 1e12 AND basis_after = trunc(basis_after, 2)"
            " AND (quantity_before > 0 OR basis_before = 0)"
            " AND (quantity_after > 0 OR basis_after = 0)",
            name="basis",
        ),
    )

    trade_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    portfolio_id: Mapped[int] = mapped_column(BigInteger)
    coin_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    observation_id: Mapped[int] = mapped_column(BigInteger)
    confirmation_digest: Mapped[str] = mapped_column(Text)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cash_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cash_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    quantity_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    quantity_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
