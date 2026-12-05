"""Bind dividend posting to an immutable New York launch date.

Revision ID: 0029
Revises: 0028
"""

import re
from collections.abc import Iterator, Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SQL_SHA256 = "ff012c018534dec9fd90190917b055bc1543fc595c8501e4905d9b5ab2754bf6"
PREDECESSOR_SQL_SHA256 = "6aa0c43d7554fdb7ab85ee557bfcbee6a0fc8e286a5b118d999b3937139a28c3"


def _require_migrator() -> None:
    if (
        op.get_context().as_sql
        or not op.get_bind()
        .execute(sa.text("SELECT session_user = 'birja_migrator' AND current_user = session_user"))
        .scalar_one()
    ):
        raise RuntimeError("Dividend launch migration requires authenticated birja_migrator")


def _statements(filename: str, checksum: str) -> Iterator[str]:
    sql = (Path(__file__).parents[1] / "sql" / filename).read_bytes()
    if sha256(sql).hexdigest() != checksum:
        raise RuntimeError("Dividend launch migration SQL checksum mismatch")
    spec = spec_from_file_location(
        "portfolio_ownership_parser", Path(__file__).with_name("0017_portfolio_ownership.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing immutable portfolio SQL parser")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    yield from module._statements(sql.decode("utf-8"))


def upgrade() -> None:
    _require_migrator()
    bind = op.get_bind()
    for statement in _statements("0029_stock_dividend_launch.sql", SQL_SHA256):
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    _require_migrator()
    bind = op.get_bind()
    bind.exec_driver_sql("LOCK TABLE public.stock_dividend_launch_policy IN ACCESS EXCLUSIVE MODE")
    if bind.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM public.stock_dividend_launch_policy)")
    ).scalar_one():
        raise RuntimeError("dividend launch downgrade refused; the activation date is retained")

    replaced = (
        "CREATE FUNCTION public.stock_catalog_action_context(",
        "CREATE OR REPLACE FUNCTION public.stock_dividend_authority(",
        "CREATE OR REPLACE FUNCTION public.apply_stock_dividend(",
        "CREATE OR REPLACE FUNCTION public.record_stock_dividend_hold(",
    )
    restored = [
        statement
        for statement in _statements("0026_stock_catalog_actions.sql", PREDECESSOR_SQL_SHA256)
        if re.sub(r"\A(?:\s*--[^\n]*\n)*\s*", "", statement).startswith(replaced)
    ]
    if len(restored) != len(replaced):
        raise RuntimeError("Missing immutable predecessor dividend routines")
    for statement in restored:
        if "CREATE FUNCTION public.stock_catalog_action_context(" in statement:
            statement = statement.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
        bind.exec_driver_sql(statement)
    bind.exec_driver_sql(
        "DROP FUNCTION public.stock_dividend_observation(public.stock_action_revisions,"
        "public.stock_action_state,public.stock_instruments,bigint,jsonb,jsonb,timestamptz)"
    )
    bind.exec_driver_sql(
        "DROP FUNCTION public.stock_catalog_action_context("
        "bigint,bigint,bigint,timestamptz,timestamptz,boolean,boolean)"
    )
    bind.exec_driver_sql("DROP FUNCTION public.bind_stock_dividend_launch(date)")
    op.drop_table("stock_dividend_launch_policy", schema="public")
