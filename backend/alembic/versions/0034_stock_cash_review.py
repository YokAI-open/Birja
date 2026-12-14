"""Keep a cash dividend review out of stock share-unit settlement.

Revision ID: 0034
Revises: 0033
"""

import re
from collections.abc import Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL = Path(__file__).parents[1] / "sql"
_STOCK = "assert_stock_execution_current"
_CATALOG = "assert_catalog_stock_execution_current"

_CASH_ONLY = """
CREATE FUNCTION public.stock_action_is_cash_only(p_event bigint)
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER
SET search_path=pg_catalog,public,pg_temp AS $cash$
 SELECT EXISTS(SELECT FROM public.stock_action_revisions revision WHERE revision.event_id=p_event)
 AND NOT EXISTS(SELECT FROM public.stock_action_revisions revision WHERE revision.event_id=p_event
  AND (revision.reason NOT IN ('none','conflicting') OR NOT revision.normalized_terms @> '{
   "event_type":"cash_dividend","identity_verified":true,
   "identity_changed":false,"same_boundary_split":false
  }'::jsonb))
$cash$;
"""


def _connection() -> Connection:
    if op.get_context().as_sql:
        raise RuntimeError("Stock cash review migration requires authenticated birja_migrator")
    bind = op.get_bind()
    if not bind.scalar(
        sa.text("SELECT session_user='birja_migrator' AND current_user=session_user")
    ):
        raise RuntimeError("Stock cash review migration requires authenticated birja_migrator")
    return bind


def _original_sql(filename: str, digest: str, function: str) -> str:
    source = (_SQL / filename).read_bytes()
    if sha256(source).hexdigest() != digest:
        raise RuntimeError("Stock execution migration source checksum mismatch")
    spec = spec_from_file_location(
        "stock_cash_review_parser", Path(__file__).with_name("0017_portfolio_ownership.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing immutable portfolio SQL parser")
    parser = module_from_spec(spec)
    spec.loader.exec_module(parser)
    signature = re.compile(rf"^CREATE (?:OR REPLACE )?FUNCTION public\.{function}\(", re.M)
    (statement,) = (
        sql for sql in parser._statements(source.decode("utf-8")) if signature.search(sql)
    )
    return statement.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)


def _originals() -> tuple[str, str]:
    return (
        _original_sql(
            "0024_stock_halt_snapshot.sql",
            "fa19099943dd885cfa3548cd45f25fb5d5150307524ea41d0cae0aa4b2c6e986",
            _STOCK,
        ),
        _original_sql(
            "0026_stock_catalog_execution.sql",
            "b8cc7ea9d8c9227bf420778912f86d7f2cbddca0494e608cd157f929917630fe",
            _CATALOG,
        ),
    )


def _replace(sql: str, old: str, new: str) -> str:
    if sql.count(old) != 1:
        raise RuntimeError("Unexpected retained stock execution function")
    return sql.replace(old, new)


def _stock_sql(sql: str) -> str:
    sql = _replace(
        sql,
        "AND (EXISTS(SELECT FROM public.stock_action_revisions rv",
        """AND (
      (NOT public.stock_action_is_cash_only(ev.id)
       AND EXISTS(SELECT FROM public.stock_action_revisions rv""",
    )
    sql = _replace(
        sql,
        "('supported_dividend','supported_forward_split'))\n      OR EXISTS",
        "('supported_dividend','supported_forward_split')))\n      OR EXISTS",
    )
    start = sql.index(
        "     AND rv.classification IN ('supported_dividend','supported_forward_split')"
    )
    end = sql.index("       AS pending_boundary", start)
    return (
        sql[:start]
        + """     AND rv.classification='supported_forward_split'
     AND NOT EXISTS(SELECT FROM public.stock_split_applications sp
       WHERE sp.economic_event_id=ev.id))
"""
        + sql[end:]
    )


def _catalog_sql(sql: str) -> str:
    sql = _replace(
        sql,
        "AND (EXISTS (SELECT FROM public.stock_action_revisions rev",
        """AND (
     (NOT public.stock_action_is_cash_only(event.id)
      AND EXISTS (SELECT FROM public.stock_action_revisions rev""",
    )
    sql = _replace(
        sql,
        "('supported_dividend','supported_forward_split'))\n     OR EXISTS",
        "('supported_dividend','supported_forward_split')))\n     OR EXISTS",
    )
    start = sql.index(
        "   AND rev.classification IN ('supported_dividend','supported_forward_split')"
    )
    end = sql.index("   RAISE EXCEPTION 'catalog stock action cutoff unresolved'", start)
    return (
        sql[:start]
        + """   AND rev.classification='supported_forward_split'
   AND NOT EXISTS (SELECT FROM public.stock_split_applications applied
     WHERE applied.economic_event_id=event.id)) THEN
"""
        + sql[end:]
    )


def upgrade() -> None:
    bind = _connection()
    stock, catalog = _originals()
    bind.exec_driver_sql(_CASH_ONLY)
    bind.exec_driver_sql(
        "REVOKE ALL ON FUNCTION public.stock_action_is_cash_only(bigint) FROM PUBLIC"
    )
    bind.exec_driver_sql(_stock_sql(stock))
    bind.exec_driver_sql(_catalog_sql(catalog))


def downgrade() -> None:
    bind = _connection()
    for sql in _originals():
        bind.exec_driver_sql(sql)
    bind.exec_driver_sql("DROP FUNCTION public.stock_action_is_cash_only(bigint)")
