"""Verify an issue's contractual dates independently of price inputs."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from app.services.bond_qualification import (
    BondRefused,
    EvidenceModel,
    IssueTerms,
    SourceReference,
    TermsEvidence,
    terms_revision,
    validate_terms,
)

_NEW_YORK = ZoneInfo("America/New_York")
_DAY = timedelta(days=1)
_MAX_REVIEW_VALIDITY = timedelta(days=31)
_BANKING_SOURCES = {
    "federal_reserve": "https://www.frbservices.org/about/holiday-schedules/",
    "new_york_banking": "https://www.nysenate.gov/legislation/laws/GCN/24",
}


class PaymentCalendar(EvidenceModel):
    kind: Literal["federal_reserve", "new_york_banking"]
    source: SourceReference
    coverage_start: date
    coverage_end: date
    closed_dates: Annotated[tuple[date, ...], Field(max_length=400)]

    def business_day(self, day: date) -> bool:
        if not self.coverage_start <= day <= self.coverage_end:
            raise BondRefused("payment_calendar_out_of_range")
        return day.weekday() < 5 and day not in self.closed_dates


class ContractReviewPacket(TermsEvidence):
    schema_version: Literal[1]
    review_scope: Literal["terms_payments_and_retention"]
    banking_calendar: PaymentCalendar
    resolves_review_id: Annotated[int, Field(gt=0)] | None = None

    @property
    def issue_key(self) -> str:
        return self.terms.issue_id


@dataclass(frozen=True, slots=True)
class ContractObligation:
    kind: Literal["coupon", "principal"]
    nominal_on: date
    due_on: date
    cutoff_at: datetime
    payable_at: datetime
    coupon_percent: Decimal | None


@dataclass(frozen=True, slots=True)
class ContractSchedule:
    fingerprint: str
    obligations: tuple[ContractObligation, ...]
    hold_reason: str | None


def _clock(day: date, at: time) -> datetime:
    return datetime.combine(day, at, _NEW_YORK).astimezone(UTC)


def _fourth_preceding_business_day(day: date, calendar: PaymentCalendar) -> date:
    remaining = 4
    while remaining:
        day -= _DAY
        if calendar.business_day(day):
            remaining -= 1
    return day


def _decimal(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def schedule_fingerprint(terms: IssueTerms) -> str:
    """Compare exact contract economics regardless of evidence revision and price."""
    data = (
        terms.issue_id,
        terms.identifier,
        terms.cohort,
        terms.currency,
        terms.dated_date.isoformat(),
        terms.issue_date.isoformat(),
        terms.first_coupon_date.isoformat(),
        terms.maturity_date.isoformat(),
        _decimal(terms.coupon_percent),
        terms.day_count,
        _decimal(terms.minimum_face),
        _decimal(terms.face_increment),
        terms.settlement_policy,
        terms.restriction,
        [
            (
                row.nominal_date.isoformat(),
                row.payment_date.isoformat(),
                row.entitlement_cutoff.astimezone(UTC).isoformat(),
            )
            for row in terms.schedule
        ],
    )
    return sha256(json.dumps(data, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def derive_contract_schedule(packet: ContractReviewPacket, *, as_of: datetime) -> ContractSchedule:
    """Check normalized terms, calendars and cutoff conventions before admission."""
    terms = packet.terms
    if terms.terms_revision != terms_revision(packet):
        raise BondRefused("terms_revision_mismatch")
    validate_terms(terms, as_of=as_of, for_payment=True)
    if (
        terms.review.valid_until - terms.review.reviewed_at > _MAX_REVIEW_VALIDITY
        or terms.coupon_percent >= 100
    ):
        raise BondRefused("contract_review_validity")
    calendar = packet.banking_calendar
    expected_calendar = "federal_reserve" if terms.cohort == "treasury" else "new_york_banking"
    if (
        calendar.kind != expected_calendar
        or calendar.source.source_url != _BANKING_SOURCES[calendar.kind]
    ):
        raise BondRefused("payment_calendar_mismatch")
    if (
        not 0 <= (calendar.coverage_end - calendar.coverage_start).days <= 31 * 366
        or tuple(sorted(set(calendar.closed_dates))) != calendar.closed_dates
        or any(
            not calendar.coverage_start <= day <= calendar.coverage_end or day.weekday() > 4
            for day in calendar.closed_dates
        )
    ):
        raise BondRefused("invalid_payment_calendar")

    obligations = []
    for row in terms.schedule:
        due = row.nominal_date
        while not calendar.business_day(due) and due < row.payment_date:
            due += _DAY
        if terms.cohort == "treasury":
            cutoff_day = _fourth_preceding_business_day(due, calendar)
            cutoff = _clock(cutoff_day, time.min)
        else:
            cutoff_day = row.nominal_date - timedelta(days=15)
            if not calendar.coverage_start <= cutoff_day <= calendar.coverage_end:
                raise BondRefused("payment_calendar_out_of_range")
            cutoff = _clock(cutoff_day, time(17))
        if (
            due != row.payment_date
            or not calendar.business_day(due)
            or cutoff != row.entitlement_cutoff
        ):
            raise BondRefused("payment_schedule_conflict")
        obligations.append(
            ContractObligation(
                "coupon", row.nominal_date, due, cutoff, _clock(due, time.min), terms.coupon_percent
            )
        )
    principal = replace(obligations[-1], kind="principal", coupon_percent=None)
    obligations.append(principal)
    hold_reason = None
    # A review made after the scheduled payment can attest ordinary maturity.
    # An earlier review of the same status needs reconciliation even if delivered later.
    if not terms.review.outstanding and terms.review.reviewed_at < principal.payable_at:
        hold_reason = "contract_not_outstanding"
    return ContractSchedule(schedule_fingerprint(terms), tuple(obligations), hold_reason)
