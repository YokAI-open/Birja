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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BondIssue(Base):
    """Stable public bond identity and the currently published input."""

    __tablename__ = "bond_issues"
    __table_args__ = (
        UniqueConstraint("id", "coin_id", name="uq_bond_issues_id_coin"),
        ForeignKeyConstraint(
            ["active_input_version_id", "id"],
            ["bond_input_versions.id", "bond_input_versions.issue_id"],
            name="fk_bond_issues_active_input",
            use_alter=True,
        ),
        CheckConstraint("issue_key ~ '^[a-z0-9][a-z0-9-]{0,62}$'", name="issue_key_format"),
        CheckConstraint("category IN ('treasury', 'corporate')", name="category_known"),
        CheckConstraint("length(btrim(issuer)) BETWEEN 1 AND 128", name="issuer_length"),
        CheckConstraint(
            "display_identifier IS NULL OR length(btrim(display_identifier)) BETWEEN 1 AND 80",
            name="display_identifier_length",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    issue_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    coin_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("coins.id"), unique=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    issuer: Mapped[str] = mapped_column(Text, nullable=False)
    display_identifier: Mapped[str | None] = mapped_column(Text)
    active_input_version_id: Mapped[int | None] = mapped_column(BigInteger)


class BondInputVersion(Base):
    """Reviewed, lossless replay inputs retained after publication changes."""

    __tablename__ = "bond_input_versions"
    __table_args__ = (
        UniqueConstraint("id", "issue_id", name="uq_bond_input_versions_id_issue"),
        UniqueConstraint("issue_id", "digest", name="uq_bond_input_versions_issue_digest"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest_format"),
        CheckConstraint("source_digest ~ '^[0-9a-f]{64}$'", name="source_digest_format"),
        CheckConstraint("terms_revision ~ '^[0-9a-f]{64}$'", name="terms_revision_format"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    issue_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("bond_issues.id"))
    digest: Mapped[str] = mapped_column(Text)
    source_digest: Mapped[str] = mapped_column(Text)
    terms_revision: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(Text)
    observed_on: Mapped[date] = mapped_column(Date)
    model_version: Mapped[str] = mapped_column(Text)
    calendar_version: Mapped[str] = mapped_column(Text)
    policy_version: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)


class BondFillFacts(Base):
    """Immutable pricing inputs and reconciliation amounts for one shared fill."""

    __tablename__ = "bond_fill_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["trade_id", "portfolio_id", "coin_id", "user_id"],
            ["trades.id", "trades.portfolio_id", "trades.coin_id", "trades.user_id"],
            name="fk_bond_fill_facts_trade_identity",
        ),
        ForeignKeyConstraint(
            ["issue_id", "coin_id"],
            ["bond_issues.id", "bond_issues.coin_id"],
            name="fk_bond_fill_facts_issue_coin",
        ),
        ForeignKeyConstraint(
            ["input_version_id", "issue_id"],
            ["bond_input_versions.id", "bond_input_versions.issue_id"],
            name="fk_bond_fill_facts_input_issue",
        ),
        Index("ix_bond_fill_facts_issue_coin", "issue_id", "coin_id"),
        Index("ix_bond_fill_facts_input_issue", "input_version_id", "issue_id"),
        CheckConstraint(
            "confirmation_digest ~ '^[0-9a-f]{64}$'", name="confirmation_digest_format"
        ),
        CheckConstraint(
            "clean_per_100 > 0 AND clean_per_100 < 1e14 "
            "AND accrued_per_100 >= 0 AND dirty_per_100 > 0 AND dirty_per_100 < 1e14 "
            "AND abs(dirty_per_100 - clean_per_100 - accrued_per_100) < 1e-48",
            name="unit_economics",
        ),
        CheckConstraint(
            "cash_before >= 0 AND cash_before < 1e12 "
            "AND cash_after >= 0 AND cash_after < 1e12 "
            "AND cash_before = round(cash_before, 2) AND cash_after = round(cash_after, 2)",
            name="cash_balances",
        ),
        CheckConstraint(
            "face_before >= 0 AND face_before < 1e12 AND face_after >= 0 AND face_after < 1e12",
            name="face_balances",
        ),
        CheckConstraint(
            "basis_before >= 0 AND basis_before < 1e12 AND basis_after >= 0 AND basis_after < 1e12 "
            "AND basis_before = round(basis_before, 2) AND basis_after = round(basis_after, 2) "
            "AND (face_before > 0 OR basis_before = 0) AND (face_after > 0 OR basis_after = 0)",
            name="cost_basis",
        ),
    )

    trade_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    portfolio_id: Mapped[int] = mapped_column(BigInteger)
    coin_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    issue_id: Mapped[int] = mapped_column(BigInteger)
    input_version_id: Mapped[int] = mapped_column(BigInteger)
    confirmation_digest: Mapped[str] = mapped_column(Text)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    clean_per_100: Mapped[Decimal] = mapped_column(Numeric)
    accrued_per_100: Mapped[Decimal] = mapped_column(Numeric)
    dirty_per_100: Mapped[Decimal] = mapped_column(Numeric)
    cash_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cash_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    face_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    face_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
