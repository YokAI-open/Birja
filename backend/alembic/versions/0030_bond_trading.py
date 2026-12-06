"""Add reviewed bond inputs and immutable facts to the shared portfolio ledger.

Revision ID: 0030
Revises: 0029
"""

from collections.abc import Iterator, Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SQL_SHA256 = "c030baa469c50f1c0fbc914e9f14e7f1fd472feaf9a9b9fabf9cd3212b25baec"
PREDECESSOR_SQL_SHA256 = "3dc967baccb425ba26f73bb2fab66b7947aff73f5454ea2f85e03a6e0aa5e08b"


def _require_migrator() -> None:
    if (
        op.get_context().as_sql
        or not op.get_bind()
        .execute(sa.text("SELECT session_user = 'birja_migrator' AND current_user = session_user"))
        .scalar_one()
    ):
        raise RuntimeError("Bond migration requires authenticated birja_migrator")


def _statements(filename: str, checksum: str) -> Iterator[str]:
    sql = (Path(__file__).parents[1] / "sql" / filename).read_bytes()
    if sha256(sql).hexdigest() != checksum:
        raise RuntimeError("Bond migration SQL checksum mismatch")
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
    for statement in _statements("0030_bond_trading.sql", SQL_SHA256):
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    _require_migrator()
    bind = op.get_bind()
    bind.exec_driver_sql(
        "LOCK TABLE public.coins, public.bond_issues, public.bond_input_versions, "
        "public.bond_fill_facts IN ACCESS EXCLUSIVE MODE"
    )
    if bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT FROM public.coins WHERE asset_class='bond') "
            "OR EXISTS (SELECT FROM public.bond_issues) "
            "OR EXISTS (SELECT FROM public.bond_input_versions) "
            "OR EXISTS (SELECT FROM public.bond_fill_facts)"
        )
    ).scalar_one():
        raise RuntimeError("Bond downgrade refused; the registry and evidence are retained")

    restored = [
        statement
        for statement in _statements("0017_stock_portfolio.sql", PREDECESSOR_SQL_SHA256)
        if "CREATE OR REPLACE FUNCTION public.check_stock_fill_integrity()" in statement
    ]
    if len(restored) != 1:
        raise RuntimeError("Missing immutable predecessor stock fill routine")
    bind.exec_driver_sql(restored[0])
    bind.exec_driver_sql("DROP TRIGGER bond_trade_requires_facts ON public.trades")
    bind.exec_driver_sql(
        "ALTER TABLE public.bond_issues DROP CONSTRAINT fk_bond_issues_active_input"
    )
    for table in ("bond_fill_facts", "bond_input_versions", "bond_issues"):
        op.drop_table(table, schema="public")
    for statement in (
        "DROP FUNCTION public.check_bond_issue_identity()",
        "DROP FUNCTION public.reject_bond_evidence_mutation()",
        "DROP FUNCTION public.check_bond_fill_integrity()",
        "ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_class_known",
        "ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_kraken_mapping",
        "ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_class_known "
        "CHECK (asset_class IN ('crypto', 'stock'))",
        "ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_kraken_mapping "
        "CHECK ((asset_class = 'crypto' AND kraken_pair IS NOT NULL) "
        "OR (asset_class = 'stock' AND kraken_pair IS NULL))",
    ):
        bind.exec_driver_sql(statement)
