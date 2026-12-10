"""Verify daily capture and ordinary metal orders against terminal portfolio closure."""

import asyncio
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import SchedulerSettings
from app.db.metal_bootstrap import enroll_metal_roster
from app.services import metal_markets, metal_trading, portfolio_daily_values
from app.services.portfolios import OwnedActivePortfolio
from tests.test_metal_daily_portfolio import captured, record
from tests.test_metal_event_history import _retained, _role_engine
from tests.test_metal_markets_api import _publish
from tests.test_metal_scheduler import ControlledClock, MetalDatastores
from tests.test_metal_valuation import VALUED
from tests.test_portfolio_closure_api import CSRF, authority, closure_api, create, delete, intent
from tests.test_portfolio_closure_events import blocked
from tests.test_portfolio_closure_races import finish
from tests.test_portfolio_strategy_lifecycle import ledger

__all__ = ["authority", "closure_api"]

DAILY = "/api/v2/portfolios/value-history"


def ticket(root):
    return f"/api/v2/portfolios/{root}/metals/XAU/trade"


async def order(api, root):
    body = {"side": "buy", "quantity": "0.001"}
    preview = await api.client.post(ticket(root) + "/preview", headers=CSRF, json=body)
    assert preview.status_code == 200, preview.text
    return {
        **body,
        "preview_token": preview.json()["preview_token"],
        "idempotency_key": str(uuid4()),
    }


async def confirm(api, root, body):
    return await api.client.post(ticket(root) + "/confirm", headers=CSRF, json=body)


async def frozen(api, root):
    return (
        await ledger(api, root),
        await _retained(async_sessionmaker(api.admin), OwnedActivePortfolio(int(root), api.uid)),
        await captured(api.migrator, int(root)),
    )


@pytest_asyncio.fixture
async def funded_metals(closure_api, monkeypatch):
    api = closure_api
    async with api.migrator.begin() as conn:
        await enroll_metal_roster(conn)
    scheduler = _role_engine(api.admin, "birja_scheduler")
    try:
        stores = MetalDatastores(api.admin, api.migrator, async_sessionmaker(scheduler))
        await stores.review(1)
        await _publish(stores)
    finally:
        await scheduler.dispose()

    clock = ControlledClock()
    monkeypatch.setattr(metal_markets, "metal_clock", clock)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return VALUED

    monkeypatch.setattr(portfolio_daily_values, "datetime", FixedClock)
    roots, orders = [], []
    for name in ("Strategy", "Sibling"):
        made = await create(api, name)
        assert made.status_code == 201, made.text
        root = made.json()["id"]
        original = await order(api, root)
        bought = await confirm(api, root, original)
        assert bought.status_code == 201, bought.text
        receipt = await api.client.get(ticket(root) + "/receipts/" + original["idempotency_key"])
        assert receipt.status_code == 200 and receipt.json() == bought.json()
        roots.append(root)
        orders.append(original)
    assert await record(api.admin, api.uid, int(roots[1]))
    return api, roots[0], roots[1], orders[0]


@pytest.mark.parametrize("operation", ["capture", "trade"])
@pytest.mark.parametrize("close_first", [False, True])
async def test_real_metal_write_and_terminal_closure_both_commit_orders(
    funded_metals, monkeypatch, operation, close_first
):
    api, root, sibling, original = funded_metals
    tail = await order(api, root)
    if operation == "trade":
        assert await record(api.admin, api.uid, int(root))
    before = await frozen(api, root)
    other = await frozen(api, sibling)
    assert before[0] == (
        (Decimal("9996.17"), Decimal(10000)),
        [("XAU", Decimal(".001"), Decimal("3.83"))],
    )
    assert len(before[1]) == len(other[1]) == len(other[2]) == 1
    initial = await api.client.get(DAILY)
    assert initial.status_code == 200
    assert [series["portfolio_id"] for series in initial.json()["portfolios"]] == [root, sibling]
    original_history = await api.client.get(f"/api/v2/portfolios/{root}/event-history")
    assert len(original_history.json()["items"]) == 1

    async def write():
        if operation == "capture":
            return await record(api.admin, api.uid, int(root))
        return await confirm(api, root, tail)

    tasks = []
    release = asyncio.Event()
    async with asyncio.timeout(12):
        try:
            if close_first:
                async with api.migrator.connect() as gate:
                    await gate.execute(
                        text("SELECT id FROM accounts WHERE id=:id FOR UPDATE"), {"id": int(root)}
                    )
                    gate_pid = await gate.scalar(text("SELECT pg_backend_pid()"))
                    closer = asyncio.create_task(delete(api, root, intent()))
                    tasks.append(closer)
                    closer_pid = await blocked(api, gate_pid, "close_portfolio")
                    pending = asyncio.create_task(write())
                    tasks.append(pending)
                    await blocked(
                        api,
                        closer_pid,
                        "lock_portfolio_daily_value_root"
                        if operation == "capture"
                        else "FOR UPDATE",
                    )
                    await gate.commit()
            elif operation == "capture":
                async with async_sessionmaker(api.admin)() as db:
                    await db.execute(text("SET LOCAL ROLE birja_scheduler"))
                    assert await portfolio_daily_values.capture_portfolio_daily_value(
                        db,
                        owner_id=api.uid,
                        portfolio_id=int(root),
                        expected_day=VALUED.date(),
                        settings=SchedulerSettings(),
                        clock=lambda: VALUED,
                    )
                    pid = await db.scalar(text("SELECT pg_backend_pid()"))
                    closer = asyncio.create_task(delete(api, root, intent()))
                    tasks.append(closer)
                    await blocked(api, pid, "close_portfolio")
                    await db.commit()
                pending = None
            else:
                booked = asyncio.get_running_loop().create_future()
                book = metal_trading._book

                async def hold_after_booking(db, *args):
                    receipt = await book(db, *args)
                    booked.set_result(await db.scalar(text("SELECT pg_backend_pid()")))
                    await release.wait()
                    return receipt

                monkeypatch.setattr(metal_trading, "_book", hold_after_booking)
                pending = asyncio.create_task(write())
                tasks.append(pending)
                pid = await booked
                closer = asyncio.create_task(delete(api, root, intent()))
                tasks.append(closer)
                await blocked(api, pid, "close_portfolio")
                release.set()

            closure = await closer
            assert closure.status_code == 200, closure.text
            if pending is not None:
                result = await pending
                if operation == "capture":
                    assert result is False
                else:
                    assert result.status_code == (404 if close_first else 201), result.text
        finally:
            release.set()
            await finish(*tasks)

    terminal = await frozen(api, root)
    if close_first:
        assert terminal == before
    elif operation == "capture":
        assert terminal[:2] == before[:2]
        (row,) = terminal[2]
        assert (row.symbol, row.quantity, row.cost_basis, row.current_value, row.total_value) == (
            "XAU",
            Decimal(".001"),
            Decimal("3.83"),
            Decimal("3.83"),
            Decimal(10000),
        )
    else:
        assert terminal[0] == (
            (Decimal("9992.34"), Decimal(10000)),
            [("XAU", Decimal(".002"), Decimal("7.66"))],
        )
        assert len(terminal[1]) == 2 and terminal[1][0] == before[1][0]
        assert terminal[2] == before[2]

    for response in (
        await api.client.post(
            ticket(root) + "/preview", headers=CSRF, json={"side": "buy", "quantity": "0.001"}
        ),
        await confirm(api, root, tail),
        await api.client.get(ticket(root) + "/receipts/" + original["idempotency_key"]),
        await api.client.get(f"/api/v2/portfolios/{root}"),
        await api.client.get(f"/api/v2/portfolios/{root}/event-history"),
    ):
        assert response.status_code == 404 and response.json() == {
            "detail": {"code": "portfolio_unavailable"}
        }
        assert response.headers["cache-control"] == "no-store"
    assert not await record(api.admin, api.uid, int(root))
    current = await api.client.get(DAILY)
    assert current.json()["portfolios"] == initial.json()["portfolios"][1:]
    assert (await api.client.get(f"/api/v2/portfolios/{sibling}")).status_code == 200
    assert await frozen(api, root) == terminal
    assert await frozen(api, sibling) == other
