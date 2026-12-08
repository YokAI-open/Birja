"""Exercise the fixed dividend launch policy on owned disposable PostgreSQL."""

from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.dev_bootstrap import _authorize_portfolios
from app.db.schema_contract import require_schema
from tests.test_portfolio_daily_schema import run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database

POLICY = text("SELECT launch_date, bound_at FROM public.stock_dividend_launch_policy")
NY_DAY = text("SELECT (clock_timestamp() AT TIME ZONE 'America/New_York')::date")
BIND = text("SELECT public.bind_stock_dividend_launch(:launch_date)")
EFFECTS = (
    text("SELECT * FROM public.apply_stock_dividend(1,1,'', '')"),
    text("SELECT * FROM public.record_stock_dividend_hold(1,'')"),
)


@pytest.mark.parametrize("revision", ["0029", "0031"])
async def test_unbound_launch_refuses_both_effects_on_fresh_schema(scratch_database, revision):
    admin, migrator = scratch_database
    await run_migration(migrator, revision)
    async with admin.begin() as conn:
        raw = await conn.get_raw_connection()
        await _authorize_portfolios(raw.driver_connection, revision)
        assert await require_schema(conn, consumer="portfolio_daily") == revision
    async with migrator.connect() as conn:
        assert (await conn.execute(POLICY)).one_or_none() is None
        for effect in EFFECTS:
            with pytest.raises(DBAPIError, match="dividend launch policy is not bound"):
                async with conn.begin_nested():
                    await conn.execute(effect)
    if revision == "0031":
        with pytest.raises(RuntimeError, match="Bond payment migration is irreversible"):
            await run_migration(migrator, "0030", down=True)
        async with admin.connect() as conn:
            assert await require_schema(conn) == "0031"
        return
    await run_migration(migrator, "0028", down=True)
    async with admin.connect() as conn:
        assert await conn.scalar(text("SELECT version_num FROM public.alembic_version")) == "0028"
        assert (
            await conn.scalar(text("SELECT to_regclass('public.stock_dividend_launch_policy')"))
            is None
        )


async def test_fixed_launch_survives_retry_and_refuses_bound_downgrade(scratch_database):
    admin, migrator = scratch_database
    await run_migration(migrator, "0028")
    async with admin.begin() as conn:
        raw = await conn.get_raw_connection()
        await _authorize_portfolios(raw.driver_connection, "0028")
        assert await require_schema(conn) == "0028"
    await run_migration(migrator, "0029")
    async with migrator.begin() as conn:
        today = await conn.scalar(NY_DAY)
        with pytest.raises(DBAPIError, match="dividend launch date must be current in New York"):
            async with conn.begin_nested():
                await conn.scalar(BIND, {"launch_date": today - timedelta(days=1)})
        assert await conn.scalar(BIND, {"launch_date": today}) == today
        original = (await conn.execute(POLICY)).one()
        assert original.launch_date == today
    async with migrator.begin() as conn:
        assert await conn.scalar(BIND, {"launch_date": today}) == today
        assert (await conn.execute(POLICY)).one() == original
        with pytest.raises(DBAPIError, match="dividend launch date already bound"):
            async with conn.begin_nested():
                await conn.scalar(BIND, {"launch_date": today + timedelta(days=1)})
    async with admin.begin() as conn:
        raw = await conn.get_raw_connection()
        await _authorize_portfolios(raw.driver_connection, "0029")
        assert await require_schema(conn) == "0029"
        for role in ("birja_app", "birja_scheduler", "birja_action_operator"):
            assert await conn.scalar(
                text("""
                    SELECT NOT has_table_privilege(
                        :role, 'public.stock_dividend_launch_policy',
                        'INSERT,UPDATE,DELETE,TRUNCATE')
                      AND NOT has_function_privilege(
                        :role, 'public.bind_stock_dividend_launch(date)', 'EXECUTE')
                """),
                {"role": role},
            )
            assert await conn.scalar(
                text(
                    "SELECT has_table_privilege("
                    ":role, 'public.stock_dividend_launch_policy', 'SELECT')"
                ),
                {"role": role},
            ) is (role == "birja_scheduler")
    with pytest.raises(RuntimeError, match="dividend launch downgrade refused"):
        await run_migration(migrator, "0028", down=True)
