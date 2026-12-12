"""Exercise metal settlement through the shared ledger on PostgreSQL."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.metal import MetalFillFacts
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.schemas.metal_trades import MetalTradeConfirmation, MetalTradeRequest
from app.schemas.stock_trades import TradeIn
from app.services import (
    bond_markets,
    bond_trading,
    metal_markets,
    metal_trading,
    stock_trading,
    trading,
)
from app.services.portfolio_closure import ClosureIntent, close_owned_portfolio
from app.services.portfolios import OwnedActivePortfolio
from app.services.trade_math import TradeRefused
from app.tasks.metal_scheduler import run_metal_cycle
from tests.helpers import put_price
from tests.stock_trade_fixtures import ownership as ownership
from tests.stock_trade_fixtures import status_case as status_case
from tests.stock_trade_fixtures import stock_trade_case as stock_trade_case
from tests.test_bond_publish import BOND_TEST_NOW, TREASURY_KEY, bond_packet, publish_fixture
from tests.test_bond_publish import bond_publisher as bond_publisher
from tests.test_bond_trading import _funded_root, confirmed_request
from tests.test_metal_daily import DAY, RECEIVED, daily_body, stream_response
from tests.test_metal_markets_api import _publish
from tests.test_metal_scheduler import ControlledClock
from tests.test_metal_scheduler import metal_db as metal_db


@pytest.fixture
async def trading_book(metal_db, new_user, monkeypatch):
    await metal_db.review(1)
    await _publish(metal_db)
    clock = ControlledClock()
    monkeypatch.setattr(metal_markets, "metal_clock", clock)
    owner = await new_user()
    other_owner = await new_user()
    admin = async_sessionmaker(metal_db.owner, expire_on_commit=False)
    async with admin.begin() as db:
        first = await db.scalar(select(Account.id).where(Account.user_id == owner))
        sibling = Account(
            user_id=owner,
            name="Metals",
            name_key="metals",
            cash=Decimal(10000),
            starting_cash=Decimal(10000),
        )
        db.add(sibling)
        await db.flush()
        root = OwnedActivePortfolio(first, owner)
        peer = OwnedActivePortfolio(sibling.id, owner)
    application = create_async_engine(metal_db.owner.url)

    @event.listens_for(application.sync_engine, "begin")
    def assume_application_role(connection):
        connection.exec_driver_sql("SET LOCAL ROLE birja_app")

    try:
        yield (
            admin,
            async_sessionmaker(application, expire_on_commit=False),
            root,
            peer,
            other_owner,
            clock,
        )
    finally:
        await application.dispose()


async def _order(
    factory, portfolio, settings, *, symbol="XAU", side="buy", quantity="0.001", key=None
):
    request = MetalTradeRequest.model_validate({"side": side, "quantity": quantity})
    async with factory() as db:
        preview = await metal_trading.preview(
            db, portfolio=portfolio, symbol=symbol, order=request, settings=settings
        )
    order = MetalTradeConfirmation.model_validate(
        {
            "side": side,
            "quantity": quantity,
            "preview_token": preview.preview_token,
            "idempotency_key": key or uuid4(),
        }
    )
    return preview, order


async def _send(factory, portfolio, settings, order, symbol="XAU"):
    async with factory() as db:
        return await metal_trading.execute(
            db, portfolio=portfolio, symbol=symbol, order=order, settings=settings
        )


async def _snapshot(factory, portfolio):
    async with factory() as db:
        cash = await db.scalar(select(Account.cash).where(Account.id == portfolio.portfolio_id))
        positions = (
            await db.execute(
                select(Holding.coin_id, Holding.quantity, Holding.cost_basis)
                .where(Holding.portfolio_id == portfolio.portfolio_id)
                .order_by(Holding.coin_id)
            )
        ).all()
        trades = (
            await db.scalars(select(Trade.id).where(Trade.portfolio_id == portfolio.portfolio_id))
        ).all()
        facts = (
            await db.scalars(
                select(MetalFillFacts.trade_id).where(
                    MetalFillFacts.portfolio_id == portfolio.portfolio_id
                )
            )
        ).all()
        return cash, positions, sorted(trades), sorted(facts)


async def test_restricted_application_settles_and_replays_original_after_review_expiry(
    trading_book, settings, metal_db
):
    owner, factory, root, sibling, outsider, clock = trading_book
    draft, order = await _order(factory, root, settings)
    receipt, created = await _send(factory, root, settings, order)
    assert created and receipt.mark == draft.mark
    assert (receipt.cash_delta, receipt.cash_after, receipt.quantity_after) == (
        Decimal("-3.83"),
        Decimal("9996.17"),
        Decimal("0.001"),
    )
    final = await _snapshot(owner, root)
    assert final[1][0].cost_basis == Decimal("3.83") and final[2] == final[3]
    untouched = await _snapshot(owner, sibling)
    _, same_key = await _order(factory, root, settings, key=order.idempotency_key)
    assert same_key.preview_token != order.preview_token
    with pytest.raises(TradeRefused) as different_preview:
        await _send(factory, root, settings, same_key)
    assert different_preview.value.code == "idempotency_conflict"
    clock.now += timedelta(days=31)
    await metal_db.review(2, withdrawn=True)
    assert await _send(factory, root, settings, order) == (receipt, False)
    async with factory() as db:
        assert (
            await metal_trading.lookup_receipt(
                db, portfolio=root, symbol="XAU", idempotency_key=order.idempotency_key
            )
            == receipt
        )
        assert (
            await metal_trading.lookup_receipt(
                db, portfolio=root, symbol="XAG", idempotency_key=order.idempotency_key
            )
            is None
        )
    with pytest.raises(HTTPException) as hidden:
        await _send(factory, OwnedActivePortfolio(root.portfolio_id, outsider), settings, order)
    assert hidden.value.status_code == 404
    changed = order.model_copy(update={"side": "sell"})
    for book, symbol, intent in (
        (root, "XAU", changed),
        (sibling, "XAU", order),
        (root, "XAG", order),
    ):
        with pytest.raises(TradeRefused) as refused:
            await _send(factory, book, settings, intent, symbol)
        assert refused.value.code == "idempotency_conflict"
    assert await _snapshot(owner, root) == final
    assert await _snapshot(owner, sibling) == untouched


async def test_cash_competition_and_cross_asset_retry(trading_book, settings, clean_prices):
    owner, factory, root, _, _, _ = trading_book
    await put_price(owner.kw["bind"], "BTC", "100", datetime.now(UTC))
    async with owner.begin() as db:
        await db.execute(
            update(Account).where(Account.id == root.portfolio_id).values(cash=Decimal("3.83"))
        )
    _, order = await _order(factory, root, settings)

    async def crypto():
        async with factory() as db:
            return await trading.execute(
                db,
                portfolio=root,
                order=trading.Order("BTC", "buy", "usd", Decimal("3.83")),
                expected_mid=Decimal(100),
                idempotency_key=order.idempotency_key,
                settings=settings,
            )

    async with asyncio.timeout(15):
        results = await asyncio.gather(
            _send(factory, root, settings, order), crypto(), return_exceptions=True
        )
    assert sum(isinstance(result, tuple) for result in results) == 1, results
    assert [result.code for result in results if isinstance(result, TradeRefused)] == [
        "idempotency_conflict",
    ]
    cash, positions, ids, facts = await _snapshot(owner, root)
    assert cash == 0 and len(positions) == len(ids) == 1
    assert len(facts) <= 1


async def test_confirmation_observes_clock_after_shared_cash_fence(trading_book, settings):
    owner, factory, root, _, _, clock = trading_book
    draft, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    async with owner.begin() as blocker:
        await blocker.scalar(
            select(Account.id).where(Account.id == root.portfolio_id).with_for_update()
        )
        pending = asyncio.create_task(_send(factory, root, settings, order))
        await asyncio.sleep(0.05)
        assert not pending.done()
        clock.now = draft.valid_until
    with pytest.raises(TradeRefused) as refused:
        await asyncio.wait_for(pending, timeout=8)
    assert refused.value.code == "preview_expired"
    assert await _snapshot(owner, root) == before


async def test_shorter_review_window_invalidates_the_original_deadline(
    trading_book, metal_db, settings
):
    owner, factory, root, _, _, _ = trading_book
    _, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    await metal_db.review(2, valid_until=RECEIVED + timedelta(seconds=10))
    with pytest.raises(TradeRefused) as refused:
        await _send(factory, root, settings, order)
    assert refused.value.code == "preview_expired"
    assert await _snapshot(owner, root) == before


@pytest.mark.parametrize("stage", ["before_write", "before_commit"])
async def test_expiry_on_either_side_of_the_actual_write_rolls_back(
    trading_book, settings, monkeypatch, stage
):
    owner, factory, root, _, _, clock = trading_book
    draft, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    moments = [clock.now, draft.valid_until]
    if stage == "before_commit":
        moments.insert(1, clock.now)
    clock_values = iter(moments)
    monkeypatch.setattr(metal_markets, "metal_clock", lambda: next(clock_values))
    with pytest.raises(TradeRefused) as refused:
        await _send(factory, root, settings, order)
    assert refused.value.code == "preview_expired"
    assert await _snapshot(owner, root) == before


async def test_a_real_new_publication_fences_an_in_flight_confirmation(
    trading_book, metal_db, settings
):
    owner, factory, root, _, _, clock = trading_book
    clock.now += timedelta(days=1, seconds=-1)
    draft, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    async with owner.begin() as blocker:
        await blocker.scalar(
            select(Account.id).where(Account.id == root.portfolio_id).with_for_update()
        )
        pending = asyncio.create_task(_send(factory, root, settings, order))
        clock.now += timedelta(seconds=1)
        next_day = daily_body(day=DAY + timedelta(days=1), closes=("3800", "47.15", "1395"))
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: stream_response(next_day))
        ) as provider:
            collection = await run_metal_cycle(
                sessionmaker=metal_db.scheduler, http=provider, clock=clock
            )
        assert collection.accepted == 3
    with pytest.raises(TradeRefused) as refused:
        await asyncio.wait_for(pending, timeout=8)
    assert refused.value.code == "preview_changed"
    assert await _snapshot(owner, root) == before
    latest, replacement = await _order(factory, root, settings)
    assert latest.mark.quote_id != draft.mark.quote_id and Decimal(latest.mark.price) == 3800
    assert (await _send(factory, root, settings, replacement))[1]


async def test_no_receipt_if_required_facts_are_missing_in_the_disposable_fixture(
    trading_book, settings
):
    owner, factory, root, _, _, _ = trading_book
    _, order = await _order(factory, root, settings)
    _, created = await _send(factory, root, settings, order)
    assert created
    async with owner.begin() as db:
        await db.execute(text("TRUNCATE metal_fill_facts"))
    before = await _snapshot(owner, root)
    with pytest.raises(TradeRefused) as refused:
        await _send(factory, root, settings, order)
    assert refused.value.code == "receipt_unavailable"
    assert await _snapshot(owner, root) == before


async def test_unrelated_database_integrity_refusal_rolls_back_the_real_write(
    trading_book, settings, monkeypatch
):
    owner, factory, root, _, _, _ = trading_book
    _, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    book = metal_trading._book

    async def fail_constraint(*args):
        await book(*args)
        db, account = args[:2]
        await db.execute(update(Account).where(Account.id == account.id).values(cash=Decimal(-1)))

    monkeypatch.setattr(metal_trading, "_book", fail_constraint)
    with pytest.raises(IntegrityError):
        await _send(factory, root, settings, order)
    assert await _snapshot(owner, root) == before


async def test_closed_book_hides_original_order_and_retains_ledger(trading_book, settings):
    owner, factory, root, _, _, _ = trading_book
    _, order = await _order(factory, root, settings)
    assert (await _send(factory, root, settings, order))[1]
    original = await _snapshot(owner, root)
    async with factory() as db:
        closed = await close_owned_portfolio(
            db, ClosureIntent(root.user_id, root.portfolio_id, uuid4(), "My portfolio")
        )
    assert closed.outcome == "closed"
    with pytest.raises(HTTPException) as unavailable:
        await _send(factory, root, settings, order)
    assert unavailable.value.status_code == 404
    with pytest.raises(HTTPException) as hidden:
        async with factory() as db:
            await metal_trading.lookup_receipt(
                db, portfolio=root, symbol="XAU", idempotency_key=order.idempotency_key
            )
    assert hidden.value.status_code == 404
    assert await _snapshot(owner, root) == original


async def test_new_review_while_waiting_for_cash_requires_explicit_fresh_consent(
    trading_book, metal_db, settings
):
    owner, factory, root, _, _, clock = trading_book
    preview, order = await _order(factory, root, settings)
    before = await _snapshot(owner, root)
    async with owner.begin() as blocker:
        await blocker.scalar(
            select(Account.id).where(Account.id == root.portfolio_id).with_for_update()
        )
        pending = asyncio.create_task(_send(factory, root, settings, order))
        await metal_db.review(2)
    with pytest.raises(TradeRefused) as refused:
        await asyncio.wait_for(pending, timeout=8)
    assert refused.value.code == "preview_changed"
    assert await _snapshot(owner, root) == before
    clock.now += timedelta(seconds=1)
    latest, replacement = await _order(factory, root, settings)
    assert latest.mark == preview.mark and latest.preview_token != preview.preview_token
    assert (await _send(factory, root, settings, replacement))[1]


async def test_two_concurrent_same_key_intents_roll_back_the_other_book(
    trading_book, settings, monkeypatch
):
    owner, factory, root, sibling, _, _ = trading_book
    _, first = await _order(factory, root, settings)
    _, second = await _order(factory, sibling, settings, symbol="XAG", key=first.idempotency_key)
    hold = asyncio.Event()
    waiting = 0
    book = metal_trading._book

    async def compete(*args):
        nonlocal waiting
        waiting += 1
        if waiting == 2:
            hold.set()
        await hold.wait()
        return await book(*args)

    monkeypatch.setattr(metal_trading, "_book", compete)
    before = {
        root.portfolio_id: await _snapshot(owner, root),
        sibling.portfolio_id: await _snapshot(owner, sibling),
    }
    async with asyncio.timeout(12):
        results = await asyncio.gather(
            _send(factory, root, settings, first),
            _send(factory, sibling, settings, second, "XAG"),
            return_exceptions=True,
        )
    assert waiting == 2 and sum(isinstance(item, tuple) for item in results) == 1, results
    for book_scope, result in zip((root, sibling), results, strict=True):
        cash, holdings, ids, facts = await _snapshot(owner, book_scope)
        if isinstance(result, tuple):
            receipt, created = result
            assert created and cash == receipt.cash_after and len(ids) == len(holdings) == 1
            assert ids == facts
        else:
            assert isinstance(result, TradeRefused) and result.code == "idempotency_conflict"
            assert (cash, holdings, ids, facts) == before[book_scope.portfolio_id]


async def _only_one_fill(admin, root, first, second):
    async with asyncio.timeout(15):
        results = await asyncio.gather(first, second, return_exceptions=True)
    assert sum(isinstance(result, tuple) for result in results) == 1, results
    assert [result.code for result in results if isinstance(result, TradeRefused)] in (
        ["preview_changed"],
        ["insufficient_cash"],
    ), results
    cash, holdings, ids, _ = await _snapshot(admin, root)
    assert cash >= 0 and len(holdings) == len(ids) == 1


async def test_existing_stock_and_metal_share_the_cash_fence(
    trading_book, stock_trade_case, settings
):
    _, restricted, _, _, _, _ = trading_book
    stock, _, user_id, _ = stock_trade_case
    root = await _funded_root(stock, user_id, Decimal("102"))
    _, metal = await _order(restricted, root, settings, quantity="0.026")
    order = TradeIn.model_validate(
        {
            "symbol": "AAPL",
            "side": "buy",
            "quantity": "1",
            "expected_exec_price": "102",
            "idempotency_key": uuid4(),
        }
    )

    async def place():
        async with stock() as db:
            return await stock_trading.execute(db, portfolio=root, order=order, settings=settings)

    await _only_one_fill(stock, root, _send(restricted, root, settings, metal), place())


async def test_existing_bond_and_metal_share_the_cash_fence(
    trading_book, bond_publisher, settings, monkeypatch
):
    owner, restricted, root, _, _, _ = trading_book
    await _funded_root(owner, root.user_id, Decimal("102"))
    await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY))
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    _, metal = await _order(restricted, root, settings, quantity="0.026")
    _, bond = await confirmed_request(owner, root, TREASURY_KEY, settings)

    async def place():
        async with owner() as db:
            return await bond_trading.execute(
                db, portfolio=root, issue_key=TREASURY_KEY, order=bond, settings=settings
            )

    await _only_one_fill(owner, root, _send(restricted, root, settings, metal), place())
