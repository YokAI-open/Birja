"""Verify exact private order and receipt wire values through the normal API."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.user import Account, User
from app.services import metal_markets, metal_trading
from app.services.trade_math import TradeRefused
from tests.helpers import csrf_headers, sign_in, unique_email
from tests.test_metal_daily import DAY
from tests.test_metal_markets_api import _publish
from tests.test_metal_scheduler import ControlledClock
from tests.test_metal_scheduler import metal_db as metal_db


def _url(portfolio: int, symbol: str = "XAU") -> str:
    return f"/api/v2/portfolios/{portfolio}/metals/{symbol}/trade"


def _confirm(intent, preview, *, key=None):
    return {
        **intent,
        "preview_token": preview["preview_token"],
        "idempotency_key": str(key or uuid4()),
    }


@pytest.fixture
async def ticket(auth_client, outbox, db, new_user, metal_db, monkeypatch):
    unauthenticated = await auth_client.get(_url(1))
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["Cache-Control"] == "no-store"
    await metal_db.review(1)
    await _publish(metal_db)
    clock = ControlledClock()
    monkeypatch.setattr(metal_markets, "metal_clock", clock)
    email = unique_email("metal-ticket")
    await sign_in(auth_client, outbox, email)
    user_id = await db.scalar(select(User.id).where(User.email == email))
    primary = await db.scalar(select(Account.id).where(Account.user_id == user_id))
    foreign_id = await new_user()
    foreign = await db.scalar(select(Account.id).where(Account.user_id == foreign_id))
    strategy = Account(
        name="Metal strategy",
        name_key="metal strategy",
        user_id=user_id,
        starting_cash=Decimal(10000),
        cash=Decimal(10000),
    )
    db.add(strategy)
    await db.flush()
    selected = strategy.id
    await db.commit()
    headers = await csrf_headers(auth_client)
    return auth_client, headers, primary, selected, foreign, clock, email


@pytest.mark.parametrize(("symbol", "amount"), [("XAU", "3.83"), ("XAG", "0.05"), ("XPT", "1.39")])
async def test_selected_portfolio_round_trip_and_exact_original_receipt(
    ticket, outbox, symbol, amount
):
    client, headers, primary, selected, foreign, clock, email = ticket
    url = _url(selected, symbol)
    original = await client.get(url)
    assert original.status_code == 200 and original.headers["Cache-Control"] == "no-store"
    context = original.json()
    assert context["portfolio_id"] == str(selected)
    assert (context["cash"], context["held_quantity"]) == ("10000.00", "0.000")
    assert context["metal"]["symbol"] == symbol
    intent = {"side": "buy", "quantity": "0.001000"}
    for action in ("/preview", "/confirm"):
        assert (await client.post(url + action, json=intent)).status_code == 403
    no_scope = await client.get(_url(foreign, symbol))
    assert (
        no_scope.status_code == 404 and no_scope.json()["detail"]["code"] == "portfolio_unavailable"
    )
    preview = await client.post(url + "/preview", headers=headers, json=intent)
    assert preview.status_code == 200
    draft = preview.json()
    assert (draft["quantity"], draft["cash_delta"], draft["mark"]["price_date"]) == (
        "0.001",
        "-" + amount,
        DAY.isoformat(),
    )
    assert draft["mark"] == context["metal"]["mark"]
    assert draft["as_of"] == context["metal"]["as_of"]
    confirmation = _confirm(intent, draft)
    created = await client.post(url + "/confirm", headers=headers, json=confirmation)
    assert created.status_code == 201 and created.headers["Cache-Control"] == "no-store"
    receipt = created.json()
    assert receipt["quantity_after"] == "0.001"
    assert receipt["cash_delta"] == "-" + amount
    assert Decimal(receipt["cash_after"]) == Decimal(10000) - Decimal(amount)
    assert receipt["mark"] == draft["mark"]

    sale = {"side": "sell", "quantity": "0.001"}
    sale_preview = (await client.post(url + "/preview", headers=headers, json=sale)).json()
    sold = await client.post(url + "/confirm", headers=headers, json=_confirm(sale, sale_preview))
    assert sold.status_code == 201
    assert (
        sold.json()["quantity_after"],
        sold.json()["cash_after"],
        sold.json()["cash_delta"],
    ) == (
        "0.000",
        "10000.00",
        amount,
    )
    assert sold.json()["mark"] == receipt["mark"]
    clock.now += timedelta(days=31)
    client.cookies.clear()
    await sign_in(client, outbox, email)
    headers = await csrf_headers(client)
    replay = await client.post(url + "/confirm", headers=headers, json=confirmation)
    assert replay.status_code == 200 and replay.json() == receipt
    receipt_path = "/receipts/" + confirmation["idempotency_key"]
    assert (await client.get(url + receipt_path)).json() == receipt
    assert (await client.get(_url(primary, symbol) + receipt_path)).json()["detail"] == {
        "code": "receipt_not_found",
    }
    assert (await client.get(_url(foreign, symbol) + receipt_path)).status_code == 404
    assert (await client.get(_url(primary, symbol))).json()["cash"] == "10000.00"


async def test_api_distinguishes_changed_expired_ineligible_and_uncertain_orders(
    ticket, monkeypatch
):
    client, headers, _, selected, _, clock, _ = ticket
    url = _url(selected)
    order = {"side": "buy", "quantity": "0.001"}
    invalid = await client.post(
        url + "/preview", headers=headers, json={"side": "buy", "quantity": 0.001}
    )
    assert invalid.status_code == 422 and invalid.headers["Cache-Control"] == "no-store"
    excessive = await client.post(
        url + "/preview",
        headers=headers,
        json={"side": "sell", "quantity": ".001"},
    )
    assert excessive.status_code == 422
    unheld = await client.post(
        url + "/preview", headers=headers, json={"side": "sell", "quantity": "0.001"}
    )
    assert unheld.status_code == 422 and unheld.json()["detail"]["code"] == "insufficient_quantity"
    draft = (await client.post(url + "/preview", headers=headers, json=order)).json()
    body = _confirm(order, draft)
    unknown = await client.post(_url(selected, "ABC") + "/confirm", headers=headers, json=body)
    assert unknown.status_code == 404 and unknown.json()["detail"] == {
        "code": "metal_not_found",
        "outcome": "not_filled",
    }
    changed = await client.post(
        url + "/confirm", headers=headers, json={**body, "quantity": "0.002"}
    )
    assert changed.status_code == 409 and changed.json()["detail"] == {
        "code": "preview_changed",
        "outcome": "not_filled",
    }
    clock.now += timedelta(seconds=45)
    expired = await client.post(url + "/confirm", headers=headers, json=body)
    assert expired.status_code == 409 and expired.json()["detail"] == {
        "code": "preview_expired",
        "outcome": "not_filled",
    }
    assert (await client.get(url)).json()["cash"] == "10000.00"
    assert (await client.get(url + "/receipts/" + body["idempotency_key"])).status_code == 404
    assert (await client.get(_url(selected, "ABC"))).status_code == 404
    clock.now += timedelta(days=31)
    unavailable = await client.post(url + "/preview", headers=headers, json=order)
    assert (
        unavailable.status_code == 409
        and unavailable.json()["detail"]["code"] == "review_unavailable"
    )
    assert (await client.get(url)).json()["cash"] == "10000.00"

    async def unreadable(*args, **kwargs):
        raise TradeRefused("receipt_unavailable", "The receipt could not be opened.")

    monkeypatch.setattr(metal_trading, "lookup_receipt", unreadable)
    uncertain = await client.get(url + "/receipts/" + body["idempotency_key"])
    assert uncertain.status_code == 503 and uncertain.json()["detail"] == {
        "code": "receipt_unavailable",
    }
