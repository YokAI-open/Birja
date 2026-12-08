"""Scheduler paging and retry behavior for the restricted bond payment lane."""

import asyncio
from datetime import date
from unittest.mock import AsyncMock, sentinel

import pytest


async def test_payment_cycle_passes_resistant_groups_and_wraps(monkeypatch, caplog):
    from app.tasks import bond_payments as payments

    first, second, third = [payments.BondPaymentKey(date(2026, 12, 4), 1, n) for n in (1, 2, 3)]
    page = AsyncMock(side_effect=[[first, second], [third], [first], []])
    apply = AsyncMock(
        side_effect=[
            TimeoutError("synthetic private detail"),
            ["refused", "replayed"],
            ["posted", "posted"],
            ["no_effect"],
        ]
    )
    monkeypatch.setattr(payments, "_candidate_page", page)
    monkeypatch.setattr(payments, "_apply_group", apply)
    cursor = payments.BondPaymentCursor()

    capped = await payments.run_bond_payment_cycle(sentinel.engine, cursor, page_size=2)
    assert cursor.after == second
    assert (capped.attempted, capped.retried, capped.refused, capped.replayed) == (2, 1, 1, 1)
    assert capped.status == "ok" and capped.posted == 0

    final = await payments.run_bond_payment_cycle(sentinel.engine, cursor, page_size=2)
    assert cursor.after is None and final.attempted == 1 and final.posted == 2
    assert page.await_args.args == (sentinel.engine, second, 2)

    retry = await payments.run_bond_payment_cycle(sentinel.engine, cursor, page_size=2)
    assert retry.unchanged == 1 and page.await_args.args == (sentinel.engine, None, 2)
    assert [call.args[1] for call in apply.await_args_list] == [first, second, third, first]

    idle = await payments.run_bond_payment_cycle(sentinel.engine, cursor, page_size=2)
    assert idle.attempted == 0 and cursor.after is None
    assert "synthetic private detail" not in caplog.text


async def test_cancelled_group_remains_discoverable(monkeypatch):
    from app.tasks import bond_payments as payments

    candidate = payments.BondPaymentKey(date(2026, 12, 4), 1, 1)
    entered = asyncio.Event()
    exited = asyncio.Event()

    async def blocked(*_):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            exited.set()

    page = AsyncMock(return_value=[candidate])
    monkeypatch.setattr(payments, "_candidate_page", page)
    monkeypatch.setattr(payments, "_apply_group", blocked)
    cursor = payments.BondPaymentCursor()
    task = asyncio.create_task(payments.run_bond_payment_cycle(sentinel.engine, cursor))
    try:
        await asyncio.wait_for(entered.wait(), 1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert cursor.after is None and exited.is_set()

    monkeypatch.setattr(payments, "_apply_group", AsyncMock(return_value=["posted"]))
    restarted = await payments.run_bond_payment_cycle(sentinel.engine, payments.BondPaymentCursor())
    assert restarted.posted == 1


async def test_cycle_deadline_preserves_unvisited_work(monkeypatch, caplog):
    from app.tasks import bond_payments as payments

    first, second = [payments.BondPaymentKey(date(2026, 12, 4), 1, n) for n in (1, 2)]

    async def apply(_, key):
        if key == second:
            await asyncio.Event().wait()
        return ["posted"]

    monkeypatch.setattr(payments, "TICK_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(payments, "_candidate_page", AsyncMock(return_value=[first, second]))
    monkeypatch.setattr(payments, "_apply_group", apply)
    cursor = payments.BondPaymentCursor()
    progress = await payments.run_bond_payment_cycle(sentinel.engine, cursor)
    assert progress.status == "source_error" and progress.posted == progress.attempted == 1
    assert cursor.after == first
    assert "bond payment sweep interrupted: TimeoutError" in caplog.text


@pytest.mark.parametrize("size", [0, 101])
async def test_page_size_bound(size):
    from app.tasks import bond_payments as payments

    with pytest.raises(ValueError, match="invalid bond payment page size"):
        await payments.run_bond_payment_cycle(
            sentinel.engine, payments.BondPaymentCursor(), page_size=size
        )
