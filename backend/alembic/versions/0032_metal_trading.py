"""Add retained daily metal observations and exact settlement evidence.

Revision ID: 0032
Revises: 0031
"""

from collections.abc import Sequence
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SQL_SHA256 = "b6264ff733214f6f9f7d3a8e1ebfb7d45ebe1bff4d7560ec78fd15be1bed24b8"


def upgrade() -> None:
    if (
        op.get_context().as_sql
        or not op.get_bind()
        .execute(sa.text("SELECT session_user = 'birja_migrator' AND current_user = session_user"))
        .scalar_one()
    ):
        raise RuntimeError("Metal trading migration requires authenticated birja_migrator")
    sql = (Path(__file__).parents[1] / "sql" / "0032_metal_trading.sql").read_bytes()
    if sha256(sql).hexdigest() != SQL_SHA256:
        raise RuntimeError("Metal trading migration SQL checksum mismatch")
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
    raise RuntimeError("Metal trading migration is irreversible; restore a verified predecessor")
