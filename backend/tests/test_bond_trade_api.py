"""Exercise scoped bond tickets through normal signed-in v2 HTTP routes."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.user import Account, User
from app.services import bond_markets
from app.tasks.bond_publish import publish_bond_contract
from tests.bond_payment_fixtures import contract_for_quote, renew_contract
from tests.helpers import csrf_headers, sign_in, unique_email
from tests.test_bond_publish import (
    BOND_TEST_NOW,
    CORPORATE_KEY,
    TREASURY_KEY,
    bond_packet,
    publish_fixture,
    updated_treasury,
)
from tests.test_bond_publish import bond_publisher as bond_publisher


def trade_path(root: int, issue: str) -> str:
    return f"/api/v2/portfolios/{root}/bonds/{issue}/trade"


@pytest.fixture
async def ticket(auth_client, outbox, bond_publisher, engine, new_user, monkeypatch):
    owner_email = unique_email("bond-ticket")
    foreign = await new_user()
    root_missing = await auth_client.get(trade_path(1, TREASURY_KEY))
    assert root_missing.status_code == 401 and root_missing.headers["Cache-Control"] == "no-store"
    await sign_in(auth_client, outbox, owner_email)
    headers = await csrf_headers(auth_client)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory.begin() as db:
        owner = await db.scalar(select(User.id).where(User.email == owner_email))
        first = await db.scalar(select(Account.id).where(Account.user_id == owner))
        other = await db.scalar(select(Account.id).where(Account.user_id == foreign))
        sibling = Account(
            name="Bond strategy",
            name_key="bond strategy",
            user_id=owner,
            cash=Decimal(10000),
            starting_cash=Decimal(10000),
        )
        db.add(sibling)
        await db.flush()
        selected = sibling.id
    for key in (TREASURY_KEY, CORPORATE_KEY):
        await publish_fixture(bond_publisher, bond_packet(key))
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    return auth_client, headers, first, selected, other


def original(body, draft, *, key=None):
    return dict(body, preview_token=draft["preview_token"], idempotency_key=str(key or uuid4()))


@pytest.mark.parametrize(("issue", "face"), [(TREASURY_KEY, "100"), (CORPORATE_KEY, "2000")])
async def test_selected_bond_round_trip_and_exact_receipt(ticket, bond_publisher, issue, face):
    client, headers, first, selected, foreign = ticket
    url = trade_path(selected, issue)
    context = await client.get(url)
    assert context.status_code == 200 and context.headers["Cache-Control"] == "no-store"
    assert (context.json()["cash"], context.json()["held_face"]) == ("10000.00", "0")
    assert context.json()["bond"]["price"]["price_kind"] == "modeled"
    assert context.json()["bond"]["issue_key"] == issue
    buy = {"side": "buy", "face": face}
    for suffix in ("", "/receipts/" + str(uuid4())):
        denied = await client.get(trade_path(foreign, issue) + suffix)
        assert denied.status_code == 404
        assert denied.json()["detail"]["code"] == "portfolio_unavailable"
    assert (await client.post(url + "/preview", json=buy)).status_code == 403
    preview = await client.post(url + "/preview", json=buy, headers=headers)
    assert preview.status_code == 200
    draft = preview.json()
    assert Decimal(draft["clean_amount"]) + Decimal(draft["accrued_interest"]) == Decimal(
        draft["total"]
    )
    assert Decimal(draft["cash_delta"]) == -Decimal(draft["total"])
    assert draft["face_after"] == face and draft["portfolio_id"] == str(selected)
    request = original(buy, draft)
    assert (await client.post(url + "/confirm", json=request)).status_code == 403
    buy_receipt = await client.post(url + "/confirm", json=request, headers=headers)
    assert buy_receipt.status_code == 201 and buy_receipt.headers["Cache-Control"] == "no-store"
    saved = buy_receipt.json()
    assert (saved["cash_after"], saved["face_after"], saved["price"]) == (
        draft["cash_after"],
        face,
        draft["price"],
    )
    assert saved["idempotency_key"] == request["idempotency_key"]
    # The unselected portfolio still has all its cash.
    assert (await client.get(trade_path(first, issue))).json()["cash"] == "10000.00"
    assert (
        await client.get(trade_path(first, issue) + "/receipts/" + request["idempotency_key"])
    ).status_code == 404
    if issue == TREASURY_KEY:
        await publish_fixture(bond_publisher, updated_treasury())
    retry = await client.post(url + "/confirm", json=request, headers=headers)
    assert retry.status_code == 200 and retry.json() == saved
    fetched = await client.get(url + "/receipts/" + request["idempotency_key"])
    assert fetched.status_code == 200 and fetched.json() == saved
    conflict = await client.post(
        trade_path(first, issue) + "/confirm", json=request, headers=headers
    )
    assert (
        conflict.status_code == 409 and conflict.json()["detail"]["code"] == "idempotency_conflict"
    )
    sell = {"side": "sell", "face": face}
    preview = await client.post(url + "/preview", json=sell, headers=headers)
    assert preview.status_code == 200
    draft = preview.json()
    sold = await client.post(url + "/confirm", json=original(sell, draft), headers=headers)
    assert sold.status_code == 201 and sold.json()["face_after"] == "0"
    assert Decimal(sold.json()["cash_after"]) == Decimal(saved["cash_after"]) + Decimal(
        draft["total"]
    )
    assert (await client.get(url)).json()["cash"] == sold.json()["cash_after"]


async def test_refusals_return_precise_repreview_and_missing_receipt(
    ticket, bond_publisher, monkeypatch
):
    client, headers, _, selected, _ = ticket
    url = trade_path(selected, TREASURY_KEY)
    buy = {"side": "buy", "face": "100"}
    assert (await client.get(trade_path(selected, "different-bond"))).json()["detail"][
        "code"
    ] == "bond_not_found"
    missing = await client.get(url + "/receipts/" + str(uuid4()))
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "receipt_not_found"
    for body, reason in (
        ({"side": "buy", "face": "50"}, "invalid_face"),
        ({"side": "sell", "face": "100"}, "insufficient_face"),
    ):
        refused = await client.post(url + "/preview", json=body, headers=headers)
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == reason
    preview = await client.post(url + "/preview", json=buy, headers=headers)
    stale = original(buy, preview.json())
    await publish_fixture(bond_publisher, updated_treasury())
    changed = await client.post(url + "/confirm", json=stale, headers=headers)
    assert changed.status_code == 409 and changed.json()["detail"]["code"] == "preview_changed"
    assert (await client.get(url)).json()["cash"] == "10000.00"
    fresh = await client.post(url + "/preview", json=buy, headers=headers)
    assert fresh.status_code == 200 and fresh.json()["price"]["observed_on"] == "2026-12-04"
    filled = await client.post(url + "/confirm", json=original(buy, fresh.json()), headers=headers)
    assert filled.status_code == 201
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW + timedelta(hours=5))
    closed = await client.post(url + "/preview", json=buy, headers=headers)
    assert closed.status_code == 409 and closed.json()["detail"]["code"] == "market_closed"
    assert (await client.get(url)).json()["held_face"] == "100"


async def test_exact_retry_after_maturity_reports_no_fill(ticket, bond_publisher, monkeypatch):
    client, headers, _, selected, _ = ticket
    url = trade_path(selected, TREASURY_KEY)
    buy = {"side": "buy", "face": "100"}
    preview = await client.post(url + "/preview", json=buy, headers=headers)
    assert preview.status_code == 200
    attempt = original(buy, preview.json())
    receipt_url = url + "/receipts/" + attempt["idempotency_key"]
    assert (await client.get(receipt_url)).status_code == 404

    maturity = datetime(2029, 10, 15, 15, tzinfo=UTC)
    review = renew_contract(contract_for_quote(bond_packet(TREASURY_KEY)), maturity)
    async with bond_publisher.begin() as writer:
        await publish_bond_contract(writer, review, clock=lambda: maturity)
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: maturity)
    retry = await client.post(url + "/confirm", json=attempt, headers=headers)
    assert retry.status_code == 409
    assert retry.json() == {"detail": {"code": "terms_matured", "outcome": "not_filled"}}
    assert (await client.get(receipt_url)).status_code == 404
    context = (await client.get(url)).json()
    assert (context["cash"], context["held_face"]) == ("10000.00", "0")
