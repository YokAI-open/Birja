#!/usr/bin/env bash
# Explicit privileged operation, never an application startup hook.
# Inspect: --synthetic /tmp/birja-backup-test-*/roles.json --inspect
# Apply additionally requires --apply --approved-operation populated-role-transition.
# Production: --production (fixed /etc/birja/db-roles.json), only after the
# separately approved off-server recovery gate. No production read by tests.
set -Eeuo pipefail
umask 077
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 - "$SCRIPT_DIR" "$@" <<'PY'
import importlib.util
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("guard")


def private(path):
    p = Path(path)
    require(p.is_absolute() and p.resolve() == p)
    s = p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid() and s.st_mode & 0o077 == 0)
    return p


COLLATION_PREFLIGHT = r"""BEGIN READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL lock_timeout = '3s';
SELECT CASE WHEN
  (SELECT count(*) = 1 AND bool_and(
      datcollversion IS NOT NULL
             AND pg_database_collation_actual_version(oid) IS NOT NULL
             AND datcollversion = pg_database_collation_actual_version(oid))
   FROM pg_database WHERE datname = current_database())
  AND NOT EXISTS (
    SELECT 1 FROM pg_index i
    JOIN pg_class t ON t.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'public' AND (NOT i.indisvalid OR NOT i.indisready))
  AND NOT EXISTS (
    SELECT 1 FROM pg_index i
    JOIN pg_class t ON t.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    CROSS JOIN LATERAL unnest(i.indcollation) AS used(oid)
    JOIN pg_collation c ON c.oid = used.oid
    WHERE n.nspname = 'public' AND c.collprovider IN ('b', 'c', 'i')
      -- The built-in bytewise C/POSIX definitions are intentionally unversioned.
      -- Unknown NULL versions remain blocked, including custom collations.
      AND (c.collprovider = 'c' AND c.collnamespace = 'pg_catalog'::regnamespace
           AND c.collname IN ('C', 'POSIX') AND c.collisdeterministic
           AND c.collcollate = c.collname::text AND c.collctype = c.collname::text
           AND c.collversion IS NULL
           AND pg_collation_actual_version(c.oid) IS NULL) IS NOT TRUE
      AND (c.collversion IS NULL OR pg_collation_actual_version(c.oid) IS NULL
           OR c.collversion IS DISTINCT FROM pg_collation_actual_version(c.oid)))
  THEN 'collation_ok' ELSE 'collation_blocked' END;
ROLLBACK;
"""


def main():
    source = Path(sys.argv[1])
    args = sys.argv[2:]
    if args == ["--print-collation-preflight"]:
        print(COLLATION_PREFLIGHT, end="")
        return
    require(len(args) >= 2)
    synthetic = args[0] == "--synthetic"
    if synthetic:
        p = private(args[1])
        require(re.fullmatch(r"/tmp/birja-backup-test-[A-Za-z0-9_-]+/roles\.json", str(p)))
        rest = args[2:]
        root = p.parent
        require(root.stat().st_mode & 0o077 == 0)
    else:
        require(args[0] == "--production" and os.geteuid() == 0)
        p = private("/etc/birja/db-roles.json")
        rest = args[1:]
        root = Path("/etc/birja")
    bond = rest == ["--resume-bond-migration", "--approved-operation", "bond-0031-cutover"]
    resume = bond or rest == ["--resume-portfolio-migration", "--approved-operation",
                             "portfolio-migration-to-final"]
    # Recovery-only synthetic Compose intentionally contains no application or
    # migration service. Actual staged runner tests use owned dev Compose.
    require(not resume or not synthetic)
    apply = rest == ["--apply", "--approved-operation", "populated-role-transition"] or resume
    require(apply or rest == ["--inspect"])
    c = json.loads(p.read_text())
    require(set(c) == {"project", "db_name", "bootstrap", "password_files"})
    require((c["project"], c["db_name"], c["bootstrap"]) ==
            (("birja-ops-test", "birja_source_test", "birja_ops_bootstrap") if synthetic else
             ("birja-prod", "birja", "birja")))
    require(set(c["password_files"]) == {"app", "scheduler", "migrator"})
    # Source/config are never sourced or evaluated. Secrets go to psql stdin,
    # constrained hex plus psql literal binding, never argv/environment/logs.
    values = {"apply": "true" if apply else "false", "bootstrap": c["bootstrap"], "db_name": c["db_name"]}
    for role, path in c["password_files"].items():
        require(Path(path).parent == root and Path(path).name == role)
        if apply:
            password = private(path).read_text().strip()
            require(re.fullmatch(r"[0-9a-f]{64}", password))
            values[role + "_password"] = password
    # Retained helper must use its authenticated orchestration, even when the
    # selected application checkout is an older release.
    compose = source.parent / ("docker-compose.ops-test.yml" if synthetic else "docker-compose.prod.yml")
    require(compose.is_file() and not compose.is_symlink())
    if synthetic:
        require(hashlib.sha256(compose.read_bytes()).hexdigest() in (
            "634eabc7c1c3e4235a2d506e7ac1b8417b5cffcca0203df6f4f578f0420ddc91",
            "d570e22ff4d1bb5e72b07a228ff3c468f97a4d2404c51997147b7683b52f4101",
        ))
    env_file = "/dev/null" if synthetic else "/etc/birja/prod.env"
    dc = ["/usr/bin/docker", "compose", "--env-file", env_file, "-p", c["project"], "-f", str(compose)]
    lock = root / "operation.lock" if synthetic else Path("/var/lock/birja-deploy.lock")
    spec = importlib.util.spec_from_file_location("backup", source / "backup-snapshot.py")
    backup = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(backup)
    with backup.acquire_operation_lock(lock) as held:
        cmd_env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"}
        if bond:
            require(os.environ.get("BIRJA_BACKUP_LOCK_FD") is not None)
            spec = importlib.util.spec_from_file_location("bond", source / "bond-release-stage.py")
            stage = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(stage)
            dc, cmd_env = stage.migration_command(source.parent, held)
        if not synthetic:
            binding_spec = importlib.util.spec_from_file_location("bindings", source / "datastore-bindings.py")
            bindings = importlib.util.module_from_spec(binding_spec)
            binding_spec.loader.exec_module(bindings)
            check = "--check-running" if apply else "--check-running-before-upgrade"
            bindings.main([check], inherited=str(held.fileno()))
        # Read-only and bounded: never refresh catalog versions or rebuild an
        # index here. Unknown versions require separately approved maintenance.

        probe = subprocess.run(dc + ["exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", c["bootstrap"], "-d", c["db_name"]],
                               input=COLLATION_PREFLIGHT.encode(), capture_output=True, timeout=15, check=False,
                               env=cmd_env)
        require(probe.returncode == 0 and probe.stdout == b"collation_ok\n")
        if resume:
            running = subprocess.run(dc + ["ps", "--status", "running", "--services"],
                capture_output=True, timeout=15, check=False,
                env=cmd_env)
            require(running.returncode == 0 and not
                    ({"backend", "scheduler"} & set(running.stdout.decode().splitlines())))
            # The reviewed migrate image authenticates session_user exactly as
            # birja_migrator and verifies its fixed source before touching SQL.
            # Never invoke ordinary bootstrap/readiness on a staged schema.
            result = subprocess.run(dc + ["run", "--rm", "--no-deps", "migrate",
                "env", "OTP_HMAC_SECRET=migration-unused-not-an-otp-secret-000000",
                "JWT_SECRET=migration-unused-not-a-jwt-secret-000000",
                "EMAIL_BACKEND=resend", "RESEND_API_KEY=migration-unused",
                "EMAIL_FROM=migration@example.invalid", "python", "-m",
                "app.db.portfolio_migrate"], capture_output=True, timeout=200, check=False,
                env=cmd_env)
            require(result.returncode == 0)
        prefix = "".join("\\set " + k + " '" + v + "'\n" for k, v in values.items())
        # The revision-selected bootstrap validates exact0014 definer/helper
        # bodies, owners, paths and ACLs before any role/table privilege change.
        # Inspection executes that same read-only identity preflight; it cannot
        # silently repair a substituted financial function.
        sql = prefix + (source / "db/bootstrap-roles.sql").read_text()
        result = subprocess.run(dc + ["exec", "-T", "postgres", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", c["bootstrap"], "-d", c["db_name"]],
                                input=sql.encode(), capture_output=True, timeout=150, check=False,
                                env=cmd_env)
        require(result.returncode == 0)
    print("db_roles_preflight=true mode=" + ("apply" if apply else "inspect") + " tables=9 owners=migrator runtime=app,scheduler secrets_printed=false")


try:
    main()
except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired):
    print("db_roles_failed=true diagnostics=redacted", file=sys.stderr)
    sys.exit(1)
PY
