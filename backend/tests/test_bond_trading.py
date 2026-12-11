"""PostgreSQL confirmation, receipt and shared-portfolio tests on 0031."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.bond import BondFillFacts, BondInputVersion, BondIssue
from app.models.trade import Holding, Trade
from app.models.user import Account
from app.schemas.bond_trades import BondTradeConfirmation, BondTradeRequest
from app.schemas.stock_catalog_quotes import CatalogConfirmIn
from app.schemas.stock_trades import TradeIn
from app.services import bond_markets, bond_trading, stock_catalog_trading, stock_trading, trading
from app.services.bond_authority import BondInputPacket
from app.services.bond_qualification import qualify_replay_issue
from app.services.portfolio_closure import ClosureIntent, close_owned_portfolio
from app.services.portfolios import OwnedActivePortfolio
from app.services.trade_math import TradeRefused
from app.tasks.bond_publish import publish_bond_contract, publish_bond_input
from tests.bond_payment_fixtures import (
    archived_contract_payload,
    contract_for_quote,
    controlled_bond,
    controlled_quote,
    fill_bond,
    reviewed_packet,
)
from tests.helpers import put_price
from tests.portfolio_fixtures import seed_portfolio_world
from tests.stock_trade_fixtures import ownership, status_case, stock_trade_case
from tests.test_bond_publish import (
    BOND_TEST_NOW,
    CORPORATE_KEY,
    TREASURY_KEY,
    bond_packet,
    publish_fixture,
    updated_treasury,
)
from tests.test_bond_publish import bond_publisher as bond_publisher
from tests.test_migrations import install_current_test_grants, run_test_migration
from tests.test_migrations import test_migration_url as migration_url
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database
from tests.test_stock_catalog_trading import (
    catalog_market,
    execution_market,
    finance_0025,
    finance_0026,
)

__all__ = [
    "ownership",
    "status_case",
    "stock_trade_case",
    "catalog_market",
    "execution_market",
    "finance_0025",
    "finance_0026",
]


@pytest.fixture
async def bond_book(engine, bond_publisher, new_user, monkeypatch):
    owner = await new_user()
    outsider = await new_user()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory.begin() as db:
        first = await db.scalar(select(Account).where(Account.user_id == owner))
        assert first is not None
        sibling = Account(
            name="Sibling",
            name_key="sibling",
            user_id=owner,
            cash=Decimal(10000),
            starting_cash=Decimal(10000),
        )
        db.add(sibling)
        await db.flush()
        roots = (
            OwnedActivePortfolio(first.id, owner),
            OwnedActivePortfolio(sibling.id, owner),
            OwnedActivePortfolio(first.id, outsider),
        )
    versions = {}
    for key in (TREASURY_KEY, CORPORATE_KEY):
        versions[key] = await publish_fixture(bond_publisher, bond_packet(key))
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    return factory, roots, versions


async def confirmed_request(factory, root, key, settings, *, face="100", side="buy", id_key=None):
    order = BondTradeRequest.model_validate({"side": side, "face": face})
    async with factory() as db:
        draft = await bond_trading.preview(
            db, portfolio=root, issue_key=key, order=order, settings=settings
        )
    body = BondTradeConfirmation.model_validate(
        {
            "side": side,
            "face": face,
            "preview_token": draft.preview_token,
            "idempotency_key": id_key or uuid4(),
        }
    )
    return draft, body


async def submit(factory, root, issue, order, settings, *, restricted=False):
    async with factory() as db:
        if restricted:
            await db.execute(text("SET LOCAL ROLE birja_app"))
        return await bond_trading.execute(
            db, portfolio=root, issue_key=issue, order=order, settings=settings
        )


async def snapshot(factory, root):
    async with factory() as db:
        cash = await db.scalar(select(Account.cash).where(Account.id == root.portfolio_id))
        holdings = (
            await db.execute(
                select(Holding.quantity, Holding.cost_basis)
                .where(Holding.portfolio_id == root.portfolio_id)
                .order_by(Holding.coin_id)
            )
        ).all()
        trades = await db.scalar(
            select(func.count()).select_from(Trade).where(Trade.portfolio_id == root.portfolio_id)
        )
        return cash, holdings, trades


@pytest.mark.parametrize(("key", "face"), [(TREASURY_KEY, "100"), (CORPORATE_KEY, "2000")])
async def test_exact_restricted_trade_and_retained_receipt(
    bond_book, bond_publisher, settings, monkeypatch, key, face
):
    factory, (root, sibling, _), versions = bond_book
    before = await snapshot(factory, sibling)
    draft, order = await confirmed_request(factory, root, key, settings, face=face)
    purchase, created = await submit(factory, root, key, order, settings, restricted=True)
    assert created and purchase.face_after == Decimal(face)
    assert purchase.cash_after == draft.cash_after == Decimal(10000) + draft.cash_delta
    assert purchase.price == draft.price
    sell_draft, sale = await confirmed_request(factory, root, key, settings, face=face, side="sell")
    sold, created = await submit(factory, root, key, sale, settings, restricted=True)
    assert created and sold.cash_delta == sell_draft.total == -purchase.cash_delta
    assert sold.cash_after == 10000 and sold.face_after == 0
    assert await snapshot(factory, root) == (Decimal(10000), [(Decimal(0), Decimal(0))], 2)
    assert await snapshot(factory, sibling) == before
    if key == TREASURY_KEY:
        await publish_fixture(bond_publisher, updated_treasury())
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW + timedelta(days=4))
    async with factory() as db:
        recovered = await bond_trading.lookup_receipt(
            db, portfolio=root, issue_key=key, idempotency_key=order.idempotency_key
        )
        assert recovered == purchase
        facts = await db.get(BondFillFacts, int(purchase.trade_id))
        assert facts is not None and facts.input_version_id == versions[key].version_id
        assert facts.executed_at == BOND_TEST_NOW
        version = await db.get(BondInputVersion, facts.input_version_id)
        assert version is not None
        original = BondInputPacket.model_validate_json(json.dumps(version.payload))
        repro = qualify_replay_issue(original.issue, facts.executed_at)
        assert repro.price is not None
        assert (repro.price.clean_per_100, repro.price.dirty_per_100) == (
            purchase.price.clean_per_100,
            purchase.price.dirty_per_100,
        )
    assert await submit(factory, root, key, order, settings) == (purchase, False)


async def test_contract_hold_stops_new_trade_but_replays_an_original_receipt(
    bond_book, bond_publisher, settings, monkeypatch
):
    factory, (root, _, _), _ = bond_book
    _, completed = await confirmed_request(factory, root, TREASURY_KEY, settings)
    original, created = await submit(factory, root, TREASURY_KEY, completed, settings)
    assert created
    draft, outstanding = await confirmed_request(factory, root, TREASURY_KEY, settings)
    proposal = archived_contract_payload("treasury")
    now = BOND_TEST_NOW + timedelta(seconds=1)
    proposal["terms"]["coupon_percent"] = "5.125"
    for row in proposal["terms"]["treasury_rows"]:
        row["coupon_percent"] = "5.125"
    proposal["terms"]["review"]["reviewed_at"] = now.isoformat()
    async with bond_publisher.begin() as writer:
        held = await publish_bond_contract(writer, reviewed_packet(proposal), clock=lambda: now)
    assert held.held
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: now)
    with pytest.raises(TradeRefused) as refused:
        await submit(factory, root, TREASURY_KEY, outstanding, settings, restricted=True)
    assert refused.value.code == "contract_review_hold"
    assert await submit(factory, root, TREASURY_KEY, completed, settings, restricted=True) == (
        original,
        False,
    )
    assert await snapshot(factory, root) == (
        original.cash_after,
        [(original.face_after, original.total)],
        1,
    )
    resolved_at = now + timedelta(seconds=1)
    matching = archived_contract_payload("treasury")
    matching["terms"]["review"]["reviewed_at"] = resolved_at.isoformat()
    matching["resolves_review_id"] = held.review_id
    async with bond_publisher.begin() as writer:
        resolved = await publish_bond_contract(
            writer, reviewed_packet(matching), clock=lambda: resolved_at
        )
        assert not resolved.held and resolved.review_id != held.review_id
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: resolved_at)
    assert resolved_at < draft.valid_until
    with pytest.raises(TradeRefused) as changed:
        await submit(factory, root, TREASURY_KEY, outstanding, settings, restricted=True)
    assert changed.value.code == "preview_changed"
    fresh, confirmation = await confirmed_request(factory, root, TREASURY_KEY, settings)
    assert (fresh.price, fresh.total) == (draft.price, draft.total)
    assert (await submit(factory, root, TREASURY_KEY, confirmation, settings, restricted=True))[1]
    assert await submit(factory, root, TREASURY_KEY, completed, settings, restricted=True) == (
        original,
        False,
    )


async def test_retained_preview_requires_fresh_consent_after_0031_upgrade(
    scratch_database, settings, monkeypatch
):
    admin, migrator = scratch_database
    await run_migration(migrator, "0030")
    await authorize_dev(admin, "0030")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
    factory = async_sessionmaker(admin, expire_on_commit=False)
    writer = async_sessionmaker(migrator, expire_on_commit=False)
    root = OwnedActivePortfolio(world.first, world.owner)
    sibling = OwnedActivePortfolio(world.sibling, world.owner)
    quote = bond_packet(TREASURY_KEY)
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    async with writer.begin() as db:
        retained = await publish_bond_input(db, quote, clock=lambda: BOND_TEST_NOW)
        assert retained.version_id is not None and retained.contract_review_id is None
    _, completed = await confirmed_request(factory, sibling, TREASURY_KEY, settings)
    original, created = await submit(factory, sibling, TREASURY_KEY, completed, settings)
    assert created
    draft, pending = await confirmed_request(factory, root, TREASURY_KEY, settings)
    before = await snapshot(factory, root)
    await run_migration(migrator, "0031")
    await authorize_dev(admin, "0031")
    async with writer.begin() as db:
        review = await publish_bond_contract(
            db, contract_for_quote(quote), clock=lambda: BOND_TEST_NOW
        )
        assert review.changed and not review.held
    with pytest.raises(TradeRefused) as changed:
        await submit(factory, root, TREASURY_KEY, pending, settings, restricted=True)
    assert changed.value.code == "preview_changed"
    assert await snapshot(factory, root) == before
    fresh, confirmation = await confirmed_request(factory, root, TREASURY_KEY, settings)
    assert (fresh.price, fresh.valid_until, fresh.total) == (
        draft.price,
        draft.valid_until,
        draft.total,
    )
    assert (await submit(factory, root, TREASURY_KEY, confirmation, settings, restricted=True))[1]
    assert await submit(factory, sibling, TREASURY_KEY, completed, settings, restricted=True) == (
        original,
        False,
    )


@pytest.mark.parametrize(("cohort", "face"), [("treasury", "100"), ("corporate", "2000")])
async def test_controlled_due_fixture_buys_and_renews_under_separate_roles(
    cohort, face, bond_publisher, engine, new_user, settings
):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    owner = await new_user()
    async with factory() as db:
        db_now = await db.scalar(text("SELECT clock_timestamp()"))
        portfolio_id = await db.scalar(select(Account.id).where(Account.user_id == owner))
    fixture = controlled_bond(cohort, db_now, mature=True)
    quote = controlled_quote(fixture.entry_contract, fixture.buy_at)
    async with bond_publisher.begin() as writer:
        admitted = await publish_bond_input(
            writer, quote, contract=fixture.entry_contract, clock=lambda: fixture.buy_at
        )
    assert admitted.changed and admitted.refusal is None and admitted.version_id
    fill = await fill_bond(
        factory,
        OwnedActivePortfolio(portfolio_id, owner),
        fixture.issue_key,
        settings,
        fixture.buy_at,
        face=face,
    )
    assert fill.face_after == Decimal(face)
    async with bond_publisher.begin() as writer:
        renewal = await publish_bond_contract(
            writer, fixture.current_contract, clock=lambda: db_now
        )
    assert renewal.changed and not renewal.held
    first, principal = fixture.schedule.obligations
    assert fixture.buy_at < first.cutoff_at < first.payable_at < db_now
    assert first.payable_at == principal.payable_at


async def test_exact_confirmation_is_bound_to_book_issue_and_original_token(bond_book, settings):
    factory, (root, sibling, outsider), _ = bond_book
    _, body = await confirmed_request(factory, root, TREASURY_KEY, settings)
    with pytest.raises(TradeRefused, match="review") as changed:
        await submit(factory, sibling, TREASURY_KEY, body, settings)
    assert changed.value.code == "preview_changed"
    with pytest.raises(HTTPException) as forbidden:
        await submit(factory, outsider, TREASURY_KEY, body, settings)
    assert forbidden.value.status_code == 404
    await submit(factory, root, TREASURY_KEY, body, settings)
    for target, issue, request in (
        (sibling, TREASURY_KEY, body),
        (root, CORPORATE_KEY, body),
        (root, TREASURY_KEY, body.model_copy(update={"face": Decimal(200)})),
        (root, TREASURY_KEY, body.model_copy(update={"preview_token": "123." + "a" * 64})),
    ):
        with pytest.raises(TradeRefused) as refused:
            await submit(factory, target, issue, request, settings)
        assert refused.value.code == "idempotency_conflict"
    async with factory() as db:
        for target, issue in ((sibling, TREASURY_KEY), (root, CORPORATE_KEY)):
            assert (
                await bond_trading.lookup_receipt(
                    db, portfolio=target, issue_key=issue, idempotency_key=body.idempotency_key
                )
                is None
            )
    assert (await snapshot(factory, root))[2] == 1
    assert (await snapshot(factory, sibling))[2] == 0


async def test_concurrent_same_key_books_one_original(bond_book, settings):
    factory, (root, _, _), _ = bond_book
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    async with asyncio.timeout(15):
        a, b = await asyncio.gather(
            *(
                submit(factory, root, TREASURY_KEY, order, settings, restricted=True)
                for _ in range(2)
            )
        )
    assert a[0] == b[0]
    assert {a[1], b[1]} == {True, False}
    assert (await snapshot(factory, root))[2] == 1


async def test_waiting_confirmation_uses_new_publication_not_preview(
    bond_book, bond_publisher, settings, monkeypatch
):
    from app.services.bond_authority import lock_bond_issue

    factory, (root, _, _), _ = bond_book
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    entered = asyncio.Event()

    async def watch_lock(db, issue_key):
        entered.set()
        await lock_bond_issue(db, issue_key)

    monkeypatch.setattr(bond_trading, "lock_bond_issue", watch_lock)
    async with asyncio.timeout(15):
        async with bond_publisher.begin() as publisher:
            await lock_bond_issue(publisher, TREASURY_KEY)
            pending = asyncio.create_task(submit(factory, root, TREASURY_KEY, order, settings))
            await entered.wait()
            assert not pending.done()
            await publish_bond_input(publisher, updated_treasury(), clock=lambda: BOND_TEST_NOW)
        with pytest.raises(TradeRefused) as refused:
            await pending
    assert refused.value.code == "preview_changed"
    assert await snapshot(factory, root) == (Decimal(10000), [], 0)


async def test_waiting_confirmation_observes_expiry_after_account_lock(
    bond_book, settings, monkeypatch
):
    factory, (root, _, _), _ = bond_book
    draft, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    acquired = asyncio.Event()
    lock_issue = bond_trading.lock_bond_issue

    async def watched_lock(db, issue_key):
        await lock_issue(db, issue_key)
        acquired.set()

    monkeypatch.setattr(bond_trading, "lock_bond_issue", watched_lock)
    async with asyncio.timeout(15):
        async with factory.begin() as blocker:
            await blocker.scalar(
                select(Account).where(Account.id == root.portfolio_id).with_for_update()
            )
            pending = asyncio.create_task(submit(factory, root, TREASURY_KEY, order, settings))
            await acquired.wait()
            assert not pending.done()
            monkeypatch.setattr(bond_markets, "bond_clock", lambda: draft.valid_until)
        with pytest.raises(TradeRefused) as refused:
            await pending
    assert refused.value.code == "preview_expired"
    assert await snapshot(factory, root) == (Decimal(10000), [], 0)


@pytest.mark.parametrize("first", ["bond", "closure"])
async def test_closure_and_fill_serialize_without_side_effects_on_refusal(
    bond_book, settings, first, monkeypatch
):
    factory, (root, _, _), _ = bond_book
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    owns_root = asyncio.Event()
    second_started = asyncio.Event()
    book = bond_trading._book

    async def hold_first_fill(*args):
        receipt = await book(*args)
        owns_root.set()
        await second_started.wait()
        return receipt

    async def close():
        async with factory() as db:
            if first == "closure":
                commit = db.commit

                async def hold_first_close():
                    owns_root.set()
                    await second_started.wait()
                    await commit()

                monkeypatch.setattr(db, "commit", hold_first_close)
            else:
                second_started.set()
            return await close_owned_portfolio(
                db,
                ClosureIntent(
                    user_id=root.user_id,
                    portfolio_id=root.portfolio_id,
                    intent_key=uuid4(),
                    confirmation_name="My portfolio",
                ),
            )

    async def submit_order():
        if first == "closure":
            second_started.set()
        return await submit(factory, root, TREASURY_KEY, order, settings)

    async with asyncio.timeout(15):
        if first == "bond":
            monkeypatch.setattr(bond_trading, "_book", hold_first_fill)
            pending_fill = asyncio.create_task(submit_order())
            await owns_root.wait()
            result = await close()
            receipt, created = await pending_fill
            assert created
        else:
            pending_close = asyncio.create_task(close())
            await owns_root.wait()
            with pytest.raises(HTTPException) as closed:
                await submit_order()
            assert closed.value.status_code == 404
            result = await pending_close
    assert result.outcome == "closed"
    with pytest.raises(HTTPException) as closed:
        await submit(factory, root, TREASURY_KEY, order, settings)
    assert closed.value.status_code == 404
    if first == "bond":
        assert (await snapshot(factory, root)) == (
            receipt.cash_after,
            [(receipt.face_after, receipt.total)],
            1,
        )
    else:
        assert await snapshot(factory, root) == (Decimal(10000), [], 0)


@pytest.mark.parametrize("same_key", [False, True])
async def test_bond_and_crypto_serialize_on_existing_cash_row(
    bond_book, engine, settings, clean_prices, same_key
):
    factory, (root, sibling, _), _ = bond_book
    await put_price(engine, "BTC", "100", datetime.now(UTC))
    async with factory.begin() as db:
        await db.execute(
            update(Account).where(Account.id == root.portfolio_id).values(cash=Decimal(102))
        )
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    before = await snapshot(factory, sibling)

    async def crypto():
        async with factory() as db:
            return await trading.execute(
                db,
                portfolio=root,
                order=trading.Order("BTC", "buy", "usd", Decimal(102)),
                expected_mid=Decimal(100),
                idempotency_key=order.idempotency_key if same_key else uuid4(),
                settings=settings,
            )

    async with asyncio.timeout(15):
        results = await asyncio.gather(
            submit(factory, root, TREASURY_KEY, order, settings),
            crypto(),
            return_exceptions=True,
        )
    assert sum(isinstance(result, tuple) for result in results) == 1
    refused = next(result for result in results if isinstance(result, TradeRefused))
    assert refused.code == ("idempotency_conflict" if same_key else "insufficient_cash")
    cash, holdings, trade_count = await snapshot(factory, root)
    assert cash >= 0 and len(holdings) == trade_count == 1
    assert await snapshot(factory, sibling) == before


async def test_bond_and_curated_stock_compete_on_shared_cash(
    bond_publisher, stock_trade_case, settings, monkeypatch
):
    factory, _, owner, _ = stock_trade_case
    root = await _funded_root(factory, owner, Decimal(102))
    await publish_fixture(bond_publisher, bond_packet(TREASURY_KEY))
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    stock = TradeIn.model_validate(
        {
            "symbol": "AAPL",
            "side": "buy",
            "quantity": "1",
            "expected_exec_price": "102",
            "idempotency_key": uuid4(),
        }
    )

    async def place_stock():
        async with factory() as db:
            return await stock_trading.execute(db, portfolio=root, order=stock, settings=settings)

    await _assert_single_funded_fill(
        factory, root, submit(factory, root, TREASURY_KEY, order, settings), place_stock()
    )


async def _funded_root(factory, owner, cash):
    async with factory.begin() as db:
        account = (
            await db.scalars(
                select(Account).where(Account.user_id == owner).order_by(Account.id).limit(1)
            )
        ).one()
        account.cash = cash
        return OwnedActivePortfolio(account.id, owner)


async def _assert_single_funded_fill(factory, root, bond, other):
    _, previous_holdings, previous_trade_count = await snapshot(factory, root)
    async with asyncio.timeout(15):
        results = await asyncio.gather(bond, other, return_exceptions=True)
    assert sum(isinstance(result, tuple) for result in results) == 1, results
    assert [r.code for r in results if isinstance(r, TradeRefused)] == ["insufficient_cash"], (
        results
    )
    cash, holdings, trade_count = await snapshot(factory, root)
    assert cash >= 0
    assert len(holdings) == len(previous_holdings) + 1
    assert trade_count == previous_trade_count + 1


async def test_bond_and_catalog_stock_compete_on_shared_cash(
    catalog_market, finance_0026, engine, monkeypatch
):
    market = catalog_market
    # Carry the fixture's active 0026 grants through the supported predecessor.
    await asyncio.to_thread(run_test_migration, "0031")
    await install_current_test_grants()
    await asyncio.to_thread(run_test_migration, "head")
    await install_current_test_grants()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    root = await _funded_root(factory, market["u"], Decimal(105))
    async with engine.begin() as conn:
        await conn.execute(text("ALTER SCHEMA public OWNER TO pg_database_owner"))
    migrator = create_async_engine(migration_url())
    try:
        await publish_fixture(async_sessionmaker(migrator), bond_packet(TREASURY_KEY))
    finally:
        await migrator.dispose()
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: BOND_TEST_NOW)
    cfg = market["settings"]
    _, order = await confirmed_request(factory, root, TREASURY_KEY, cfg)
    stock = CatalogConfirmIn.model_validate(
        {
            "listing_version": str(market["listing"]),
            "side": "buy",
            "quantity": "1",
            "expected_exec_price": "10.005",
            "idempotency_key": uuid4(),
        }
    )

    async def place_catalog():
        async with factory() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            return await stock_catalog_trading.execute(
                db, portfolio=root, catalog_id=market["catalog"], order=stock, settings=cfg
            )

    await _assert_single_funded_fill(
        factory, root, submit(factory, root, TREASURY_KEY, order, cfg), place_catalog()
    )


async def test_unique_key_race_rolls_back_other_portfolio_and_receipt(
    bond_book, settings, monkeypatch
):
    factory, (root, sibling, _), _ = bond_book
    key = uuid4()
    _, left = await confirmed_request(factory, root, TREASURY_KEY, settings, id_key=key)
    _, right = await confirmed_request(
        factory, sibling, CORPORATE_KEY, settings, face="2000", id_key=key
    )
    entered = asyncio.Barrier(2)
    book = bond_trading._book

    async def coordinated_book(*args):
        await entered.wait()
        return await book(*args)

    monkeypatch.setattr(bond_trading, "_book", coordinated_book)
    async with asyncio.timeout(15):
        results = await asyncio.gather(
            submit(factory, root, TREASURY_KEY, left, settings),
            submit(factory, sibling, CORPORATE_KEY, right, settings),
            return_exceptions=True,
        )
    assert sum(isinstance(result, tuple) for result in results) == 1, results
    assert [r.code for r in results if isinstance(r, TradeRefused)] == ["idempotency_conflict"], (
        results
    )
    original = next(result[0] for result in results if isinstance(result, tuple))
    unaffected = sibling if original.portfolio_id == str(root.portfolio_id) else root
    assert await snapshot(factory, unaffected) == (Decimal(10000), [], 0)


async def test_expiry_after_deferred_constraints_rolls_back_fill(bond_book, settings, monkeypatch):
    factory, (root, _, _), _ = bond_book
    draft, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    snapshots = iter((BOND_TEST_NOW, draft.valid_until))
    monkeypatch.setattr(bond_markets, "bond_clock", lambda: next(snapshots))
    with pytest.raises(TradeRefused) as refused:
        await submit(factory, root, TREASURY_KEY, order, settings, restricted=True)
    assert refused.value.code == "preview_expired"
    assert await snapshot(factory, root) == (Decimal(10000), [], 0)


async def test_unavailable_bond_and_unassociated_fill_leave_the_ledger_intact(bond_book, settings):
    factory, (root, _, _), _ = bond_book
    draft, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    with pytest.raises(TradeRefused) as refused:
        await submit(factory, root, "unlisted-bond", order, settings)
    assert refused.value.code == "bond_not_found"
    async with factory() as db:
        state = await bond_markets.load_bond_market_state(db, TREASURY_KEY, as_of=BOND_TEST_NOW)
        assert state is not None and state.decision == "open"
        with pytest.raises(TradeRefused) as incomplete:
            bond_trading._project(
                replace(state, version=None), root, order, Decimal(10000), Decimal(0), Decimal(0)
            )
        assert incomplete.value.code == "quote_unavailable"
    receipt, created = await submit(factory, root, TREASURY_KEY, order, settings)
    assert created and receipt.total == draft.total
    async with factory() as db:
        trade = await db.get(Trade, int(receipt.trade_id))
        issue = await db.scalar(select(BondIssue).where(BondIssue.issue_key == CORPORATE_KEY))
        assert trade is not None and issue is not None
        with pytest.raises(TradeRefused) as unmatched:
            await bond_trading._stored_receipt(db, trade, issue)
        assert unmatched.value.code == "receipt_unavailable"
    assert (await snapshot(factory, root))[2] == 1


async def test_unrelated_integrity_error_rolls_back_booked_effects(
    bond_book, settings, monkeypatch
):
    factory, (root, _, _), _ = bond_book
    _, order = await confirmed_request(factory, root, TREASURY_KEY, settings)
    book = bond_trading._book

    async def fail_after_book(*args):
        await book(*args)
        raise IntegrityError("isolated database failure", None, ValueError("unrelated constraint"))

    monkeypatch.setattr(bond_trading, "_book", fail_after_book)
    with pytest.raises(IntegrityError):
        await submit(factory, root, TREASURY_KEY, order, settings, restricted=True)
    assert await snapshot(factory, root) == (Decimal(10000), [], 0)


async def test_two_bond_cohorts_share_the_same_remaining_cash(bond_book, settings):
    factory, (root, _, _), _ = bond_book
    async with factory.begin() as db:
        await db.execute(
            update(Account).where(Account.id == root.portfolio_id).values(cash=Decimal(2000))
        )
    _, treasury = await confirmed_request(factory, root, TREASURY_KEY, settings)
    _, corporate = await confirmed_request(factory, root, CORPORATE_KEY, settings, face="2000")
    await _assert_single_funded_fill(
        factory,
        root,
        submit(factory, root, TREASURY_KEY, treasury, settings),
        submit(factory, root, CORPORATE_KEY, corporate, settings),
    )
