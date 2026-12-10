"""Contractual bond cash on a real role-separated ledger and its logical clone."""

import asyncio
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import SchedulerSettings
from app.db.portfolio_bootstrap import (
    ACL_0031_SHA256,
    ACL_SQL,
    CATALOGUE_0023_SQL,
    CATALOGUE_0031_SHA256,
    DEFAULT_ACL_0023_SHA256,
    DEFAULT_ACL_0023_SQL,
)
from app.db.schema_contract import require_schema
from app.models.bond import BondIssue
from app.models.bond_payment import BondContractHead, BondContractReview, BondPaymentReceipt
from app.models.trade import Holding
from app.models.user import Account
from app.schemas.bond_trades import BondTradeRequest
from app.services import bond_trading
from app.services.bond_authority import NEW_YORK
from app.services.bond_markets import load_bond_market_state
from app.services.bond_qualification import BondRefused
from app.services.portfolios import OwnedActivePortfolio
from app.services.trade_math import TradeRefused
from app.tasks import bond_payments as payments
from app.tasks import portfolio_daily_values as daily
from app.tasks import scheduler, stock_scheduler
from app.tasks.bond_publish import publish_bond_contract, publish_bond_input
from tests.bond_payment_fixtures import (
    controlled_bond,
    controlled_quote,
    fill_bond,
    renew_contract,
    reviewed_packet,
)
from tests.guard import dividend_replay_stack, ensure_test_stack
from tests.portfolio_fixtures import PortfolioWorld, seed_portfolio_world
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database

_APPLY = text("""
    SELECT disposition, receipt_id, kind, amount, effective_on, recorded_at
    FROM public.apply_bond_payments(:issue, :portfolio)
""")
_APP_NAME = "birja_bond_payment_test"
_TEST_COMPOSE = Path(__file__).resolve().parents[2] / "docker-compose.test.yml"


@dataclass(frozen=True)
class SettlementBook:
    admin: AsyncEngine
    scheduler: AsyncEngine
    world: PortfolioWorld
    treasury: payments.BondPaymentKey
    corporate: payments.BondPaymentKey
    treasury_cash: Decimal
    corporate_cash: Decimal
    corporate_basis: Decimal


@pytest.fixture
async def bond_book(scratch_database, settings):
    admin, migrator = scratch_database
    await run_migration(migrator, "0031")
    await authorize_dev(admin, "0031")
    async with migrator.begin() as conn:
        world = await seed_portfolio_world(conn)
        now = await conn.scalar(text("SELECT clock_timestamp()"))
    assert now is not None
    treasury = controlled_bond("treasury", now)
    corporate = controlled_bond("corporate", now, mature=True)
    operator = async_sessionmaker(migrator, expire_on_commit=False)
    trading = async_sessionmaker(admin, expire_on_commit=False)
    for bond in (treasury, corporate):
        async with operator.begin() as db:
            admission = await publish_bond_input(
                db,
                controlled_quote(bond.entry_contract, bond.buy_at),
                contract=bond.entry_contract,
                clock=lambda buy_at=bond.buy_at: buy_at,
            )
            assert admission.version_id is not None

    seller = OwnedActivePortfolio(world.first, world.owner)
    zero_at_cutoff = OwnedActivePortfolio(world.single, world.single_owner)
    buyer = OwnedActivePortfolio(world.sibling, world.owner)
    await fill_bond(trading, seller, treasury.issue_key, settings, treasury.buy_at, face="100")
    for side in ("buy", "sell"):
        await fill_bond(
            trading,
            zero_at_cutoff,
            treasury.issue_key,
            settings,
            treasury.buy_at,
            face="100",
            side=side,
        )
    purchase = await fill_bond(
        trading, buyer, corporate.issue_key, settings, corporate.buy_at, face="2000"
    )
    first = treasury.schedule.obligations[0]
    blocked_time = datetime.combine(
        first.cutoff_at.astimezone(NEW_YORK).date(), time(11), NEW_YORK
    ).astimezone(UTC)
    blocked_contract = renew_contract(treasury.entry_contract, blocked_time)
    async with operator.begin() as db:
        blocked = await publish_bond_input(
            db,
            controlled_quote(blocked_contract, blocked_time),
            contract=blocked_contract,
            clock=lambda: blocked_time,
        )
        assert blocked.refusal == "entitlement_window" and blocked.version_id is None
    sale_time = datetime.combine(first.due_on, time(11), NEW_YORK).astimezone(UTC)
    assert first.cutoff_at < first.payable_at <= sale_time < now
    sale_contract = renew_contract(treasury.entry_contract, sale_time)
    async with operator.begin() as db:
        admitted = await publish_bond_input(
            db,
            controlled_quote(sale_contract, sale_time),
            contract=sale_contract,
            clock=lambda: sale_time,
        )
        assert admitted.version_id is not None
    sale = await fill_bond(
        trading, seller, treasury.issue_key, settings, sale_time, face="100", side="sell"
    )
    assert sale.face_after == 0
    for bond in (treasury, corporate):
        async with operator.begin() as db:
            review = await publish_bond_contract(db, bond.current_contract, clock=lambda: now)
            assert review.changed and not review.held
        async with trading() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            market = await load_bond_market_state(db, bond.issue_key, as_of=now)
            assert market is not None and market.qualification.price is None

    async with admin.begin() as conn:
        issues = dict(
            (await conn.execute(select(BondIssue.issue_key, BondIssue.id))).tuples().all()
        )
        scheduler_password = secrets.token_hex(32)
        grant = await conn.scalar(
            text("SELECT format('ALTER ROLE birja_scheduler LOGIN PASSWORD %L', CAST(:p AS text))"),
            {"p": scheduler_password},
        )
        await conn.exec_driver_sql(grant)
        basis = await conn.scalar(
            select(Holding.cost_basis)
            .join(BondIssue, BondIssue.coin_id == Holding.coin_id)
            .where(
                Holding.portfolio_id == world.sibling, BondIssue.issue_key == corporate.issue_key
            )
        )
        assert basis == purchase.total and basis > 0
    scheduler = create_async_engine(
        admin.url.set(username="birja_scheduler", password=scheduler_password),
        connect_args={"server_settings": {"application_name": _APP_NAME}},
        poolclass=NullPool,
    )
    try:
        async with scheduler.connect() as conn:
            assert await conn.scalar(text("SELECT session_user")) == "birja_scheduler"
            assert await require_schema(conn, consumer="bond_payment") == "0031"
        yield SettlementBook(
            admin,
            scheduler,
            world,
            payments.BondPaymentKey(first.due_on, issues[treasury.issue_key], world.first),
            payments.BondPaymentKey(
                corporate.schedule.obligations[0].due_on, issues[corporate.issue_key], world.sibling
            ),
            sale.cash_after,
            purchase.cash_after,
            basis,
        )
    finally:
        await scheduler.dispose()


@pytest.fixture
async def restore_database(bond_book):
    source = bond_book.admin
    coordinator = create_async_engine(
        source.url.set(database="birja_test"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    name = f"bond_payment_restore_{uuid4().hex}_test"
    clone = create_async_engine(source.url.set(database=name), poolclass=NullPool)
    try:
        async with coordinator.connect() as conn:
            assert await conn.scalar(
                text("""
                SELECT current_database()='birja_test' AND session_user='birja_test' AND rolsuper
                FROM pg_roles WHERE rolname=session_user
                """)
            )
            await conn.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE template0')
        try:
            yield clone
        finally:
            await clone.dispose()
            async with coordinator.connect() as conn:
                await conn.exec_driver_sql(f'DROP DATABASE "{name}"')
    finally:
        await coordinator.dispose()


async def _apply(conn: AsyncConnection, target: payments.BondPaymentKey) -> list[tuple]:
    result = await conn.execute(
        _APPLY, {"issue": target.issue_id, "portfolio": target.portfolio_id}
    )
    return [tuple(row) for row in result]


async def _commit_payment(engine: AsyncEngine, target: payments.BondPaymentKey) -> list[tuple]:
    async with engine.begin() as conn:
        return await _apply(conn, target)


async def _snapshot(engine: AsyncEngine) -> tuple:
    async with engine.connect() as conn:
        accounts = (
            await conn.execute(
                select(Account.id, Account.cash, Account.closed_at).order_by(Account.id)
            )
        ).all()
        positions = (
            await conn.execute(
                select(
                    Holding.portfolio_id, Holding.coin_id, Holding.quantity, Holding.cost_basis
                ).order_by(Holding.portfolio_id, Holding.coin_id)
            )
        ).all()
        receipts = (
            await conn.execute(select(BondPaymentReceipt.__table__).order_by(BondPaymentReceipt.id))
        ).all()
    return accounts, positions, receipts


async def _docker(*args: str, data: bytes | None = None) -> bytes:
    child = await asyncio.create_subprocess_exec(
        "/usr/bin/docker",
        *args,
        stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(30):
            output, error = await child.communicate(data)
    except TimeoutError:
        child.kill()
        await child.wait()
        raise
    assert child.returncode == 0, error.decode()
    return output


def _owned_restore_stack() -> tuple[Path, str]:
    ensure_test_stack(os.environ["DATABASE_URL"], os.environ["REDIS_URL"])
    return dividend_replay_stack() or (_TEST_COMPOSE, "birja-test")


async def _logical_restore(source: AsyncEngine, target: AsyncEngine) -> None:
    manifest, project = await asyncio.to_thread(_owned_restore_stack)
    container = (
        (await _docker("compose", "-f", str(manifest), "-p", project, "ps", "-q", "postgres"))
        .decode()
        .strip()
    )
    assert re.fullmatch(r"[a-f0-9]{12,64}", container)
    metadata = (
        await _docker(
            "inspect",
            "--format",
            "{{json .Config.Labels}} {{json .NetworkSettings.Ports}}",
            container,
        )
    ).decode()
    labels_json, offset = json.JSONDecoder().raw_decode(metadata)
    ports = json.loads(metadata[offset:])
    assert labels_json["com.docker.compose.project"] == project
    assert labels_json["com.docker.compose.service"] == "postgres"
    assert labels_json["com.docker.compose.project.config_files"] == str(manifest)
    assert source.url.port == target.url.port
    assert ports["5432/tcp"] == [{"HostIp": "127.0.0.1", "HostPort": str(source.url.port)}]
    databases = (source.url.database, target.url.database)
    assert databases[0] != databases[1]
    assert re.fullmatch(r"daily_values_[a-f0-9]{32}_test", str(databases[0]))
    assert re.fullmatch(r"bond_payment_restore_[a-f0-9]{32}_test", str(databases[1]))
    archive = await _docker(
        "exec", container, "pg_dump", "-U", "birja_test", "-Fc", "-d", str(databases[0])
    )
    assert archive.startswith(b"PGDMP")
    await _docker(
        "exec",
        "-i",
        container,
        "pg_restore",
        "-U",
        "birja_test",
        "--exit-on-error",
        "--single-transaction",
        "-d",
        str(databases[1]),
        data=archive,
    )


async def test_exact_payments_rollback_two_workers_and_restore(bond_book, restore_database):
    book = bond_book
    original = await _snapshot(book.admin)
    cursor = payments.BondPaymentCursor()
    treasury_outcome = await payments.run_bond_payment_cycle(book.scheduler, cursor, page_size=1)
    assert treasury_outcome == payments.BondPaymentProgress("ok", attempted=1, posted=1)
    assert cursor.after == book.treasury
    treasury_rows = await _commit_payment(book.scheduler, book.treasury)
    assert [row[:1] + row[2:4] for row in treasury_rows] == [
        ("replayed", "coupon", Decimal("2.44"))
    ]
    after_treasury = await _snapshot(book.admin)

    async with book.scheduler.connect() as conn:
        staged = await _apply(conn, book.corporate)
        assert [row[:1] + row[2:4] for row in staged] == [
            ("posted", "coupon", Decimal("41.50")),
            ("posted", "principal", Decimal("2000.00")),
        ]
        await conn.rollback()
    assert await _snapshot(book.admin) == after_treasury

    lost_receipt = []

    async def lose_response_after_commit():
        lost_receipt.extend(await _commit_payment(book.scheduler, book.corporate))
        raise ConnectionError("synthetic response lost after commit")

    received, disconnected = await asyncio.gather(
        _commit_payment(book.scheduler, book.corporate),
        lose_response_after_commit(),
        return_exceptions=True,
    )
    assert isinstance(disconnected, ConnectionError) and isinstance(received, list)
    posted, replayed = sorted((received, lost_receipt), key=lambda group: group[0][0])
    assert [row[0] for row in posted] == ["posted", "posted"]
    assert [row[0] for row in replayed] == ["replayed", "replayed"]
    assert [row[1:] for row in posted] == [row[1:] for row in replayed]
    assert posted[0][4:] == posted[1][4:] and posted[0][4] == book.corporate.due_on
    assert await _commit_payment(book.scheduler, book.corporate) == replayed

    final = await _snapshot(book.admin)
    before_cash = {row.id: row.cash for row in original[0]}
    after_cash = {row.id: row.cash for row in final[0]}
    assert after_cash == {
        **before_cash,
        book.world.first: book.treasury_cash + Decimal("2.44"),
        book.world.sibling: book.corporate_cash + Decimal("2041.50"),
    }
    principal = next(row for row in final[2] if row.kind == "principal")
    assert (principal.face_before, principal.face_after) == (2000, 0)
    assert (principal.basis_before, principal.basis_after) == (book.corporate_basis, 0)
    assert len(final[2]) == 3

    clone = restore_database
    await _logical_restore(book.admin, clone)
    clone_role = create_async_engine(
        book.scheduler.url.set(database=clone.url.database), poolclass=NullPool
    )
    try:
        async with clone_role.connect() as conn:
            assert await conn.scalar(text("SELECT session_user")) == "birja_scheduler"
            assert await conn.scalar(text(CATALOGUE_0023_SQL)) == CATALOGUE_0031_SHA256
            assert await conn.scalar(text(ACL_SQL)) == ACL_0031_SHA256
            assert await conn.scalar(text(DEFAULT_ACL_0023_SQL)) == DEFAULT_ACL_0023_SHA256
            assert await require_schema(conn, consumer="bond_payment") == "0031"
        assert await _snapshot(clone) == final
        assert await _commit_payment(clone_role, book.treasury) == treasury_rows
        assert await _commit_payment(clone_role, book.corporate) == replayed
        assert await _snapshot(clone) == final
    finally:
        await clone_role.dispose()


async def test_verified_early_termination_holds_trade_and_due_coupon(
    bond_book, scratch_database, settings, monkeypatch
):
    book = bond_book
    _, migrator = scratch_database
    writer = async_sessionmaker(migrator, expire_on_commit=False)
    async with writer() as db:
        head = await db.get(BondContractHead, book.treasury.issue_id)
        assert head is not None and head.hold_review_id is None
        original_review_id = head.review_id
        original = await db.get(BondContractReview, original_review_id)
        issue = await db.get(BondIssue, book.treasury.issue_id)
        assert original is not None and issue is not None
        now = await db.scalar(text("SELECT clock_timestamp()"))
        issue_key = issue.issue_key
        payload = original.payload
    payload["terms"]["review"].update(outstanding=False, reviewed_at=now.isoformat())
    checked = reviewed_packet(payload)
    invalid = checked.model_dump(mode="json")
    invalid["banking_calendar"]["kind"] = "new_york_banking"
    async with writer.begin() as db:
        with pytest.raises(BondRefused, match="payment_calendar_mismatch"):
            await publish_bond_contract(db, reviewed_packet(invalid), clock=lambda: now)
        head = await db.get(BondContractHead, book.treasury.issue_id)
        assert head is not None and head.hold_review_id is None
    before = await _snapshot(book.admin)
    async with writer.begin() as db:
        result = await publish_bond_contract(db, checked, clock=lambda: now)
        assert result.changed and result.held
    async with writer() as db:
        held = await db.get(BondContractHead, book.treasury.issue_id)
        evidence = await db.get(BondContractReview, result.review_id)
        assert held is not None and evidence is not None
        assert held.review_id == original_review_id and held.hold_review_id == evidence.id
        assert held.hold_reason == "contract_not_outstanding"
        assert evidence.payload == checked.model_dump(mode="json")
    monkeypatch.setattr("app.services.bond_markets.bond_clock", lambda: now)
    async with async_sessionmaker(book.admin).begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_app"))
        with pytest.raises(TradeRefused) as refused:
            await bond_trading.preview(
                db,
                portfolio=OwnedActivePortfolio(book.world.first, book.world.owner),
                issue_key=issue_key,
                order=BondTradeRequest.model_validate({"side": "buy", "face": "100"}),
                settings=settings,
            )
        assert refused.value.code == "contract_review_hold"
    assert await _commit_payment(book.scheduler, book.treasury) == [
        ("no_effect", None, None, None, None, None)
    ]
    assert await _snapshot(book.admin) == before
    paid = await _commit_payment(book.scheduler, book.corporate)
    assert [(row[0], row[2], row[3]) for row in paid] == [
        ("posted", "coupon", Decimal("41.50")),
        ("posted", "principal", Decimal("2000.00")),
    ]


async def test_real_resisted_group_does_not_starve_next_and_restarts_from_pending(bond_book):
    book = bond_book
    cursor = payments.BondPaymentCursor()
    async with book.admin.begin() as conn:
        await conn.execute(
            text("SELECT id FROM public.accounts WHERE id=:p FOR UPDATE"), {"p": book.world.first}
        )
        timed_out = await payments.run_bond_payment_cycle(book.scheduler, cursor, page_size=1)
        assert timed_out == payments.BondPaymentProgress("ok", attempted=1, retried=1)
        assert cursor.after == book.treasury
        following = await payments.run_bond_payment_cycle(book.scheduler, cursor, page_size=1)
        assert following == payments.BondPaymentProgress("ok", attempted=1, posted=2)
        assert cursor.after == book.corporate
        held_cash = await conn.scalar(select(Account.cash).where(Account.id == book.world.first))
        assert held_cash == book.treasury_cash
    restarted = await payments.run_bond_payment_cycle(book.scheduler, payments.BondPaymentCursor())
    assert restarted == payments.BondPaymentProgress("ok", attempted=1, posted=1)
    async with book.admin.begin() as conn:
        await conn.execute(text("UPDATE public.alembic_version SET version_num='0033'"))
    assert await payments.run_bond_payment_cycle(
        book.scheduler, payments.BondPaymentCursor()
    ) == payments.BondPaymentProgress("unavailable")


async def _wait_for_scheduler_lock(engine: AsyncEngine) -> None:
    async with asyncio.timeout(1), engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        while not await conn.scalar(  # noqa: ASYNC110 - PostgreSQL exposes the lock as data
            text("""
                SELECT EXISTS(SELECT FROM pg_stat_activity
                    WHERE datname=current_database() AND application_name=:app
                    AND wait_event_type='Lock')
            """),
            {"app": _APP_NAME},
        ):
            await asyncio.sleep(0.01)


async def test_close_wins_between_worklist_and_locked_application(bond_book):
    book = bond_book
    async with book.admin.connect() as conn:
        await conn.execute(text("SET LOCAL ROLE birja_app"))
        closed = await conn.scalar(
            text("""
                SELECT outcome FROM public.close_portfolio(
                    :owner,:portfolio,:key,'Strategy B','freeze_at_closure_v1')
            """),
            {"owner": book.world.owner, "portfolio": book.world.sibling, "key": uuid4()},
        )
        assert closed == "closed"
        # Candidate discovery sees the committed active row. The settlement worker
        # must acquire its lock and recheck after the closure commits.
        candidates = await payments._candidate_page(book.scheduler, None, 100)
        assert book.corporate in candidates
        async with asyncio.TaskGroup() as task_group:
            worker = task_group.create_task(_commit_payment(book.scheduler, book.corporate))
            await _wait_for_scheduler_lock(book.admin)
            await conn.commit()
        assert [row[0] for row in worker.result()] == ["no_effect"]
    snapshot = await _snapshot(book.admin)
    frozen = next(row for row in snapshot[0] if row.id == book.world.sibling)
    assert frozen.cash == book.corporate_cash and frozen.closed_at is not None
    assert not snapshot[2]
    progress = await payments.run_bond_payment_cycle(book.scheduler, payments.BondPaymentCursor())
    assert progress == payments.BondPaymentProgress("ok", attempted=1, posted=1)
    after = await _snapshot(book.admin)
    assert frozen in after[0] and after[1] == snapshot[1]
    assert [row.portfolio_id for row in after[2]] == [book.world.first]


async def test_scheduler_entry_settles_before_daily_even_when_prices_fail(bond_book, monkeypatch):
    settings = SchedulerSettings(
        database_url=bond_book.scheduler.url.render_as_string(hide_password=False),
        price_source="fake",
        stock_data_enabled=True,
        alpaca_api_key="synthetic-key",
        alpaca_secret_key="synthetic-secret",
        portfolio_daily_capture_enabled=True,
    )
    calls = []

    async def price_failed(**_):
        calls.append("price")
        return scheduler.CycleResult("source_error")

    async def stock_failed(**_):
        calls.append("stock")
        return scheduler.CycleResult("source_error")

    async def stock_allowed(_):
        return True

    async def capture(**kwargs):
        async with kwargs["sessionmaker"]() as db:
            assert await db.scalar(text("SELECT session_user")) == "birja_scheduler"
            receipts = (await db.execute(select(BondPaymentReceipt.amount))).scalars().all()
            assert sorted(receipts) == [Decimal("2.44"), Decimal("41.50"), Decimal("2000.00")]
        calls.append("daily")
        return scheduler.CycleResult("ok", accepted=1)

    async def once(*, cycle, interval, stop, heartbeat=scheduler.HEARTBEAT_PATH):
        if cycle.__name__ in {"cycle", "stock_cycle"}:
            assert (await cycle()).status == "source_error"
        elif cycle.__name__ == "settlement_cycle":
            assert heartbeat is None
            assert await cycle() == scheduler.CycleResult("ok", accepted=4)

    monkeypatch.setattr(scheduler, "get_scheduler_settings", lambda: settings)
    monkeypatch.setattr(scheduler, "run_cycle", price_failed)
    monkeypatch.setattr(scheduler, "personal_stock_collection_allowed", stock_allowed)
    monkeypatch.setattr(stock_scheduler, "run_stock_cycle", stock_failed)
    monkeypatch.setattr(daily, "run_portfolio_daily_capture", capture)
    monkeypatch.setattr(scheduler, "run", once)
    await scheduler.amain(asyncio.Event())
    assert calls == ["price", "stock", "daily"]
