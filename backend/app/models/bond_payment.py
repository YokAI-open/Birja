"""Retained provenance, stable obligations and virtual bond payments."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BondContractReview(Base):
    __tablename__ = "bond_contract_reviews"
    __table_args__ = (
        UniqueConstraint("id", "issue_id", name="uq_bond_contract_reviews_id_issue"),
        CheckConstraint(
            "terms_revision ~ '^[0-9a-f]{64}$' AND schedule_fingerprint ~ '^[0-9a-f]{64}$' "
            "AND source_digest ~ '^[0-9a-f]{64}$'",
            name="digests",
        ),
        CheckConstraint(
            "length(btrim(source_id)) >= 1 AND length(btrim(source_id)) <= 128 "
            "AND length(btrim(source_version)) >= 1 AND length(btrim(source_version)) <= 128 "
            "AND length(btrim(review_scope)) >= 1 AND length(btrim(review_scope)) <= 128",
            name="source",
        ),
        CheckConstraint(
            "isfinite(verified_at) AND isfinite(valid_until) AND verified_at < valid_until",
            name="validity",
        ),
        CheckConstraint(
            "jsonb_typeof(payload) = 'object' AND jsonb_typeof(evidence) = 'object'", name="objects"
        ),
        Index(
            "ix_bond_contract_reviews_issue_verified",
            "issue_id",
            text("verified_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("bond_issues.id", name="fk_bond_contract_reviews_issue")
    )
    terms_revision: Mapped[str] = mapped_column(Text)
    schedule_fingerprint: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(Text)
    source_digest: Mapped[str] = mapped_column(Text)
    review_scope: Mapped[str] = mapped_column(Text)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    evidence: Mapped[dict[str, object]] = mapped_column(JSONB)


class BondContractHead(Base):
    __tablename__ = "bond_contract_heads"
    __table_args__ = (
        ForeignKeyConstraint(
            ["review_id", "issue_id"],
            ["bond_contract_reviews.id", "bond_contract_reviews.issue_id"],
            name="fk_bond_contract_heads_review",
        ),
        ForeignKeyConstraint(
            ["hold_review_id", "issue_id"],
            ["bond_contract_reviews.id", "bond_contract_reviews.issue_id"],
            name="fk_bond_contract_heads_hold_review",
        ),
        CheckConstraint(
            "isfinite(changed_at) AND ((review_id IS NOT NULL AND hold_review_id IS NULL "
            "AND hold_reason IS NULL) OR (hold_review_id IS NOT NULL AND hold_reason IS NOT NULL "
            "AND length(btrim(hold_reason)) BETWEEN 1 AND 128))",
            name="state",
        ),
    )

    issue_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("bond_issues.id", name="fk_bond_contract_heads_issue"),
        primary_key=True,
        autoincrement=False,
    )
    review_id: Mapped[int | None] = mapped_column(BigInteger)
    hold_review_id: Mapped[int | None] = mapped_column(BigInteger)
    hold_reason: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BondObligation(Base):
    __tablename__ = "bond_obligations"
    __table_args__ = (
        UniqueConstraint("issue_id", "kind", "nominal_on", name="uq_bond_obligations_slot"),
        UniqueConstraint(
            "id", "issue_id", "kind", "due_on", name="uq_bond_obligations_receipt_identity"
        ),
        ForeignKeyConstraint(
            ["review_id", "issue_id"],
            ["bond_contract_reviews.id", "bond_contract_reviews.issue_id"],
            name="fk_bond_obligations_review",
        ),
        CheckConstraint(
            "isfinite(nominal_on) AND isfinite(due_on) AND due_on >= nominal_on "
            "AND isfinite(cutoff_at) AND isfinite(payable_at) AND cutoff_at <= payable_at "
            "AND (payable_at AT TIME ZONE 'America/New_York')::date = due_on",
            name="dates",
        ),
        CheckConstraint(
            "(kind = 'coupon' AND coupon_percent IS NOT NULL AND coupon_percent > 0 "
            "AND coupon_percent < 100) OR (kind = 'principal' AND coupon_percent IS NULL)",
            name="rate",
        ),
        Index(
            "uq_bond_obligations_principal",
            "issue_id",
            unique=True,
            postgresql_where=text("kind = 'principal'"),
        ),
        Index("ix_bond_obligations_due", "due_on", "issue_id", "id"),
        Index("ix_bond_obligations_review", "review_id", "issue_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    issue_id: Mapped[int] = mapped_column(BigInteger)
    review_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(Text)
    nominal_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payable_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    coupon_percent: Mapped[Decimal | None] = mapped_column(Numeric)


# Revision 0031 adds a scoped reference key and retained-fill lookup to the existing ledger.
_fills = Base.metadata.tables["bond_fill_facts"]
_fills.append_constraint(
    UniqueConstraint(
        "trade_id",
        "issue_id",
        "portfolio_id",
        "user_id",
        name="uq_bond_fill_facts_cutoff_identity",
    )
)
Index(
    "ix_bond_fill_facts_cutoff",
    _fills.c.issue_id,
    _fills.c.portfolio_id,
    _fills.c.user_id,
    _fills.c.executed_at.desc(),
    _fills.c.trade_id.desc(),
    postgresql_include=["face_after"],
)


class BondPaymentReceipt(Base):
    __tablename__ = "bond_payment_receipts"
    __table_args__ = (
        UniqueConstraint(
            "portfolio_id", "obligation_id", name="uq_bond_payment_receipts_obligation"
        ),
        ForeignKeyConstraint(
            ["obligation_id", "issue_id", "kind", "effective_on"],
            [
                "bond_obligations.id",
                "bond_obligations.issue_id",
                "bond_obligations.kind",
                "bond_obligations.due_on",
            ],
            name="fk_bond_payment_receipts_obligation",
        ),
        ForeignKeyConstraint(
            ["review_id", "issue_id"],
            ["bond_contract_reviews.id", "bond_contract_reviews.issue_id"],
            name="fk_bond_payment_receipts_review",
        ),
        ForeignKeyConstraint(
            ["portfolio_id", "user_id"],
            ["accounts.id", "accounts.user_id"],
            name="fk_bond_payment_receipts_account",
        ),
        ForeignKeyConstraint(
            ["cutoff_fill_id", "issue_id", "portfolio_id", "user_id"],
            [
                "bond_fill_facts.trade_id",
                "bond_fill_facts.issue_id",
                "bond_fill_facts.portfolio_id",
                "bond_fill_facts.user_id",
            ],
            name="fk_bond_payment_receipts_cutoff",
        ),
        CheckConstraint("isfinite(recorded_at)", name="time"),
        CheckConstraint(
            "amount > 0 AND amount = round(amount, 2) "
            "AND cash_before >= 0 AND cash_before = round(cash_before, 2) "
            "AND cash_after = cash_before + amount AND cash_after < 1e12",
            name="cash",
        ),
        CheckConstraint(
            "credited_face > 0 AND credited_face < 1e12 "
            "AND face_before >= 0 AND face_before < 1e12 AND face_after >= 0 AND face_after < 1e12 "
            "AND basis_before >= 0 AND basis_before < 1e12 "
            "AND basis_before = round(basis_before, 2) "
            "AND basis_after >= 0 AND basis_after < 1e12 AND basis_after = round(basis_after, 2) "
            "AND (face_before > 0 OR basis_before = 0) AND (face_after > 0 OR basis_after = 0)",
            name="holding",
        ),
        CheckConstraint(
            "(kind = 'coupon' AND cutoff_fill_id IS NOT NULL AND face_before = face_after "
            "AND basis_before = basis_after) OR (kind = 'principal' AND cutoff_fill_id IS NULL "
            "AND credited_face = face_before AND amount = credited_face AND face_after = 0 "
            "AND basis_after = 0)",
            name="effect",
        ),
        Index(
            "ix_bond_payment_receipts_history",
            "portfolio_id",
            "user_id",
            text("effective_on DESC"),
            text("id DESC"),
        ),
        Index("ix_bond_payment_receipts_group", "issue_id", "portfolio_id", "effective_on", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    obligation_id: Mapped[int] = mapped_column(BigInteger)
    issue_id: Mapped[int] = mapped_column(BigInteger)
    review_id: Mapped[int] = mapped_column(BigInteger)
    portfolio_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(Text)
    effective_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cutoff_fill_id: Mapped[int | None] = mapped_column(BigInteger)
    credited_face: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cash_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    cash_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    face_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    face_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_before: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    basis_after: Mapped[Decimal] = mapped_column(Numeric(20, 8))
