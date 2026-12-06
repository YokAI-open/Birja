"""Legacy History continues from the same cursor across paired bond fills."""

from datetime import UTC, datetime

from sqlalchemy import text

from app.core.security import create_access_token
from tests.test_bond_portfolio_compatibility import seed_bond_fill
from tests.test_bond_schema import _seed_input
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


async def test_existing_history_pages_cross_equal_time_bond_fills(stock_books, management_api):
    api = management_api
    factory, _, (root, *_), _ = stock_books
    stock, created = await execute(factory, root, api.app.state.settings)
    assert created
    now = datetime.now(UTC)
    async with api.migrator.begin() as conn:
        sid = await conn.scalar(
            text("INSERT INTO auth_sessions(user_id) VALUES (:u) RETURNING id"),
            {"u": root.user_id},
        )
        instrument = await _seed_input(conn, suffix="5", now=now)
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
    for resource, filters in (
        ("history", {}),
        ("event-history", {}),
        ("event-history", {"activity": "buy"}),
    ):
        prefix = "trade:" if resource == "event-history" else ""
        params = {"limit": "2", **filters}
        first = await get_page(resource, params)
        assert [row["id"] for row in first["items"]] == [
            f"{prefix}{row['trade_id']}" for row in reversed(crypto)
        ]
        assert first["next_cursor"]
        next_params = {**params, "cursor": first["next_cursor"]}
        second = await get_page(resource, next_params)
        assert [row["id"] for row in second["items"]] == [f"{prefix}{stock.trade_id}"]
        assert second["next_cursor"] is None
        baselines.append((resource, params, first, next_params, second))

    async with api.restricted.begin() as db:
        for side, row in zip(("buy", "sell"), crypto, strict=True):
            await seed_bond_fill(
                db,
                owner=root.user_id,
                portfolio=root.portfolio_id,
                instrument=instrument,
                at=datetime.fromisoformat(row["created_at"]),
                side=side,
            )

    for resource, params, first, next_params, second in baselines:
        assert await get_page(resource, params) == first
        assert await get_page(resource, next_params) == second
