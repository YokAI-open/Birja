import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.models.bond import BondIssue
from app.services import bond_markets
from app.services.bond_authority import BondInputPacket
from tests.helpers import OutboxSender, sign_in, unique_email
from tests.test_bond_publish import (
    CORPORATE_KEY,
    TREASURY_KEY,
    bond_packet,
    publish_fixture,
)
from tests.test_bond_publish import bond_publisher as bond_publisher

_ARCHIVE_CLOCK = datetime(2026, 12, 6, 19, 47, tzinfo=UTC)
_MONDAY_OPEN = datetime(2026, 12, 7, 14, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("as_of", "decision", "next_open_at"),
    [
        (_MONDAY_OPEN - timedelta(microseconds=1), "market_closed", _MONDAY_OPEN),
        (_MONDAY_OPEN, "open", None),
        (
            datetime(2026, 12, 7, 21, tzinfo=UTC),
            "market_closed",
            datetime(2026, 12, 8, 14, 30, tzinfo=UTC),
        ),
        (datetime(2026, 12, 24, 18, 59, tzinfo=UTC), "open", None),
        (
            datetime(2026, 12, 24, 19, tzinfo=UTC),
            "market_closed",
            datetime(2026, 12, 28, 14, 30, tzinfo=UTC),
        ),
        (
            datetime(2026, 12, 25, 16, tzinfo=UTC),
            "market_closed",
            datetime(2026, 12, 28, 14, 30, tzinfo=UTC),
        ),
        (datetime(2027, 1, 5, 16, tzinfo=UTC), "order_calendar_unavailable", None),
    ],
)
def test_bond_orders_follow_reviewed_us_fixed_income_window(
    as_of: datetime, decision: str, next_open_at: datetime | None
) -> None:
    session = bond_markets.bond_order_session(bond_packet(TREASURY_KEY).order_calendar, as_of)
    assert (session.state, session.next_open_at) == (decision, next_open_at)


async def test_bond_discovery_is_signed_in_scoped_and_exposes_modeled_terms(
    auth_client: httpx.AsyncClient,
    outbox: OutboxSender,
    bond_publisher: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY), _ARCHIVE_CLOCK)
    await publish_fixture(bond_publisher, bond_packet(CORPORATE_KEY), _ARCHIVE_CLOCK)
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: _MONDAY_OPEN)
    denied = await auth_client.get("/api/v2/bonds")
    assert denied.status_code == 401 and denied.headers["Cache-Control"] == "no-store"
    await sign_in(auth_client, outbox, unique_email("bond-discovery"))
    result = await auth_client.get("/api/v2/bonds")
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert [row["issue_key"] for row in result.json()["items"]] == [CORPORATE_KEY, TREASURY_KEY]
    for key, query in ((TREASURY_KEY, "TREASURY"), (CORPORATE_KEY, "northern-trust")):
        search = await auth_client.get("/api/v2/bonds", params={"q": query})
        assert [row["issue_key"] for row in search.json()["items"]] == [key]
    assert (await auth_client.get("/api/v2/bonds", params={"q": "91282CRQ6"})).json() == {
        "items": []
    }
    for key, category, source, observation, coupon, lot in (
        (TREASURY_KEY, "treasury", "treasury_cmt", "2026-12-03", "4.875", "100"),
        (CORPORATE_KEY, "corporate", "treasury_hqm_eom", "2026-11-30", "4.150", "2000"),
    ):
        detail = await auth_client.get(f"/api/v2/bonds/{key}")
        assert detail.status_code == 200
        row = detail.json()
        assert row["category"] == category and row["state"] == "open"
        assert datetime.fromisoformat(row["valid_until"]) == datetime(2026, 12, 7, 21, tzinfo=UTC)
        assert Decimal(row["coupon_percent"]) == Decimal(coupon)
        assert Decimal(row["minimum_face"]) == Decimal(lot)
        assert date.fromisoformat(row["next_coupon_date"]) < date.fromisoformat(
            row["maturity_date"]
        )
        assert row["price"]["source_id"] == source
        assert row["price"]["observed_on"] == observation
        assert row["price"]["price_kind"] == "modeled"
        assert isinstance(row["price"]["clean_per_100"], str)
        assert "terms" not in row and "payload" not in row
        assert "91282CRQ6" not in detail.text and "US665859AY02" not in detail.text
    assert (await auth_client.get("/api/v2/bonds/other-issue")).status_code == 404
    assert (await auth_client.get("/api/v2/bonds", params={"q": "x" * 81})).status_code == 422

    closes_at = datetime(2026, 12, 7, 21, tzinfo=UTC)
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: closes_at)
    closed = (await auth_client.get(f"/api/v2/bonds/{TREASURY_KEY}")).json()
    assert closed["state"] == "market_closed" and closed["valid_until"] is None
    assert closed["price"]["price_kind"] == "modeled"


async def test_bond_display_and_executable_authority_expire_independently(
    bond_publisher: async_sessionmaker[AsyncSession],
) -> None:
    await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY), _ARCHIVE_CLOCK)
    await publish_fixture(bond_publisher, bond_packet(CORPORATE_KEY), _ARCHIVE_CLOCK)
    async with bond_publisher() as db:
        closed = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=_ARCHIVE_CLOCK)
        assert closed is not None and closed.decision == "market_closed"
        assert closed.display_price is not None and closed.valid_until is None
        exact_expiry = datetime(2026, 12, 7, 23, tzinfo=UTC)
        stale_closed = await bond_markets.load_bond_market_state(
            db, TREASURY_KEY, as_of=exact_expiry
        )
        assert stale_closed is not None and stale_closed.decision == "observation_expired"
        assert stale_closed.display_price is not None and stale_closed.valid_until is None
        trading = datetime(2026, 12, 8, 16, tzinfo=UTC)
        stale = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=trading)
        current = await bond_markets.load_bond_market_state(db, CORPORATE_KEY, as_of=trading)
        assert stale is not None and stale.decision == "observation_expired"
        assert stale.display_price is None and stale.valid_until is None
        assert current is not None and current.decision == "open"
        assert current.valid_until == datetime(2026, 12, 8, 21, tzinfo=UTC)
        monthly = await bond_markets.load_bond_market_state(
            db, CORPORATE_KEY, as_of=datetime(2026, 12, 16, 23, tzinfo=UTC)
        )
        assert monthly is not None and monthly.decision == "observation_expired"


async def test_closed_and_stale_price_disappears_after_source_display_right_expires(
    bond_publisher: async_sessionmaker[AsyncSession],
) -> None:
    body = bond_packet(TREASURY_KEY).model_dump(mode="json")
    body["issue"]["observation"]["use_review"]["valid_until"] = "2026-12-07T23:00:00Z"
    packet = BondInputPacket.model_validate_json(json.dumps(body))
    await publish_fixture(bond_publisher, packet, _ARCHIVE_CLOCK)
    async with bond_publisher() as db:
        closed = await bond_markets.load_bond_market_state(
            db, TREASURY_KEY, as_of=datetime(2026, 12, 7, 23, tzinfo=UTC)
        )
        assert closed is not None and closed.decision == "source_use_expired"
        assert closed.display_price is None


async def test_market_uses_only_active_input_under_the_restricted_read_role(
    bond_publisher: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY), _ARCHIVE_CLOCK)
    async with AsyncSession(engine) as app, app.begin():
        await app.execute(text("SET LOCAL ROLE birja_app"))
        admitted = await bond_markets.load_bond_market_state(app, TREASURY_KEY, as_of=_MONDAY_OPEN)
        assert admitted is not None and admitted.decision == "open"
        async with bond_publisher.begin() as writer:
            issue = (await writer.scalars(select(BondIssue))).one()
            issue.active_input_version_id = None
        cleared = await bond_markets.load_bond_market_state(app, TREASURY_KEY, as_of=_MONDAY_OPEN)
        assert cleared is not None and cleared.decision == "observation_missing"
        assert cleared.version is None and cleared.display_price is None


async def test_market_fences_an_expired_contract_at_its_exact_timestamp(bond_publisher):
    packet = bond_packet(TREASURY_KEY)
    await publish_fixture(bond_publisher, packet, _ARCHIVE_CLOCK)
    expiry = packet.issue.terms.review.valid_until
    async with bond_publisher() as db:
        future = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=expiry)
        assert future is not None and future.decision == "contract_review_expired"
        assert future.display_price is None and future.valid_until is None
