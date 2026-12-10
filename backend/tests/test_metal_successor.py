"""Preserve admitted bond and stock consumers across the metals migration."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import SchedulerSettings
from app.db.schema_contract import require_schema
from app.services.bond_markets import load_bond_market_state
from app.services.event_history import list_event_history
from app.services.portfolios import OwnedActivePortfolio
from app.tasks.bond_payments import BondPaymentCursor, run_bond_payment_cycle
from app.tasks.bond_publish import publish_bond_input
from app.tasks.stock_catalog_import import _check_connection
from app.tasks.stock_dividend_activation import DividendActivation, _bind_launch, read_activation
from tests.bond_payment_fixtures import contract_for_quote
from tests.test_bond_payments import bond_book as bond_book
from tests.test_bond_publish import BOND_TEST_NOW, TREASURY_KEY, bond_packet
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database


@pytest.mark.parametrize("revision", ["0032", "0033"])
async def test_successor_operator_and_runtime_keep_stock_and_bond_authority(
    scratch_database, revision
):
    admin, migrator = scratch_database
    await run_migration(migrator, revision)
    await authorize_dev(admin, revision)
    async with migrator.begin() as conn:
        launch = await conn.scalar(text("SELECT (now() AT TIME ZONE 'America/New_York')::date"))
        assert await _bind_launch(conn, launch) == DividendActivation(
            "bound", revision, launch, launch
        )
        await _check_connection(conn, fixture=False, for_finance=True)
    stock = SchedulerSettings(
        env="test",
        stock_actions_enabled=True,
        stock_actions_coverage_start=datetime(2026, 10, 1, tzinfo=UTC),
        stock_dividend_posting_enabled=True,
        stock_dividend_launch_date=launch,
        alpaca_api_key="synthetic-key",
        alpaca_secret_key="synthetic-secret",
    )
    async with admin.begin() as conn:
        await conn.exec_driver_sql("SET LOCAL ROLE birja_scheduler")
        await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        assert await read_activation(conn, stock) == DividendActivation(
            "ready", revision, launch, launch, True
        )

    session = async_sessionmaker(migrator, expire_on_commit=False)
    packet = bond_packet(TREASURY_KEY)
    async with session.begin() as db:
        result = await publish_bond_input(
            db, packet, contract=contract_for_quote(packet), clock=lambda: BOND_TEST_NOW
        )
        assert result.refusal is None and result.contract_review_id is not None
    async with AsyncSession(admin) as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        assert await require_schema(await db.connection(), consumer="bond_payment") == revision
        market = await load_bond_market_state(db, TREASURY_KEY, as_of=BOND_TEST_NOW)
        assert market is not None and market.qualification.price is not None
        assert market.contract_review_id == result.contract_review_id


@pytest.mark.parametrize("revision", ["0032", "0033"])
async def test_successor_preserves_posted_bond_amounts_and_owned_seek_order(
    bond_book, scratch_database, revision
):
    book = bond_book
    admin, migrator = scratch_database
    portfolio = OwnedActivePortfolio(book.world.sibling, book.world.owner)

    async def activity(cursor=None):
        async with AsyncSession(book.admin) as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            return await list_event_history(
                db, portfolio=portfolio, include_bonds=True, limit=1, cursor=cursor
            )

    result = await run_bond_payment_cycle(book.scheduler, BondPaymentCursor())
    assert result.posted == 3
    principal = await activity()
    coupon = await activity(principal.next_cursor)
    assert principal.items[0].kind == "principal"
    assert Decimal(principal.items[0].cash_delta) == Decimal(2000)
    assert coupon.items[0].kind == "coupon"
    assert Decimal(coupon.items[0].cash_delta) == Decimal("41.50")

    # Use the same isolated authenticated owner as the upgrade path, without
    # restarting or re-enrolling the restricted scheduler that owns these events.
    cash = text("SELECT cash FROM accounts WHERE id=:id")
    parameters = {"id": portfolio.portfolio_id}
    async with admin.connect() as conn:
        before = await conn.scalar(cash, parameters)
    await run_migration(migrator, revision)
    await authorize_dev(admin, revision)
    async with book.scheduler.connect() as conn:
        assert await require_schema(conn, consumer="bond_payment") == revision
    replay = await run_bond_payment_cycle(book.scheduler, BondPaymentCursor())
    assert replay.posted == 0
    assert await activity() == principal
    assert await activity(principal.next_cursor) == coupon
    async with admin.connect() as conn:
        assert await conn.scalar(cash, parameters) == before
