"""Explicit source/schema admission; checks never migrate or repair a database."""

from typing import Literal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.portfolio_bootstrap import (
    ACL_0023_SHA256,
    ACL_0025_SHA256,
    ACL_0026_SHA256,
    ACL_0028_SHA256,
    ACL_0029_SHA256,
    ACL_0030_SHA256,
    ACL_0031_SHA256,
    ACL_0032_SHA256,
    ACL_0033_SHA256,
    ACL_0034_SHA256,
    ACL_SQL,
    CURRENT_PORTFOLIO_REVISION,
    DEFAULT_ACL_0023_SHA256,
    DEFAULT_ACL_0023_SQL,
    PORTFOLIO_PREFLIGHT_SQL,
)

Consumer = Literal[
    "portfolio",
    "portfolio_daily",
    "bond",
    "bond_payment",
    "metal",
    "metal_daily",
    "retained0025",
    "retained0024",
    "retained0023",
    "retained0020",
    "retained0017",
    "retained0014",
    "retained0008",
]
SUPPORTED = {
    # The additive provenance constraint does not change financial runtime
    # permissions or behavior on the qualified 0026 predecessor.
    "portfolio": frozenset(
        {"0026", "0027", "0028", "0029", "0030", "0031", "0032", "0033", CURRENT_PORTFOLIO_REVISION}
    ),
    "portfolio_daily": frozenset(
        {"0028", "0029", "0030", "0031", "0032", "0033", CURRENT_PORTFOLIO_REVISION}
    ),
    "bond": frozenset({"0030", "0031", "0032", "0033", CURRENT_PORTFOLIO_REVISION}),
    "bond_payment": frozenset({"0031", "0032", "0033", CURRENT_PORTFOLIO_REVISION}),
    "metal": frozenset({"0032", "0033", CURRENT_PORTFOLIO_REVISION}),
    "metal_daily": frozenset({"0033", CURRENT_PORTFOLIO_REVISION}),
    "retained0025": frozenset({"0025"}),
    "retained0024": frozenset({"0024"}),
    "retained0023": frozenset({"0023"}),
    "retained0020": frozenset({"0020"}),
    "retained0017": frozenset({"0017"}),
    "retained0014": frozenset({"0013", "0014"}),
    "retained0008": frozenset({"0007", "0008"}),
}
MIGRATION_ONLY = frozenset({"0015", "0016", "0018", "0019", "0021", "0022"})


class SchemaAdmissionError(RuntimeError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


async def require_schema(conn: AsyncConnection, *, consumer: Consumer = "portfolio") -> str:
    """Bind a reviewed consumer to its finite schema contract before any writes."""
    try:
        versions = (
            (await conn.execute(text("SELECT version_num FROM public.alembic_version")))
            .scalars()
            .all()
        )
    except DBAPIError:
        raise SchemaAdmissionError("schema_unavailable") from None
    if len(versions) != 1:
        raise SchemaAdmissionError("schema_unavailable")
    revision = versions[0]
    if not isinstance(revision, str):
        raise SchemaAdmissionError("schema_unavailable")
    if revision in MIGRATION_ONLY:
        raise SchemaAdmissionError("migration_only")
    if consumer not in SUPPORTED or revision not in SUPPORTED[consumer]:
        raise SchemaAdmissionError("incompatible_schema")
    if revision in PORTFOLIO_PREFLIGHT_SQL:
        acl_sha256 = {
            "0025": ACL_0025_SHA256,
            "0026": ACL_0026_SHA256,
            "0027": ACL_0026_SHA256,
            "0028": ACL_0028_SHA256,
            "0029": ACL_0029_SHA256,
            "0030": ACL_0030_SHA256,
            "0031": ACL_0031_SHA256,
            "0032": ACL_0032_SHA256,
            "0033": ACL_0033_SHA256,
            "0034": ACL_0034_SHA256,
        }.get(revision, ACL_0023_SHA256)
        try:
            await conn.execute(text(PORTFOLIO_PREFLIGHT_SQL[revision]))
            if (await conn.execute(text(ACL_SQL))).scalar_one() != acl_sha256:
                raise SchemaAdmissionError("incompatible_authority")
            if (
                await conn.execute(text(DEFAULT_ACL_0023_SQL))
            ).scalar_one() != DEFAULT_ACL_0023_SHA256:
                raise SchemaAdmissionError("incompatible_authority")
        except DBAPIError:
            raise SchemaAdmissionError("incompatible_authority") from None
    return revision
