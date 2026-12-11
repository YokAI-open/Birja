"""An entered metal position stays visible without a fabricated mark."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v2.portfolios import overview, portfolio
from app.db.metal_bootstrap import enroll_metal_roster
from app.services.portfolio_closure import ClosureIntent, close_owned_portfolio
from app.services.portfolio_daily_values import capture_portfolio_daily_value
from app.services.portfolios import OwnedActivePortfolio
from tests.portfolio_fixtures import seed_portfolio_world
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database


async def test_unpriced_owned_metal_keeps_statement_and_daily_capture_incomplete(
    scratch_database, settings
):
    admin, migrator = scratch_database
    initial_capture = datetime(2026, 12, 9, 22, 30, tzinfo=UTC)
    await run_migration(migrator, "0032")
    await authorize_dev(admin, "0032")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        await enroll_metal_roster(conn)
        gold_id = await conn.scalar(text("SELECT id FROM coins WHERE symbol='XAU'"))
        await conn.execute(
            text("INSERT INTO prices(coin_id,mid,as_of,source) VALUES (:coin,1000,:at,'fake')"),
            {"coin": world.crypto, "at": initial_capture - timedelta(minutes=1)},
        )
        await conn.execute(
            text("""
                INSERT INTO holdings(portfolio_id,user_id,coin_id,quantity,cost_basis)
                VALUES (:book,:owner,:coin,0.001,3.83)
            """),
            {"book": world.first, "owner": world.owner, "coin": gold_id},
        )
    owner = SimpleNamespace(id=world.owner)
    first = OwnedActivePortfolio(world.first, world.owner)
    factory = async_sessionmaker(admin)

    async with factory() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        comparison = {item.id: item for item in await overview(owner, db, settings)}
        index = comparison[world.first]
        assert not index.valuation_complete and index.total_value is None
        assert index.unvalued_holding_count == 1 and index.known_value == Decimal("1334.56")
        sibling = comparison[world.sibling]
        assert sibling.valuation_complete and sibling.total_value == Decimal("4521.09")
        assert world.closed not in comparison and world.foreign not in comparison

        snapshot = await portfolio(first, db, settings)
        assert snapshot.cash == Decimal("1234.56")
        assert snapshot.known_value == index.known_value and snapshot.unvalued_holding_count == 1
        assert snapshot.total_value is snapshot.total_pl is snapshot.cash_allocation_percent is None
        assert snapshot.class_values == {
            "cash": Decimal("1234.56"),
            "stocks": Decimal(0),
            "crypto": Decimal(100),
            "bonds": Decimal(0),
        }
        btc, gold = snapshot.holdings
        assert btc.symbol == "BTC" and btc.current_value == Decimal(100)
        assert gold.symbol == "XAU" and gold.asset_class == "metal"
        assert gold.quantity == Decimal("0.001") and gold.cost_basis == Decimal("3.83")
        assert gold.mid is gold.as_of is gold.current_value is gold.allocation_percent is None
        assert gold.status == "unpriced"
        for statement in (snapshot, index):
            wire = statement.model_dump(mode="json")
            assert "metal_mark" not in wire["holdings"][1]
            assert "metals" not in wire["class_values"]
            assert "metals" not in wire["class_allocation_percent"]
        with pytest.raises(HTTPException) as unavailable:
            await portfolio(OwnedActivePortfolio(world.first, world.foreign_owner), db, settings)
        assert unavailable.value.status_code == 404

    async def capture(at):
        async with factory.begin() as db:
            await db.execute(text("SET LOCAL ROLE birja_scheduler"))
            assert await capture_portfolio_daily_value(
                db,
                owner_id=world.owner,
                portfolio_id=world.first,
                expected_day=at.date(),
                settings=settings,
                clock=lambda: at,
            )

    await capture(initial_capture)
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        await db.execute(
            text(
                "UPDATE holdings SET quantity=0,cost_basis=0 WHERE portfolio_id=:p AND coin_id=:c"
            ),
            {"p": world.first, "c": gold_id},
        )
    await capture(initial_capture + timedelta(days=1))
    async with factory() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        recovered = await portfolio(first, db, settings)
        assert recovered.valuation_complete and recovered.total_value == Decimal("1334.56")
        assert recovered.unvalued_holding_count == 0
        assert [holding.symbol for holding in recovered.holdings] == ["BTC"]
        persisted = await db.execute(
            text("""
                SELECT valuation_complete,total_value FROM portfolio_daily_values
                WHERE portfolio_id=:p ORDER BY utc_day
            """),
            {"p": world.first},
        )
        assert persisted.all() == [(False, None), (True, Decimal("1334.56"))]

    position = {"p": world.first, "c": gold_id}
    async with factory.begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        await db.execute(
            text(
                "UPDATE holdings SET quantity=0.001,cost_basis=3.83 "
                "WHERE portfolio_id=:p AND coin_id=:c"
            ),
            position,
        )
    async with factory() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        closed = await close_owned_portfolio(
            db, ClosureIntent(world.owner, world.first, uuid4(), "Strategy A")
        )
        assert closed.outcome == "closed"
    async with factory() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        assert [item.id for item in await overview(owner, db, settings)] == [world.sibling]
        assert (
            await db.execute(
                text(
                    "SELECT quantity,cost_basis FROM holdings WHERE portfolio_id=:p AND coin_id=:c"
                ),
                position,
            )
        ).one() == (Decimal("0.001"), Decimal("3.83"))
