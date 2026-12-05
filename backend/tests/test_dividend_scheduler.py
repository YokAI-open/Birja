# ruff: noqa: F811
"""Real retained work discovery and restricted cash publication."""

import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.services.accounts import get_or_create_user
from app.services.corporate_actions import (
    derive_dividend_entitlements,
    latest_verified_entitlements,
)
from app.services.event_history import list_event_history
from app.services.portfolios import OwnedActivePortfolio
from app.tasks import dividends
from app.tasks.dividends import run_dividend_cycle
from app.tasks.scheduler import CycleResult
from app.tasks.stock_dividend_activation import DividendActivation
from tests.dividend_fixtures import (  # noqa: F401
    books,
    configured_posting,
    dividend_case,
    ownership,
    posting_settings,
    revise,
    scheduler,
    status_case,
    stock_trade_case,
    waiting,
)
from tests.helpers import unique_email
from tests.stock_action_fixtures import synthetic_corruption, synthetic_opening

__all__ = ["dividend_case"]


@pytest_asyncio.fixture
async def worker(dividend_case):
    factory, _ = dividend_case
    # dividend_case already installs the exact final restricted bootstrap.
    return lambda: scheduler(factory)


@pytest.fixture
def ready_session(monkeypatch):
    day = date(2026, 11, 1)
    monkeypatch.setattr(
        dividends,
        "read_activation",
        AsyncMock(return_value=DividendActivation("ready", "0029", day, day)),
    )

    @asynccontextmanager
    async def session():
        yield SimpleNamespace(connection=AsyncMock())

    return session


async def test_retained_due_target_credits_once(dividend_case, worker):
    factory, ids = dividend_case
    settings = await posting_settings(factory)
    first = await run_dividend_cycle(sessionmaker=worker, settings=settings)
    second = await run_dividend_cycle(sessionmaker=worker, settings=settings)
    assert first.accepted == second.accepted == 1
    cash, rows = await books(factory, ids["user_id"])
    assert cash == 101 and len(rows[0]) == 1


async def test_mismatched_runtime_policy_never_dispatches_the_due_payment(dividend_case, worker):
    factory, ids = dividend_case
    launch = (await posting_settings(factory)).stock_dividend_launch_date
    configured = configured_posting(launch + timedelta(days=1))
    result = await run_dividend_cycle(sessionmaker=worker, settings=configured)
    assert result == CycleResult("source_error")
    assert await books(factory, ids["user_id"]) == (100, [[], [], []])


@pytest.mark.parametrize("dividend_case", ["prelaunch", "future"], indirect=True)
async def test_cycle_skips_dates_outside_the_launch_payable_window(dividend_case, worker):
    factory, ids = dividend_case
    result = await run_dividend_cycle(sessionmaker=worker, settings=await posting_settings(factory))
    assert result == CycleResult("ok")
    assert await books(factory, ids["user_id"]) == (100, [[], [], []])


async def test_corrected_prelaunch_date_records_one_hold_for_the_original(dividend_case, worker):
    factory, ids = dividend_case
    settings = await posting_settings(factory)
    assert (await run_dividend_cycle(sessionmaker=worker, settings=settings)).accepted == 1
    original = (await books(factory, ids["user_id"]))[1][0]
    launch = settings.stock_dividend_launch_date
    assert launch is not None
    changed = await revise(factory, ids, payable_date=launch - timedelta(days=1))
    async with factory() as db:
        assert await latest_verified_entitlements(db, ids["event_id"])
    for _ in range(2):
        result = await run_dividend_cycle(sessionmaker=worker, settings=settings)
        assert result == CycleResult("ok", accepted=1)
    cash, rows = await books(factory, ids["user_id"])
    assert cash == 101 and rows[0] == original
    [decision] = rows[1]
    assert decision["outcome"] == "held_uncertain"
    assert decision["revision_fingerprint"] == changed["revision_fingerprint"]
    assert Decimal(decision["applied_delta"]) == 0


@pytest.mark.parametrize("applied", [False, True])
async def test_revised_paid_event_with_cutoff_outside_calendar(dividend_case, worker, applied):
    factory, ids = dividend_case
    settings = await posting_settings(factory)
    assert (await run_dividend_cycle(sessionmaker=worker, settings=settings)).accepted == 1
    original = (await books(factory, ids["user_id"]))[1][0]
    await revise(factory, ids, rate=".75")
    if applied:
        assert (await run_dividend_cycle(sessionmaker=worker, settings=settings)).accepted == 1
        previous = await books(factory, ids["user_id"])
        assert previous[0] == Decimal("101.5") and previous[1][1][0]["outcome"] == "applied"
    async with factory.begin() as db:
        await db.execute(
            text("""
            UPDATE stock_data_admissions
              SET calendar=jsonb_set(calendar,'{coverage_start}',to_jsonb(
                (SELECT ((normalized_terms->>'ex_date')::date + 1)::text
                 FROM stock_action_revisions WHERE id=stock_action_events.current_revision_id)))
             FROM stock_action_events
             WHERE product='calendar' AND stock_action_events.id=:event_id
            """),
            ids,
        )
    for _ in range(2):
        result = await run_dividend_cycle(sessionmaker=worker, settings=settings)
        assert result == CycleResult("ok", accepted=0 if applied else 1)
    if applied:
        assert await books(factory, ids["user_id"]) == previous
    else:
        cash, rows = await books(factory, ids["user_id"])
        assert cash == 101 and rows[0] == original
        [decision] = rows[1]
        assert decision["outcome"] == "held_uncertain"


@pytest.mark.parametrize("classification", ["uncertain", "cancelled"])
async def test_uncertain_paid_anchor_helper_empty_dedup_and_reconciliation(
    dividend_case, worker, classification
):
    factory, ids = dividend_case
    settings = await posting_settings(factory)
    cursor = dividends.DividendCursor()
    await run_dividend_cycle(sessionmaker=worker, settings=settings, cursor=cursor)
    original = (await books(factory, ids["user_id"]))[1][0]
    changed = await revise(factory, ids, classification=classification, eligible=False)
    async with factory() as db:
        assert not await latest_verified_entitlements(db, ids["event_id"])
    for _ in range(3):
        result = await run_dividend_cycle(sessionmaker=worker, settings=settings, cursor=cursor)
        assert result.accepted == 1
    cash, rows = await books(factory, ids["user_id"])
    assert cash == 101 and rows[0] == original and len(rows[1]) == 1
    assert rows[1][0]["outcome"] == "held_uncertain"
    async with factory() as db:
        page = await list_event_history(
            db, portfolio=OwnedActivePortfolio(ids["portfolio_id"], ids["user_id"])
        )
    assert page.items[0].kind == "dividend_correction"
    assert page.items[0].applied_delta == "0.00000000"
    assert page.items[0].desired_total is None
    corrected = await revise(factory, changed, rate=".75")
    # Existing audit reconciliation is required after a retained uncertain revision.
    async with factory.begin() as db:
        await db.execute(
            text(
                "INSERT INTO stock_action_resolutions(event_id,coin_id,expected_revision,"
                "admission_generation,epoch,decision,decision_key,evidence,evidence_hash,"
                "before_digest,after_digest,actor_ref,created_at) SELECT :event_id,:coin_id,"
                ":revision_id,4,3,'accept_corrected_supported_revision',:key,"
                "jsonb_build_object('format',1,'held_revision_ids',"
                "(SELECT jsonb_agg(r.id ORDER BY r.id) FROM stock_action_revisions r "
                "WHERE r.event_id=:event_id)),repeat('a',64),repeat('b',64),repeat('c',64),"
                "'synthetic-reviewed-operator',clock_timestamp()"
            ),
            {**corrected, "key": str(uuid4())},
        )
    for _ in range(2):
        await run_dividend_cycle(sessionmaker=worker, settings=settings, cursor=cursor)
    cash, rows = await books(factory, ids["user_id"])
    assert cash == Decimal("101.5") and rows[0] == original and len(rows[1]) == 2
    assert rows[1][1]["outcome"] == "applied"


async def test_uncertainty_before_anchor_publishes_nothing(dividend_case, worker):
    factory, ids = dividend_case
    await revise(factory, ids, classification="uncertain", eligible=False)
    for _ in range(2):
        result = await run_dividend_cycle(
            sessionmaker=worker,
            settings=await posting_settings(factory),
        )
        assert result.accepted == result.rejected == 0
    assert (await books(factory, ids["user_id"])) == (100, [[], [], []])


async def test_bounded_retained_keyset_reaches_later_owners_and_wraps(dividend_case, worker):
    factory, ids = dividend_case
    owners = []
    try:
        async with factory.begin() as db:
            cutoff = await db.scalar(
                text("SELECT cutoff FROM stock_dividend_entitlements WHERE id=:entitlement_id"),
                ids,
            )
            sequence = await db.scalar(
                text("SELECT max(sequence) FROM stock_ownership_movements WHERE coin_id=:coin_id"),
                ids,
            )
            for index in range(104):
                uid, _ = await get_or_create_user(db, unique_email())
                owners.append(uid)
                await synthetic_opening(
                    db,
                    ids["coin_id"],
                    uid,
                    cutoff - timedelta(days=1),
                    sequence=sequence + index + 1,
                )
        async with worker() as db, db.begin():
            snapshots = await derive_dividend_entitlements(db, ids["event_id"])
            assert len(snapshots) == 105 and all(row.eligible_quantity == 2 for row in snapshots)
        cursor = dividends.DividendCursor()
        counts = []
        for _ in range(4):
            result = await run_dividend_cycle(
                sessionmaker=worker,
                settings=await posting_settings(factory),
                cursor=cursor,
            )
            counts.append(result.accepted + result.rejected)
        assert counts == [50, 50, 5, 50]
        async with factory() as db:
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM stock_dividend_payments WHERE event_id=:event_id"),
                    ids,
                )
                == 105
            )
        assert (await books(factory, owners[-1]))[0] == 10001
        async with factory.begin() as db:
            await db.execute(
                text("UPDATE stock_action_state SET health='unknown' WHERE coin_id=:coin_id"), ids
            )
        mixed = await run_dividend_cycle(
            sessionmaker=worker,
            settings=await posting_settings(factory),
            cursor=cursor,
        )
        assert mixed.accepted + mixed.rejected == 100
        async with factory() as db:
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM stock_dividend_decisions WHERE event_id=:event_id"),
                    ids,
                )
                == 50
            )
    finally:
        if owners:
            async with factory.begin() as db:
                # Same guarded disposable-owner maintenance as dividend_case.
                assert await db.scalar(
                    text("SELECT current_database()='birja_test' AND current_user='birja_test'")
                )
                for table, trigger in (
                    ("stock_dividend_decisions", "stock_dividend_immutable"),
                    ("stock_dividend_payments", "stock_dividend_immutable"),
                    ("stock_dividend_entitlements", "portfolio_association_only"),
                    ("stock_ownership_movements", "stock_record_immutable"),
                ):
                    async with synthetic_corruption(db, table, trigger=trigger):
                        await db.execute(
                            text(f"DELETE FROM public.{table} WHERE user_id=ANY(:owners)"),  # noqa: S608 - fixed tuple
                            {"owners": owners},
                        )
                await db.execute(
                    text("DELETE FROM public.holdings WHERE user_id=ANY(:owners)"),
                    {"owners": owners},
                )
                # These owners were genuinely initialized through the grant
                # authority. Keep immutable root/journal/latch evidence until
                # the disposable database is removed; do not bypass its FKs.
                assert (
                    await db.scalar(
                        text(
                            "SELECT count(*) FROM portfolio_initializations "
                            "WHERE user_id=ANY(:owners)"
                        ),
                        {"owners": owners},
                    )
                ) == len(owners)


@pytest.mark.parametrize(
    "worker_settings",
    [
        SimpleNamespace(stock_actions_enabled=False, stock_dividend_posting_enabled=True),
        SimpleNamespace(stock_actions_enabled=True, stock_dividend_posting_enabled=False),
        SimpleNamespace(stock_actions_enabled=True),
    ],
)
async def test_disabled_cycle_never_opens_database(worker_settings):
    def forbidden():
        pytest.fail("disabled cycle must not open a database session")

    result = await run_dividend_cycle(sessionmaker=forbidden, settings=worker_settings)
    assert result == CycleResult("ok")


async def test_posting_off_preserves_due_entitlement_cash_and_history(dividend_case, worker):
    factory, ids = dividend_case
    portfolio = OwnedActivePortfolio(ids["portfolio_id"], ids["user_id"])
    async with factory() as db:
        entitlements = await latest_verified_entitlements(db, ids["event_id"])
        assert [
            (entitlement.id, entitlement.eligible_quantity) for entitlement in entitlements
        ] == [
            (ids["entitlement_id"], Decimal(2)),
        ]
        history_before = await list_event_history(db, portfolio=portfolio)
    books_before = await books(factory, ids["user_id"])
    assert books_before == (Decimal(100), [[], [], []])

    result = await run_dividend_cycle(
        sessionmaker=worker,
        settings=SimpleNamespace(stock_actions_enabled=True, stock_dividend_posting_enabled=False),
    )

    assert await books(factory, ids["user_id"]) == books_before
    async with factory() as db:
        assert await list_event_history(db, portfolio=portfolio) == history_before
        assert await latest_verified_entitlements(db, ids["event_id"]) == entitlements
    assert result == CycleResult("ok")


async def test_revoked_rights_refuse_each_candidate_without_publication(dividend_case, worker):
    factory, ids = dividend_case
    async with factory.begin() as db:
        await db.execute(text("UPDATE stock_data_admissions SET state='denied'"))
    result = await run_dividend_cycle(
        sessionmaker=worker,
        settings=await posting_settings(factory),
    )
    assert result.rejected == 1 and result.accepted == 0
    assert (await books(factory, ids["user_id"])) == (100, [[], [], []])


async def test_timeout_includes_discovery_and_cancels_cleanup(monkeypatch, ready_session):
    closed = asyncio.Event()

    async def blocked(*args):
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    monkeypatch.setattr(dividends, "_page", blocked)
    monkeypatch.setattr(dividends, "CYCLE_SECONDS", 0.01)
    result = await run_dividend_cycle(
        sessionmaker=ready_session,
        settings=configured_posting(date(2026, 11, 1)),
    )
    assert result.status == "source_error" and closed.is_set()


async def test_external_cancellation_propagates_after_cleanup(monkeypatch, ready_session):
    started, closed = asyncio.Event(), asyncio.Event()

    async def blocked(*args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    monkeypatch.setattr(dividends, "_page", blocked)
    task = asyncio.create_task(
        run_dividend_cycle(
            sessionmaker=ready_session,
            settings=configured_posting(date(2026, 11, 1)),
        )
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()


async def test_bounded_cycle_cancels_actual_financial_account_wait(
    dividend_case, worker, monkeypatch
):
    factory, ids = dividend_case
    seen = []
    started = asyncio.Event()

    @asynccontextmanager
    async def observed():
        async with worker() as db:
            seen.append(db.info["pid"])
            if len(seen) == 2:
                started.set()
            yield db

    monkeypatch.setattr(dividends, "CYCLE_SECONDS", 1)
    async with factory.begin() as blocker:
        await blocker.execute(text("SELECT FROM accounts WHERE user_id=:user_id FOR UPDATE"), ids)
        task = asyncio.create_task(
            run_dividend_cycle(
                sessionmaker=observed,
                settings=await posting_settings(factory),
            )
        )
        await asyncio.wait_for(started.wait(), timeout=2)
        await waiting(factory, seen[-1], task)
        result = await task
    assert result.status == "source_error"
    assert (await books(factory, ids["user_id"])) == (100, [[], [], []])


async def test_duplicate_unaffordable_target_later_funded_once(dividend_case, worker):
    factory, ids = dividend_case
    settings = await posting_settings(factory)
    await run_dividend_cycle(sessionmaker=worker, settings=settings)
    await revise(factory, ids, rate=".1")
    async with factory.begin() as db:
        await db.execute(text("UPDATE accounts SET cash=.79 WHERE user_id=:user_id"), ids)
    for _ in range(2):
        result = await run_dividend_cycle(sessionmaker=worker, settings=settings)
        assert result.accepted == 1
    cash, rows = await books(factory, ids["user_id"])
    assert cash == Decimal(".79") and len(rows[1]) == 1
    assert rows[1][0]["outcome"] == "held_unaffordable"
    async with factory.begin() as db:
        await db.execute(text("UPDATE accounts SET cash=.80 WHERE user_id=:user_id"), ids)
    for _ in range(2):
        await run_dividend_cycle(sessionmaker=worker, settings=settings)
    cash, rows = await books(factory, ids["user_id"])
    assert cash == 0 and len(rows[1]) == 2
    assert rows[1][1]["outcome"] == "applied"


async def test_retained_entitlement_discovered_after_actual_sale(dividend_case, worker, settings):
    from tests.test_stock_trading_concurrency import stock_request
    from tests.test_stock_trading_service import trade_order

    factory, ids = dividend_case
    receipt, created = await stock_request(
        factory,
        ids["user_id"],
        settings,
        trade_order(side="sell", quantity="2", expected_exec_price="100"),
    )
    assert created and receipt.held_after == 0
    before = (await books(factory, ids["user_id"]))[0]
    result = await run_dividend_cycle(
        sessionmaker=worker,
        settings=await posting_settings(factory),
    )
    cash, rows = await books(factory, ids["user_id"])
    assert result.accepted == 1 and cash == before + 1
    assert rows[0][0]["eligible_quantity"] == 2
