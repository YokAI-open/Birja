"""Exact metal daily facts on real, disposable PostgreSQL schema revisions."""

from datetime import timedelta
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.db.base import Base
from app.models.metal import MetalObservation, MetalSourceReview
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.price import Coin
from tests.portfolio_fixtures import PortfolioWorld, seed_portfolio_world
from tests.test_metal_schema import AUTHORED_AT, PUBLISHED_AT, SOURCE
from tests.test_portfolio_daily_schema import (
    MIGRATION_REVISION,
    OBSERVATION,
    observation,
    run_migration,
)
from tests.test_portfolio_daily_schema import scratch_database as scratch_database

CAPTURED_AT = PUBLISHED_AT.replace(hour=22, minute=0)
DAILY_ROWS = text("SELECT * FROM public.portfolio_daily_values ORDER BY id")
ADD_CHILD = text("""
    INSERT INTO public.portfolio_daily_metal_values (
        daily_value_id, coin_id, quantity, cost_basis, current_value,
        unrealized_pl, unrealized_pl_percent, allocation_percent,
        observation_id, valuation_review_revision, unavailable_reason
    ) VALUES (:daily, :coin, :quantity, :basis, :value, :gain, :return_, :allocation,
        :mark, :review, :reason)
""")


async def _seed_metal_positions(conn: AsyncConnection) -> tuple[PortfolioWorld, int, int, int]:
    world = await seed_portfolio_world(conn)
    gold = await conn.scalar(
        insert(Coin)
        .values(symbol="XAU", name="Gold", asset_class="metal", sort_order=0)
        .returning(Coin.id)
    )
    silver = await conn.scalar(
        insert(Coin)
        .values(symbol="XAG", name="Silver", asset_class="metal", sort_order=1)
        .returning(Coin.id)
    )
    await conn.execute(
        insert(MetalSourceReview).values(
            revision=1,
            digest="a" * 64,
            endpoint="https://worldspotrate.com/api/data/metals-daily.csv",
            reviewed_at=AUTHORED_AT,
            valid_until=AUTHORED_AT + timedelta(days=30),
            withdrawn=False,
            scopes={symbol: {"purposes": ["valuation"]} for symbol in ("XAU", "XAG", "XPT")},
            **SOURCE,
        )
    )
    mark = await conn.scalar(
        insert(MetalObservation)
        .values(
            coin_id=gold,
            price_date=AUTHORED_AT.date(),
            price=Decimal("2500"),
            observed_at=AUTHORED_AT,
            published_at=PUBLISHED_AT,
            next_publication_at=AUTHORED_AT + timedelta(days=2),
            valid_until=AUTHORED_AT + timedelta(hours=52),
            review_revision=1,
            **SOURCE,
        )
        .returning(MetalObservation.id)
    )
    assert gold is not None and silver is not None and mark is not None
    await conn.execute(
        text("""INSERT INTO public.holdings (portfolio_id, user_id, coin_id, quantity, cost_basis)
        VALUES (:portfolio, :owner, :gold, 0.001, 2.48), (:portfolio, :owner, :silver, 0.004, 0.35)
        """),
        {"portfolio": world.first, "owner": world.owner, "gold": gold, "silver": silver},
    )
    return world, gold, silver, mark


async def _seed_predecessor(engine: AsyncEngine) -> tuple[PortfolioWorld, int, int, int, list]:
    await run_migration(engine, "0032")
    async with engine.begin() as conn:
        world, gold, silver, mark = await _seed_metal_positions(conn)
        await conn.execute(OBSERVATION, observation(world.owner, world.first))
        rows = (await conn.execute(DAILY_ROWS)).all()
    return world, gold, silver, mark, list(rows)


async def test_populated_upgrade_and_empty_downgrade_preserve_predecessor(scratch_database):
    _, migrator = scratch_database
    *_, before = await _seed_predecessor(migrator)
    async with migrator.connect() as conn:
        additions = await conn.run_sync(
            lambda sync: [
                diff[1].name
                for diff in compare_metadata(MigrationContext.configure(sync), Base.metadata)
                if diff[0] == "add_table"
            ]
        )
        assert additions == ["portfolio_daily_metal_values"]
    await run_migration(migrator, "0033")
    async with migrator.connect() as conn:
        assert await conn.scalar(MIGRATION_REVISION) == "0033"
        assert (await conn.execute(DAILY_ROWS)).all() == before
        assert not await conn.scalar(
            text("SELECT count(*) FROM public.portfolio_daily_metal_values")
        )
    await run_migration(migrator, "0032", down=True)
    async with migrator.connect() as conn:
        assert await conn.scalar(MIGRATION_REVISION) == "0032"
        assert (await conn.execute(DAILY_ROWS)).all() == before


async def test_typed_child_matches_price_instrument_and_cannot_be_rewritten(scratch_database):
    _, migrator = scratch_database
    world, gold, silver, mark, _ = await _seed_predecessor(migrator)
    await run_migration(migrator, "0033")
    async with migrator.begin() as conn:
        daily = await conn.scalar(
            insert(PortfolioDailyValue)
            .values(
                portfolio_id=world.first,
                user_id=world.owner,
                utc_day=CAPTURED_AT.date(),
                captured_at=CAPTURED_AT,
                starting_cash=Decimal("10000"),
                total_value=None,
                valuation_complete=False,
            )
            .returning(PortfolioDailyValue.id)
        )
    values = {
        "daily": daily,
        "coin": gold,
        "quantity": Decimal("0.001"),
        "basis": Decimal("2.48"),
        "value": Decimal("2.50"),
        "gain": Decimal("0.02"),
        "return_": Decimal("0.81"),
        "allocation": None,
        "mark": mark,
        "review": 1,
        "reason": None,
    }
    async with migrator.begin() as conn:
        for overrides, code in (
            ({"coin": silver}, "23503"),
            ({"quantity": Decimal("0.0012")}, "23514"),
            ({"gain": None}, "23514"),
            ({"mark": None}, "23514"),
        ):
            with pytest.raises(DBAPIError) as invalid:
                async with conn.begin_nested():
                    await conn.execute(ADD_CHILD, values | overrides)
            assert invalid.value.orig.sqlstate == code
        await conn.execute(ADD_CHILD, values)
        stored = (
            await conn.execute(text("SELECT * FROM public.portfolio_daily_metal_values"))
        ).one()
        assert stored.quantity == Decimal("0.001")
        assert stored.cost_basis == Decimal("2.48")
        assert stored.current_value == Decimal("2.50")
        assert stored.unrealized_pl == Decimal("0.02")
        assert stored.unrealized_pl_percent == Decimal("0.81")
        assert stored.allocation_percent is None
        for statement in (
            "UPDATE public.portfolio_daily_metal_values SET quantity=0.002",
            "DELETE FROM public.portfolio_daily_metal_values",
        ):
            with pytest.raises(DBAPIError) as immutable:
                async with conn.begin_nested():
                    await conn.exec_driver_sql(statement)
            assert immutable.value.orig.sqlstate == "23514"
    with pytest.raises(RuntimeError, match="captured metal evidence"):
        await run_migration(migrator, "0032", down=True)
