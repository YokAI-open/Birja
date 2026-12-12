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

# Freeze the same ACL projection and accepted lanes as 0033 preflight. The
# migration can run independently of later edits to runtime grant policies.
_INITIAL_ACL = "6dfc328bda8577360c8a2994cd5c1c00bd1cae1cbd542be6c1b3a0f3c4f71d76"
_LEGACY_0014_ACL = "8f48c68571268efe53c84883faa9f3de4c676721acc2d003be10cae58df1dc06"
_BUILTIN_DEFAULT_ACL = "3c6c72d38f50b3150f0c849954fa0842a0711cfcbda15936e470bc648d436ebe"
_PRIVATE_DEFAULT_ACL = "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
_GRANTED_0033_ACL = "577f9331dcecfb0a4eea0cc1d2f522c56a5686878692eb08e03d53776c36c8e2"
_DOWNGRADE_ACLS = {
    (_INITIAL_ACL, _BUILTIN_DEFAULT_ACL),
    (_INITIAL_ACL, _PRIVATE_DEFAULT_ACL),
    (_LEGACY_0014_ACL, _BUILTIN_DEFAULT_ACL),
    (_LEGACY_0014_ACL, _PRIVATE_DEFAULT_ACL),
    ("780155d8a526785da4d9280f2fd6f0dd33ae1c2288c4a5f29d350c7d15ee5fb7", _PRIVATE_DEFAULT_ACL),
    ("3d6dda59ab89188de416d95b06176c78b5673c650e622029d9d61354fe41235b", _PRIVATE_DEFAULT_ACL),
    (_GRANTED_0033_ACL, _PRIVATE_DEFAULT_ACL),
}
_DOWNGRADE_ACL_SQL = """
WITH entries(kind, value) AS (
 SELECT 'object', jsonb_build_array('relation',c.relname,coalesce(r.rolname,'PUBLIC'),
  x.privilege_type,x.is_grantable)
 FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,
  acldefault(CASE WHEN c.relkind='S' THEN 'S'::"char" ELSE 'r'::"char" END,c.relowner))) x
 LEFT JOIN pg_roles r ON r.oid=x.grantee
 WHERE c.relnamespace='public'::regnamespace AND c.relkind IN ('r','S')
 AND x.grantee<>c.relowner
 UNION ALL SELECT 'object', jsonb_build_array('column',c.relname,a.attname,
  coalesce(r.rolname,'PUBLIC'),x.privilege_type,x.is_grantable)
 FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
 CROSS JOIN LATERAL aclexplode(a.attacl) x LEFT JOIN pg_roles r ON r.oid=x.grantee
 WHERE c.relnamespace='public'::regnamespace AND a.attnum>0 AND NOT a.attisdropped
 AND x.grantee<>c.relowner
 UNION ALL SELECT 'object', jsonb_build_array('routine',p.oid::regprocedure::text,
  coalesce(r.rolname,'PUBLIC'),x.privilege_type,x.is_grantable)
 FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x
 LEFT JOIN pg_roles r ON r.oid=x.grantee
 WHERE p.pronamespace='public'::regnamespace AND x.grantee<>p.proowner
 UNION ALL SELECT 'default', jsonb_build_array('default',CASE WHEN scope.namespace=0 THEN 'global'
  ELSE 'public' END,scope.kind,coalesce(grantee.rolname,'PUBLIC'),x.privilege_type,x.is_grantable)
 FROM (VALUES (0::oid,'r'),(0::oid,'S'),(0::oid,'f'),
  ('public'::regnamespace::oid,'r'),('public'::regnamespace::oid,'S'),
  ('public'::regnamespace::oid,'f')) scope(namespace,kind)
 CROSS JOIN pg_roles creator
 LEFT JOIN pg_default_acl d ON d.defaclrole=creator.oid
  AND d.defaclnamespace=scope.namespace AND d.defaclobjtype=scope.kind::"char"
 CROSS JOIN LATERAL unnest(coalesce(d.defaclacl,CASE WHEN scope.namespace=0
  THEN acldefault(scope.kind::"char",creator.oid) ELSE '{}'::aclitem[] END)) item(value)
 CROSS JOIN LATERAL aclexplode(ARRAY[item.value]) x
 LEFT JOIN pg_roles grantee ON grantee.oid=x.grantee
 WHERE creator.rolname='birja_migrator' AND x.grantee<>creator.oid
)
SELECT encode(sha256(convert_to(coalesce(jsonb_agg(value ORDER BY value::text)
 FILTER (WHERE kind='object'),'[]')::text,'UTF8')),'hex'),
 encode(sha256(convert_to(coalesce(jsonb_agg(value ORDER BY value::text)
 FILTER (WHERE kind='default'),'[]')::text,'UTF8')),'hex')
FROM entries
"""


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
    # Take the parent first, matching the order of the capture transaction.
    bind.exec_driver_sql("""
        LOCK TABLE public.portfolio_daily_values, public.portfolio_daily_metal_values
        IN ACCESS EXCLUSIVE MODE
    """)
    if bind.scalar(sa.text("SELECT EXISTS (SELECT FROM public.portfolio_daily_metal_values)")):
        raise RuntimeError("Cannot downgrade with captured metal evidence")
    acl, default_acl = bind.exec_driver_sql(_DOWNGRADE_ACL_SQL).one()
    if (acl, default_acl) not in _DOWNGRADE_ACLS:
        raise RuntimeError("Cannot downgrade with unexpected daily metal downgrade privileges")
    bind.exec_driver_sql("""
        DROP FUNCTION public.append_portfolio_daily_value(
            bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb
        )
    """)
    bind.exec_driver_sql("DROP TABLE public.portfolio_daily_metal_values")
    if acl == _GRANTED_0033_ACL:
        bind.exec_driver_sql("""
            GRANT INSERT (
                portfolio_id,user_id,utc_day,captured_at,starting_cash,total_value,valuation_complete
            ) ON public.portfolio_daily_values TO birja_scheduler
        """)
        bind.exec_driver_sql("""
            GRANT USAGE ON SEQUENCE public.portfolio_daily_values_id_seq TO birja_scheduler
        """)
