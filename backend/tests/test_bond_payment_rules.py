import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app.services.bond_payment_rules import ContractReviewPacket, derive_contract_schedule
from app.services.bond_qualification import BondRefused, terms_revision, validate_terms

ARCHIVE = Path(__file__).resolve().parents[2] / (
    ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json"
)
REVIEW_CLOCK = datetime(2026, 12, 7, 16, tzinfo=UTC)
TREASURY = "treasury"
CORPORATE = "corporate"


def archived_contract_payload(cohort):
    row = next(
        row
        for row in json.loads(ARCHIVE.read_bytes())["issues"]
        if row["terms"]["cohort"] == cohort
    )
    return {
        "schema_version": 1,
        "terms": row["terms"],
        "terms_sources": row["terms_sources"],
        "review_scope": "terms_payments_and_retention",
        "banking_calendar": {
            "kind": "federal_reserve" if cohort == TREASURY else "new_york_banking",
            "source": {
                "publisher": "Reviewed fixture calendar",
                "source_url": (
                    "https://www.frbservices.org/about/holiday-schedules/"
                    if cohort == TREASURY
                    else "https://www.nysenate.gov/legislation/laws/GCN/24"
                ),
                "source_version": "phase-28-fixture",
                "sha256": "a" * 64,
                "locator": "Verified closure days affecting the fixture",
                "scope_reference": row["terms_sources"][0]["scope_reference"],
            },
            "coverage_start": "2026-04-30",
            "coverage_end": "2030-11-20",
            "closed_dates": ["2027-10-11", "2028-10-09", "2029-10-08"]
            if cohort == TREASURY
            else [],
        },
    }


def reviewed_packet(payload):
    packet = ContractReviewPacket.model_validate_json(json.dumps(payload))
    revision = terms_revision(packet)
    payload["terms"]["terms_revision"] = revision
    payload["terms"]["review"]["terms_revision"] = revision
    return ContractReviewPacket.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    ("cohort", "nominal", "adjusted", "cutoff", "payable", "maturity"),
    [
        (
            TREASURY,
            "2028-04-15",
            "2028-04-17",
            "2028-04-11T04:00",
            "2028-04-17T04:00",
            "2029-10-15",
        ),
        (
            CORPORATE,
            "2028-11-19",
            "2028-11-20",
            "2028-11-04T21:00",
            "2028-11-20T05:00",
            "2030-11-19",
        ),
    ],
)
def test_contract_preserves_verified_adjustments_and_independent_maturity(
    cohort, nominal, adjusted, cutoff, payable, maturity
):
    packet = reviewed_packet(archived_contract_payload(cohort))
    result = derive_contract_schedule(packet, as_of=REVIEW_CLOCK)
    coupon = next(slot for slot in result.obligations if slot.nominal_on.isoformat() == nominal)
    assert coupon.due_on == date.fromisoformat(adjusted)
    assert coupon.cutoff_at == datetime.fromisoformat(cutoff).replace(tzinfo=UTC)
    assert coupon.payable_at == datetime.fromisoformat(payable).replace(tzinfo=UTC)
    final_coupon, principal = result.obligations[-2:]
    assert final_coupon.kind == "coupon" and principal.kind == "principal"
    assert final_coupon.due_on == principal.due_on == date.fromisoformat(maturity)
    assert final_coupon.coupon_percent == packet.terms.coupon_percent
    assert principal.coupon_percent is None


@pytest.mark.parametrize("cohort", [TREASURY, CORPORATE])
def test_maturity_review_can_renew_without_curves_or_outstanding_trade_status(cohort):
    payload = archived_contract_payload(cohort)
    original = reviewed_packet(payload)
    before = derive_contract_schedule(original, as_of=REVIEW_CLOCK)
    maturity = date.fromisoformat(payload["terms"]["maturity_date"])
    now = datetime.combine(maturity, datetime.min.time(), UTC) + timedelta(hours=18)
    payload["terms"]["review"].update(
        outstanding=False,
        high_grade=False,
        reviewed_at=(now - timedelta(hours=1)).isoformat(),
        valid_until=(now + timedelta(days=30)).isoformat(),
    )
    payload["terms_sources"][0]["source_version"] = "maturity evidence"
    renewed = reviewed_packet(payload)
    after = derive_contract_schedule(renewed, as_of=now)
    assert after.obligations == before.obligations
    assert after.fingerprint == before.fingerprint
    assert renewed.terms.terms_revision != original.terms.terms_revision
    with pytest.raises(BondRefused, match="terms_matured"):
        validate_terms(renewed.terms, as_of=now)


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("bad_digest", "terms_revision_mismatch"),
        ("coverage", "payment_calendar_out_of_range"),
        ("wrong_calendar", "payment_calendar_mismatch"),
        ("removed_holiday", "payment_schedule_conflict"),
        ("wrong_cutoff", "payment_schedule_conflict"),
        ("expired", "terms_review_expired"),
        ("unbounded", "contract_review_validity"),
    ],
)
def test_incomplete_or_conflicting_proof_is_refused(case, reason):
    payload = archived_contract_payload(TREASURY)
    if case == "bad_digest":
        payload["terms"]["terms_revision"] = "b" * 64
    elif case == "coverage":
        payload["banking_calendar"]["coverage_end"] = "2029-10-14"
    elif case == "wrong_calendar":
        payload["banking_calendar"]["kind"] = "new_york_banking"
    elif case == "removed_holiday":
        payload["banking_calendar"]["closed_dates"] = []
    elif case == "wrong_cutoff":
        payload["terms"]["schedule"][0]["entitlement_cutoff"] = "2027-04-09T05:00:00Z"
    elif case == "expired":
        payload["terms"]["review"]["valid_until"] = REVIEW_CLOCK.isoformat()
    else:
        payload["terms"]["review"]["valid_until"] = "2030-01-05T00:00:00Z"
    packet = (
        ContractReviewPacket.model_validate_json(json.dumps(payload))
        if case == "bad_digest"
        else reviewed_packet(payload)
    )
    with pytest.raises(BondRefused, match=reason):
        derive_contract_schedule(packet, as_of=REVIEW_CLOCK)
