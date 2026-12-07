"""Private History reconciles guarded bond trades and actual settlement receipts."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.schemas.event_history import BondEventHistoryFilters
from app.services.event_history import (
    EventHistoryCursor,
    InvalidCursor,
    encode_cursor,
    list_event_history,
)
from app.services.portfolios import OwnedActivePortfolio
from app.tasks.bond_payments import BondPaymentCursor, run_bond_payment_cycle
from tests.portfolio_fixtures import seed_owned_crypto_trade, seed_portfolio_world
from tests.test_bond_payments import bond_book
from tests.test_portfolio_daily_schema import authorize_dev, run_migration, scratch_database

__all__ = ["bond_book", "scratch_database"]


async def test_exact_bond_receipts_keep_a_stable_owned_page(bond_book):
    book = bond_book
    owner = book.world.owner
    seller = OwnedActivePortfolio(book.world.first, owner)
    buyer = OwnedActivePortfolio(book.world.sibling, owner)
    factory = async_sessionmaker(book.admin, expire_on_commit=False)

    async def page(root, *, cursor=None, **filters):
        async with factory() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            value = await list_event_history(
                db,
                portfolio=root,
                include_bonds=True,
                limit=1,
                cursor=cursor,
                filters=BondEventHistoryFilters(**filters),
            )
            return value.model_dump(mode="json")

    first = await page(buyer)
    assert [row["kind"] for row in first["items"]] == ["bond_trade"]
    assert Decimal(first["items"][0]["face"]) == Decimal(2000)
    assert first["items"][0]["side"] == "buy"
    assert Decimal(first["items"][0]["cash_delta"]) == -book.corporate_basis
    assert first["next_cursor"] is None

    outcome = await run_bond_payment_cycle(book.scheduler, BondPaymentCursor())
    assert outcome.posted == 3
    principal = await page(buyer)
    coupon = await page(buyer, cursor=principal["next_cursor"])
    trade = await page(buyer, cursor=coupon["next_cursor"])

    [first_row], [second_row] = principal["items"], coupon["items"]
    assert first_row["kind"] == "principal" and Decimal(first_row["cash_delta"]) == 2000
    assert Decimal(first_row["retired_cost_basis"]) == book.corporate_basis
    assert second_row["kind"] == "coupon" and Decimal(second_row["cash_delta"]) == Decimal("41.50")
    assert Decimal(second_row["coupon_percent"]) == Decimal("4.150")
    assert first_row["recorded_at"] == second_row["recorded_at"]
    assert first_row["effective_on"] == second_row["effective_on"]
    assert first_row["id"] != second_row["id"]
    assert trade == first
    assert await page(buyer) == principal
    for row in (first_row, second_row):
        assert await page(buyer, asset="bond", activity=row["kind"]) == {
            "items": [row],
            "next_cursor": None,
        }
    assert (await page(buyer, activity="coupon"))["items"] == [second_row]
    with pytest.raises(InvalidCursor):
        await page(seller, cursor=principal["next_cursor"])

    treasury = await page(seller)
    [row] = treasury["items"]
    assert row["kind"] == "coupon" and Decimal(row["cash_delta"]) == Decimal("2.44")
    assert row["issue_key"] != second_row["issue_key"]
    sale = await page(seller, cursor=treasury["next_cursor"])
    assert sale["items"][0]["kind"] == "bond_trade"
    assert sale["items"][0]["side"] == "sell"
    assert Decimal(sale["items"][0]["cash_delta"]) > 0


async def test_retained_schema_keeps_history_independent_of_current_payment_tables(
    scratch_database,
):
    admin, migrator = scratch_database
    await run_migration(migrator, "0030")
    await authorize_dev(admin, "0030")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        fill, _ = await seed_owned_crypto_trade(conn, world, world.first)
    owner = OwnedActivePortfolio(world.first, world.owner)

    async with AsyncSession(admin) as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        for enabled in (False, True):
            page = await list_event_history(db, portfolio=owner, include_bonds=enabled)
            assert [item.id for item in page.items] == [f"trade:{fill}"]
        filters = BondEventHistoryFilters(asset="bond")
        page = await list_event_history(db, portfolio=owner, include_bonds=True, filters=filters)
        assert page.items == [] and page.next_cursor is None
        cursor = encode_cursor(
            EventHistoryCursor(datetime.now(UTC), 7, fill, owner.portfolio_id, filters),
            include_bonds=True,
        )
        with pytest.raises(InvalidCursor):
            await list_event_history(
                db, portfolio=owner, include_bonds=True, filters=filters, cursor=cursor
            )

    async with AsyncSession(admin) as db:
        await db.execute(text("UPDATE alembic_version SET version_num='0032'"))
        await db.execute(text("SET LOCAL ROLE birja_app"))
        with pytest.raises(HTTPException) as unavailable:
            await list_event_history(db, portfolio=owner, include_bonds=True)
        assert unavailable.value.status_code == 503
        await db.rollback()
