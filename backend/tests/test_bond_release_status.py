import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.bond_authority import BondInputPacket
from app.tasks import bond_release_status as release
from tests.bond_payment_fixtures import contract_for_quote, reviewed_packet
from tests.test_bond_publish import CORPORATE_KEY, TREASURY_KEY, bond_packet, publish_fixture
from tests.test_bond_publish import bond_publisher as bond_publisher

ARCHIVE_CLOCK = datetime(2026, 12, 6, 19, 47, tzinfo=UTC)
MONDAY_OPEN = datetime(2026, 12, 7, 14, 30, tzinfo=UTC)
MONDAY_CLOSE = datetime(2026, 12, 7, 21, tzinfo=UTC)
TUESDAY_OPEN = datetime(2026, 12, 8, 14, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("issue_key", "at", "status", "reason", "next_open"),
    [
        (TREASURY_KEY, MONDAY_OPEN, "ready", "open", None),
        (CORPORATE_KEY, ARCHIVE_CLOCK, "ready", "market_closed", MONDAY_OPEN),
        (
            TREASURY_KEY,
            MONDAY_CLOSE,
            "refused",
            "observation_expired_before_open",
            TUESDAY_OPEN,
        ),
        (
            TREASURY_KEY,
            datetime(2026, 12, 7, 23, tzinfo=UTC),
            "refused",
            "observation_expired",
            TUESDAY_OPEN,
        ),
    ],
)
def test_packet_acceptance_follows_the_current_and_next_order_window(
    issue_key, at, status, reason, next_open
):
    quote = bond_packet(issue_key)
    contract = contract_for_quote(quote)
    result = release.check_packet(issue_key, quote, contract, as_of=at)
    assert (result.status, result.reason, result.next_open_at) == (status, reason, next_open)
    assert result.input_digest == quote.digest()
    if status == "ready":
        assert result.contract_digest and result.valuation_date and result.observed_on
        assert result.expires_at is not None and result.expires_at > (next_open or at)


@pytest.mark.parametrize(
    ("expired", "reason"),
    [
        ("order", "order_calendar_unavailable"),
        ("contract", "contract_review_expired_before_open"),
        ("source", "source_use_expired_before_open"),
    ],
)
def test_an_exact_boundary_at_open_refuses_packet(expired, reason):
    quote = bond_packet(CORPORATE_KEY)
    contract = contract_for_quote(quote)
    if expired == "contract":
        body = contract.model_dump(mode="json")
        body["terms"]["review"]["valid_until"] = MONDAY_OPEN.isoformat()
        contract = reviewed_packet(body)
    else:
        body = quote.model_dump(mode="json")
        if expired == "order":
            body["order_calendar"]["valid_until"] = MONDAY_OPEN.isoformat()
        else:
            body["issue"]["observation"]["use_review"]["valid_until"] = MONDAY_OPEN.isoformat()
        quote = BondInputPacket.model_validate_json(json.dumps(body))
    result = release.check_packet(CORPORATE_KEY, quote, contract, as_of=ARCHIVE_CLOCK)
    assert (result.status, result.reason) == ("refused", reason)


def test_packet_requires_exact_issue_standing_and_contract_lineage():
    quote = bond_packet(CORPORATE_KEY)
    contract = contract_for_quote(quote)
    other = contract_for_quote(bond_packet(TREASURY_KEY))
    assert release.check_packet(CORPORATE_KEY, quote, other, as_of=MONDAY_OPEN).reason == (
        "contract_packet_mismatch"
    )
    body = contract.model_dump(mode="json")
    body["terms"]["review"]["high_grade"] = False
    result = release.check_packet(CORPORATE_KEY, quote, reviewed_packet(body), as_of=MONDAY_OPEN)
    assert (result.status, result.reason) == ("refused", "terms_unsupported")
    revised = replace(contract.terms, coupon_percent=contract.terms.coupon_percent + 1)
    body = contract.model_copy(update={"terms": revised}).model_dump(mode="json")
    result = release.check_packet(CORPORATE_KEY, quote, reviewed_packet(body), as_of=MONDAY_OPEN)
    assert (result.status, result.reason) == ("refused", "contract_terms_conflict")


async def test_active_check_uses_published_version_and_requires_both_issues(bond_publisher):
    quote = bond_packet(TREASURY_KEY)
    published = await publish_fixture(bond_publisher, quote, ARCHIVE_CLOCK)
    async with bond_publisher() as session:
        assert isinstance(session, AsyncSession)
        first, missing = await release.check_admitted(session, as_of=MONDAY_OPEN)
        assert first.status == "ready" and missing.reason == "issue_not_admitted"
        assert first.version_id == published.version_id and first.input_digest == quote.digest()
        assert first.contract_review_id == published.contract_review_id
        assert first.contract_digest == release.check_packet(
            TREASURY_KEY, quote, contract_for_quote(quote), as_of=MONDAY_OPEN
        ).contract_digest
    await publish_fixture(bond_publisher, bond_packet(CORPORATE_KEY), ARCHIVE_CLOCK)
    async with bond_publisher() as session:
        treasury, corporate = await release.check_admitted(session, as_of=MONDAY_CLOSE)
    assert treasury.reason == "observation_expired_before_open" and treasury.status == "refused"
    assert corporate.reason == "market_closed" and corporate.status == "ready"
