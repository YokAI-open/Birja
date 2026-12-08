"""Verify a 0029 dividend snapshot and restricted replay on an owned PostgreSQL clone."""

import asyncio
import hashlib
import importlib.util
import json
import os
import time
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.tasks.dividends import run_dividend_cycle
from app.tasks.scheduler import CycleResult
from app.tasks.stock_dividend_activation import read_activation
from tests.dividend_fixtures import (  # noqa: F401
    books,
    configured_posting,
    ownership,
    posting_settings,
    process,
    revise,
    scheduler,
    status_case,
    stock_trade_case,
)
from tests.dividend_fixtures import (
    dividend_case as dividend_case,
)
from tests.guard import dividend_replay_stack
from tests.portfolio_fixtures import reset_disposable_schema, restore_current_test_schema
from tests.test_migrations import run_test_migration

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def recovery_stack():
    source, project = dividend_replay_stack() or (ROOT / "docker-compose.test.yml", "birja-test")
    return (
        ["/usr/bin/docker", "compose", "--env-file", "/dev/null", "-p", project, "-f", str(source)],
        source,
        project,
    )


def recovery_module(name, root=ROOT):
    spec = importlib.util.spec_from_file_location(name, root / "deploy" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def refresh_synthetic_observation(factory, target):
    async with factory.begin() as db:
        assert await db.scalar(text("SELECT current_database() = 'birja_restore_test'"))
        now, marker = (
            await db.execute(
                text("""
            SELECT clock_timestamp(), staged_continuation FROM public.stock_action_state
            WHERE coin_id=:coin_id AND health='current' AND valid_until>clock_timestamp()
        """),
                target,
            )
        ).one()
        sweep = hashlib.sha256(now.isoformat().encode("ascii")).hexdigest()
        marker["last_completed"].update(known_sweep_key=sweep, checked_at=now.isoformat())
        await db.execute(
            text("""
            INSERT INTO public.stock_action_observations(event_id,revision_id,source_id,
                admission_generation,source_kind,observed_at,cycle_id)
            SELECT event_id,id,source_id,admission_generation,'rest',:now,:sweep
            FROM public.stock_action_revisions WHERE id=:revision_id
        """),
            {**target, "now": now, "sweep": sweep},
        )
        await db.execute(
            text("""
            UPDATE public.stock_action_state SET checked_at=:now,
                staged_continuation=CAST(:marker AS jsonb) WHERE coin_id=:coin_id
        """),
            {**target, "now": now, "marker": json.dumps(marker)},
        )


@pytest.fixture
def recovery_tooling():
    installed = os.environ.get("BIRJA_DIVIDEND_TEST_RECOVERY_ROOT")
    tooling = Path(installed).resolve() if installed else ROOT
    if installed:
        inventory = json.loads((tooling / "INVENTORY.json").read_text())
        payload = inventory["portfolio_payload"]
        assert (inventory["recovery_profile"], payload["version"], payload["revision"]) in {
            ("deploy-recovery-v10", 9, "0029"),
            ("deploy-recovery-v11", 10, "0031"),
        }
    return tooling


@pytest_asyncio.fixture
async def retained_dividend_replay_schema(engine, migrated):
    """Keep the stock-dividend recovery test on its real 0029 predecessor."""
    await reset_disposable_schema(engine)
    try:
        await asyncio.to_thread(run_test_migration, "0029")
        yield
    finally:
        await restore_current_test_schema(engine)


async def test_restored_dividend_policy_original_and_correction_replay(
    retained_dividend_replay_schema,
    dividend_case,
    tmp_path,
    monkeypatch,
    recovery_tooling,
    recovery_stack,
):
    docker, source, project = recovery_stack
    factory, target = dividend_case
    expected_original = await process(factory, target)
    corrected = await revise(factory, target, rate="0.75")
    expected_correction = await process(factory, corrected)
    expected = await books(factory, target["user_id"])
    assert expected_correction.outcome == "applied"
    assert expected_correction.payment_id == expected_original.payment_id
    assert expected_correction.decision_id != expected_original.decision_id
    assert expected[0] == Decimal("101.50")
    assert [len(rows) for rows in expected[1]] == [1, 1, 0]

    producer = recovery_module("backup-snapshot", recovery_tooling)
    restore = recovery_module("verify-restore", recovery_tooling)
    monkeypatch.setattr(restore, "BOOT", "birja_test")
    # The checked-in test compose and test harness admit only the disposable
    # owner. Keep its source database and the verifier's clone independent.
    source_identity = restore.call(
        docker
        + ["exec", "-T", "postgres", "psql", "-XqAt", "-U", "birja_test", "-d", "birja_test"],
        b"SELECT current_database(), session_user;",
    )
    assert source_identity.strip() == b"birja_test|birja_test"
    job = producer.Job(
        {
            "_synthetic": True,
            "state_dir": str(tmp_path),
            "source_compose": str(source),
            "source_project": project,
            "password_file": str(tmp_path / "unused"),
            "repository": str(tmp_path / "local"),
            "docker_binary": "/usr/bin/docker",
            "db_user": "birja_test",
            "db_name": "birja_test",
            "release": "synthetic-0029",
            "timeout_seconds": 60,
            "max_stage_bytes": 32 * 1024 * 1024,
        }
    )
    job.bundle = tmp_path / "snapshot"
    job.bundle.mkdir()
    job.start_utc = producer.utc()
    job.data_epoch = int(time.time())
    job.snapshot()
    manifest = json.loads((job.bundle / "manifest.json").read_text())
    dump = (job.bundle / "database.dump").read_bytes()
    assert manifest["archive_sha256"] == hashlib.sha256(dump).hexdigest()
    assert manifest["revision"] == "0029"
    settings = await posting_settings(factory)
    launch = settings.stock_dividend_launch_date
    assert manifest["dividend_launch_policy"]["launch_date"] == launch.isoformat()

    admin = docker + [
        "exec",
        "-T",
        "postgres",
        "psql",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "birja_test",
        "-d",
        "birja_test",
    ]
    restore.call(admin, b"CREATE DATABASE birja_ops_test TEMPLATE template0;")
    try:
        with restore.restored(docker, dump, manifest=manifest):
            restore.verify(docker, manifest, quarantined=False)
            clone = create_async_engine(
                factory.kw["bind"].url.set(database=restore.CLONE),
                poolclass=NullPool,
            )
            try:
                sessions = async_sessionmaker(clone, expire_on_commit=False)
                disabled = configured_posting(launch, stock_dividend_posting_enabled=False)
                async with scheduler(sessions) as db:
                    state = await read_activation(await db.connection(), disabled)
                assert state.status == "disabled" and state.bound_date == launch
                assert await books(sessions, target["user_id"]) == expected

                await refresh_synthetic_observation(sessions, corrected)
                before_replay = restore.canonical(docker)
                cursorless = await run_dividend_cycle(
                    sessionmaker=lambda: scheduler(sessions),
                    settings=settings,
                )
                assert cursorless == CycleResult("ok", accepted=1)
                replay = await process(sessions, corrected)
                assert replay == expected_correction
                assert await books(sessions, target["user_id"]) == expected
                restore.verify(docker, before_replay, quarantined=False)
            finally:
                await clone.dispose()
    finally:
        restore.call(admin, b"DROP DATABASE birja_ops_test;")
