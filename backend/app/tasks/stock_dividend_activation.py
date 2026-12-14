"""Check the dividend scheduler or bind its launch day through the migrator."""

import argparse
import asyncio
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date

from sqlalchemy import Date, bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.core.config import SchedulerSettings, get_scheduler_settings
from app.db.connection import database_connect_args
from app.db.portfolio_migrate import require_migrator
from app.db.schema_contract import SchemaAdmissionError, require_schema
from app.services.access_list import personal_stock_collection_allowed

_SUPPORTED_REVISIONS = frozenset({"0029", "0030", "0031", "0032", "0033", "0034"})
_SCHEDULER_ROLE = text("""
    SELECT current_user = 'birja_scheduler'
       AND (NOT :authenticated OR session_user = current_user)
""")
_POLICY = text("SELECT launch_date FROM public.stock_dividend_launch_policy")
_BIND = text("SELECT public.bind_stock_dividend_launch(:launch_date)").bindparams(
    bindparam("launch_date", type_=Date)
)


@dataclass(frozen=True)
class DividendActivation:
    status: str
    revision: str | None = None
    configured_date: date | None = None
    bound_date: date | None = None
    posting_enabled: bool | None = None


async def read_activation(conn: AsyncConnection, settings: SchedulerSettings) -> DividendActivation:
    """Verify the schema, scheduler role and launch day without financial writes."""
    enabled = settings.stock_dividend_posting_enabled
    if not await conn.scalar(_SCHEDULER_ROLE, {"authenticated": settings.env == "prod"}):
        return DividendActivation("incompatible_role", posting_enabled=enabled)
    try:
        revision = await require_schema(conn)
    except SchemaAdmissionError as exc:
        return DividendActivation(exc.reason, posting_enabled=enabled)
    if revision not in _SUPPORTED_REVISIONS:
        return DividendActivation("incompatible_schema", revision, posting_enabled=enabled)

    configured = settings.stock_dividend_launch_date
    bound = (await conn.execute(_POLICY)).scalar_one_or_none()
    if bound is not None and configured is not None and configured != bound:
        status = "mismatched"
    elif not enabled:
        status = "disabled"
    elif bound is None:
        status = "unbound"
    elif configured != bound or not settings.stock_actions_enabled:
        status = "invalid_configuration"
    elif not await personal_stock_collection_allowed(settings):
        status = "personal_scope_unavailable"
    else:
        status = "ready"
    return DividendActivation(status, revision, configured, bound, enabled)


async def _bind_launch(conn: AsyncConnection, launch_date: date) -> DividendActivation:
    revision = await require_migrator(conn)
    if revision not in _SUPPORTED_REVISIONS:
        return DividendActivation("incompatible_schema", revision, launch_date)
    bound = (await conn.execute(_BIND, {"launch_date": launch_date})).scalar_one()
    return DividendActivation("bound", revision, launch_date, bound)


async def _command(launch_date: date | None) -> DividendActivation:
    settings = get_scheduler_settings()
    engine = create_async_engine(
        settings.database_url,
        connect_args=database_connect_args(settings, migration=launch_date is not None),
    )
    try:
        async with engine.begin() as conn:
            if launch_date is not None:
                return await _bind_launch(conn, launch_date)
            await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            return await read_activation(conn, settings)
    finally:
        await engine.dispose()


def _calendar_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Expected YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Expected YYYY-MM-DD")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check the scheduler without writes")
    mode.add_argument("--bind", action="store_true", help="Bind the launch day as the migrator")
    parser.add_argument("--launch-date", type=_calendar_date)
    args = parser.parse_args(argv)
    if args.bind != (args.launch_date is not None):
        parser.error("--launch-date is required with --bind and unavailable with --check")
    try:
        result = asyncio.run(_command(args.launch_date))
    except Exception:
        result = DividendActivation("unavailable")
    print(json.dumps(asdict(result), default=str))
    return int(result.status not in {"ready", "disabled", "bound"})


if __name__ == "__main__":
    raise SystemExit(main())
