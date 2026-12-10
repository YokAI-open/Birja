"""Exact metal daily facts on real, disposable PostgreSQL schema revisions."""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.db.base import Base
from app.db.portfolio_bootstrap import ACL_0032_SHA256, ACL_0033_SHA256, ACL_SQL
from app.db.portfolio_migrate import require_migrator
from app.db.schema_contract import require_schema
from app.models.metal import MetalObservation, MetalSourceReview
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.price import Coin
from tests.portfolio_fixtures import PortfolioWorld, seed_portfolio_world
from tests.test_metal_schema import AUTHORED_AT, PUBLISHED_AT, SOURCE
from tests.test_migrations import install_runtime_grants_for_revision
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
APPEND = text("""
    SELECT public.append_portfolio_daily_value(
        :owner, :portfolio, :day, :capture, :starting_cash, :total, :complete,
        CAST(:metals AS jsonb)
    )
""")


async def _seed_metal_positions(
    conn: AsyncConnection, price: Decimal
) -> tuple[PortfolioWorld, int, int, int]:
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
            scopes={
                symbol: {"purposes": ["display", "valuation"]} for symbol in ("XAU", "XAG", "XPT")
            },
            **SOURCE,
        )
    )
    mark = await conn.scalar(
        insert(MetalObservation)
        .values(
            coin_id=gold,
            price_date=AUTHORED_AT.date(),
            price=price,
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


async def _seed_predecessor(
    engine: AsyncEngine, *, price: Decimal = Decimal("2500")
) -> tuple[PortfolioWorld, int, int, int, list]:
    await run_migration(engine, "0032")
    async with engine.begin() as conn:
        world, gold, silver, mark = await _seed_metal_positions(conn, price)
        await conn.execute(OBSERVATION, observation(world.owner, world.first))
        rows = (await conn.execute(DAILY_ROWS)).all()
    return world, gold, silver, mark, list(rows)


async def test_populated_upgrade_and_empty_downgrade_preserve_predecessor(scratch_database):
    _, migrator = scratch_database
    *_, before = await _seed_predecessor(migrator)
    async with migrator.connect() as conn:
        prior_acl = await conn.scalar(text(ACL_SQL))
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
        assert await conn.scalar(text(ACL_SQL)) == prior_acl


async def test_empty_downgrade_restores_exact_prior_scheduler_grants(scratch_database):
    admin, migrator = scratch_database
    world, *_, before = await _seed_predecessor(migrator)
    async with admin.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0032")
        assert await conn.scalar(text(ACL_SQL)) == ACL_0032_SHA256
    await run_migration(migrator, "0033")
    async with admin.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0033")
        assert await conn.scalar(text(ACL_SQL)) == ACL_0033_SHA256
    await run_migration(migrator, "0032", down=True)
    async with migrator.connect() as conn:
        assert (await conn.execute(DAILY_ROWS)).all() == before
        assert await conn.scalar(text(ACL_SQL)) == ACL_0032_SHA256
        assert await require_migrator(conn) == "0032"
    async with admin.begin() as conn:
        await conn.exec_driver_sql("SET LOCAL ROLE birja_scheduler")
        assert await require_schema(conn, consumer="portfolio_daily") == "0032"
        capture = observation(world.owner, world.sibling, total=Decimal("4321.09"))
        legacy_append = text(
            OBSERVATION.text + " ON CONFLICT (portfolio_id,utc_day) DO NOTHING RETURNING portfolio_id"
        )
        assert await conn.scalar(legacy_append, capture) == world.sibling


async def test_empty_downgrade_rejects_partial_runtime_grants(scratch_database):
    _, migrator = scratch_database
    *_, before = await _seed_predecessor(migrator)
    await run_migration(migrator, "0033")
    async with migrator.begin() as conn:
        await conn.exec_driver_sql("""
            GRANT EXECUTE ON FUNCTION public.append_portfolio_daily_value(
                bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb) TO birja_scheduler
        """)
        partial_acl = await conn.scalar(text(ACL_SQL))
    with pytest.raises(RuntimeError, match="unexpected daily metal downgrade privileges"):
        await run_migration(migrator, "0032", down=True)
    async with migrator.connect() as conn:
        assert await conn.scalar(MIGRATION_REVISION) == "0033"
        assert await conn.scalar(text(ACL_SQL)) == partial_acl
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


def _priced(coin: int, mark: int) -> dict[str, str | None]:
    return {
        "coin_id": str(coin),
        "quantity": "0.00100000",
        "cost_basis": "2.48000000",
        "current_value": "2.50",
        "unrealized_pl": "0.02",
        "unrealized_pl_percent": "0.81",
        "allocation_percent": None,
        "observation_id": str(mark),
        "valuation_review_revision": "1",
        "unavailable_reason": None,
    }


def _unpriced(coin: int) -> dict[str, str | None]:
    return {
        "coin_id": str(coin),
        "quantity": "0.00400000",
        "cost_basis": "0.35000000",
        "current_value": None,
        "unrealized_pl": None,
        "unrealized_pl_percent": None,
        "allocation_percent": None,
        "observation_id": None,
        "valuation_review_revision": None,
        "unavailable_reason": "price_missing",
    }


def _capture(owner: int, portfolio: int, metals: object, **overrides: object) -> dict[str, object]:
    return (
        observation(
            owner,
            portfolio,
            day=CAPTURED_AT.date(),
            capture=CAPTURED_AT,
            total=None,
            complete=False,
            metals=json.dumps(metals),
        )
        | overrides
    )


async def test_atomic_append_accounts_for_held_metals_under_restricted_scheduler(scratch_database):
    admin, migrator = scratch_database
    world, gold, silver, mark, earlier = await _seed_predecessor(migrator)
    await run_migration(migrator, "0033")
    capture = _capture(world.owner, world.first, [_priced(gold, mark), _unpriced(silver)])
    async with admin.begin() as conn:
        for role in ("birja_app", "birja_scheduler", "birja_action_operator"):
            assert not await conn.scalar(
                text("""
                    SELECT has_function_privilege(:role,
                        'public.append_portfolio_daily_value(bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb)',
                        'EXECUTE')
                    OR has_table_privilege(:role, 'public.portfolio_daily_metal_values', 'INSERT')
                """),
                {"role": role},
            )
        # 34-07 will install the canonical runtime grant. Exercise just that
        # privilege here on this scratch database, without extra table access.
        await conn.exec_driver_sql("""
            GRANT EXECUTE ON FUNCTION public.append_portfolio_daily_value(
                bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb) TO birja_scheduler
        """)
        await conn.exec_driver_sql("SET LOCAL ROLE birja_scheduler")
        assert await conn.scalar(APPEND, capture)
        assert not await conn.scalar(APPEND, capture | {"metals": "[]"})
        assert not await conn.scalar(APPEND, capture | {"owner": world.foreign_owner})
        assert not await conn.scalar(APPEND, _capture(world.owner, world.closed, []))
        assert await conn.scalar(
            APPEND,
            _capture(world.single_owner, world.single, [], total=Decimal("9876.54"), complete=True),
        )
        with pytest.raises(DBAPIError) as denied:
            async with conn.begin_nested():
                await conn.exec_driver_sql("DELETE FROM public.portfolio_daily_metal_values")
        assert denied.value.orig.sqlstate == "42501"
        await conn.exec_driver_sql("RESET ROLE")
        rows = (await conn.execute(DAILY_ROWS)).all()
        assert rows[0] == earlier[0] and len(rows) == 3
        assert rows[1].portfolio_id == world.first and rows[1].total_value is None
        assert rows[2].portfolio_id == world.single and rows[2].total_value == Decimal("9876.54")
        children = (
            await conn.execute(
                text("SELECT * FROM public.portfolio_daily_metal_values ORDER BY coin_id")
            )
        ).all()
        assert [row.daily_value_id for row in children] == [rows[1].id, rows[1].id]
        assert children[0].observation_id == mark and children[0].unrealized_pl == Decimal("0.02")
        assert children[0].allocation_percent is None
        assert (
            children[1].current_value is None and children[1].unavailable_reason == "price_missing"
        )


async def test_atomic_append_rolls_back_invalid_payload_and_serializes_first_day(scratch_database):
    _, migrator = scratch_database
    world, gold, silver, mark, earlier = await _seed_predecessor(migrator, price=Decimal("2505"))
    await run_migration(migrator, "0033")
    # Both 2.505 market value and 0.025 gain choose the even cent.
    priced = _priced(gold, mark) | {"unrealized_pl_percent": "1.01"}
    unpriced = _unpriced(silver)
    async with migrator.begin() as conn:
        for metals in (
            [priced],
            [priced, "not an object"],
            [priced, priced],
            [priced, unpriced | {"quantity": "0.004000001"}],
            [priced, unpriced | {"quantity": 0.004}],
            [priced, unpriced | {"current_value": "0.00"}],
            [priced | {"current_value": "2.51"}, unpriced],
            [priced | {"valuation_review_revision": "9"}, unpriced],
        ):
            with pytest.raises(DBAPIError) as invalid:
                async with conn.begin_nested():
                    await conn.scalar(APPEND, _capture(world.owner, world.first, metals))
            assert invalid.value.orig.sqlstate == "23514"
            assert (await conn.execute(DAILY_ROWS)).all() == earlier
            assert not await conn.scalar(
                text("SELECT count(*) FROM public.portfolio_daily_metal_values")
            )
        with pytest.raises(DBAPIError) as outside_window:
            async with conn.begin_nested():
                await conn.scalar(
                    APPEND,
                    _capture(
                        world.owner,
                        world.first,
                        [priced, unpriced],
                        capture=CAPTURED_AT - timedelta(microseconds=1),
                    ),
                )
        assert outside_window.value.orig.sqlstate == "23514"
        with pytest.raises(DBAPIError) as scope_refused:
            async with conn.begin_nested():
                await conn.execute(
                    text("""
                    INSERT INTO public.metal_source_reviews (
                        revision, digest, source, endpoint, basis, terms_url, license_url,
                        attribution, reviewed_at, valid_until, withdrawn, scopes
                    ) SELECT 2, repeat('b', 64), source, endpoint, basis, terms_url, license_url,
                        attribution, reviewed_at, valid_until, false,
                        jsonb_set(scopes, '{XAU,purposes}', '["valuation"]')
                    FROM public.metal_source_reviews WHERE revision=1
                """)
                )
                await conn.scalar(
                    APPEND,
                    _capture(
                        world.owner,
                        world.first,
                        [priced | {"valuation_review_revision": "2"}, unpriced],
                    ),
                )
        assert scope_refused.value.orig.sqlstate == "23514"

    async def append() -> bool:
        async with migrator.begin() as conn:
            return bool(
                await conn.scalar(APPEND, _capture(world.owner, world.first, [priced, unpriced]))
            )

    assert sorted(await asyncio.gather(append(), append())) == [False, True]
    async with migrator.connect() as conn:
        assert len((await conn.execute(DAILY_ROWS)).all()) == 2
        assert (
            await conn.scalar(text("SELECT count(*) FROM public.portfolio_daily_metal_values")) == 2
        )

    async with migrator.begin() as conn:
        await conn.execute(
            text("""
                INSERT INTO public.holdings (portfolio_id, user_id, coin_id, quantity, cost_basis)
                VALUES (:portfolio, :owner, :gold, 0.001, 2.48)
            """),
            {"portfolio": world.sibling, "owner": world.owner, "gold": gold},
        )
        sibling = _capture(
            world.owner, world.sibling, [priced], complete=True, total=Decimal("4323.60")
        )
        with pytest.raises(DBAPIError) as allocation_required:
            async with conn.begin_nested():
                await conn.scalar(APPEND, sibling)
        assert allocation_required.value.orig.sqlstate == "23514"
        assert await conn.scalar(
            APPEND, sibling | {"metals": json.dumps([priced | {"allocation_percent": "0.06"}])}
        )
