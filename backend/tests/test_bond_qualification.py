from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

import pytest

from app.services.bond_qualification import (
    BondRefused,
    Cohort,
    CouponPayment,
    CurveObservation,
    CurvePoint,
    IssueReview,
    IssueTerms,
    TreasuryAuctionTerms,
    price_bond,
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


def observation(cohort: Cohort) -> CurveObservation:
    if cohort == "treasury":
        points = (("0.25", "4"), ("0.5", "4"), ("1", "4"), ("2", "4"))
        source_id = "treasury_cmt"
        observed_on = date(2026, 12, 3)
    else:
        points = (("0.5", "5"), ("1", "6"), ("1.5", "6.5"))
        source_id = "treasury_hqm_eom"
        observed_on = date(2026, 11, 30)
    return CurveObservation(
        cohort=cohort,
        source_id=source_id,
        source_version="test-v1",
        observed_on=observed_on,
        acquired_at=AS_OF,
        digest="b" * 64,
        points=tuple(CurvePoint(Decimal(tenor), Decimal(rate)) for tenor, rate in points),
    )


def test_price_treasury_coupon_date_and_first_accrual() -> None:
    terms = issue("treasury")
    curve = observation("treasury")
    par = price_bond(terms, curve, date(2026, 6, 15))
    assert par.price_kind == "modeled"
    assert par.model_version == "treasury_cmt_ytm_v1"
    assert par.clean_per_100 == par.dirty_per_100 == Decimal(100)
    assert par.accrued_per_100 == Decimal(0)
    assert par.minimum_cash_usd == Decimal("100.00")

    # Independent first-period table: 92 elapsed and 91 remaining of 183 days.
    # Coupon 2 plus the final 102/1.02, then divide by 1 + .02*(91/183).
    accrued = price_bond(terms, curve, date(2026, 9, 15))
    assert accrued.dirty_per_100.quantize(Decimal("0.00000001")) == Decimal("100.99556325")
    assert accrued.accrued_per_100.quantize(Decimal("0.00000001")) == Decimal("1.00546448")
    assert accrued.clean_per_100.quantize(Decimal("0.00000001")) == Decimal("99.99009877")
    assert accrued.minimum_cash_usd == Decimal("101.00")


def test_price_corporate_hqm_cashflows_and_accrual() -> None:
    # Independent table: 2 due at 164/365 years at 5.0% simple, then 102 due
    # at 348/365 at the interpolated spot rate and compounded semiannually.
    # November 19 to December 6 is 17 days on 30/360.
    result = price_bond(issue("corporate"), observation("corporate"), date(2026, 12, 6))
    assert result.model_version == "corporate_hqm_spot_v1"
    assert result.dirty_per_100.quantize(Decimal("0.00000001")) == Decimal("98.44911494")
    assert result.accrued_per_100.quantize(Decimal("0.00000001")) == Decimal("0.18888889")
    assert result.clean_per_100.quantize(Decimal("0.00000001")) == Decimal("98.26022605")
    assert result.minimum_cash_usd == Decimal("1968.98")


def test_price_corporate_half_year_switch() -> None:
    terms = issue("corporate")
    curve = observation("corporate")
    maturity = terms.maturity_date
    # Only the last payment remains on these dates. The exact face amount
    # and final coupon are discounted together on either side of 0.5 years.
    with localcontext() as ctx:
        ctx.prec = 64
        for days, expected in (
            (182, Decimal(102) / (1 + Decimal("0.05") * 182 / 365)),
            (
                183,
                Decimal(102)
                / (1 + (Decimal("0.05") + Decimal("0.01") / 365) / 2) ** (Decimal(366) / 365),
            ),
        ):
            mark = price_bond(terms, curve, maturity - timedelta(days=days))
            assert mark.dirty_per_100.quantize(Decimal("0.00000001")) == expected.quantize(
                Decimal("0.00000001")
            )


def test_price_refuses_cutoff_and_bad_curve_coverage() -> None:
    terms = issue("treasury")
    curve = observation("treasury")
    with pytest.raises(BondRefused, match="entitlement_window"):
        price_bond(terms, curve, date(2026, 12, 10))
    with pytest.raises(BondRefused, match="invalid_curve"):
        price_bond(terms, replace(curve, points=(curve.points[0],) * 2), date(2026, 9, 15))
    with pytest.raises(BondRefused, match="curve_out_of_range"):
        price_bond(terms, replace(curve, points=curve.points[:2]), date(2026, 9, 15))


def test_price_minimum_cash_at_starting_balance() -> None:
    terms = issue("treasury")
    curve = observation("treasury")
    valuation_date = date(2026, 6, 15)
    at_limit = price_bond(replace(terms, minimum_face=Decimal(10000)), curve, valuation_date)
    over = price_bond(replace(terms, minimum_face=Decimal(10001)), curve, valuation_date)
    assert at_limit.minimum_cash_usd == Decimal("10000.00")
    assert over.minimum_cash_usd == Decimal("10001.00")
