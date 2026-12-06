from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.services.bond_qualification import (
    BondRefused,
    Cohort,
    CouponPayment,
    IssueReview,
    IssueTerms,
    TreasuryAuctionTerms,
    validate_terms,
)

NY = ZoneInfo("America/New_York")
AS_OF = datetime(2026, 12, 6, 16, tzinfo=UTC)


def at_ny(day: date, hour: int = 17) -> datetime:
    return datetime.combine(day, time(hour), NY).astimezone(UTC)


def payment(year: int, month: int, day: int, *, delay: int = 0) -> CouponPayment:
    nominal = date(year, month, day)
    return CouponPayment(
        nominal, nominal + timedelta(days=delay), at_ny(nominal - timedelta(days=5))
    )


def issue(cohort: Cohort) -> IssueTerms:
    if cohort == "treasury":
        dated = date(2026, 6, 15)
        schedule = (payment(2026, 12, 15), payment(2027, 6, 15))
        identifier = "TEST00001"
        day_count = "actual_actual"
        minimum, increment = Decimal(100), Decimal(100)
    else:
        dated = date(2025, 11, 19)
        schedule = (
            payment(2026, 5, 19),
            payment(2026, 11, 19),
            payment(2027, 5, 19),
            payment(2027, 11, 19),
        )
        identifier = "USTEST000002"
        day_count = "thirty_360"
        minimum, increment = Decimal(2000), Decimal(1000)
    revision = "a" * 64
    issue_id = f"test-{cohort}"
    return IssueTerms(
        issue_id=issue_id,
        identifier=identifier,
        cohort=cohort,
        currency="USD",
        dated_date=dated,
        issue_date=dated,
        first_coupon_date=schedule[0].nominal_date,
        maturity_date=schedule[-1].nominal_date,
        coupon_percent=Decimal("4.00"),
        day_count=day_count,
        minimum_face=minimum,
        face_increment=increment,
        schedule=schedule,
        terms_revision=revision,
        entitlement_basis="Test depository record cutoff in America/New_York",
        settlement_policy="hold_from_cutoff_to_payment",
        restriction="plain_fixed_coupon",
        review=IssueReview(
            issue_id=issue_id,
            identifier=identifier,
            terms_revision=revision,
            reviewed_at=AS_OF - timedelta(days=1),
            valid_until=AS_OF + timedelta(days=30),
            outstanding=True,
            high_grade=cohort == "corporate",
        ),
    )


def auction(terms: IssueTerms) -> TreasuryAuctionTerms:
    return TreasuryAuctionTerms(
        identifier=terms.identifier,
        issue_date=terms.issue_date,
        dated_date=terms.dated_date,
        maturity_date=terms.maturity_date,
        first_coupon_date=terms.first_coupon_date,
        coupon_percent=terms.coupon_percent,
        minimum_face=terms.minimum_face,
        face_increment=terms.face_increment,
        reopening=False,
    )


@pytest.mark.parametrize("cohort", ("treasury", "corporate"))
def test_terms_review_and_lot(cohort: Cohort) -> None:
    terms = issue(cohort)
    rows = (auction(terms),) if cohort == "treasury" else ()
    validate_terms(terms, as_of=AS_OF, treasury_rows=rows)
    assert terms.valid_face(terms.minimum_face)
    assert terms.valid_face(terms.minimum_face + terms.face_increment)
    assert not terms.valid_face(terms.minimum_face + Decimal("0.01"))
    assert not terms.valid_face(terms.minimum_face - Decimal("0.01"))


def test_terms_match_original_across_treasury_reopening() -> None:
    terms = issue("treasury")
    original = auction(terms)
    reopening = replace(original, issue_date=date(2026, 8, 15), reopening=True)
    announcement = replace(original, issue_date=date(2026, 12, 15), coupon_percent=None)
    validate_terms(terms, as_of=AS_OF, treasury_rows=(announcement, reopening, original))
    with pytest.raises(BondRefused, match="terms_conflict"):
        validate_terms(
            terms,
            as_of=AS_OF,
            treasury_rows=(original, replace(reopening, coupon_percent=Decimal("4.01"))),
        )
    with pytest.raises(BondRefused, match="terms_incomplete"):
        validate_terms(terms, as_of=AS_OF, treasury_rows=(announcement, reopening))
    with pytest.raises(BondRefused, match="terms_incomplete"):
        validate_terms(terms, as_of=AS_OF, treasury_rows=(replace(original, coupon_percent=None),))


def test_terms_refuse_unusable_reviews() -> None:
    terms = issue("corporate")
    for review, reason in (
        (replace(terms.review, issue_id="another"), "terms_conflict"),
        (replace(terms.review, terms_revision="b" * 64), "terms_conflict"),
        (replace(terms.review, high_grade=False), "terms_unsupported"),
        (replace(terms.review, outstanding=False), "terms_unsupported"),
        (replace(terms.review, valid_until=AS_OF), "terms_review_expired"),
        (replace(terms.review, reviewed_at=AS_OF + timedelta(hours=1)), "terms_review_future"),
    ):
        with pytest.raises(BondRefused, match=reason):
            validate_terms(replace(terms, review=review), as_of=AS_OF)


def test_terms_refuse_unusable_contracts() -> None:
    terms = issue("corporate")
    for invalid, reason in (
        (replace(terms, schedule=()), "terms_incomplete"),
        (replace(terms, entitlement_basis=""), "terms_incomplete"),
        (replace(terms, maturity_date=date(2026, 12, 5)), "terms_matured"),
        (replace(terms, restriction="callable"), "terms_unsupported"),
        (replace(terms, minimum_face=Decimal(0)), "invalid_face_lot"),
        (replace(terms, face_increment=Decimal("NaN")), "invalid_face_lot"),
        (replace(terms, schedule=terms.schedule[::-1]), "invalid_payment_schedule"),
        (
            replace(terms, schedule=(terms.schedule[0], *terms.schedule[2:])),
            "invalid_payment_schedule",
        ),
    ):
        with pytest.raises(BondRefused, match=reason):
            validate_terms(invalid, as_of=AS_OF)
