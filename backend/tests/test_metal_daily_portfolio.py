"""Daily metal values from the actual restricted scheduler and owned read path."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import SchedulerSettings
from app.services import portfolio_daily_values as daily
from app.tasks.portfolio_daily_values import DailyValueCursor, run_portfolio_daily_capture
from tests.test_metal_event_history import _role_engine
from tests.test_metal_valuation import VALUED, review
from tests.test_metal_valuation import metal_book as metal_book
from tests.test_portfolio_daily_schema import scratch_database as scratch_database


async def captured(migrator, portfolio_id):
    async with migrator.connect() as conn:
        return (
            await conn.execute(
                text("""
                    SELECT v.utc_day, v.captured_at, v.total_value, v.valuation_complete,
                        c.symbol, m.quantity, m.cost_basis, m.current_value, m.unrealized_pl,
                        m.unrealized_pl_percent, m.allocation_percent, m.observation_id,
                        m.valuation_review_revision, m.unavailable_reason
                    FROM portfolio_daily_values v
                    LEFT JOIN portfolio_daily_metal_values m ON m.daily_value_id=v.id
                    LEFT JOIN coins c ON c.id=m.coin_id
                    WHERE v.portfolio_id=:portfolio
                    ORDER BY v.utc_day, c.sort_order, c.id
                """),
                {"portfolio": portfolio_id},
            )
        ).all()


async def record(admin, owner, portfolio, *, clock=lambda: VALUED):
    async with async_sessionmaker(admin).begin() as db:
        await db.execute(text("SET LOCAL ROLE birja_scheduler"))
        return await daily.capture_portfolio_daily_value(
            db,
            owner_id=owner,
            portfolio_id=portfolio,
            expected_day=VALUED.date(),
            settings=SchedulerSettings(),
            clock=clock,
        )


@pytest.mark.parametrize("missing_silver", [False, True])
async def test_scheduler_records_exact_owned_values_and_preserves_first_capture(
    metal_book, missing_silver
):
    admin, migrator, world, coins = metal_book
    async with migrator.begin() as conn:
        if missing_silver:
            await conn.execute(
                text("UPDATE coins SET is_active=false WHERE id=:id"), {"id": coins["XAG"]}
            )

    engine = _role_engine(admin, "birja_scheduler")
    try:
        result = await run_portfolio_daily_capture(
            sessionmaker=async_sessionmaker(engine),
            settings=SchedulerSettings(),
            cursor=DailyValueCursor(),
            clock=lambda: VALUED,
        )
    finally:
        await engine.dispose()
    assert result.status == "ok" and result.rejected == 0
    saved = await captured(migrator, world.first)
    assert [row.symbol for row in saved] == ["XAU", "XAG", "XPT"]
    assert {row.total_value for row in saved} == {None if missing_silver else Decimal("10000.23")}
    assert {row.valuation_complete for row in saved} == {not missing_silver}
    assert {row.captured_at for row in saved} == {VALUED}
    assert [row.quantity for row in saved] == [Decimal("0.001")] * 3
    assert [row.cost_basis for row in saved] == [Decimal("3.83"), Decimal("0.05"), Decimal("1.39")]
    assert [row.current_value for row in saved] == [
        Decimal("3.90"),
        None if missing_silver else Decimal("0.05"),
        Decimal("1.45"),
    ]
    assert [row.unrealized_pl for row in saved] == [
        Decimal("0.07"),
        None if missing_silver else Decimal("0.00"),
        Decimal("0.06"),
    ]
    assert [row.unrealized_pl_percent for row in saved] == [
        Decimal("1.83"),
        None if missing_silver else Decimal("2.50"),
        Decimal("4.32"),
    ]
    assert [row.allocation_percent for row in saved] == (
        [None] * 3 if missing_silver else [Decimal("0.04"), Decimal("0.00"), Decimal("0.01")]
    )
    assert [row.unavailable_reason for row in saved] == [
        None,
        "price_missing" if missing_silver else None,
        None,
    ]
    assert saved[0].observation_id > 0 and saved[0].valuation_review_revision == 1
    sibling = await captured(migrator, world.sibling)
    assert len(sibling) == 1 and sibling[0].symbol is None
    async with async_sessionmaker(migrator).begin() as db:
        db.add(review(2, reviewed_at=VALUED, withdrawn=True))
    assert not await record(admin, world.foreign_owner, world.first)
    assert not await record(admin, world.owner, world.closed)
    assert not await record(admin, world.owner, world.first)
    assert await captured(migrator, world.first) == saved
    assert await captured(migrator, world.sibling) == sibling


async def test_first_capture_is_atomic_and_retries_do_not_replace_it(metal_book, monkeypatch):
    admin, migrator, world, _ = metal_book
    load = daily.load_daily_portfolio_snapshot

    async def inconsistent_amount(db, **kwargs):
        snapshot = await load(db, **kwargs)
        first, *others = snapshot.metal_holdings
        return replace(
            snapshot,
            metal_holdings=(replace(first, current_value=Decimal("4.00")), *others),
        )

    with monkeypatch.context() as patch:
        patch.setattr(daily, "load_daily_portfolio_snapshot", inconsistent_amount)
        with pytest.raises(IntegrityError, match="daily metal amount mismatch"):
            await record(admin, world.owner, world.first)
    assert await captured(migrator, world.first) == []

    results = await asyncio.wait_for(
        asyncio.gather(*(record(admin, world.owner, world.first) for _ in range(2))),
        timeout=10,
    )
    assert sorted(results) == [False, True]
    assert len(await captured(migrator, world.first)) == 3


async def test_effective_review_deadline_is_rechecked_before_append(metal_book):
    admin, migrator, world, _ = metal_book
    deadline = VALUED + timedelta(seconds=1)
    async with async_sessionmaker(migrator).begin() as db:
        db.add(review(2, reviewed_at=VALUED, deadline=deadline))

    times = iter((VALUED, VALUED, VALUED, VALUED, deadline))
    assert not await record(admin, world.owner, world.first, clock=lambda: next(times))
    assert await captured(migrator, world.first) == []
    assert await record(admin, world.owner, world.first, clock=lambda: deadline)
    rows = await captured(migrator, world.first)
    assert len(rows) == 3
    assert {row.unavailable_reason for row in rows} == {"review_unavailable"}
    assert {row.total_value for row in rows} == {None}
