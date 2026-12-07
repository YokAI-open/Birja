import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.portfolio_fixtures import economic_snapshot, seed_owned_crypto_trade, seed_portfolio_world
from tests.test_migrations import run_test_migration, test_migration_url
from tests.test_migrations import retained_migration_db as retained_migration_db


async def test_0031_schema_contract(retained_migration_db: AsyncEngine) -> None:
    await asyncio.to_thread(run_test_migration, "0031")
    async with retained_migration_db.connect() as conn:
        assert await conn.scalar(text("SELECT version_num FROM public.alembic_version")) == "0031"
        for name in (
            "bond_contract_reviews",
            "bond_contract_heads",
            "bond_obligations",
            "bond_payment_receipts",
        ):
            assert await conn.scalar(text("SELECT to_regclass(:name)"), {"name": name}) == name


async def test_populated_0030_upgrade(retained_migration_db: AsyncEngine) -> None:
    await asyncio.to_thread(run_test_migration, "0030")
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            world = await seed_portfolio_world(conn)
            await seed_owned_crypto_trade(conn, world, world.first)
            before = await economic_snapshot(conn)
        await asyncio.to_thread(run_test_migration, "0031")
        async with migrator.connect() as conn:
            assert await economic_snapshot(conn) == before
    finally:
        await migrator.dispose()
