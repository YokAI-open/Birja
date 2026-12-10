"""Capture immutable daily metal holdings alongside the portfolio aggregate.

Revision ID: 0033
Revises: 0032
"""

from collections.abc import Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SQL_SHA256 = "ebc328c3b4fa3c87f3fd99dfa9720ea68a5720ebae0f6362f4f2e51623653a32"


def _migrator() -> Connection:
    if op.get_context().as_sql:
        raise RuntimeError("Daily metal values migration requires authenticated birja_migrator")
    bind = op.get_bind()
    if not bind.scalar(
        sa.text("SELECT session_user = 'birja_migrator' AND current_user = session_user")
    ):
        raise RuntimeError("Daily metal values migration requires authenticated birja_migrator")
    return bind


def upgrade() -> None:
    bind = _migrator()
    sql = (Path(__file__).parents[1] / "sql" / "0033_portfolio_daily_metal_values.sql").read_bytes()
    if sha256(sql).hexdigest() != SQL_SHA256:
        raise RuntimeError("Daily metal values migration SQL checksum mismatch")
    spec = spec_from_file_location(
        "portfolio_ownership_parser", Path(__file__).with_name("0017_portfolio_ownership.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing immutable portfolio SQL parser")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    for statement in module._statements(sql.decode("utf-8")):
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    bind = _migrator()
    bind.exec_driver_sql("LOCK TABLE public.portfolio_daily_metal_values IN ACCESS EXCLUSIVE MODE")
    if bind.scalar(sa.text("SELECT EXISTS (SELECT FROM public.portfolio_daily_metal_values)")):
        raise RuntimeError("Cannot downgrade with captured metal evidence")
    bind.exec_driver_sql("""
        DROP FUNCTION public.append_portfolio_daily_value(
            bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb
        )
    """)
    bind.exec_driver_sql("DROP TABLE public.portfolio_daily_metal_values")
