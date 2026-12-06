import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from pydantic_core import to_jsonable_python

from app.services.bond_qualification import (
    BondRefused,
    Cohort,
    CouponPayment,
    CurveObservation,
    CurvePoint,
    FreshnessPolicy,
    IssueReview,
    IssueTerms,
    SourceUseReview,
    TreasuryAuctionTerms,
    price_bond,
    qualify_issue,
    validate_terms,
)
from app.tasks import bond_qualification as runner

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


def reviewed_observation(cohort: Cohort) -> CurveObservation:
    curve = observation(cohort)
    return replace(
        curve,
        use_review=SourceUseReview(
            source_id=curve.source_id,
            source_version=curve.source_version,
            reviewed_at=AS_OF - timedelta(days=1),
            valid_until=AS_OF + timedelta(days=30),
            purposes=frozenset({"collection", "display", "derivation", "retention"}),
        ),
    )


def freshness_policy(curve: CurveObservation) -> FreshnessPolicy:
    start = date(2026, 11, 25)
    end = date(2027, 1, 15)
    holidays = {date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1)}
    dates = (start + timedelta(days=index) for index in range((end - start).days + 1))
    return FreshnessPolicy(
        cohort=curve.cohort,
        source_id=curve.source_id,
        source_version=curve.source_version,
        policy_version="test-cadence-v1",
        calendar_version="test-holidays-v1",
        coverage_start=start,
        coverage_end=end,
        business_days=tuple(day for day in dates if day.weekday() < 5 and day not in holidays),
        publication_time=time(18),
        monthly_release_business_day=10 if curve.cohort == "corporate" else None,
        grace_business_days=2 if curve.cohort == "corporate" else 1,
        max_age_days=50 if curve.cohort == "corporate" else 7,
    )


def runner_input(tmp_path: Path) -> Path:
    items = []
    for cohort in ("treasury", "corporate"):
        terms = issue(cohort)
        if cohort == "treasury":
            terms = replace(terms, treasury_rows=(auction(terms),))
        curve = reviewed_observation(cohort)
        body = {
            "terms": to_jsonable_python(terms),
            "terms_sources": [
                {
                    "publisher": "U.S. Treasury" if cohort == "treasury" else "SEC EDGAR",
                    "source_url": "https://example.test/terms",
                    "source_version": "terms-v1",
                    "sha256": "a" * 64,
                    "locator": "exact public contract",
                    "scope_reference": "https://example.test/terms-use",
                }
            ],
            "observation": to_jsonable_python(curve),
            "benchmark": {
                "publisher": "U.S. Treasury",
                "source_url": next(
                    entry.url for entry in runner.ENDPOINTS if entry.source_id == curve.source_id
                ),
                "source_version": curve.source_version,
                "sha256": curve.digest,
                "locator": "selected observation",
                "scope_reference": "https://example.test/curve-use",
            },
            "policy": to_jsonable_python(freshness_policy(curve)),
        }
        revision = runner.terms_revision(runner.ReplayIssue.model_validate_json(json.dumps(body)))
        body["terms"]["terms_revision"] = revision
        body["terms"]["review"]["terms_revision"] = revision
        items.append(body)
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps({"schema_version": 1, "as_of": AS_OF.isoformat(), "issues": items}))
    return path


def test_runner_replay_is_offline_and_deterministic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = runner_input(tmp_path)

    def deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("Replay instantiated a network client")

    monkeypatch.setattr(httpx, "AsyncClient", deny)
    args = ["replay", "--input", str(path), "--as-of", AS_OF.isoformat()]
    assert runner.main(args) == 0
    result = capsys.readouterr().out
    assert runner.main(args) == 0
    assert capsys.readouterr().out == result
    receipt = json.loads(result)
    assert receipt["input_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert [row["evidence"]["cohort"] for row in receipt["issues"]] == ["treasury", "corporate"]
    for row in receipt["issues"]:
        assert row["price"]["price_kind"] == "modeled"
        assert isinstance(row["price"]["minimum_cash_usd"], str)
        assert row["evidence"]["identifier"]
        assert row["evidence"]["terms_revision"]
        assert row["evidence"]["source_version"]
        assert row["evidence"]["observed_on"]
        assert row["evidence"]["expires_at"]


@pytest.mark.parametrize(
    ("tamper", "reason"),
    [
        ("drop", "both_cohorts_required"),
        ("unknown", "invalid_input"),
        ("numeric", "invalid_input"),
        ("terms", "terms_revision_mismatch"),
        ("source", "benchmark_mismatch"),
        ("rights", "source_use_unreviewed"),
        ("expired", "observation_expired"),
        ("clock", "as_of_mismatch"),
    ],
)
def test_runner_replay_refusals(
    tamper: str, reason: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = runner_input(tmp_path)
    body = json.loads(path.read_bytes())
    treasury = body["issues"][0]
    as_of = AS_OF
    match tamper:
        case "drop":
            body["issues"].pop()
        case "unknown":
            treasury["terms"]["unreviewed"] = True
        case "numeric":
            treasury["terms"]["coupon_percent"] = 4
        case "terms":
            treasury["terms"]["coupon_percent"] = "4.01"
        case "source":
            treasury["benchmark"]["sha256"] = "d" * 64
        case "rights":
            treasury["observation"]["use_review"]["purposes"].remove("retention")
        case "expired":
            as_of += timedelta(days=3)
            body["as_of"] = as_of.isoformat()
        case "clock":
            as_of += timedelta(days=1)
    path.write_text(json.dumps(body))
    args = ["replay", "--input", str(path), "--as-of", as_of.isoformat()]
    assert runner.main(args) == 1
    evidence = capsys.readouterr()
    assert reason in evidence.out + evidence.err
    assert '"complete": true' not in evidence.out


def collect_review(tmp_path: Path, *, include_retention: bool = True) -> Path:
    uses = ["collection", "display", "derivation"]
    if include_retention:
        uses.append("retention")
    now = datetime.now(UTC)
    path = tmp_path / "review.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "treasury_identifier": "91282CRQ6",
                "grants": [
                    {
                        "source_id": endpoint.source_id,
                        "scope_reference": "https://example.test/official-use",
                        "reviewed_at": (now - timedelta(minutes=1)).isoformat(),
                        "valid_until": (now + timedelta(minutes=5)).isoformat(),
                        "purposes": uses,
                    }
                    for endpoint in runner.ENDPOINTS
                ],
            }
        )
    )
    return path


@respx.mock(assert_all_called=False)
def test_runner_does_not_collect_unreviewed_data(tmp_path: Path) -> None:
    path = collect_review(tmp_path, include_retention=False)
    stage = tmp_path / "stage"
    assert runner.main(["collect", "--review", str(path), "--output-dir", str(stage)]) == 1
    assert not respx.calls
    assert not stage.exists()


def runner_http_payload(source_id: str) -> tuple[bytes, str]:
    if source_id in {"fiscal_data_v2", "fiscal_data_legacy"}:
        return b'{"data":[]}', "application/json"
    if source_id == "treasury_cmt":
        return b'<feed xmlns="http://www.w3.org/2005/Atom"/>', "application/xml"
    return bytes.fromhex("d0cf11e0a1b11ae1") + b"workbook", "application/vnd.ms-excel"


@respx.mock
def test_runner_collects_only_fixed_public_endpoints(tmp_path: Path) -> None:
    expected = {}
    for endpoint in runner.ENDPOINTS:
        body, media_type = runner_http_payload(endpoint.source_id)
        expected[endpoint.source_id] = body
        respx.get(url__startswith=endpoint.url).respond(
            content=body, headers={"Content-Type": media_type, "Set-Cookie": "reject=private"}
        )
    path = collect_review(tmp_path)
    stage = tmp_path / "stage"
    assert runner.main(["collect", "--review", str(path), "--output-dir", str(stage)]) == 0
    assert len(respx.calls) == 4
    for call in respx.calls:
        assert call.request.method == "GET"
        assert "authorization" not in call.request.headers
        assert "cookie" not in call.request.headers
    info = json.loads((stage / "collection.json").read_bytes())
    assert info["attempts"] == 4
    for row in info["sources"]:
        body = expected[row["source_id"]]
        assert (stage / row["file"]).read_bytes() == body
        assert row["sha256"] == sha256(body).hexdigest()


@pytest.mark.parametrize(
    ("day", "month", "accepted"),
    [(1, "202612", True), (4, "202612", True), (4, "202701", True), (4, "202611", False)],
)
def test_runner_collects_reviewed_cmt_month_at_rollover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: int, month: str, accepted: bool
) -> None:
    now = at_ny(date(2027, 1, day), 17)

    class CollectionClock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return now

    monkeypatch.setattr(runner, "datetime", CollectionClock)
    path = collect_review(tmp_path)
    review = json.loads(path.read_bytes())
    for grant in review["grants"]:
        grant["reviewed_at"] = (now - timedelta(minutes=1)).isoformat()
        grant["valid_until"] = (now + timedelta(minutes=5)).isoformat()
    review["treasury_cmt_month"] = month
    path.write_text(json.dumps(review))
    stage = tmp_path / "stage"
    with respx.mock(assert_all_called=accepted) as mock:
        for endpoint in runner.ENDPOINTS:
            body, media_type = runner_http_payload(endpoint.source_id)
            mock.get(url__startswith=endpoint.url).respond(
                content=body, headers={"Content-Type": media_type}
            )

        assert runner.main(["collect", "--review", str(path), "--output-dir", str(stage)]) == int(
            not accepted
        )
        if accepted:
            assert len(mock.calls) == 4
            cmt = next(
                call.request for call in mock.calls if call.request.url.path.endswith("/xml")
            )
            assert cmt.url.params["field_tdr_date_value_month"] == month
        else:
            assert not mock.calls
            assert not stage.exists()


@respx.mock
def test_runner_collection_refuses_oversize_redirect_and_repeated_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "_MAX_RESPONSE_BYTES", 50)
    for endpoint in runner.ENDPOINTS:
        route = respx.get(url__startswith=endpoint.url)
        body, media_type = runner_http_payload(endpoint.source_id)
        if endpoint.source_id == "fiscal_data_v2":
            route.respond(content=b"0" * 51, headers={"Content-Type": media_type})
        elif endpoint.source_id == "fiscal_data_legacy":
            route.respond(302, headers={"Location": "https://example.test/alternate"})
        elif endpoint.source_id == "treasury_hqm_eom":
            route.mock(side_effect=httpx.ReadTimeout("fixture timeout"))
        else:
            route.respond(content=body, headers={"Content-Type": media_type})
    path = collect_review(tmp_path)
    stage = tmp_path / "stage"
    assert runner.main(["collect", "--review", str(path), "--output-dir", str(stage)]) == 1
    receipt = json.loads((stage / "collection.json").read_bytes())
    assert receipt["attempts"] == 5
    assert [source["source_id"] for source in receipt["sources"]] == ["treasury_cmt"]
    assert {row["reason"] for row in receipt["errors"]} == {
        "response_too_large",
        "http_302",
        "request_timeout",
    }


@pytest.mark.parametrize("cohort", ("treasury", "corporate"))
def test_freshness_accepts_current_and_rejects_retrieved_again(cohort: Cohort) -> None:
    terms = issue(cohort)
    if cohort == "treasury":
        terms = replace(terms, treasury_rows=(auction(terms),))
        # December 4 is the next period. Monday December 7 is the grace day.
        expiry = at_ny(date(2026, 12, 7), 18)
    else:
        # November's input expires at the tenth December business day
        # (December 14) plus two business days.
        expiry = at_ny(date(2026, 12, 16), 18)
    curve = reviewed_observation(cohort)
    policy = freshness_policy(curve)
    for now in (AS_OF, expiry - timedelta(microseconds=1)):
        result = qualify_issue(terms, curve, policy, as_of=now, starting_cash=Decimal(10000))
        assert result.allowed
        assert result.reason == "qualified"
        assert result.price is not None
        assert result.evidence is not None
        assert result.evidence.observed_on == curve.observed_on
        assert result.evidence.observation_expires_at == result.evidence.expires_at == expiry
        assert result.evidence.source_digest == curve.digest
        assert result.evidence.terms_revision == terms.terms_revision
    for now in (expiry, expiry + timedelta(seconds=1)):
        repeated = replace(curve, acquired_at=now)
        result = qualify_issue(terms, repeated, policy, as_of=now, starting_cash=Decimal(10000))
        assert (result.allowed, result.reason, result.price) == (False, "observation_expired", None)


def test_freshness_weekend_holiday_and_absolute_bound() -> None:
    terms = issue("treasury")
    terms = replace(terms, treasury_rows=(auction(terms),))
    curve = replace(reviewed_observation("treasury"), observed_on=date(2026, 12, 24))
    now = at_ny(date(2026, 12, 27))
    curve = replace(curve, acquired_at=now)
    policy = freshness_policy(curve)
    result = qualify_issue(terms, curve, policy, as_of=now, starting_cash=Decimal(10000))
    assert result.evidence is not None
    assert result.evidence.observation_expires_at == at_ny(date(2026, 12, 29), 18)

    policy = replace(policy, max_age_days=4)
    cap = at_ny(date(2026, 12, 28), 0)
    just_before = qualify_issue(
        terms, curve, policy, as_of=cap - timedelta(microseconds=1), starting_cash=Decimal(10000)
    )
    assert just_before.evidence is not None
    assert just_before.evidence.observation_expires_at == cap
    at_cap = qualify_issue(terms, curve, policy, as_of=cap, starting_cash=Decimal(10000))
    assert at_cap.reason == "observation_expired"


def test_freshness_input_horizon_does_not_extend_entitlement() -> None:
    terms = issue("treasury")
    terms = replace(terms, treasury_rows=(auction(terms),))
    as_of = at_ny(date(2026, 12, 9), 19)
    curve = replace(
        reviewed_observation("treasury"), observed_on=date(2026, 12, 9), acquired_at=as_of
    )
    policy = freshness_policy(curve)
    result = qualify_issue(terms, curve, policy, as_of=as_of, starting_cash=Decimal(10000))
    assert result.allowed
    assert result.evidence is not None
    cutoff_date = at_ny(date(2026, 12, 10), 0)
    assert cutoff_date < result.evidence.expires_at
    next_result = qualify_issue(
        terms, curve, policy, as_of=cutoff_date, starting_cash=Decimal(10000)
    )
    assert (next_result.allowed, next_result.reason) == (False, "entitlement_window")


def test_freshness_refuses_missing_scope_and_unusable_inputs() -> None:
    terms = issue("corporate")
    curve = reviewed_observation("corporate")
    policy = freshness_policy(curve)
    rights = curve.use_review
    assert rights is not None
    for invalid_curve, invalid_policy, reason in (
        (None, policy, "observation_missing"),
        (replace(curve, source_version="test-v2"), policy, "source_mismatch"),
        (replace(curve, observed_on=date(2026, 12, 31)), policy, "observation_future"),
        (replace(curve, observed_on=date(2026, 11, 27)), policy, "invalid_observation_period"),
        (
            replace(curve, acquired_at=AS_OF + timedelta(microseconds=1)),
            policy,
            "observation_future",
        ),
        (replace(curve, use_review=None), policy, "source_use_unreviewed"),
        (
            replace(curve, use_review=replace(rights, purposes=rights.purposes - {"retention"})),
            policy,
            "source_use_unreviewed",
        ),
        (
            replace(curve, use_review=replace(rights, valid_until=AS_OF)),
            policy,
            "source_use_expired",
        ),
        (
            curve,
            replace(
                policy, coverage_start=date(2026, 12, 1), business_days=policy.business_days[3:]
            ),
            "calendar_out_of_range",
        ),
    ):
        result = qualify_issue(
            terms, invalid_curve, invalid_policy, as_of=AS_OF, starting_cash=Decimal(10000)
        )
        assert not result.allowed
        assert result.reason == reason
        assert result.price is result.evidence is None


def test_freshness_only_admits_an_affordable_minimum_lot() -> None:
    terms = issue("treasury")
    curve = reviewed_observation("treasury")
    policy = freshness_policy(curve)
    # Adjust the fixture to its first day and use a daily row from the same day.
    now = at_ny(terms.issue_date, 19)
    dated_curve = replace(
        curve,
        acquired_at=now,
        observed_on=terms.issue_date,
        use_review=replace(curve.use_review, reviewed_at=now) if curve.use_review else None,
    )
    dates = tuple(date(2026, 6, day) for day in (15, 16, 17, 18, 19, 22))
    dated_policy = replace(
        policy, coverage_start=dates[0], coverage_end=dates[-1], business_days=dates
    )
    for amount, allowed in ((Decimal(10000), True), (Decimal(10001), False)):
        issue_at_cost = replace(
            terms, minimum_face=amount, review=replace(terms.review, reviewed_at=now)
        )
        issue_at_cost = replace(issue_at_cost, treasury_rows=(auction(issue_at_cost),))
        result = qualify_issue(
            issue_at_cost, dated_curve, dated_policy, as_of=now, starting_cash=Decimal(10000)
        )
        assert result.allowed is allowed
        assert result.reason == ("qualified" if allowed else "unaffordable_minimum_lot")
        assert (result.price.minimum_cash_usd if result.price else None) == (
            Decimal("10000.00") if allowed else None
        )
