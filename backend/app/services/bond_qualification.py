"""Pure qualification for reviewed USD fixed-coupon issues and benchmark models."""

from __future__ import annotations

import json
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from app.services.accounts import STARTING_CASH
from app.services.trade_math import Q2

Cohort = Literal["treasury", "corporate"]
DayCount = Literal["actual_actual", "thirty_360"]
PriceModel = Literal["treasury_cmt_ytm_v1", "corporate_hqm_spot_v1"]

_NEW_YORK = ZoneInfo("America/New_York")
_MAX_FACE = Decimal("999999999999")
_PAR = Decimal(100)
_HALF_YEAR = Decimal("0.5")
_DECIMAL_CONTEXT = Context(prec=64, rounding=ROUND_HALF_EVEN)
_COHORT_SOURCES = {"treasury": "treasury_cmt", "corporate": "treasury_hqm_eom"}
_PRICE_USES = frozenset({"collection", "display", "derivation", "retention"})
_CMT_URL = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
_HQM_URL = "https://home.treasury.gov/system/files/226/hqmeom_24_28.xls"
BENCHMARK_URLS = {"treasury_cmt": _CMT_URL, "treasury_hqm_eom": _HQM_URL}

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
HttpsReference = Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=1024)]
Label = Annotated[str, Field(min_length=1, max_length=512)]


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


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
class CurvePoint:
    tenor_years: Decimal
    rate_percent: Decimal


@dataclass(frozen=True)
class SourceUseReview:
    source_id: str
    source_version: str
    reviewed_at: datetime
    valid_until: datetime
    purposes: frozenset[str]


@dataclass(frozen=True)
class CurveObservation:
    cohort: Cohort
    source_id: str
    source_version: str
    observed_on: date
    acquired_at: datetime
    digest: str
    points: tuple[CurvePoint, ...]
    use_review: SourceUseReview | None = None


@dataclass(frozen=True)
class FreshnessPolicy:
    cohort: Cohort
    source_id: str
    source_version: str
    policy_version: str
    calendar_version: str
    coverage_start: date
    coverage_end: date
    business_days: tuple[date, ...]
    publication_time: time
    monthly_release_business_day: int | None
    grace_business_days: int
    max_age_days: int


@dataclass(frozen=True)
class BondPrice:
    price_kind: Literal["modeled"]
    model_version: PriceModel
    valuation_date: date
    clean_per_100: Decimal
    dirty_per_100: Decimal
    accrued_per_100: Decimal
    minimum_cash_usd: Decimal


@dataclass(frozen=True)
class QualificationEvidence:
    """Provenance and validity horizon for the inputs to a single qualification.

    ``expires_at`` bounds input use. A new valuation date or entitlement
    decision requires a fresh qualification even within that horizon.
    """

    issue_id: str
    identifier: str
    cohort: Cohort
    terms_revision: str
    source_id: str
    source_version: str
    source_digest: str
    observed_on: date
    acquired_at: datetime
    age_days: int
    observation_expires_at: datetime
    expires_at: datetime
    policy_version: str
    calendar_version: str


@dataclass(frozen=True)
class Qualification:
    reason: str
    price: BondPrice | None = None
    evidence: QualificationEvidence | None = None

    @property
    def allowed(self) -> bool:
        return self.price is not None and self.evidence is not None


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


def _validate_contract(terms: IssueTerms, local_date: date, *, for_payment: bool = False) -> None:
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
    if terms.maturity_date <= local_date and not for_payment:
        raise BondRefused("terms_matured")
    if not terms.dated_date <= terms.issue_date <= local_date:
        raise BondRefused("terms_unissued")
    if not terms.issue_date < terms.first_coupon_date <= terms.maturity_date:
        raise BondRefused("invalid_payment_schedule")
    if not terms.valid_face(terms.minimum_face):
        raise BondRefused("invalid_face_lot")
    _validate_schedule(terms)


def validate_terms(
    terms: IssueTerms,
    *,
    as_of: datetime,
    treasury_rows: tuple[TreasuryAuctionTerms, ...] | None = None,
    for_payment: bool = False,
) -> None:
    """Require an original issue, matching current review and a supported cash schedule."""
    if not _utc(as_of):
        raise BondRefused("invalid_as_of")
    local_date = as_of.astimezone(_NEW_YORK).date()
    _validate_contract(terms, local_date, for_payment=for_payment)
    review = terms.review
    if (review.issue_id, review.identifier, review.terms_revision) != (
        terms.issue_id,
        terms.identifier,
        terms.terms_revision,
    ):
        raise BondRefused("terms_conflict")
    mature_payment = for_payment and local_date >= terms.schedule[-1].payment_date
    if (not mature_payment and not review.outstanding) or (
        not for_payment and terms.cohort == "corporate" and not review.high_grade
    ):
        raise BondRefused("terms_unsupported")
    if not _utc(review.reviewed_at) or not _utc(review.valid_until):
        raise BondRefused("invalid_review_clock")
    if as_of < review.reviewed_at:
        raise BondRefused("terms_review_future")
    if review.reviewed_at.astimezone(_NEW_YORK).date() < terms.issue_date:
        raise BondRefused("terms_review_unissued")
    if as_of >= review.valid_until:
        raise BondRefused("terms_review_expired")
    if terms.cohort == "treasury":
        rows = terms.treasury_rows if treasury_rows is None else treasury_rows
        _validate_auction(terms, rows, local_date)


def _check_curve(observation: CurveObservation) -> None:
    if not 2 <= len(observation.points) <= 200:
        raise BondRefused("invalid_curve")
    previous = Decimal(0)
    for point in observation.points:
        if (
            not point.tenor_years.is_finite()
            or not previous < point.tenor_years <= 100
            or not point.rate_percent.is_finite()
            or not -100 < point.rate_percent <= 100
        ):
            raise BondRefused("invalid_curve")
        previous = point.tenor_years
    if observation.cohort == "corporate" and observation.points[0].tenor_years != _HALF_YEAR:
        raise BondRefused("invalid_curve")


def _rate_at(points: tuple[CurvePoint, ...], years: Decimal) -> Decimal:
    if not points[0].tenor_years <= years <= points[-1].tenor_years:
        raise BondRefused("curve_out_of_range")
    for left, right in zip(points, points[1:], strict=False):
        if years <= right.tenor_years:
            fraction = (years - left.tenor_years) / (right.tenor_years - left.tenor_years)
            return (left.rate_percent + fraction * (right.rate_percent - left.rate_percent)) / _PAR
    raise BondRefused("curve_out_of_range")


def _thirty_360_days(start: date, end: date) -> int:
    start_day = min(start.day, 30)
    end_day = min(end.day, 30) if start_day == 30 else end.day
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + end_day - start_day


def _cash_schedule(
    terms: IssueTerms, valuation_date: date
) -> tuple[date, tuple[CouponPayment, ...]]:
    previous = terms.dated_date
    for index, row in enumerate(terms.schedule):
        if row.payment_date > valuation_date:
            if row.entitlement_cutoff.astimezone(_NEW_YORK).date() <= valuation_date:
                # Date-only price evidence holds the whole cutoff day. Preserve the actual
                # cutoff in the terms for coupon settlement.
                raise BondRefused("entitlement_window")
            return previous, terms.schedule[index:]
        previous = row.nominal_date
    raise BondRefused("terms_matured")


def _treasury_price(
    nominal_start: date,
    valuation_date: date,
    future: tuple[CouponPayment, ...],
    coupon: Decimal,
    points: tuple[CurvePoint, ...],
) -> tuple[Decimal, Decimal]:
    # XRM §4 Eq. 4.8 uses nominal periods for Treasury yield. Cash dates
    # remain distinct in the terms and govern the entitlement hold.
    period_days = (future[0].nominal_date - nominal_start).days
    first_fraction = Decimal((future[0].nominal_date - valuation_date).days) / period_days
    years = _HALF_YEAR * (first_fraction + len(future) - 1)
    half_yield = _rate_at(points, years) / 2
    first_factor = 1 + first_fraction * half_yield
    regular_factor = 1 + half_yield
    if first_factor <= 0 or regular_factor <= 0:
        raise BondRefused("invalid_discount_factor")
    dirty = sum(
        (coupon + (_PAR if index == len(future) - 1 else 0))
        / (first_factor * regular_factor**index)
        for index in range(len(future))
    )
    accrued = coupon * Decimal((valuation_date - nominal_start).days) / period_days
    return Decimal(dirty), accrued


def _corporate_price(
    nominal_start: date,
    valuation_date: date,
    future: tuple[CouponPayment, ...],
    coupon: Decimal,
    points: tuple[CurvePoint, ...],
) -> tuple[Decimal, Decimal]:
    # Spot horizons use ACT/365 fixed through adjusted payment dates.
    # The HQM workbook begins at 0.5 years, so use that rate below 0.5.
    dirty = Decimal(0)
    for index, row in enumerate(future):
        years = Decimal((row.payment_date - valuation_date).days) / 365
        rate = _rate_at(points, max(_HALF_YEAR, years))
        divisor = 1 + rate * years if years < _HALF_YEAR else (1 + rate / 2) ** (2 * years)
        if divisor <= 0:
            raise BondRefused("invalid_discount_factor")
        dirty += (coupon + (_PAR if index == len(future) - 1 else 0)) / divisor
    accrued = coupon * _thirty_360_days(nominal_start, valuation_date) / 180
    return dirty, accrued


def price_bond(terms: IssueTerms, observation: CurveObservation, valuation_date: date) -> BondPrice:
    """Calculate explicitly modeled values from terms and dated rates without I/O."""
    _validate_contract(terms, valuation_date)
    if terms.cohort != observation.cohort:
        raise BondRefused("wrong_curve_cohort")
    _check_curve(observation)
    prior, future = _cash_schedule(terms, valuation_date)
    with localcontext(_DECIMAL_CONTEXT):
        coupon = terms.coupon_percent / 2
        if terms.cohort == "treasury":
            model: PriceModel = "treasury_cmt_ytm_v1"
            dirty, accrued = _treasury_price(
                prior, valuation_date, future, coupon, observation.points
            )
        else:
            model = "corporate_hqm_spot_v1"
            dirty, accrued = _corporate_price(
                prior, valuation_date, future, coupon, observation.points
            )
        clean = dirty - accrued
        minimum_cash = (dirty * terms.minimum_face / _PAR).quantize(Q2, rounding=ROUND_HALF_EVEN)
        if clean <= 0 or minimum_cash <= 0:
            raise BondRefused("invalid_model_price")
    return BondPrice("modeled", model, valuation_date, clean, dirty, accrued, minimum_cash)


def _validate_source_use(observation: CurveObservation, as_of: datetime) -> SourceUseReview:
    review = observation.use_review
    if (
        review is None
        or review.source_id != observation.source_id
        or review.source_version != observation.source_version
        or review.purposes != _PRICE_USES
    ):
        raise BondRefused("source_use_unreviewed")
    if not _utc(review.reviewed_at) or not _utc(review.valid_until):
        raise BondRefused("invalid_review_clock")
    if review.reviewed_at > as_of:
        raise BondRefused("source_use_future")
    if review.valid_until <= as_of:
        raise BondRefused("source_use_expired")
    return review


def _source_expiry(
    observation: CurveObservation, policy: FreshnessPolicy, valuation_date: date
) -> datetime:
    day = observation.observed_on
    if (
        not policy.policy_version.strip()
        or not policy.calendar_version.strip()
        or policy.publication_time.tzinfo is not None
        or not 1 <= policy.max_age_days <= 366
        or not 0 <= policy.grace_business_days <= 31
    ):
        raise BondRefused("invalid_freshness_policy")
    if not policy.coverage_start <= day <= valuation_date <= policy.coverage_end:
        raise BondRefused("calendar_out_of_range")
    if (
        not policy.business_days
        or tuple(sorted(set(policy.business_days))) != policy.business_days
        or any(
            not policy.coverage_start <= slot <= policy.coverage_end or slot.weekday() > 4
            for slot in policy.business_days
        )
    ):
        raise BondRefused("invalid_publication_calendar")

    release_slot = policy.monthly_release_business_day
    future_days = [slot for slot in policy.business_days if slot > day]
    if policy.cohort == "treasury":
        if release_slot is not None:
            raise BondRefused("invalid_freshness_policy")
        if day not in policy.business_days:
            raise BondRefused("invalid_observation_period")
        initial_index = 0
    else:
        if release_slot is None or not 1 <= release_slot <= 31:
            raise BondRefused("invalid_freshness_policy")
        if day.day != monthrange(day.year, day.month)[1]:
            raise BondRefused("invalid_observation_period")
        initial_index = release_slot - 1
        next_month = day + timedelta(days=1)
        if (
            len(future_days) <= initial_index
            or future_days[initial_index].month != next_month.month
            or future_days[initial_index].year != next_month.year
        ):
            raise BondRefused("calendar_out_of_range")

    expiry_index = initial_index + policy.grace_business_days
    if len(future_days) <= expiry_index:
        raise BondRefused("calendar_out_of_range")
    scheduled = datetime.combine(future_days[expiry_index], policy.publication_time, _NEW_YORK)
    absolute = datetime.combine(day + timedelta(days=policy.max_age_days), time.min, _NEW_YORK)
    return min(scheduled, absolute).astimezone(UTC)


def qualify_issue(
    terms: IssueTerms,
    observation: CurveObservation | None,
    policy: FreshnessPolicy,
    *,
    as_of: datetime,
    starting_cash: Decimal,
) -> Qualification:
    """Accept only dated, reviewed input and a price within the virtual starting cash."""
    try:
        validate_terms(terms, as_of=as_of)
        if observation is None:
            raise BondRefused("observation_missing")
        if (
            terms.cohort != observation.cohort
            or terms.cohort != policy.cohort
            or observation.source_id != _COHORT_SOURCES.get(terms.cohort)
            or observation.source_id != policy.source_id
            or not observation.source_version.strip()
            or observation.source_version != policy.source_version
        ):
            raise BondRefused("source_mismatch")
        if not _digest(observation.digest) or not _utc(observation.acquired_at):
            raise BondRefused("invalid_observation")
        if (
            observation.acquired_at > as_of
            or observation.observed_on > observation.acquired_at.astimezone(_NEW_YORK).date()
        ):
            raise BondRefused("observation_future")
        use_review = _validate_source_use(observation, as_of)
        valuation_date = as_of.astimezone(_NEW_YORK).date()
        source_expiry = _source_expiry(observation, policy, valuation_date)
        if as_of >= source_expiry:
            raise BondRefused("observation_expired")
        if not starting_cash.is_finite() or starting_cash < 0:
            raise BondRefused("invalid_starting_cash")
        price = price_bond(terms, observation, valuation_date)
        if price.minimum_cash_usd > starting_cash:
            raise BondRefused("unaffordable_minimum_lot")
    except BondRefused as refusal:
        return Qualification(refusal.reason)

    evidence = QualificationEvidence(
        issue_id=terms.issue_id,
        identifier=terms.identifier,
        cohort=terms.cohort,
        terms_revision=terms.terms_revision,
        source_id=observation.source_id,
        source_version=observation.source_version,
        source_digest=observation.digest,
        observed_on=observation.observed_on,
        acquired_at=observation.acquired_at,
        age_days=(valuation_date - observation.observed_on).days,
        observation_expires_at=source_expiry,
        expires_at=min(source_expiry, terms.review.valid_until, use_review.valid_until),
        policy_version=policy.policy_version,
        calendar_version=policy.calendar_version,
    )
    return Qualification("qualified", price, evidence)


class SourceReference(EvidenceModel):
    publisher: Label
    source_url: HttpsReference
    source_version: Label
    sha256: Digest
    locator: Label
    scope_reference: HttpsReference


class TermsEvidence(EvidenceModel):
    terms: IssueTerms
    terms_sources: Annotated[tuple[SourceReference, ...], Field(min_length=1, max_length=8)]


class ReplayIssue(TermsEvidence):
    observation: CurveObservation
    benchmark: SourceReference
    policy: FreshnessPolicy


def terms_revision(item: TermsEvidence) -> str:
    """Bind the normalized contract and its reviewed source locators."""
    data = item.model_dump(mode="json", include={"terms", "terms_sources"})
    data["terms"].pop("review")
    data["terms"].pop("terms_revision")
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def qualify_replay_issue(item: ReplayIssue, as_of: datetime) -> Qualification:
    """Verify normalized provenance before evaluating one archived or live model input."""
    quote_source = BENCHMARK_URLS.get(item.observation.source_id)
    if item.terms.terms_revision != terms_revision(item):
        return Qualification("terms_revision_mismatch")
    if (
        quote_source is None
        or item.benchmark.source_url.split("?", 1)[0] != quote_source
        or item.benchmark.source_version != item.observation.source_version
        or item.benchmark.sha256 != item.observation.digest
    ):
        return Qualification("benchmark_mismatch")
    return qualify_issue(
        item.terms, item.observation, item.policy, as_of=as_of, starting_cash=STARTING_CASH
    )
