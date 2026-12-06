import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from app.db.portfolio_bootstrap import (
    ACL_0029_SHA256,
    ACL_0030_SHA256,
    ACL_SQL,
    CATALOGUE_0023_SQL,
    CATALOGUE_0030_SHA256,
    DEFAULT_ACL_0023_SHA256,
    DEFAULT_ACL_0023_SQL,
)
from app.db.portfolio_migrate import require_migrator, require_source
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.models.bond import BondFillFacts, BondInputVersion, BondIssue
from app.models.portfolio_daily_value import PortfolioDailyValue
from app.models.price import Coin
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.tasks import portfolio_daily_values as daily_task
from app.tasks import stock_catalog_import
from app.tasks import stock_dividend_activation as activation
from tests.portfolio_fixtures import (
    economic_snapshot,
    seed_owned_crypto_trade,
    seed_portfolio_world,
)
from tests.test_migrations import (
    install_runtime_grants_for_revision,
    run_test_migration,
    test_migration_url,
)
from tests.test_migrations import retained_migration_db as retained_migration_db
from tests.test_stock_dividend_activation import settings as activation_settings


async def _catalogue(conn: AsyncConnection) -> str:
    return str((await conn.execute(text(CATALOGUE_0023_SQL))).scalar_one())


async def _current_contract(conn: AsyncConnection) -> None:
    assert await require_schema(conn, consumer="bond") == "0030"
    assert await _catalogue(conn) == CATALOGUE_0030_SHA256
    assert (await conn.execute(text(ACL_SQL))).scalar_one() == ACL_0030_SHA256
    assert (await conn.execute(text(DEFAULT_ACL_0023_SQL))).scalar_one() == DEFAULT_ACL_0023_SHA256


async def _revision(conn: AsyncConnection) -> str:
    return str(
        (await conn.execute(text("SELECT version_num FROM public.alembic_version"))).scalar_one()
    )


async def test_bond_upgrade_preserves_populated_portfolio_and_launch_authority(
    retained_migration_db: AsyncEngine,
) -> None:
    require_source()
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0029")
    async with db.begin() as conn:
        # Match the schema ownership of a restricted migration target.
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
        await install_runtime_grants_for_revision(conn, "0029")

    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            assert await require_migrator(conn) == "0029"
            assert await require_schema(conn) == "0029"
            with pytest.raises(SchemaAdmissionError, match="incompatible_schema"):
                await require_schema(conn, consumer="bond")
            world = await seed_portfolio_world(conn)
            await seed_owned_crypto_trade(conn, world, world.first)
            before = await economic_snapshot(conn)
            today = await conn.scalar(
                text("SELECT (clock_timestamp() AT TIME ZONE 'America/New_York')::date")
            )
            activation_0029 = await activation._bind_launch(conn, today)
            assert activation_0029 == activation.DividendActivation("bound", "0029", today, today)
        await asyncio.to_thread(run_test_migration, "0030")
        async with migrator.connect() as conn:
            assert await require_migrator(conn) == "0030"
            # External grants continue to be an explicit, separate step.
            assert (await conn.execute(text(ACL_SQL))).scalar_one() == ACL_0029_SHA256
        async with db.begin() as conn:
            await install_runtime_grants_for_revision(conn, "0030")
            assert await economic_snapshot(conn) == before
            await conn.execute(text("SET LOCAL ROLE birja_scheduler"))
            enabled = activation_settings(
                stock_dividend_launch_date=today, stock_dividend_posting_enabled=True
            )
            assert await activation.read_activation(conn, enabled) == activation.DividendActivation(
                "ready", "0030", today, today, True
            )
        async with migrator.begin() as conn:
            await _current_contract(conn)
            assert await activation._bind_launch(conn, today) == activation.DividendActivation(
                "bound", "0030", today, today
            )
            await stock_catalog_import._check_connection(conn, False)
            await stock_catalog_import._check_connection(conn, False, for_finance=True)
        with pytest.raises(DBAPIError, match="bond issue requires bond registry coin"):
            async with migrator.begin() as conn:
                await conn.execute(
                    insert(BondIssue).values(
                        issue_key="test-non-bond-registry",
                        coin_id=world.crypto,
                        category="treasury",
                        issuer="Test issuer",
                    )
                )
    finally:
        await migrator.dispose()


async def test_scheduler_captures_daily_values_on_0030(retained_migration_db: AsyncEngine) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0030")
    async with db.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0030")
    migrator = create_async_engine(test_migration_url())
    scheduler = create_async_engine(
        db.url, connect_args={"server_settings": {"role": "birja_scheduler"}}
    )
    try:
        async with migrator.begin() as conn:
            world = await seed_portfolio_world(conn)
        async with scheduler.connect() as conn:
            assert await conn.scalar(text("SELECT current_user")) == "birja_scheduler"
        assert await daily_task.daily_capture_schema_available(scheduler)

        capture_at = datetime(2026, 12, 6, 22, 30, tzinfo=UTC)
        result = await daily_task.run_portfolio_daily_capture(
            sessionmaker=async_sessionmaker(scheduler),
            settings=activation_settings(),
            cursor=daily_task.DailyValueCursor(),
            clock=lambda: capture_at,
        )
        assert (result.status, result.accepted, result.rejected) == ("ok", 4, 0)
        async with db.connect() as conn:
            observations = dict(
                (
                    await conn.execute(
                        select(
                            PortfolioDailyValue.portfolio_id, PortfolioDailyValue.total_value
                        ).where(PortfolioDailyValue.utc_day == capture_at.date())
                    )
                )
                .tuples()
                .all()
            )
        assert observations.keys() == {world.single, world.first, world.sibling, world.foreign}
        assert observations[world.single] == Decimal("9876.54")
    finally:
        await scheduler.dispose()
        await migrator.dispose()


async def test_bond_empty_downgrade_restores_retained_catalogue(
    retained_migration_db: AsyncEngine,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0029")
    async with db.connect() as conn:
        before = await _catalogue(conn)
    await asyncio.to_thread(run_test_migration, "0030")
    async with db.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0030")
        await _current_contract(conn)
    await asyncio.to_thread(run_test_migration, "0029", down=True)
    async with db.connect() as conn:
        assert await _revision(conn) == "0029"
        assert await _catalogue(conn) == before
        # The additional grants disappeared with the three new tables.
        assert (await conn.execute(text(ACL_SQL))).scalar_one() == ACL_0029_SHA256


async def _seed_input(
    conn: AsyncConnection,
    *,
    suffix: str,
    now: datetime,
) -> tuple[int, int, int]:
    coin_id = (
        await conn.execute(
            insert(Coin)
            .values(symbol=f"BOND{suffix}", asset_class="bond", sort_order=0, name="Test bond")
            .returning(Coin.id)
        )
    ).scalar_one()
    issue_id = (
        await conn.execute(
            insert(BondIssue)
            .values(
                issue_key=f"test-bond-{suffix}",
                coin_id=coin_id,
                category="treasury",
                issuer="Test issuer",
            )
            .returning(BondIssue.id)
        )
    ).scalar_one()
    version_id = (
        await conn.execute(
            insert(BondInputVersion)
            .values(
                issue_id=issue_id,
                digest="a" * 64,
                source_digest="b" * 64,
                terms_revision="c" * 64,
                source_id="treasury_cmt",
                source_version="test-source-v1",
                observed_on=now.date(),
                model_version="test-model-v1",
                calendar_version="test-calendar-v1",
                policy_version="test-policy-v1",
                published_at=now,
                payload={"clean_per_100": "100.575"},
            )
            .returning(BondInputVersion.id)
        )
    ).scalar_one()
    await conn.execute(
        update(BondIssue).where(BondIssue.id == issue_id).values(active_input_version_id=version_id)
    )
    return coin_id, issue_id, version_id


@pytest.mark.parametrize("case", ("paired", "unpaired", "different_issue"))
async def test_bond_fill_requires_matching_immutable_facts(
    retained_migration_db: AsyncEngine,
    case: str,
) -> None:
    db = retained_migration_db
    await asyncio.to_thread(run_test_migration, "0030")
    async with db.begin() as conn:
        await install_runtime_grants_for_revision(conn, "0030")
    now = datetime.now(UTC)
    migrator = create_async_engine(test_migration_url())
    try:
        async with migrator.begin() as conn:
            world = await seed_portfolio_world(conn)
            coin, issue, version = await _seed_input(conn, suffix="1", now=now)
            if case == "different_issue":
                _, _, version = await _seed_input(conn, suffix="2", now=now)

        async def submit() -> int:
            async with db.begin() as conn:
                await conn.execute(text("SET LOCAL ROLE birja_app"))
                await _current_contract(conn)
                assert (
                    await conn.execute(
                        text(
                            "SELECT current_user, "
                            "has_table_privilege('public.bond_issues','UPDATE'), "
                            "has_table_privilege('public.bond_input_versions','UPDATE'), "
                            "has_table_privilege('public.bond_fill_facts','UPDATE')"
                        )
                    )
                ).one() == ("birja_app", False, False, False)
                await conn.execute(
                    update(Account).where(Account.id == world.first).values(cash=Decimal("1133.90"))
                )
                await conn.execute(
                    insert(Holding).values(
                        portfolio_id=world.first,
                        user_id=world.owner,
                        coin_id=coin,
                        quantity=100,
                        cost_basis=Decimal("100.66"),
                    )
                )
                trade_id = (
                    await conn.execute(
                        insert(Trade)
                        .values(
                            portfolio_id=world.first,
                            user_id=world.owner,
                            coin_id=coin,
                            side="buy",
                            input_kind="quantity",
                            quantity=100,
                            input_value=100,
                            mid_price=Decimal("1.00575"),
                            exec_price=Decimal("1.00665"),
                            price_as_of=now,
                            fee=0,
                            cash_delta=Decimal("-100.66"),
                            cash_after=Decimal("1133.90"),
                            idempotency_key=uuid4(),
                            created_at=now,
                        )
                        .returning(Trade.id)
                    )
                ).scalar_one()
                if case != "unpaired":
                    await conn.execute(
                        insert(BondFillFacts).values(
                            trade_id=trade_id,
                            portfolio_id=world.first,
                            user_id=world.owner,
                            coin_id=coin,
                            issue_id=issue,
                            input_version_id=version,
                            confirmation_digest="d" * 64,
                            executed_at=now,
                            clean_per_100=Decimal("100.575"),
                            accrued_per_100=Decimal("0.090"),
                            dirty_per_100=Decimal("100.665"),
                            cash_before=Decimal("1234.56"),
                            cash_after=Decimal("1133.90"),
                            face_before=0,
                            face_after=100,
                            basis_before=0,
                            basis_after=Decimal("100.66"),
                        )
                    )
                return trade_id

        if case == "paired":
            retained_id = await submit()
            with pytest.raises(RuntimeError, match="Bond downgrade refused"):
                await asyncio.to_thread(run_test_migration, "0029", down=True)
            async with db.connect() as conn:
                assert await _revision(conn) == "0030"
                receipt = (
                    await conn.execute(
                        select(
                            BondFillFacts.cash_after,
                            BondFillFacts.face_after,
                            BondFillFacts.executed_at,
                        ).where(BondFillFacts.trade_id == retained_id)
                    )
                ).one()
                assert receipt == (Decimal("1133.90"), Decimal("100"), now)
            # Even the authorized publishing role cannot revise historical inputs.
            with pytest.raises(DBAPIError, match="bond evidence is immutable"):
                async with migrator.begin() as conn:
                    await conn.execute(
                        update(BondInputVersion)
                        .where(BondInputVersion.id == version)
                        .values(observed_on=now.date())
                    )
            with pytest.raises(DBAPIError, match="bond evidence is immutable"):
                async with migrator.begin() as conn:
                    await conn.execute(
                        update(BondFillFacts)
                        .where(BondFillFacts.trade_id == retained_id)
                        .values(cash_after=Decimal("1133.90"))
                    )
        else:
            expected = (
                "bond fill integrity rejected"
                if case == "unpaired"
                else "fk_bond_fill_facts_input_issue"
            )
            with pytest.raises(DBAPIError, match=expected):
                await submit()
            async with db.connect() as conn:
                assert (
                    await conn.execute(select(Account.cash).where(Account.id == world.first))
                ).scalar_one() == Decimal("1234.56")
                assert (
                    await conn.execute(select(Holding.id).where(Holding.coin_id == coin))
                ).first() is None
                assert (
                    await conn.execute(select(Trade.id).where(Trade.coin_id == coin))
                ).first() is None
    finally:
        await migrator.dispose()
