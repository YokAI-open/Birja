"""Authenticated legacy and mixed pages across equal-time retained bond fills."""

import base64
import json
from datetime import UTC, datetime

from sqlalchemy import insert, text

from app.core.security import create_access_token
from app.models.bond import BondInputVersion, BondIssue
from app.models.price import Coin
from app.services.bond_authority import NEW_YORK
from tests.test_bond_portfolio_compatibility import seed_bond_fill
from tests.test_portfolio_creation import authority, management_api
from tests.test_portfolio_stock_trading import execute
from tests.test_portfolio_strategy_lifecycle import trade
from tests.test_portfolio_valuation import (
    migrated,
    ownership,
    status_case,
    stock_books,
    stock_trade_case,
)

__all__ = [
    "authority",
    "management_api",
    "migrated",
    "ownership",
    "status_case",
    "stock_books",
    "stock_trade_case",
]


async def _seed_input(conn, suffix, at):
    coin = await conn.scalar(
        insert(Coin)
        .values(symbol=f"BOND{suffix}", asset_class="bond", sort_order=0, name="Same issuer")
        .returning(Coin.id)
    )
    issue = await conn.scalar(
        insert(BondIssue)
        .values(
            issue_key=f"compat-bond-{suffix}",
            coin_id=coin,
            category="treasury",
            issuer="Same issuer",
        )
        .returning(BondIssue.id)
    )
    version = await conn.scalar(
        insert(BondInputVersion)
        .values(
            issue_id=issue,
            digest="a" * 64,
            source_digest="b" * 64,
            terms_revision="c" * 64,
            source_id="treasury_cmt",
            source_version="isolated-test",
            observed_on=at.astimezone(NEW_YORK).date(),
            model_version="treasury_cmt_ytm_v1",
            calendar_version="isolated-test",
            policy_version="isolated-test",
            published_at=at,
            payload={"clean_per_100": "100.575"},
        )
        .returning(BondInputVersion.id)
    )
    return coin, issue, version


def _cursor_version(value):
    return json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))["v"]


async def test_existing_history_pages_cross_equal_time_bond_fills(stock_books, management_api):
    api = management_api
    factory, _, (root, sibling, closed, foreign), _ = stock_books
    stock, created = await execute(factory, root, api.app.state.settings)
    assert created
    now = datetime.now(UTC)
    async with api.migrator.begin() as conn:
        sid = await conn.scalar(
            text("INSERT INTO auth_sessions(user_id) VALUES (:u) RETURNING id"),
            {"u": root.user_id},
        )
        first_issue = await _seed_input(conn, "5", now)
        other_issue = await _seed_input(conn, "6", now)
        await conn.execute(text("DELETE FROM prices"))
        await conn.execute(
            text("""
                INSERT INTO prices(coin_id,mid,as_of,source)
                SELECT id,100,:t,'fake' FROM coins WHERE symbol='BTC'
                """),
            {"t": now},
        )
    api.client.cookies.set(
        "bj_access", create_access_token(root.user_id, sid, api.app.state.settings.jwt_secret)
    )

    crypto = []
    for _ in range(2):
        response = await trade(api, str(root.portfolio_id), quantity="0.1")
        assert response.status_code == 201, response.text
        crypto.append(response.json())

    parent = f"/api/v2/portfolios/{root.portfolio_id}"

    async def get_page(resource, params):
        response = await api.client.get(f"{parent}/{resource}", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    baselines = []
    crypto_order = [row["trade_id"] for row in reversed(crypto)]
    descending_ids = [*crypto_order, stock.trade_id]
    for resource, filters, size, order in (
        ("history", {}, 2, descending_ids),
        ("event-history", {}, 2, descending_ids),
        ("event-history", {"activity": "buy"}, 2, descending_ids),
        ("event-history", {"asset": "crypto"}, 1, crypto_order),
    ):
        prefix = "trade:" if resource == "event-history" else ""
        params = {"limit": size, **filters}
        expected = [f"{prefix}{identifier}" for identifier in order]
        first = await get_page(resource, params)
        assert [row["id"] for row in first["items"]] == expected[:size]
        assert first["next_cursor"]
        if resource == "event-history":
            assert _cursor_version(first["next_cursor"]) == (4 if filters else 3)
        next_params = {**params, "cursor": first["next_cursor"]}
        second = await get_page(resource, next_params)
        assert [row["id"] for row in second["items"]] == expected[size:]
        assert second["next_cursor"] is None
        baselines.append((resource, params, first, next_params, second))

    async with api.restricted.begin() as db:
        buy = await seed_bond_fill(
            db,
            owner=root.user_id,
            portfolio=root.portfolio_id,
            instrument=first_issue,
            at=datetime.fromisoformat(crypto[0]["created_at"]),
        )
        stamp = datetime.fromisoformat(crypto[1]["created_at"])
        sell = await seed_bond_fill(
            db,
            owner=root.user_id,
            portfolio=root.portfolio_id,
            instrument=first_issue,
            at=stamp,
            side="sell",
        )
        different = await seed_bond_fill(
            db,
            owner=root.user_id,
            portfolio=root.portfolio_id,
            instrument=other_issue,
            at=stamp,
        )

    for resource, params, first, next_params, second in baselines:
        if resource == "history" or params.get("asset") == "crypto":
            assert await get_page(resource, params) == first
        else:
            page = await get_page(resource, params)
            assert page["items"][0]["id"] == f"bond_trade:{different}"
        assert await get_page(resource, next_params) == second

    old_stock = await get_page("event-history", {"asset": "stock"})
    assert [row["id"] for row in old_stock["items"]] == [f"trade:{stock.trade_id}"]
    first = await get_page("event-history", {"asset": "bond", "limit": 1})
    assert _cursor_version(first["next_cursor"]) == 5
    second = await get_page("event-history", {"asset": "bond", "cursor": first["next_cursor"]})
    assert second["next_cursor"] is None
    newest, sale, purchase = first["items"] + second["items"]
    assert [row["id"] for row in (newest, sale, purchase)] == [
        f"bond_trade:{different}",
        f"bond_trade:{sell}",
        f"bond_trade:{buy}",
    ]
    assert newest["name"] == sale["name"] == purchase["name"] == "Same issuer"
    assert newest["issue_key"] != sale["issue_key"] == purchase["issue_key"]
    assert newest["recorded_at"] == sale["recorded_at"]
    assert sale["cash_delta"] == "100.66000000" and purchase["cash_delta"] == "-100.66000000"
    assert purchase["price"]["clean_per_100"] == "100.575"
    assert purchase["price"]["dirty_per_100"] == "100.665"
    assert (await get_page("event-history", {"activity": "sell", "asset": "bond"}))["items"] == [
        sale
    ]
    assert (await get_page("event-history", {"activity": "buy", "asset": "bond"}))["items"] == [
        newest,
        purchase,
    ]
    for params in (
        {"asset": "bond", "activity": "dividend"},
        {"asset": "stock", "activity": "coupon"},
    ):
        assert await get_page("event-history", params) == {"items": [], "next_cursor": None}

    query = {"asset": "bond", "cursor": first["next_cursor"]}
    mismatch = await api.client.get(f"{parent}/event-history", params={**query, "activity": "sell"})
    assert mismatch.status_code == 422 and mismatch.json()["detail"]["code"] == "invalid_cursor"
    sibling_path = f"/api/v2/portfolios/{sibling.portfolio_id}/event-history"
    rejected = await api.client.get(sibling_path, params=query)
    assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "invalid_cursor"
    empty = await api.client.get(sibling_path, params={"asset": "bond"})
    assert empty.status_code == 200 and empty.json() == {"items": [], "next_cursor": None}
    for target in (closed, foreign):
        response = await api.client.get(
            f"/api/v2/portfolios/{target.portfolio_id}/event-history", params={"asset": "bond"}
        )
        assert response.status_code == 404 and response.headers["cache-control"] == "no-store"
