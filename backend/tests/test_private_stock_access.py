import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.api.v2 import market_history
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.user import User
from tests.helpers import csrf_headers, selected_portfolio_path, sign_in, unique_email
from tests.stock_trade_fixtures import ownership, status_case, stock_trade_case

__all__ = ["ownership", "status_case", "stock_trade_case"]


@pytest.mark.asyncio
async def test_each_listed_user_can_trade_and_revocation_blocks_only_stock_access(
    running_app, settings, auth_client, outbox, stock_trade_case, tmp_path, monkeypatch
) -> None:
    factory, _, owner_id, _ = stock_trade_case
    async with factory() as db:
        owner = (await db.execute(select(User.email).where(User.id == owner_id))).scalar_one()
    guest = unique_email("guest")
    email_file = tmp_path / "allowed-emails.txt"
    monkeypatch.setattr(
        running_app.state,
        "settings",
        settings.model_copy(
            update={
                "auth_allowed_emails_file": str(email_file),
                "stock_data_owner_id": owner_id,
                "stock_data_owner_email": owner,
            }
        ),
    )

    await asyncio.to_thread(email_file.write_text, owner, encoding="utf-8")
    await sign_in(auth_client, outbox, owner)
    portfolio = await selected_portfolio_path(auth_client)
    stocks = "/api/v1/stocks"
    trade = portfolio + "/stock-trades"
    order = {"symbol": "AAPL", "side": "buy", "quantity": "1"}
    headers = await csrf_headers(auth_client)

    def apple_quotes(response: httpx.Response):
        assert response.status_code == 200
        return next(item["quote"] for item in response.json()["items"] if item["symbol"] == "AAPL")

    assert Decimal(apple_quotes(await auth_client.get(stocks))["ask"]) == 102
    assert (
        await auth_client.post(trade + "/quote", json=order, headers=headers)
    ).status_code == 200
    fill = {
        **order,
        "expected_exec_price": "102",
        "idempotency_key": str(uuid4()),
    }
    assert (await auth_client.post(trade, json=fill, headers=headers)).status_code == 201
    assert Decimal((await auth_client.get(portfolio)).json()["holdings"][0]["mid"]) == 101
    captured = (datetime.now(UTC) - timedelta(days=1)).replace(hour=22, minute=0)
    async with factory.begin() as db:
        db.add(
            PortfolioDailyValue(
                portfolio_id=int(portfolio.rsplit("/", 1)[1]),
                user_id=owner_id,
                utc_day=captured.date(),
                captured_at=captured,
                starting_cash=Decimal("10000"),
                total_value=Decimal("9999"),
                valuation_complete=True,
            )
        )
    daily_url = "/api/v2/portfolios/value-history"
    visible = await auth_client.get(daily_url)
    assert visible.status_code == 200 and visible.json()["portfolios"][0]["points"]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=running_app), base_url="https://test"
    ) as guest_client:
        await sign_in(guest_client, outbox, guest)
        guest_portfolio = await selected_portfolio_path(guest_client)
        for path in (stocks, "/api/v1/stock-catalog/search?q=Apple", "/api/v1/stock-catalog/1"):
            assert (await guest_client.get(path)).status_code == 409
        assert (await guest_client.get("/api/v1/prices")).status_code == 200
        await asyncio.to_thread(email_file.write_text, f"{owner}\n{guest}", encoding="utf-8")
        assert Decimal(apple_quotes(await guest_client.get(stocks))["ask"]) == 102
        assert Decimal(apple_quotes(await auth_client.get(stocks))["ask"]) == 102
        guest_trade = guest_portfolio + "/stock-trades"
        guest_headers = await csrf_headers(guest_client)
        assert (
            await guest_client.post(guest_trade + "/quote", json=order, headers=guest_headers)
        ).status_code == 200
        assert (
            await guest_client.post(
                guest_trade, json={**fill, "idempotency_key": str(uuid4())}, headers=guest_headers
            )
        ).status_code == 201

    await asyncio.to_thread(email_file.write_text, guest, encoding="utf-8")
    assert (await auth_client.get(stocks)).status_code == 409
    assert (await auth_client.get("/api/v2/me")).json() == {"email": owner}
    preview = await auth_client.post(trade + "/quote", json=order, headers=headers)
    assert preview.status_code == 409
    assert preview.json()["detail"]["code"] == "permission_unavailable"
    assert (await auth_client.get(trade + "/AAPL/context")).status_code == 409
    assert (
        await auth_client.post(
            trade, json={**fill, "idempotency_key": str(uuid4())}, headers=headers
        )
    ).status_code == 409
    owner_book = (await auth_client.get(portfolio)).json()
    assert owner_book["holdings"][0]["mid"] is None
    assert Decimal(owner_book["holdings"][0]["quantity"]) == 1
    redacted = await auth_client.get(daily_url)
    assert redacted.status_code == 200 and redacted.json()["portfolios"][0]["points"] == []
    history = await auth_client.get(portfolio + "/event-history")
    assert history.status_code == 200 and history.json()["items"][0]["symbol"] == "AAPL"
    catalog = await auth_client.post(
        "/api/v2/stock-catalog/1/quote", json={"listing_version": "1"}, headers=headers
    )
    assert catalog.status_code == 409
    assert catalog.json()["detail"]["code"] == "permission_unavailable"
    catalog_trade = portfolio + "/stock-catalog/1"
    for endpoint, body in (
        ("/preview", {"listing_version": "1", "side": "buy", "quantity": "1"}),
        (
            "/confirm",
            {
                "listing_version": "1",
                "side": "buy",
                "quantity": "1",
                "expected_exec_price": "102",
                "idempotency_key": str(uuid4()),
            },
        ),
    ):
        denied = await auth_client.post(catalog_trade + endpoint, json=body, headers=headers)
        assert denied.status_code == 409
        assert denied.json()["detail"]["code"] == "permission_unavailable"
    assert (await auth_client.get(catalog_trade + "/trade-context")).status_code == 409

    async def unexpected_history(*args):
        pytest.fail("The personal stock chart was resolved for a widened audience")

    monkeypatch.setattr(market_history, "_resolve", unexpected_history)
    chart = await auth_client.post(
        "/api/v2/market-history/query",
        json={"instrument": {"kind": "featured", "symbol": "AAPL"}, "range": "1W"},
        headers=headers,
    )
    assert chart.status_code == 200 and chart.json()["state"] == "unavailable"

    await asyncio.to_thread(email_file.write_text, owner, encoding="utf-8")
    assert Decimal(apple_quotes(await auth_client.get(stocks))["bid"]) == 100
    sale = await auth_client.post(
        trade,
        json={
            **order,
            "side": "sell",
            "expected_exec_price": "100",
            "idempotency_key": str(uuid4()),
        },
        headers=headers,
    )
    assert sale.status_code == 201
    assert Decimal(sale.json()["cash_after"]) - Decimal(owner_book["cash"]) == 100
    assert (await auth_client.get(portfolio)).json()["holdings"] == []
