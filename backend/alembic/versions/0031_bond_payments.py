"""Retain reviewed bond obligations and exact settlement evidence.

Revision ID: 0031
Revises: 0030
"""

from collections.abc import Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SQL_SHA256 = "cf4462c86320428de8660fd595263c23cfa01c8509bdb8b19087df3917cb888a"


def upgrade() -> None:
    if (
        op.get_context().as_sql
        or not op.get_bind()
        .execute(sa.text("SELECT session_user = 'birja_migrator' AND current_user = session_user"))
        .scalar_one()
    ):
        raise RuntimeError("Bond payment migration requires authenticated birja_migrator")
    sql = (Path(__file__).parents[1] / "sql" / "0031_bond_payments.sql").read_bytes()
    if sha256(sql).hexdigest() != SQL_SHA256:
        raise RuntimeError("Bond payment migration SQL checksum mismatch")
    spec = spec_from_file_location(
        "portfolio_ownership_parser", Path(__file__).with_name("0017_portfolio_ownership.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing immutable portfolio SQL parser")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    for statement in module._statements(sql.decode("utf-8")):
        op.get_bind().exec_driver_sql(statement)


def downgrade() -> None:
    raise RuntimeError("Bond payment migration is irreversible; restore a verified predecessor")
