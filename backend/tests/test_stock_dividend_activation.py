"""Verify locked activation in a disposable database and the operator CLI."""

import json
import runpy
import sys
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import text

from app.core.config import SchedulerSettings
from app.tasks import stock_dividend_activation as activation
from tests.test_db_connection import create_test_ca
from tests.test_portfolio_daily_schema import authorize_dev, run_migration
from tests.test_portfolio_daily_schema import scratch_database as scratch_database

TODAY = text("SELECT (clock_timestamp() AT TIME ZONE 'America/New_York')::date")
DAY = date(2026, 11, 1)


def settings(**overrides):
    return SchedulerSettings(
        **{
            "env": "test",
            "stock_actions_enabled": True,
            "stock_actions_coverage_start": datetime(2026, 10, 1, tzinfo=UTC),
            "alpaca_api_key": "synthetic-key",
            "alpaca_secret_key": "synthetic-secret",
            **overrides,
        }
    )


@asynccontextmanager
async def scheduler_connection(admin):
    async with admin.begin() as conn:
        await conn.exec_driver_sql("SET LOCAL ROLE birja_scheduler")
        await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        yield conn


async def test_staged_unbound_ready_mismatch_and_restart(scratch_database, tmp_path):
    admin, migrator = scratch_database
    await run_migration(migrator, "0028")
    await authorize_dev(admin, "0028")
    async with scheduler_connection(admin) as conn:
        assert await activation.read_activation(conn, settings()) == activation.DividendActivation(
            "incompatible_schema", "0028", posting_enabled=False
        )
    async with migrator.begin() as conn:
        assert (await activation._bind_launch(conn, DAY)).status == "incompatible_schema"

    await run_migration(migrator, "0029")
    await authorize_dev(admin, "0029")
    async with admin.connect() as conn:
        today = await conn.scalar(TODAY)
        assert (await activation.read_activation(conn, settings())).status == "incompatible_role"
    enabled = settings(stock_dividend_launch_date=today, stock_dividend_posting_enabled=True)
    async with scheduler_connection(admin) as conn:
        assert await activation.read_activation(conn, settings()) == activation.DividendActivation(
            "disabled", "0029", posting_enabled=False
        )
        assert await activation.read_activation(conn, enabled) == activation.DividendActivation(
            "unbound", "0029", today, posting_enabled=True
        )
        # A dev/test SET ROLE is not authenticated production scheduler access.
        production = settings(env="prod", database_ssl_ca_file=create_test_ca(tmp_path))
        assert (await activation.read_activation(conn, production)).status == "incompatible_role"
    async with migrator.begin() as conn:
        assert await activation._bind_launch(conn, today) == activation.DividendActivation(
            "bound", "0029", today, today
        )
    async with scheduler_connection(admin) as conn:
        assert await activation.read_activation(conn, enabled) == activation.DividendActivation(
            "ready", "0029", today, today, True
        )
        assert (await activation.read_activation(conn, settings())).status == "disabled"
        for unsafe in (
            enabled.model_copy(update={"stock_dividend_launch_date": None}),
            enabled.model_copy(update={"stock_actions_enabled": False}),
        ):
            assert (
                await activation.read_activation(conn, unsafe)
            ).status == "invalid_configuration"
        assert (
            await activation.read_activation(
                conn,
                settings(
                    stock_dividend_launch_date=today + timedelta(days=1),
                    stock_dividend_posting_enabled=True,
                ),
            )
        ).status == "mismatched"
        email_file = tmp_path / "allowed-emails.txt"
        email_file.write_text("owner@example.com\nother@example.com\n")
        personal = settings(
            stock_dividend_launch_date=today,
            stock_dividend_posting_enabled=True,
            stock_data_owner_id=1,
            stock_data_owner_email="owner@example.com",
            auth_allowed_emails_file=str(email_file),
        )
        assert (await activation.read_activation(conn, personal)).status == "ready"
        email_file.write_text("")
        assert (
            await activation.read_activation(conn, personal)
        ).status == "personal_scope_unavailable"
    async with migrator.begin() as conn:
        assert (await activation._bind_launch(conn, today)).bound_date == today
    async with scheduler_connection(admin) as conn:
        assert (await activation.read_activation(conn, enabled)).bound_date == today


async def test_readback_refuses_schema_absence(scratch_database):
    admin, _ = scratch_database
    async with scheduler_connection(admin) as conn:
        assert (await activation.read_activation(conn, settings())).status == "schema_unavailable"


@pytest.mark.parametrize("launch_date", [None, DAY])
async def test_command_selects_connection_policy(monkeypatch, launch_date, tmp_path):
    config = settings(env="prod", database_ssl_ca_file=create_test_ca(tmp_path))
    connection = Mock(exec_driver_sql=AsyncMock())

    @asynccontextmanager
    async def begin():
        yield connection

    make_engine = Mock(return_value=Mock(begin=begin, dispose=AsyncMock()))
    monkeypatch.setattr(activation, "create_async_engine", make_engine)
    monkeypatch.setattr(activation, "get_scheduler_settings", lambda: config)
    check = AsyncMock(return_value=activation.DividendActivation("disabled", "0029"))
    bind = AsyncMock(return_value=activation.DividendActivation("bound", "0029", DAY, DAY))
    monkeypatch.setattr(activation, "read_activation", check)
    monkeypatch.setattr(activation, "_bind_launch", bind)
    result = await activation._command(launch_date)
    args = make_engine.call_args.kwargs["connect_args"]
    assert args["ssl"].check_hostname
    assert ("lock_timeout" in args["server_settings"]) is (launch_date is not None)
    if launch_date is None:
        connection.exec_driver_sql.assert_awaited_once_with("SET TRANSACTION READ ONLY")
        check.assert_awaited_once_with(connection, config)
        bind.assert_not_awaited()
        assert result.status == "disabled"
    else:
        connection.exec_driver_sql.assert_not_awaited()
        bind.assert_awaited_once_with(connection, launch_date)
        check.assert_not_awaited()
        assert result.status == "bound"
    make_engine.return_value.dispose.assert_awaited_once()


@pytest.mark.parametrize(
    "flag,status,code",
    [
        ("--check", "ready", 0),
        ("--check", "unbound", 1),
        ("--bind", "bound", 0),
    ],
)
def test_cli_status_contains_only_public_activation_fields(monkeypatch, capsys, flag, status, code):
    result = activation.DividendActivation(
        status,
        "0029",
        DAY,
        DAY if status != "unbound" else None,
        True if flag == "--check" else None,
    )
    command = AsyncMock(return_value=result)
    monkeypatch.setattr(activation, "_command", command)
    extra = ["--launch-date", DAY.isoformat()] if flag == "--bind" else []
    assert activation.main([flag, *extra]) == code
    command.assert_awaited_once_with(DAY if extra else None)
    payload = json.loads(capsys.readouterr().out)
    assert payload == {
        "status": status,
        "revision": "0029",
        "configured_date": DAY.isoformat(),
        "bound_date": DAY.isoformat() if status != "unbound" else None,
        "posting_enabled": True if flag == "--check" else None,
    }


@pytest.mark.parametrize(
    "args",
    [
        ["--bind"],
        ["--check", "--launch-date", "2026-11-01"],
        ["--bind", "--launch-date", "20261101"],
        ["--bind", "--launch-date", "2026-02-31"],
    ],
)
def test_invalid_cli_usage_refuses_before_connecting(monkeypatch, args):
    command = AsyncMock()
    monkeypatch.setattr(activation, "_command", command)
    with pytest.raises(SystemExit) as exc:
        activation.main(args)
    assert exc.value.code == 2
    command.assert_not_awaited()


def test_cli_errors_are_redacted(monkeypatch, capsys):
    command = AsyncMock(side_effect=RuntimeError("private synthetic connection detail"))
    monkeypatch.setattr(activation, "_command", command)
    assert activation.main(["--check"]) == 1
    output = capsys.readouterr().out
    assert json.loads(output)["status"] == "unavailable"
    assert "private synthetic" not in output


def test_module_entrypoint(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stock_dividend_activation", "--check"])

    def run(coroutine):
        coroutine.close()
        return activation.DividendActivation("disabled", "0029")

    monkeypatch.setattr(activation.asyncio, "run", run)
    with (
        pytest.warns(RuntimeWarning, match="found in sys.modules"),
        pytest.raises(SystemExit) as exc,
    ):
        runpy.run_module("app.tasks.stock_dividend_activation", run_name="__main__")
    assert exc.value.code == 0
    assert json.loads(capsys.readouterr().out)["status"] == "disabled"
