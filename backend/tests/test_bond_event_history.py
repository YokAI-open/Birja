"""Private History reconciles guarded bond trades and actual settlement receipts."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.event_history import list_event_history
from app.services.portfolios import OwnedActivePortfolio
from app.tasks.bond_payments import BondPaymentCursor, run_bond_payment_cycle
from tests.test_bond_payments import bond_book
from tests.test_portfolio_daily_schema import scratch_database

__all__ = ["bond_book", "scratch_database"]


async def test_exact_bond_receipts_keep_a_stable_owned_page(bond_book):
    book = bond_book
    owner = book.world.owner
    seller = OwnedActivePortfolio(book.world.first, owner)
    buyer = OwnedActivePortfolio(book.world.sibling, owner)
    factory = async_sessionmaker(book.admin, expire_on_commit=False)

    async def page(root, *, cursor=None):
        async with factory() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            value = await list_event_history(
                db, portfolio=root, include_bonds=True, limit=1, cursor=cursor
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
    assert second_row["kind"] == "coupon" and Decimal(second_row["cash_delta"]) == Decimal("41.50")
    assert Decimal(second_row["coupon_percent"]) == Decimal("4.150")
    assert first_row["recorded_at"] == second_row["recorded_at"]
    assert first_row["effective_on"] == second_row["effective_on"]
    assert first_row["id"] != second_row["id"]
    assert trade == first
    assert await page(buyer) == principal

    treasury = await page(seller)
    [row] = treasury["items"]
    assert row["kind"] == "coupon" and Decimal(row["cash_delta"]) == Decimal("2.44")
    assert row["issue_key"] != second_row["issue_key"]
    sale = await page(seller, cursor=treasury["next_cursor"])
    assert sale["items"][0]["kind"] == "bond_trade"
    assert sale["items"][0]["side"] == "sell"
    assert Decimal(sale["items"][0]["cash_delta"]) > 0
