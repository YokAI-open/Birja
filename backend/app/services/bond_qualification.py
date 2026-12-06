"""Pure qualification for reviewed USD fixed-coupon issues and benchmark models."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

Cohort = Literal["treasury", "corporate"]
DayCount = Literal["actual_actual", "thirty_360"]

_NEW_YORK = ZoneInfo("America/New_York")
_MAX_FACE = Decimal("999999999999")


class BondRefused(ValueError):
    """Stable reason for evidence, price or affordability refusal."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class CouponPayment:
    nominal_date: date
    payment_date: date
    entitlement_cutoff: datetime


@dataclass(frozen=True)
class IssueReview:
    issue_id: str
    identifier: str
    terms_revision: str
    reviewed_at: datetime
    valid_until: datetime
    outstanding: bool
    high_grade: bool


@dataclass(frozen=True)
class TreasuryAuctionTerms:
    """Reviewed normalized auction row. Announcements may have missing terms."""

    identifier: str
    issue_date: date
    dated_date: date
    maturity_date: date
    first_coupon_date: date | None
    coupon_percent: Decimal | None
    minimum_face: Decimal | None
    face_increment: Decimal | None
    reopening: bool


@dataclass(frozen=True)
class IssueTerms:
    issue_id: str
    identifier: str
    cohort: Cohort
    currency: str
    dated_date: date
    issue_date: date
    first_coupon_date: date
    maturity_date: date
    coupon_percent: Decimal
    day_count: DayCount
    minimum_face: Decimal
    face_increment: Decimal
    schedule: tuple[CouponPayment, ...]
    terms_revision: str
    entitlement_basis: str
    settlement_policy: str
    restriction: str
    review: IssueReview
    treasury_rows: tuple[TreasuryAuctionTerms, ...] = ()

    def valid_face(self, face: Decimal) -> bool:
        return (
            _whole_face(face)
            and _whole_face(self.minimum_face)
            and _whole_face(self.face_increment)
            and face >= self.minimum_face
            and (int(face) - int(self.minimum_face)) % int(self.face_increment) == 0
        )


def _whole_face(value: Decimal) -> bool:
    return (
        isinstance(value, Decimal)
        and value.is_finite()
        and 0 < value <= _MAX_FACE
        and value == value.to_integral_value()
    )


def _utc(value: datetime) -> bool:
    return value.utcoffset() == timedelta(0)


def _digest(value: str) -> bool:
    return re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _validate_schedule(terms: IssueTerms) -> None:
    rows = terms.schedule
    if not rows:
        raise BondRefused("terms_incomplete")
    if (
        len(rows) > 60
        or rows[0].nominal_date != terms.first_coupon_date
        or rows[-1].nominal_date != terms.maturity_date
    ):
        raise BondRefused("invalid_payment_schedule")
    previous_nominal = terms.dated_date
    previous_payment = terms.issue_date
    for row in rows:
        months = (row.nominal_date.year - previous_nominal.year) * 12 + (
            row.nominal_date.month - previous_nominal.month
        )
        # Phase 28 admits regular semiannual schedules on fixed day numbers.
        if (
            months != 6
            or row.nominal_date.day != previous_nominal.day
            or row.payment_date <= previous_payment
            or not timedelta(0) <= row.payment_date - row.nominal_date <= timedelta(days=7)
            or not _utc(row.entitlement_cutoff)
            or not previous_payment
            <= row.entitlement_cutoff.astimezone(_NEW_YORK).date()
            < row.payment_date
        ):
            raise BondRefused("invalid_payment_schedule")
        previous_nominal = row.nominal_date
        previous_payment = row.payment_date


def _validate_auction(
    terms: IssueTerms, rows: tuple[TreasuryAuctionTerms, ...], local_date: date
) -> None:
    original_found = False
    for row in rows:
        if row.identifier != terms.identifier or row.issue_date > local_date:
            continue
        if (
            row.coupon_percent is None
            or row.minimum_face is None
            or row.face_increment is None
            or (not row.reopening and row.first_coupon_date is None)
        ):
            raise BondRefused("terms_incomplete")
        if (
            row.dated_date != terms.dated_date
            or row.maturity_date != terms.maturity_date
            or row.coupon_percent != terms.coupon_percent
            or row.minimum_face != terms.minimum_face
            or row.face_increment != terms.face_increment
        ):
            raise BondRefused("terms_conflict")
        if row.reopening:
            if not terms.issue_date < row.issue_date < terms.maturity_date:
                raise BondRefused("terms_conflict")
            continue
        if row.issue_date != terms.issue_date or row.first_coupon_date != terms.first_coupon_date:
            raise BondRefused("terms_conflict")
        original_found = True
    if not original_found:
        raise BondRefused("terms_incomplete")


def validate_terms(
    terms: IssueTerms,
    *,
    as_of: datetime,
    treasury_rows: tuple[TreasuryAuctionTerms, ...] | None = None,
) -> None:
    """Require an original issue, matching current review and a supported cash schedule."""
    if not _utc(as_of):
        raise BondRefused("invalid_as_of")
    if (
        not terms.issue_id.strip()
        or not terms.identifier.strip()
        or not terms.entitlement_basis.strip()
        or not _digest(terms.terms_revision)
    ):
        raise BondRefused("terms_incomplete")
    day_counts = {"treasury": "actual_actual", "corporate": "thirty_360"}
    if (
        terms.currency != "USD"
        or day_counts.get(terms.cohort) != terms.day_count
        or not terms.coupon_percent.is_finite()
        or not 0 < terms.coupon_percent <= 100
        or terms.restriction != "plain_fixed_coupon"
        or terms.settlement_policy != "hold_from_cutoff_to_payment"
    ):
        raise BondRefused("terms_unsupported")
    local_date = as_of.astimezone(_NEW_YORK).date()
    if terms.maturity_date <= local_date:
        raise BondRefused("terms_matured")
    if not terms.dated_date <= terms.issue_date <= local_date < terms.maturity_date:
        raise BondRefused("terms_unissued")
    if not terms.issue_date < terms.first_coupon_date <= terms.maturity_date:
        raise BondRefused("invalid_payment_schedule")
    review = terms.review
    if (review.issue_id, review.identifier, review.terms_revision) != (
        terms.issue_id,
        terms.identifier,
        terms.terms_revision,
    ):
        raise BondRefused("terms_conflict")
    if not review.outstanding or (terms.cohort == "corporate" and not review.high_grade):
        raise BondRefused("terms_unsupported")
    if not _utc(review.reviewed_at) or not _utc(review.valid_until):
        raise BondRefused("invalid_review_clock")
    if as_of < review.reviewed_at:
        raise BondRefused("terms_review_future")
    if not review.reviewed_at.astimezone(_NEW_YORK).date() >= terms.issue_date:
        raise BondRefused("terms_review_unissued")
    if as_of >= review.valid_until:
        raise BondRefused("terms_review_expired")
    if not terms.valid_face(terms.minimum_face):
        raise BondRefused("invalid_face_lot")
    _validate_schedule(terms)
    if terms.cohort == "treasury":
        rows = terms.treasury_rows if treasury_rows is None else treasury_rows
        _validate_auction(terms, rows, local_date)
