"""Verify the private source-health projection with disposable PostgreSQL state."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import respx
from sqlalchemy import select, text

from app.models.corporate_action import StockActionState
from app.models.stock import StockDataAdmission
from app.models.stock_catalog import StockCatalogAdmission
from app.tasks import stock_action_status as status
from tests.test_stock_action_monitoring import catalog_monitor as catalog_monitor
from tests.test_stock_action_monitoring import clean_account_attempts as clean_account_attempts
from tests.test_stock_action_monitoring import cycle, routes, states
from tests.test_stock_action_monitoring import finance_0025 as finance_0025
from tests.test_stock_action_monitoring import finance_0026 as finance_0026
from tests.test_stock_action_monitoring import monitor as monitor


def settings_for(scheduler):
    return status._StatusSettings(
        **{key: getattr(scheduler, key) for key in status._StatusSettings.model_fields}
    )


async def inspect(factory, scheduler, at, **options):
    async with factory() as db, db.begin():
        await status._read_only(db)
        assert await db.scalar(text("SHOW transaction_read_only")) == "on"
        return await status._inspect(db, settings_for(scheduler), now=at, **options)


async def test_featured_quiet_is_distinct_from_stalled_or_changed_authority(monitor, redis_client):
    factory, scheduler, origin = monitor
    async with factory.begin() as db:
        calendar = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "calendar")
        )
        assert calendar is not None
        calendar.calendar = {
            **calendar.calendar,
            "review_valid_until": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
        }
    with respx.mock() as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle(monitor, redis_client, http)).status == "ok"

    before = [(row.coin_id, row.staged_continuation) for row in await states(factory)]
    checked = datetime.now(UTC)
    report = await inspect(factory, scheduler, checked, cohort="featured")
    assert len(report["instruments"]) == 20
    assert report["attention"]
    for row in report["instruments"]:
        assert row["authority"]["status"] == "expiring"
        assert row["authority"]["limiting"] == "calendar"
        assert row["coverage"] == "current"
        assert row["last_completed"]["status"] == "quiet"
        assert row["last_completed"]["covered_from"] == origin.isoformat()
        assert row["fresh_until"] < row["authority"]["valid_until"]
    assert before == [(row.coin_id, row.staged_continuation) for row in await states(factory)]

    async with factory.begin() as db:
        state = await db.get(StockActionState, before[0][0])
        assert state is not None
        state.staged_continuation = {
            **state.staged_continuation,
            "last_attempt": {
                "started_at": (checked - timedelta(minutes=5)).isoformat(),
                "progress_at": (checked - timedelta(minutes=4)).isoformat(),
                "checked_at": checked.isoformat(),
                "outcome": "pending",
                "reason": "https://private.invalid/?key=do-not-disclose",
                "attempts": 2,
                "observations": 0,
            },
        }
    report = await inspect(factory, scheduler, checked, cohort="featured")
    row = report["instruments"][0]
    assert row["activity"] == "stalled"
    assert row["last_attempt"]["reason"] == "unknown"
    assert row["last_attempt"]["progress_age_seconds"] == 240
    assert row["last_completed"]["status"] == "quiet"
    assert "private.invalid" not in json.dumps(report)

    async with factory.begin() as db:
        grant = await db.scalar(
            select(StockDataAdmission).where(StockDataAdmission.product == "reference")
        )
        assert grant is not None
        grant.generation += 1
    after_change = await inspect(factory, scheduler, checked, cohort="featured")
    assert all(row["coverage"] == "stale" for row in after_change["instruments"])
    assert after_change["instruments"][0]["last_completed"]["status"] == "quiet"


async def test_expired_catalog_row_is_pageable_with_no_dispatch_or_completed_state(
    catalog_monitor,
):
    factory, scheduler, _, binding, admission_id = catalog_monitor
    checked = datetime.now(UTC)
    async with factory.begin() as db:
        grant = await db.get(StockCatalogAdmission, admission_id)
        assert grant is not None
        grant.valid_until = checked - timedelta(seconds=1)
        grant.reference = "operator-private-reference"
    scheduler.stock_actions_enabled = False
    report = await inspect(factory, scheduler, checked, cohort="catalog", limit=1)
    assert report["next_after"] is None
    (row,) = report["instruments"]
    assert row["coin_id"] == binding.coin_id
    assert row["authority"]["status"] == "expired"
    assert row["authority"]["limiting"] == "actions"
    assert row["dispatch"] == "disabled"
    assert row["coverage"] == "missing"
    assert row["last_attempt"] is None
    assert row["last_completed"] is None
    assert "operator-private-reference" not in json.dumps(report)
    after = await inspect(factory, scheduler, checked, cohort="catalog", after=binding.coin_id)
    assert after["instruments"] == []


async def test_catalog_diagnostics_use_the_exact_completed_lease(catalog_monitor, redis_client):
    factory, scheduler, origin, binding, admission_id = catalog_monitor
    with respx.mock() as router:
        routes(router)
        async with httpx.AsyncClient(trust_env=False) as http:
            assert (await cycle((factory, scheduler, origin), redis_client, http)).status == "ok"

    checked = datetime.now(UTC)
    report = await inspect(factory, scheduler, checked, cohort="catalog", coin_id=binding.coin_id)
    (row,) = report["instruments"]
    assert row["authority"]["status"] == "expiring"
    assert row["coverage"] == "current" and row["last_completed"]["status"] == "quiet"
    assert row["lease_until"] <= row["fresh_until"]
    async with factory.begin() as db:
        admission = await db.get(StockCatalogAdmission, admission_id)
        assert admission is not None
        admission.revoked_at = checked
    denied = await inspect(factory, scheduler, checked, cohort="catalog")
    (row,) = denied["instruments"]
    assert row["authority"]["status"] == "denied"
    assert row["coverage"] == "stale" and row["dispatch"] == "blocked"
    assert row["last_completed"]["status"] == "quiet"


def test_private_command_refuses_wrong_role_and_omits_connection_details(monkeypatch, capsys):
    monkeypatch.setenv(
        "BIRJA_CATALOG_DATABASE_URL",
        "postgresql+asyncpg://birja_scheduler:private-value@localhost:55432/birja_test",
    )
    assert status.main(["featured"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.err)["reason"] == "action_status_refused"
    assert "private-value" not in output.err
