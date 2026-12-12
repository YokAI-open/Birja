from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Coin(Base):
    """The curated coin list (D-01), kept as data."""

    __tablename__ = "coins"
    __table_args__ = (
        CheckConstraint("symbol = upper(symbol)", name="symbol_upper"),
        CheckConstraint(
            "CASE WHEN asset_class = 'stock' AND left(symbol, 1) = '@' THEN "
            "CASE WHEN symbol ~ '^@[1-9][0-9]{0,18}$' THEN "
            "substring(symbol FROM 2)::numeric <= 9223372036854775807 ELSE false END "
            "ELSE length(symbol) >= 1 AND length(symbol) <= 10 END",
            name="symbol_length",
        ),
        CheckConstraint("length(name) BETWEEN 1 AND 64", name="name_length"),
        CheckConstraint("length(kraken_pair) BETWEEN 1 AND 32", name="kraken_pair_length"),
        CheckConstraint(
            "asset_class IN ('crypto', 'stock', 'bond', 'metal')", name="asset_class_known"
        ),
        CheckConstraint(
            "(asset_class = 'crypto' AND kraken_pair IS NOT NULL) OR "
            "(asset_class IN ('stock', 'bond') AND kraken_pair IS NULL) OR "
            "(asset_class = 'metal' AND kraken_pair IS NULL AND symbol IN ('XAU', 'XAG', 'XPT'))",
            name="asset_kraken_mapping",
        ),
        UniqueConstraint("asset_class", "symbol", name="uq_coins_asset_class_symbol"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    asset_class: Mapped[str] = mapped_column(Text, nullable=False, server_default="crypto")
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Both the Ticker request pair and the key in Kraken's response.
    kraken_pair: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())


class Price(Base):
    """Latest good mid price per coin (D-05: mid only, no history)."""

    __tablename__ = "prices"
    __table_args__ = (
        CheckConstraint("mid > 0", name="mid_positive"),
        CheckConstraint("source IN ('kraken', 'fake')", name="source_known"),
    )

    coin_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("coins.id"), primary_key=True)
    mid: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
