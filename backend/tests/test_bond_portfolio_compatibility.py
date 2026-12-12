"""The current portfolio readers preserve known value after real paired bond fills."""

from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from app.core.security import create_access_token
from app.models.bond import BondFillFacts
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.services import portfolio as portfolio_service
from app.services.portfolio_daily_values import capture_portfolio_daily_value
from tests.test_bond_schema import _seed_input
from tests.test_portfolio_creation import authority, management_api, post
from tests.test_portfolio_stock_trading import execute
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


async def seed_bond_fill(
    db: AsyncConnection,
    *,
    owner: int,
    portfolio: int,
    instrument: tuple[int, int, int],
    at: datetime,
    side: Literal["buy", "sell"] = "buy",
) -> int:
    coin, issue, version = instrument
    quantity = Decimal(100)
    cost = Decimal("100.66")
    cash_before = (
        await db.execute(
            select(Account.cash).where(Account.id == portfolio, Account.user_id == owner)
        )
    ).scalar_one()
    cash_delta = -cost if side == "buy" else cost
    cash_after = cash_before + cash_delta
    face_before, face_after = (Decimal(0), quantity) if side == "buy" else (quantity, Decimal(0))
    basis_before, basis_after = (Decimal(0), cost) if side == "buy" else (cost, Decimal(0))
    await db.execute(update(Account).where(Account.id == portfolio).values(cash=cash_after))
    if side == "buy":
        await db.execute(
            insert(Holding).values(
                portfolio_id=portfolio,
                user_id=owner,
                coin_id=coin,
                quantity=face_after,
                cost_basis=basis_after,
            )
        )
    else:
        await db.execute(
            update(Holding)
            .where(Holding.portfolio_id == portfolio, Holding.coin_id == coin)
            .values(quantity=face_after, cost_basis=basis_after)
        )
    trade_id = (
        await db.execute(
            insert(Trade)
            .values(
                portfolio_id=portfolio,
                user_id=owner,
                coin_id=coin,
                side=side,
                input_kind="quantity",
                quantity=quantity,
                input_value=quantity,
                mid_price=Decimal("1.00575"),
                exec_price=Decimal("1.00665"),
                price_as_of=at,
                fee=0,
                cash_delta=cash_delta,
                cash_after=cash_after,
                idempotency_key=uuid4(),
                created_at=at,
            )
            .returning(Trade.id)
        )
    ).scalar_one()
    await db.execute(
        insert(BondFillFacts).values(
            trade_id=trade_id,
            portfolio_id=portfolio,
            coin_id=coin,
            user_id=owner,
            issue_id=issue,
            input_version_id=version,
            confirmation_digest="d" * 64,
            executed_at=at,
            clean_per_100=Decimal("100.575"),
            accrued_per_100=Decimal("0.090"),
            dirty_per_100=Decimal("100.665"),
            cash_before=cash_before,
            cash_after=cash_after,
            face_before=face_before,
            face_after=face_after,
            basis_before=basis_before,
            basis_after=basis_after,
        )
    )
    return trade_id


async def test_mixed_held_bond_marks_both_signed_in_views_incomplete(
    stock_books, management_api, monkeypatch
):
    api = management_api
    factory, _, (root, sibling, *_), _ = stock_books
    settings = api.app.state.settings
    await execute(factory, root, settings)
    now = datetime.now(UTC)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(portfolio_service, "datetime", FixedClock)
    async with api.migrator.begin() as conn:
        session_id = (
            await conn.execute(
                text("INSERT INTO auth_sessions(user_id) VALUES (:u) RETURNING id"),
                {"u": root.user_id},
            )
        ).scalar_one()
        btc = (await conn.execute(text("SELECT id FROM coins WHERE symbol='BTC'"))).scalar_one()
        await conn.execute(text("DELETE FROM prices"))
        await conn.execute(
            text("INSERT INTO prices(coin_id,mid,as_of,source) VALUES (:c,100,:t,'fake')"),
            {"c": btc, "t": now},
        )
        await conn.execute(
            insert(Holding).values(
                portfolio_id=root.portfolio_id,
                user_id=root.user_id,
                coin_id=btc,
                quantity=Decimal("0.1"),
                cost_basis=Decimal(5),
            )
        )
        instrument = await _seed_input(conn, suffix="3", now=now)
    api.client.cookies.set(
        "bj_access", create_access_token(root.user_id, session_id, settings.jwt_secret)
    )
    route = f"/api/v2/portfolios/{root.portfolio_id}"
    response = await api.client.get(route)
    assert response.status_code == 200, response.text
    before = response.json()
    assert before["total_value"] == "1008.00"
    assert "unvalued_bond_count" not in before

    async with api.restricted.begin() as db:
        assert await db.scalar(text("SELECT session_user")) == "birja_app"
        await seed_bond_fill(
            db, owner=root.user_id, portfolio=root.portfolio_id, instrument=instrument, at=now
        )
    response = await api.client.get(route)
    assert response.status_code == 200, response.text
    detail = response.json()
    overview = await api.client.get("/api/v2/portfolios/overview")
    assert overview.status_code == 200, overview.text
    by_id = {row["id"]: row for row in overview.json()}
    assert {
        k: v
        for k, v in by_id[str(root.portfolio_id)].items()
        if k not in {"id", "description", "valued_at"}
    } == {k: v for k, v in detail.items() if k not in {"portfolio_id", "valued_at"}}
    assert detail["cash"] == "695.34"
    assert detail["known_value"] == "907.34"
    assert detail["class_values"] == {
        "cash": "695.34",
        "crypto": "10.00",
        "stocks": "202.00",
        "bonds": None,
        "metals": "0.00",
    }
    assert detail["valuation_complete"] is False
    assert detail["unvalued_bond_count"] == detail["unvalued_holding_count"] == 1
    assert {row["asset_class"] for row in detail["holdings"]} == {"stock", "crypto", "bond"}
    bond = next(row for row in detail["holdings"] if row["asset_class"] == "bond")
    assert bond["issue_key"] == "test-bond-3"
    assert Decimal(bond["quantity"]) == Decimal(100)
    assert bond["cost_basis"] == "100.66"
    assert bond["current_value"] is None and bond["bond_mark"]["state"] == "unavailable"
    assert bond["stock_mark"] is bond["provider_asset_id"] is None
    assert detail["pending_bond_cash"] == []
    assert all(
        row["current_value"] and row["allocation_percent"] is None
        for row in detail["holdings"]
        if row["asset_class"] != "bond"
    )
    assert all(
        detail[field] is None
        for field in ("total_value", "total_pl", "total_pl_percent", "cash_allocation_percent")
    )
    assert all(value is None for value in detail["class_allocation_percent"].values())
    assert "unvalued_bond_count" not in by_id[str(sibling.portfolio_id)]

    async with api.restricted.begin() as db:
        await seed_bond_fill(
            db,
            owner=root.user_id,
            portfolio=root.portfolio_id,
            instrument=instrument,
            at=now,
            side="sell",
        )
    restored = await api.client.get(route)
    assert restored.status_code == 200, restored.text
    after = restored.json()
    assert "unvalued_bond_count" not in after
    assert {k: v for k, v in after.items() if k != "valued_at"} == {
        k: v for k, v in before.items() if k != "valued_at"
    }


async def test_scheduler_records_incomplete_value_for_bond_face(management_api, engine):
    api = management_api
    root = await post(api, "Bond position")
    sibling = await post(api, "Cash only")
    assert root.status_code == sibling.status_code == 201
    root_id, sibling_id = int(root.json()["id"]), int(sibling.json()["id"])
    capture_at = datetime.combine(datetime.now(UTC).date(), time(22, 30), UTC)
    async with api.migrator.begin() as conn:
        instrument = await _seed_input(conn, suffix="4", now=capture_at)
    async with api.restricted.begin() as db:
        await seed_bond_fill(
            db, owner=api.uid, portfolio=root_id, instrument=instrument, at=capture_at
        )

    factory = async_sessionmaker(engine)
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_scheduler"))
        for portfolio_id in (root_id, sibling_id):
            assert await capture_portfolio_daily_value(
                db,
                owner_id=api.uid,
                portfolio_id=portfolio_id,
                expected_day=capture_at.date(),
                settings=api.app.state.settings,
                clock=lambda: capture_at,
            )
    async with api.restricted.connect() as db:
        rows = (
            await db.execute(
                select(PortfolioDailyValue.total_value, PortfolioDailyValue.valuation_complete)
                .where(PortfolioDailyValue.portfolio_id.in_((root_id, sibling_id)))
                .order_by(PortfolioDailyValue.portfolio_id)
            )
        ).all()
    assert rows == [(None, False), (Decimal("10000.00"), True)]
