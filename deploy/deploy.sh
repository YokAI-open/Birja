#!/usr/bin/env bash
# Birja production deploy (the single deploy command, D-02).
#
#   /srv/birja/deploy/deploy.sh              deploy main
#   DEPLOY_REF=<branch|tag|sha> /srv/birja/deploy/deploy.sh
#   /srv/birja/deploy/deploy.sh --rollback   return to the previous deploy
#
# Rollback target (deploys.log, one line per successful deploy or rollback:
# "time sha release ref", ref "rollback" for rollbacks):
#   The log is replayed as a stack of live releases. A deploy pushes its
#   entry. A rollback entry pops entries until its own SHA is on top, so a
#   rolled-back release is never picked again.
#   - Normal case: the target is the newest stack entry below the top whose
#     SHA differs from the top (skips repeated deploys of the same SHA).
#   - After a failed deploy (it never logs; $PENDING_MARK is left behind, or
#     the checkout HEAD differs from the top SHA) the top entry itself is the
#     last good release, so that is the target.
#   Migrations are never undone.
#   The price scheduler (Phase 3) is built and started with the backend; a
#   rollback to a release without it removes it (--remove-orphans).
# Self re-exec: if the checked-out ref changes deploy/deploy.sh, the deploy
#   re-runs the new script once (BIRJA_DEPLOY_REEXEC guard) for the same SHA,
#   keeping the lock. Rollback never re-execs: it runs this script's logic.
#
# Undo / teardown:
#   docker compose -p birja-prod down   stops the stack; volumes are kept.
#   (down -v deletes ALL prod data: only run it with explicit intent.)
#   Then: rm -rf /srv/birja /var/www/birja /var/lib/birja
set -Eeuo pipefail
umask 022

APP_DIR=/srv/birja                          # prod checkout; never the dev tree
ENV_FILE=/etc/birja/prod.env                # root-600 prod secrets
WEB_ROOT=/var/www/birja                     # releases/ + current symlink served by nginx
STATE_DIR=/var/lib/birja                    # deploy history
DEPLOY_LOG=$STATE_DIR/deploys.log           # time sha release ref, one line per deploy
PENDING_MARK=$STATE_DIR/deploy.pending      # exists while a deploy is unfinished/failed
LOCK=/var/lock/birja-deploy.lock            # prevents concurrent deploys
HOST=birja.nist.one                         # public host name
CERT=/etc/nginx/certs/nist.one/fullchain.pem  # installed origin certificate
NODE_BASE_IMAGE=docker.io/library/alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf # frontend toolchain base
KEEP_RELEASES=3                             # static releases kept on disk
BUILD_UID=1000                              # unprivileged uid for the frontend build (node in the image)
REF="${DEPLOY_REF:-main}"                   # D-05: ref override
NEW_SCRIPT=$APP_DIR/deploy/deploy.sh        # this script as checked out by a deploy
if [ -n "${BIRJA_RETAINED_DIR:-}" ]; then
  # The entrypoint verified the immutable bundle before executing this file.
  NEW_SCRIPT=$BIRJA_RETAINED_DIR/deploy/deploy.sh
fi
# Hash of the script bash is running now, taken before any checkout can
# replace it on disk (compared after checkout, see maybe_reexec).
SELF_HASH=$(sha256sum 2>/dev/null < "${BASH_SOURCE[0]}" | awk '{print $1}' || true)

STEP="startup"

bindings() {
  BIRJA_BACKUP_LOCK_FD=9 python3 "$BIRJA_RETAINED_DIR/deploy/datastore-bindings.py" "$@"
}

dc() {
  if [ -n "${BIRJA_RETAINED_DIR:-}" ]; then
    bindings --write-overlay || return 1
    if [ "${1:-}" = up ]; then bindings --check-volumes || return 1; fi
    local suffix=""
    if [ "$(git -C "$APP_DIR" rev-parse HEAD)" = "$(git -C "$APP_DIR" rev-parse 'v0.3.1^{commit}')" ]; then suffix='?ssl=verify-full'; fi
    BIRJA_OLD_TLS_SUFFIX=$suffix BIRJA_APP_DIR=$APP_DIR BIRJA_OPS_DIR=$BIRJA_RETAINED_DIR BIRJA_MIGRATOR_CONTEXT=$BIRJA_RETAINED_DIR/backend \
      docker compose -p birja-prod -f "$BIRJA_RETAINED_DIR/docker-compose.prod.yml" \
        -f "$BIRJA_RETAINED_DIR/deploy/db-security.compose.yml" \
        -f /var/lib/birja/ops/datastore-volumes.json --env-file "$ENV_FILE" "$@"
  else
    docker compose -f "$APP_DIR/docker-compose.prod.yml" --env-file "$ENV_FILE" "$@"
  fi
}

supported_ref() {
  # Explicit compatibility set: other releases require a reviewed bundle update.
  case "$1" in main|v0.3.1|"${BIRJA_TESTED_SOURCE:-unsupported}") return 0 ;; *) return 1 ;; esac
}

application_schema_incompatible() {
  echo 'application_schema_incompatible=true' >&2
  return 1
}

portfolio_source_supported() {
  local digest
  digest=$(git -C "$APP_DIR" show "$1:backend/alembic/versions/0017_portfolio_ownership.py" 2>/dev/null |
    sha256sum | awk '{print $1}') || return 1
  [ "$digest" = 92cff0699a40b0b8f5f4d66bc56a39a2ef88e3184860d86d6957607a3413f32b ]
}

closure_source_supported() {
  # The retained tested commit alone is insufficient when its schema authority
  # is missing or altered. Authenticate the exact reviewed successor profile.
  local name expected actual
  while read -r name expected; do
    actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
    [ "$actual" = "$expected" ] || return 1
  done <<'CLOSURE_PINS'
backend/alembic/versions/0023_portfolio_closure_authority.py d62c175438c9b1022771df1cac6e4b9333f77a2b8c3375aa365840daa78ce8b5
backend/alembic/sql/0023_portfolio_closure.sql 59577ba16c9e9ea9740c2cb0d171b7006931bb6b1b9e5d0408c9a6f673f7c920
backend/app/db/portfolio_bootstrap.py 15d84249e11bad99c8e259c54680fdc5303e6771c63b501c71f79601ab0bc071
backend/app/db/portfolio_migrate.py bfc2990eca9e70993b228b7ca52ab7c47fb17610719944779ad97b94dd57cd17
backend/app/db/schema_contract.py c48e0aee909bad9ff263d1ccc2552b17921c9a802ba0b6f75a30fdffbbfd4542
CLOSURE_PINS
}

reported_halt_source_supported() {
  local name expected actual
  while read -r name expected; do
    actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
    [ "$actual" = "$expected" ] || return 1
  done <<'HALT_PINS'
backend/alembic/versions/0023_portfolio_closure_authority.py d62c175438c9b1022771df1cac6e4b9333f77a2b8c3375aa365840daa78ce8b5
backend/alembic/sql/0023_portfolio_closure.sql 59577ba16c9e9ea9740c2cb0d171b7006931bb6b1b9e5d0408c9a6f673f7c920
backend/alembic/versions/0024_stock_halt_snapshot.py 792f45724769b22df272a119633bc19a789e8b4153dedc96397b4ba0efcad7fd
backend/alembic/sql/0024_stock_halt_snapshot.sql fa19099943dd885cfa3548cd45f25fb5d5150307524ea41d0cae0aa4b2c6e986
backend/app/db/portfolio_bootstrap.py 2b2fd62abb5fbd7915172de17a3bdee13f5957a00216932f32897ded30547fb5
backend/app/db/portfolio_migrate.py c604cdd6ba5cdc1c991a1c3783d7af58cd9b416cb731b07bfbda8310047eea35
backend/app/db/schema_contract.py 3b8c8dee9e2211365a322efe2be44ebb921d640edfdcd9ae0a52bd365092f324
HALT_PINS
}

stock_catalog_source_supported() {
  local name expected actual
  while read -r name expected; do
    actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
    [ "$actual" = "$expected" ] || return 1
  done <<'CATALOG_PINS'
backend/alembic/versions/0023_portfolio_closure_authority.py d62c175438c9b1022771df1cac6e4b9333f77a2b8c3375aa365840daa78ce8b5
backend/alembic/sql/0023_portfolio_closure.sql 59577ba16c9e9ea9740c2cb0d171b7006931bb6b1b9e5d0408c9a6f673f7c920
backend/alembic/versions/0024_stock_halt_snapshot.py 792f45724769b22df272a119633bc19a789e8b4153dedc96397b4ba0efcad7fd
backend/alembic/sql/0024_stock_halt_snapshot.sql fa19099943dd885cfa3548cd45f25fb5d5150307524ea41d0cae0aa4b2c6e986
backend/alembic/versions/0025_stock_catalog.py cd1890bfec3b1dc4b638fd3e86c9217d6eb331be3e895f2443b74fd88d078826
backend/alembic/sql/0025_stock_catalog.sql 7665f5df6c828f681f6d7db7dda8b4cbf1a19d4f645fa4003fec94c1a5fa32fa
backend/app/db/portfolio_bootstrap.py 01bec26cbefcf006f2ad3d5ded58a089d270f0afd984c5f1f4193f066d827c1b
backend/app/db/portfolio_migrate.py cc180f5f87b14acc8cafc85a621f26254bed7ac11bf03cca7c0997714c6ad531
backend/app/db/schema_contract.py 8d67928947550073688dbd2ea5713db66c00c1658d31206766588ccce9052b0a
backend/app/db/dev_bootstrap.py df74dc8fe71f6b18f8ed0c5b435055172c2c4f9289eb503fb0bbe497cc6d47fd
deploy/db/bootstrap-roles.sql 78e1c8d9e461b50900c70199ac6f5fc41d997c11c471eb93121e4689afad24ca
CATALOG_PINS
}

daily_value_source_supported() {
  local name expected actual
  while read -r name expected; do
    actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
    [ "$actual" = "$expected" ] || return 1
  done <<'DAILY_VALUE_PINS'
backend/alembic/sql/0028_portfolio_daily_values.sql 6982dea7fb2590633d622f53e856a079f15510766f3043bc4dda808458846954
backend/alembic/versions/0028_portfolio_daily_values.py 99ad0ef275fc877225ea13408b5c7c407465b5fb3cbae1b6ca1aefcaa80f0879
backend/app/db/dev_bootstrap.py 483ba7f4cd0b743e1a57f3fb6708d223f0517fc8c0a5ee2e4981eec0ecea0801
backend/app/db/portfolio_bootstrap.py ea5aa7924c69662ee9ac649d7b215071b23f240f74835306126205e4551769f8
backend/app/db/portfolio_migrate.py 315d19423840ebf05ee5df0cb330b60b964ccd7e8bbbb7921f73fcb2f8c6e1be
backend/app/db/schema_contract.py 452680b4c8193ed52541b14095707eeabaa150373ab13c494caae974bc7d0ffd
backend/app/models/__init__.py 670efc0f7a2d6a7d78b10c1afe9cb0fe18807dd966ee32ae3bd9b85b6af71bbc
backend/app/models/portfolio_daily_value.py 718bb9e5d0619bbe48d4feec977b903071111de90627c03c394d5ea225d218c4
backend/app/schemas/portfolio_daily_values.py 75f59be479aa2c33576b05407864685f287cf2b78fdc6a5b720dbe0ea9ad0871
backend/app/services/portfolio_daily_values.py 429a676027185c40f35ecd9d9c11cce6138c3387a2b8699d988fa9d1f8623e08
backend/app/tasks/portfolio_daily_values.py e1c3b5e1f619b0f9f24dc3984c17d30cf741e09caf66ac438ad97ed2f1e27aca
deploy/db/bootstrap-roles.sql 7e51a8bb080519e838a3cf756db4214a9d45fd45eb383248f2ee55270acda03d
DAILY_VALUE_PINS
}

stock_catalog_finance_source_supported() {
  local name expected actual revision=${2:-0026}
  if [ "$revision" = 0028 ]; then
    daily_value_source_supported "$1" || return 1
  fi
  if [[ "$revision" = 0027 || "$revision" = 0028 ]]; then
    while read -r name expected; do
      if [ "$revision" = 0028 ]; then
        case "$name" in
          backend/app/db/dev_bootstrap.py|backend/app/db/portfolio_bootstrap.py|backend/app/db/portfolio_migrate.py|backend/app/db/schema_contract.py|deploy/db/bootstrap-roles.sql) continue ;;
        esac
      fi
      actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
      [ "$actual" = "$expected" ] || return 1
    done <<'CATALOG_NYSE_PINS'
backend/alembic/versions/0027_stock_catalog_nyse_source.py 9ebf379351b670ac376100bb6922d5fda8a27bcecb44d031cf9db080c105c427
backend/app/db/dev_bootstrap.py 142a83e62460fc747e994d0bea5de492860eaadf27f136e08b6b1748fc232a70
backend/app/db/portfolio_bootstrap.py a038e69cd351c4f7a51883ac1af1bffb28c9dd59bdccb5445d9f87d450324eac
backend/app/db/portfolio_migrate.py 52d270a4f91f3f6015fe8b07b57430450337d98822edf37e5ec56ac704fe471e
backend/app/db/schema_contract.py e9d0783c2a87f888b0ccc79cec350ca0ae2403a69d4629a5ee6b50213d7763ed
backend/app/models/stock_catalog.py 343adeb595efc1c4cfba39b7a10d6c7d5dc446adaf70615cc103f8a3b093613f
deploy/db/bootstrap-roles.sql 229a9c1dafcaeaf76b99c5f9db05574c88a08d7a1baff65a2fcde26d659c0a88
CATALOG_NYSE_PINS
  fi
  while read -r name expected; do
    if [[ "$revision" = 0027 || "$revision" = 0028 ]]; then
      case "$name" in
        backend/app/db/dev_bootstrap.py|backend/app/db/portfolio_bootstrap.py|backend/app/db/portfolio_migrate.py|backend/app/db/schema_contract.py|deploy/db/bootstrap-roles.sql) continue ;;
      esac
    fi
    if [[ "$revision" = 0028 && "$name" = backend/app/models/__init__.py ]]; then continue; fi
    actual=$(git -C "$APP_DIR" show "$1:$name" 2>/dev/null | sha256sum | awk '{print $1}') || return 1
    [ "$actual" = "$expected" ] || return 1
  done <<'CATALOG_FINANCE_PINS'
backend/alembic/versions/0023_portfolio_closure_authority.py d62c175438c9b1022771df1cac6e4b9333f77a2b8c3375aa365840daa78ce8b5
backend/alembic/sql/0023_portfolio_closure.sql 59577ba16c9e9ea9740c2cb0d171b7006931bb6b1b9e5d0408c9a6f673f7c920
backend/alembic/versions/0024_stock_halt_snapshot.py 792f45724769b22df272a119633bc19a789e8b4153dedc96397b4ba0efcad7fd
backend/alembic/sql/0024_stock_halt_snapshot.sql fa19099943dd885cfa3548cd45f25fb5d5150307524ea41d0cae0aa4b2c6e986
backend/alembic/versions/0025_stock_catalog.py cd1890bfec3b1dc4b638fd3e86c9217d6eb331be3e895f2443b74fd88d078826
backend/alembic/sql/0025_stock_catalog.sql 7665f5df6c828f681f6d7db7dda8b4cbf1a19d4f645fa4003fec94c1a5fa32fa
backend/alembic/versions/0026_stock_catalog_finance.py b003b09d70d6ea4df410874015cbe2b8230726fe9f9d5d0c587e65f91b6e1189
backend/alembic/sql/0026_stock_catalog_finance.sql eb4a44fd9a2812aa693607db00d7d53240d8afb4d7e0bd1305035b1e15845a04
backend/alembic/sql/0026_stock_catalog_execution.sql b8cc7ea9d8c9227bf420778912f86d7f2cbddca0494e608cd157f929917630fe
backend/alembic/sql/0026_stock_catalog_actions.sql 6aa0c43d7554fdb7ab85ee557bfcbee6a0fc8e286a5b118d999b3937139a28c3
backend/app/db/portfolio_bootstrap.py c19b779e6949bad9fafa79ade0f3faf22e38497f56ea4e471348ee1ca6c52225
backend/app/db/portfolio_migrate.py c33f3569a4bbad31fb21db4b0f30e538936f01fbd36e7903fa2400ec831d77d0
backend/app/db/schema_contract.py a7342206005e59e6560ebcb90abdb98daef85a984dc5041cc8787197e4e49d65
backend/app/db/dev_bootstrap.py 414cf383977c21a2c9decc3ae3c85092c8a2acb80855b896c652955d887ecf20
backend/app/models/__init__.py dfc017825d1faa1cd56a0da35526c1fbb3984b39eee8d0f19f35b81199dbf3e0
backend/app/models/stock_catalog_finance.py 4ae1034ef17a80133503ea1dc917c929a189997ca13dfe327f6b3a6202a82e11
backend/app/models/price.py 423c4c3860929d7e6a4500e15a2d80bb8d5b93a87ccccbddf2464c4a7ee078c1
backend/app/services/corporate_actions.py 62dc0a9dc399cc1c0771d83be850237117779147b00e6d4c63f42088eb1c4d9c
deploy/db/bootstrap-roles.sql 51ce20003aea6a9c9d4d03f8eae67e708a4571555b56e9de61a6104122dfd128
CATALOG_FINANCE_PINS
}

daily_value_source_marker() {
  git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0028_portfolio_daily_values.py" 2>/dev/null
}

dividend_launch_source_marker() {
  git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0029_stock_dividend_launch.py" 2>/dev/null
}

dividend_launch_source_supported() {
  # Use the same reviewed pins as the recovery producer, against the selected
  # Git object. The helper is an authenticated file in the retained installer.
  python3 -I - "$BIRJA_RETAINED_DIR/deploy/backup-snapshot.py" "$APP_DIR" "$1" <<'PYTHON'
import hashlib
import importlib.util
import subprocess
import sys

sys.dont_write_bytecode = True
helper, checkout, commit = sys.argv[1:]
spec = importlib.util.spec_from_file_location('backup_source', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
for name, expected in module.DIVIDEND_LAUNCH_SOURCE_SHA256.items():
    source = subprocess.run(['git', '-C', checkout, 'show', commit + ':' + name],
                            capture_output=True, check=False)
    if source.returncode != 0 or hashlib.sha256(source.stdout).hexdigest() != expected:
        sys.exit(1)
PYTHON
}

admit_application_source() {
  # ADMITTED_REVISION is authenticated by recovery_gate; tested_source is
  # pinned by the retained manifest. A mutable ref name proves neither.
  [[ "${1:-}" =~ ^[0-9a-f]{40}$ ]] || { application_schema_incompatible; return 1; }
  if git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0031_bond_payments.py" 2>/dev/null; then
    # The protected single-lock stage alone can bring up 0031 writers from
    # the exact selected clone. Legacy deploy and rollback stay finite.
    application_schema_incompatible
    return 1
  fi
  if dividend_launch_source_marker "$1"; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && dividend_launch_source_supported "$1" || {
      application_schema_incompatible; return 1;
    }
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0028|0029) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0029 ] && return 0
    application_schema_incompatible
    return 1
  fi
  if daily_value_source_marker "$1"; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && stock_catalog_finance_source_supported "$1" 0028 || {
      application_schema_incompatible; return 1;
    }
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0027|0028) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0028 ] && return 0
    application_schema_incompatible
    return 1
  fi
  if git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0027_stock_catalog_nyse_source.py" 2>/dev/null; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && stock_catalog_finance_source_supported "$1" 0027 || {
      application_schema_incompatible; return 1;
    }
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0007|0008|0009|0010|0011|0012|0013|0014|0017|0020|0023|0024|0025|0026|0027) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0027 ] && return 0
    application_schema_incompatible
    return 1
  fi
  if git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0026_stock_catalog_finance.py" 2>/dev/null; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && stock_catalog_finance_source_supported "$1" || {
      application_schema_incompatible; return 1;
    }
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0007|0008|0009|0010|0011|0012|0013|0014|0017|0020|0023|0024|0025|0026) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0026 ] && return 0
    application_schema_incompatible
    return 1
  fi
  if git -C "$APP_DIR" cat-file -e "$1:backend/alembic/versions/0025_stock_catalog.py" 2>/dev/null; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && stock_catalog_source_supported "$1" || {
      application_schema_incompatible; return 1;
    }
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0007|0008|0009|0010|0011|0012|0013|0014|0017|0020|0023|0024|0025) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0025 ] && return 0
    application_schema_incompatible
    return 1
  fi
  if [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && reported_halt_source_supported "$1"; then
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0007|0008|0009|0010|0011|0012|0013|0014|0017|0020|0023|0024) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    case "${ADMITTED_REVISION:-}" in 0023|0024) return 0 ;; esac
  fi
  if [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && closure_source_supported "$1"; then
    if [ "${2:-runtime}" = portfolio-upgrade ]; then
      case "${ADMITTED_REVISION:-}" in
        0007|0008|0009|0010|0011|0012|0013|0014|0017|0020|0023) return 0 ;;
        *) application_schema_incompatible; return 1 ;;
      esac
    fi
    [ "${ADMITTED_REVISION:-}" = 0023 ] && return 0
    # Earlier runtime rollback contracts remain below; no downgrade is run.
  fi
  if [ "${2:-runtime}" = portfolio-upgrade ]; then
    [ "$1" = "${BIRJA_TESTED_SOURCE:-}" ] && portfolio_source_supported "$1" || {
      application_schema_incompatible; return 1;
    }
    case "${ADMITTED_REVISION:-}" in
      0007|0008|0009|0010|0011|0012|0013|0014|0017) return 0 ;;
      *) application_schema_incompatible; return 1 ;;
    esac
  fi
  case "${ADMITTED_REVISION:-}" in
    0007|0008|0009|0010|0011|0012|0013)
      if portfolio_source_supported "$1"; then application_schema_incompatible; return 1; fi
      return 0 ;;
    0014|0017)
      [[ "${BIRJA_TESTED_SOURCE:-}" =~ ^[0-9a-f]{40}$ ]] &&
        [ "$1" = "$BIRJA_TESTED_SOURCE" ] || { application_schema_incompatible; return 1; }
      if [ "$ADMITTED_REVISION" = 0017 ]; then
        portfolio_source_supported "$1" || {
          application_schema_incompatible; return 1;
        }
      elif portfolio_source_supported "$1"; then
        application_schema_incompatible; return 1
      fi
      return 0 ;;
  esac
  application_schema_incompatible
}

checkout_source() {
  # The installer owns this launcher outside the sparse application source.
  # Git still detects an existing excluded tracked path as a local change.
  # Remove only our exact launcher during checkout, then restore it even if
  # checkout fails. The path is absent, never an old executable, in between.
  python3 - "$APP_DIR" "$1" "$LOCK" <<'PY'
import importlib.util, os, pathlib, stat, subprocess, sys
sys.dont_write_bytecode = True
app = pathlib.Path(sys.argv[1])
launcher = app / 'deploy/deploy.sh'
content = '#!/bin/bash\nexec /usr/local/sbin/birja-deploy "$@"\n'
s = launcher.lstat()
assert stat.S_ISREG(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022
assert launcher.read_text() == content
patterns = subprocess.run(['git','-C',str(app),'sparse-checkout','list'], capture_output=True, check=True).stdout.decode().splitlines()
assert patterns == ['/*', '!/deploy/']
status = subprocess.run(['git','-C',str(app),'status','--porcelain','-z'], capture_output=True, check=True).stdout
assert status in [b'', b' M deploy/deploy.sh\0'], 'unapproved source changes'
if sys.argv[2] == '--check':
    sys.exit(0)
helper = pathlib.Path('/var/lib/birja/recovery/current/deploy/backup-snapshot.py')
spec = importlib.util.spec_from_file_location('backup_lock', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
held = module.acquire_operation_lock(pathlib.Path(sys.argv[3]), '9')
launcher.unlink()
try:
    result = subprocess.run(['git','-C',str(app),'checkout','--detach',sys.argv[2]], capture_output=True)
finally:
    # Sparse checkout must never produce an old privileged launcher.
    assert not launcher.exists() and not launcher.is_symlink()
    launcher.parent.mkdir(mode=0o755, exist_ok=True)
    assert not launcher.parent.is_symlink()
    temporary = launcher.with_name('deploy.sh.handoff')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o500)
    with os.fdopen(fd, 'w') as out:
        out.write(content)
    os.replace(temporary, launcher)
assert result.returncode == 0, 'source checkout failed; diagnostics=redacted'
PY
}

startup_revision() {
  python3 - "$1" "$2" <<'PY'
import json, re, stat, sys
from pathlib import Path
p = Path('/var/lib/birja/backup/restore-last-success.json')
assert p == p.resolve()
s, parent = p.lstat(), p.parent.lstat()
assert stat.S_ISREG(s.st_mode) and s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o600
assert stat.S_ISDIR(parent.st_mode) and parent.st_uid == 0 and stat.S_IMODE(parent.st_mode) == 0o700
d = json.loads(p.read_text())
assert d['ok'] is True and d['source_release'] == sys.argv[1] and d['snapshot_id'] == sys.argv[2]
assert isinstance(d['source_revision'], str) and re.fullmatch('[A-Za-z0-9_]{1,64}', d['source_revision'])
print(d['source_revision'])
PY
}

database_revision() {
  dc exec -T postgres sh -c 'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version_num FROM alembic_version"'
}

recovery_gate() {
  local recovery snapshot source_sha revision bundle
  recovery=$(readlink -f /var/lib/birja/recovery/current)
  [[ "$recovery" =~ ^/var/lib/birja/recovery/releases/[0-9a-f]{64}$ ]] || return 1
  bundle=${recovery##*/}
  source_sha=$(live_sha "$DEPLOY_LOG")
  if [ -z "$source_sha" ]; then source_sha=$(git -C "$APP_DIR" rev-parse HEAD); fi
  [[ "$source_sha" =~ ^[0-9a-f]{40}$ ]] || return 1
  snapshot=$(python3 -I -c 'import json; print(json.load(open("/var/lib/birja/backup/last-success.json"))["snapshot_id"])' 2>/dev/null)
  [[ "$snapshot" =~ ^[0-9a-f]{64}$ ]] || return 1
  if [ "${MODE:-}" = start-selected ]; then
    # Limited first-start admission: all material was prepared before the
    # fresh backup/restore, and remains unchanged while datastores are stopped.
    # The unchanged gate authenticates this exact completed profile below.
    revision=$(startup_revision "$source_sha" "$snapshot") || return 1
  else
    if [ "${MODE:-}" = deploy ]; then
      bindings --check-running-before-upgrade || return 1
    else
      bindings --check-running || return 1
    fi
    revision=$(database_revision 2>/dev/null) || return 1
  fi
  [[ "$revision" =~ ^[A-Za-z0-9_]{1,64}$ ]] || return 1
  BIRJA_BACKUP_LOCK_FD=9 python3 "$recovery/deploy/backup-snapshot.py" recovery-gate \
    --snapshot "$snapshot" --source-release "$source_sha" --source-revision "$revision" --bundle-sha "$bundle" >/dev/null 2>&1 || return 1
  ADMITTED_REVISION=$revision
}

# app_services: the services deploy/rollback build and start. Releases before
# Phase 3 have no scheduler, so it is listed only if this checkout defines it.
# A failing "dc config" fails this function: guessing "backend" would leave the
# old scheduler running silently. Call it as its own assignment
# (services=$(app_services)) so set -e and the ERR trap see the failure.
app_services() {
  local svcs
  svcs=$(dc config --services) || {
    echo "docker compose config failed; cannot tell which services to deploy" >&2
    return 1
  }
  if grep -qx scheduler <<<"$svcs"; then echo "backend scheduler"; else echo "backend"; fi
}

dividend_stage_config() {
  # Compose resolves the real scheduler environment. Read only the single
  # posting flag and keep the resolved service settings private.
  dc config --format json 2>/dev/null | python3 -I -c '
import json, sys
try:
    value = json.load(sys.stdin)["services"]["scheduler"]["environment"]["STOCK_DIVIDEND_POSTING_ENABLED"]
    assert value == "false" or value is False
except (AssertionError, KeyError, TypeError, ValueError):
    sys.exit(1)
' || { echo "dividend_posting_stage_required=true" >&2; return 1; }
}

dividend_status() {
  local mode=$1
  shift
  # The outcome is intentionally narrow. Never emit the scheduler connection
  # settings or arbitrary container output.
  dc "$@" -m app.tasks.stock_dividend_activation --check 2>/dev/null | python3 -I -c '
import json, sys
from datetime import date
try:
    result = json.load(sys.stdin)
    assert set(result) == {"status", "revision", "configured_date", "bound_date", "posting_enabled"}
    assert result["revision"] == "0029"
    configured, bound = result["configured_date"], result["bound_date"]
    assert all(value is None or date.fromisoformat(value).isoformat() == value
               for value in (configured, bound))
    if result["status"] == "disabled":
        assert result["posting_enabled"] is False
        assert configured is None or bound is None or configured == bound
    else:
        assert sys.argv[1] == "running"
        assert result["status"] == "ready" and result["posting_enabled"] is True
        assert configured is not None and configured == bound
    if sys.argv[1] == "running":
        print(json.dumps(result, sort_keys=True))
except (AssertionError, KeyError, TypeError, ValueError):
    sys.exit(1)
' "$mode" || { echo "dividend_activation_check_failed=true" >&2; return 1; }
}

stage_dividend_scheduler() {
  dividend_stage_config &&
    dividend_status staged run --rm --no-deps -T --entrypoint python scheduler
}

check_running_dividends() {
  local source scheduler selected_image expected_image running_image
  source=$(git -C "$APP_DIR" rev-parse HEAD) || return 1
  [ ! -e "$PENDING_MARK" ] && [ "$(live_sha "$DEPLOY_LOG")" = "$source" ] || return 1
  ADMITTED_REVISION=0029 admit_application_source "$source" || return 1
  dividend_launch_source_marker "$source" || return 1
  bindings --check-running || return 1
  scheduler=$(dc ps -q scheduler) || return 1
  selected_image=$(dc config --images scheduler) || return 1
  [ -n "$scheduler" ] && [ -n "$selected_image" ] || return 1
  expected_image=$(docker image inspect --format '{{.Id}}' "$selected_image") || return 1
  running_image=$(docker inspect --type container --format '{{.Image}}' "$scheduler") || return 1
  [[ "$expected_image" =~ ^sha256:[0-9a-f]{64}$ ]] && [ "$running_image" = "$expected_image" ] || return 1
  dividend_status running exec -T scheduler python
}

usage() {
  cat <<USAGE
Usage: deploy.sh [--rollback]
  (no args)    deploy origin/main (or the ref in DEPLOY_REF)
  DEPLOY_REF=<branch|tag|sha> deploy.sh   deploy that ref instead of main
  --rollback   return to the release that was live before the current one
  --dividend-status   check the running sealed 0029 scheduler without writes
  --start-selected-datastores   start only bound existing datastores after TLS checks
               (see the header of this script for how it is chosen)
  -h, --help   this text
Note: rollback does not undo database migrations.
USAGE
}

on_err() {
  local rc=$?
  echo "FAILED at step: $STEP (exit $rc)" >&2
  if [ -n "${BUILD_TMP:-}" ]; then rm -rf -- "$BUILD_TMP" || true; fi
  echo "Diagnostics withheld; inspect private service state through the approved runbook." >&2
  echo "To roll back: /usr/local/sbin/birja-deploy --rollback" >&2
  exit "$rc"
}

preflight() {
  STEP="preflight"
  [ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }
  # A re-exec'd run (maybe_reexec) inherits fd 9 with the lock still held by
  # the same open file; reopening it would drop the lock for a moment.
  if { [ "${BIRJA_DEPLOY_REEXEC:-}" = 1 ] || [ "${BIRJA_RETAINED_LOCK:-}" = 1 ]; } && [ /dev/fd/9 -ef "$LOCK" ]; then :
  else exec 9>"$LOCK"
  fi
  flock -n 9 || { echo "another deploy is running" >&2; exit 1; }
  # A valid held lock is independently checked by recovery-gate's kernel-backed
  # helper; its duplicate closes without dropping this parent's lock.
  git -C "$APP_DIR" rev-parse --git-dir >/dev/null 2>&1 \
    || { echo "$APP_DIR is not a git checkout" >&2; exit 1; }
  checkout_source --check \
    || { echo "$APP_DIR has unapproved source changes, refusing" >&2; exit 1; }
  [ -f "$ENV_FILE" ] || { echo "$ENV_FILE missing (run deploy/init-prod-env.sh)" >&2; exit 1; }
  [ "$(stat -c '%a %U' "$ENV_FILE")" = "600 root" ] \
    || { echo "$ENV_FILE must be mode 600 owned by root" >&2; exit 1; }
  if [ "${MODE:-}" = dividend-status ]; then return; fi
  grep -qE '^RESEND_API_KEY=.+' "$ENV_FILE" \
    || { echo "RESEND_API_KEY is empty in $ENV_FILE" >&2; exit 1; }
  grep -qE '^EMAIL_FROM=.+' "$ENV_FILE" \
    || { echo "EMAIL_FROM is empty in $ENV_FILE" >&2; exit 1; }
  [ -f "$CERT" ] || { echo "certificate $CERT missing" >&2; exit 1; }
  openssl x509 -checkend 0 -noout -in "$CERT" >/dev/null \
    || { echo "certificate $CERT is expired" >&2; exit 1; }
  if ! openssl x509 -checkend $((30 * 86400)) -noout -in "$CERT" >/dev/null; then
    echo "WARNING: certificate expires within 30 days, renew it (see deploy/RUNBOOK.md)" >&2
  fi
  STEP="fresh exact recovery gate"
  recovery_gate || { echo "fresh exact recovery and completed restore required" >&2; exit 1; }
  if [ "${MODE:-}" = start-selected ]; then return; fi
  STEP="read-only database compatibility preflight"
  BIRJA_BACKUP_LOCK_FD=9 "$BIRJA_RETAINED_DIR/deploy/configure-db.sh" --production --inspect
}

start_selected_datastores() {
  STEP="build selected datastore images"
  bash "$BIRJA_RETAINED_DIR/deploy/datastores/build.sh" --require-manifest || return 1
  STEP="selected datastore secure startup prerequisites"
  bindings --check-volumes || return 1
  BIRJA_BACKUP_LOCK_FD=9 "$BIRJA_RETAINED_DIR/deploy/provision-db-tls.sh" --production --check || return 1
  # The entrypoint authenticated the HBA and fixed Compose bytes in MANIFEST.
  [ -f "$BIRJA_RETAINED_DIR/deploy/db/pg_hba.conf" ] || return 1
  dc up -d --wait postgres redis || return 1
  bindings --check-running || return 1
  local actual
  actual=$(database_revision) || return 1
  [ "$actual" = "$ADMITTED_REVISION" ] || { echo "candidate_revision_mismatch=true" >&2; return 1; }
  echo "selected_datastores_started=true writers_started=false"
}

# Passes only if the API is healthy and nginx serves this release's exact
# index.html (it names the hashed assets, so it identifies the build).
health_check() {
  STEP="health check"
  local i
  for i in $(seq 1 15); do
    if curl -fsS --resolve "$HOST:443:127.0.0.1" "https://$HOST/api/v1/health" 2>/dev/null \
        | python3 -I -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get("status")=="ok" else 1)' 2>/dev/null \
      && cmp -s "$RELEASE_DIR/index.html" \
           <(curl -fsS --resolve "$HOST:443:127.0.0.1" "https://$HOST/" 2>/dev/null); then
      echo "Health check passed (serving $RELEASE_DIR)"
      return 0
    fi
    sleep 2
  done
  echo "Health check failed after 15 tries" >&2
  return 1
}

# The frontend is built from a clean `git archive` copy, as an unprivileged
# user, without dependency lifecycle scripts (WR-06: a hostile dependency must not
# get host root). Only regular files from dist/ are copied out, by root;
# nothing else the container wrote is used or executed.
build_frontend_release() {
  STEP="frontend build"
  local sha ts rel dist toolchain_file node_image
  BUILD_TMP=$(mktemp -d)                    # root 700: host users cannot reach inside
  toolchain_file="$APP_DIR/frontend/Dockerfile"
  if [ -n "${BIRJA_RETAINED_DIR:-}" ]; then
    toolchain_file="$BIRJA_RETAINED_DIR/frontend/Dockerfile"
  fi
  grep -qx "FROM $NODE_BASE_IMAGE AS toolchain" "$toolchain_file"
  mkdir "$BUILD_TMP/toolchain-context"
  docker build --target toolchain --iidfile "$BUILD_TMP/node-image-id" \
    -f "$toolchain_file" "$BUILD_TMP/toolchain-context"
  node_image=$(cat "$BUILD_TMP/node-image-id")
  [[ "$node_image" =~ ^sha256:[0-9a-f]{64}$ ]]
  node_image=$(docker image inspect "$node_image" --format '{{.Id}}')
  [[ "$node_image" =~ ^sha256:[0-9a-f]{64}$ ]]
  git -C "$APP_DIR" archive HEAD frontend | tar -x -C "$BUILD_TMP"
  chown -R "$BUILD_UID:$BUILD_UID" "$BUILD_TMP/frontend"
  # The explicitly supported historical rollback predates the derived lock.
  if [ ! -f "$BUILD_TMP/frontend/pnpm-lock.yaml" ]; then
    [ "$(git -C "$APP_DIR" rev-parse HEAD)" = "$(git -C "$APP_DIR" rev-parse --verify 'v0.3.1^{commit}')" ] \
      || { echo "Reviewed pnpm lock is missing from the release source." >&2; return 1; }
    docker run --rm --user "$BUILD_UID:$BUILD_UID" -e HOME=/tmp \
      -v "$BUILD_TMP/frontend":/app -w /app "$node_image" pnpm import
  fi
  docker run --rm --user "$BUILD_UID:$BUILD_UID" -e HOME=/tmp \
    -v "$BUILD_TMP/frontend":/app -w /app "$node_image" \
    sh -c 'pnpm install --frozen-lockfile --ignore-scripts && pnpm run build'
  STEP="frontend release"
  dist="$BUILD_TMP/frontend/dist"
  [ -f "$dist/index.html" ] || { echo "build produced no dist/index.html" >&2; return 1; }
  if [ -n "$(find "$dist" ! -type f ! -type d -print -quit)" ]; then
    echo "dist/ contains links or special files, refusing" >&2
    return 1
  fi
  sha=$(git -C "$APP_DIR" rev-parse --short HEAD)
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  rel="$WEB_ROOT/releases/$sha-$ts"
  install -d "$rel"
  cp -R --no-preserve=all "$dist/." "$rel/"
  chown -R root:root "$rel"
  chmod -R u=rwX,go=rX "$rel"
  rm -rf -- "$BUILD_TMP"
  BUILD_TMP=""
  RELEASE_DIR="$rel"
}

swap_current() {
  STEP="frontend swap"
  ln -sfn "$1" "$WEB_ROOT/current.tmp"
  mv -Tf "$WEB_ROOT/current.tmp" "$WEB_ROOT/current"
}

record() {
  STEP="record deploy"
  install -d -m 755 "$STATE_DIR"
  printf '%s %s %s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    "$(git -C "$APP_DIR" rev-parse HEAD)" "$RELEASE_DIR" "$1" >> "$DEPLOY_LOG"
  rm -f "$PENDING_MARK"
}

# rollback_target <log> <failed 0|1>: prints "sha release" of the rollback
# target, or nothing if there is none. Pure function (tested by
# deploy/tests/test-rollback-target.sh).
rollback_target() {
  [ -f "$1" ] || return 0
  awk -v failed="$2" '
    NF < 4 { next }
    $4 == "rollback" {
      while (n > 0 && sha[n] != $2) n--
      if (n == 0) { n = 1; sha[1] = $2; rel[1] = $3 }
      next
    }
    { n++; sha[n] = $2; rel[n] = $3 }
    END {
      if (n == 0) exit
      if (failed == 1) { print sha[n], rel[n]; exit }
      for (i = n - 1; i >= 1; i--) if (sha[i] != sha[n]) { print sha[i], rel[i]; exit }
    }' "$1"
}

# should_reexec <running hash> <checked-out hash> <guard>: succeeds if the
# deploy must re-run the newly checked-out deploy.sh. Only when both hashes
# are known and differ, and at most once (guard BIRJA_DEPLOY_REEXEC=1).
# Pure function (tested by deploy/tests/test-reexec.sh).
should_reexec() {
  [ "${3:-}" != 1 ] && [ -n "$1" ] && [ -n "$2" ] && [ "$1" != "$2" ]
}

# maybe_reexec <sha>: bash keeps running the functions it parsed from the old
# file even after the checkout replaced it, so a release that changes
# deploy.sh would be deployed with the previous release's logic. Re-run the
# new script once instead. It inherits fd 9 (the lock stays held) and is
# told the already resolved SHA, so it deploys exactly the same commit.
maybe_reexec() {
  STEP="re-exec check"
  local new_hash=""
  if [ -f "$NEW_SCRIPT" ]; then new_hash=$(sha256sum < "$NEW_SCRIPT" | awk '{print $1}'); fi
  if should_reexec "$SELF_HASH" "$new_hash" "${BIRJA_DEPLOY_REEXEC:-}"; then
    echo "deploy.sh changed in $REF; re-running the new version"
    exec env BIRJA_DEPLOY_REEXEC=1 BIRJA_DEPLOY_SHA="$1" DEPLOY_REF="$REF" "$NEW_SCRIPT" "${SCRIPT_ARGS[@]}"
  fi
}

# live_sha <log>: SHA on top of the replayed stack (the last good release).
live_sha() {
  [ -f "$1" ] || return 0
  awk '
    NF < 4 { next }
    $4 == "rollback" {
      while (n > 0 && sha[n] != $2) n--
      if (n == 0) { n = 1; sha[1] = $2 }
      next
    }
    { n++; sha[n] = $2 }
    END { if (n > 0) print sha[n] }' "$1"
}

prune_releases() {
  STEP="prune releases"
  local cur keep d n=0
  cur=$(readlink -f "$WEB_ROOT/current")
  # keep the release a future --rollback would return to
  keep=$(rollback_target "$DEPLOY_LOG" 0 | awk '{print $2}')
  # newest first
  while IFS= read -r d; do
    n=$((n + 1))
    [ "$n" -le "$KEEP_RELEASES" ] && continue
    [ "$(readlink -f "$d")" = "$cur" ] && continue
    if printf '%s\n' "$keep" | grep -qxF "$d"; then continue; fi
    rm -rf -- "$d"
  done < <(ls -1dt "$WEB_ROOT"/releases/*/ 2>/dev/null | sed 's:/$::')
}

do_deploy() {
  local sha
  if [ "${BIRJA_DEPLOY_REEXEC:-}" = 1 ] && [ -n "${BIRJA_DEPLOY_SHA:-}" ]; then
    # re-exec'd by the previous script: same commit, no second fetch
    STEP="git rev-parse"
    sha=$(git -C "$APP_DIR" rev-parse --verify --quiet "$BIRJA_DEPLOY_SHA^{commit}") \
      || { application_schema_incompatible; return 1; }
  else
    STEP="git fetch"
    git -C "$APP_DIR" fetch --prune --tags origin
    if sha=$(git -C "$APP_DIR" rev-parse --verify --quiet "origin/$REF^{commit}"); then :
    elif sha=$(git -C "$APP_DIR" rev-parse --verify --quiet "$REF^{commit}"); then :
    else application_schema_incompatible; return 1
    fi
  fi
  STEP="application schema compatibility"
  admit_application_source "$sha" portfolio-upgrade || return 1
  # The exact selected source determines the migration target. A retained legacy rollback has its own finite
  # no-migration lane; a new deploy cannot pair old code with the final schema.
  portfolio_source_supported "$sha" || { application_schema_incompatible; return 1; }
  if dividend_launch_source_marker "$sha"; then dividend_stage_config || return 1; fi
  install -d -m 755 "$STATE_DIR"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$PENDING_MARK"
  STEP="git checkout"
  checkout_source "$sha"
  maybe_reexec "$sha"
  echo "Deploying $REF = $(git -C "$APP_DIR" rev-parse --short HEAD)"

  if [ ! -d "$APP_DIR/backend" ] || [ ! -f "$APP_DIR/docker-compose.prod.yml" ]; then
    echo "ref '$REF' has no backend/ or docker-compose.prod.yml, refusing" >&2
    exit 1
  fi

  # Prepare everything that is likely to fail first (image and frontend builds,
  # nginx config test). Nothing live changes until all of it has passed.
  STEP="build selected datastore images"
  bash "$BIRJA_RETAINED_DIR/deploy/datastores/build.sh" --require-manifest || return 1
  STEP="list services"
  local services
  services=$(app_services)
  STEP="build backend"
  # shellcheck disable=SC2086 # $services is a word list on purpose
  dc build $services
  build_frontend_release
  STEP="nginx config check"
  "$BIRJA_RETAINED_DIR/deploy/check-nginx-config.sh"

  # Quiesce both writer services before changing the datastore images or schema.
  STEP="stop financial writers"
  # shellcheck disable=SC2086 # known service names from app_services
  dc stop $services || return 1
  STEP="start postgres and redis"
  dc up -d --wait postgres redis || return 1
  bindings --check-running || return 1
  STEP="migrate"
  dc --profile migrate build migrate
  BIRJA_BACKUP_LOCK_FD=9 "$BIRJA_RETAINED_DIR/deploy/configure-db.sh" --production \
    --resume-portfolio-migration --approved-operation portfolio-migration-to-final
  if daily_value_source_marker "$sha"; then
    STEP="application schema compatibility after migration"
    local candidate_revision
    candidate_revision=$(database_revision) || { application_schema_incompatible; return 1; }
    ADMITTED_REVISION=$candidate_revision admit_application_source "$sha" || return 1
  fi
  if dividend_launch_source_marker "$sha"; then
    STEP="verify staged dividend configuration before writer start"
    stage_dividend_scheduler || return 1
  fi
  STEP="start backend"
  # shellcheck disable=SC2086 # word list on purpose; --remove-orphans drops a scheduler this release lacks
  dc up -d --wait --remove-orphans $services
  bindings --check-running
  swap_current "$RELEASE_DIR"
  STEP="nginx install"
  "$BIRJA_RETAINED_DIR/deploy/install-nginx.sh"
  health_check
  record "$REF"
  prune_releases
  echo "Deploy complete: $REF"
}

do_rollback() {
  STEP="rollback lookup"
  local failed=0 target sha rel live
  live=$(live_sha "$DEPLOY_LOG")
  if [ -e "$PENDING_MARK" ] || { [ -n "$live" ] && [ "$(git -C "$APP_DIR" rev-parse HEAD)" != "$live" ]; }; then
    failed=1
    echo "The last deploy did not finish: returning to the last good release."
  fi
  target=$(rollback_target "$DEPLOY_LOG" "$failed")
  if [ -z "$target" ]; then
    echo "nothing to roll back to (no earlier release with a different SHA)" >&2
    exit 1
  fi
  sha=${target%% *}
  rel=${target#* }
  STEP="rollback application schema compatibility"
  admit_application_source "$sha" || return 1
  # Rollback logs store immutable SHAs. Accept only the tested release or the
  # retained bundle's tested current source, never arbitrary historical refs.
  local old_sha
  old_sha=$(git -C "$APP_DIR" rev-parse --verify 'v0.3.1^{commit}')
  [ "$sha" = "$old_sha" ] || [ "$sha" = "$BIRJA_TESTED_SOURCE" ] \
    || { echo "rollback target is outside the supported compatibility set" >&2; return 1; }
  if dividend_launch_source_marker "$sha"; then dividend_stage_config || return 1; fi
  echo "Rollback target: $sha ($rel)"
  STEP="rollback checkout"
  checkout_source "$sha"
  echo "Rolling back to $(git -C "$APP_DIR" rev-parse --short HEAD)"
  STEP="rollback list services"
  local services
  services=$(app_services)
  STEP="rollback build backend"
  # shellcheck disable=SC2086 # $services is a word list on purpose
  dc build $services
  if [ -d "$rel" ]; then
    RELEASE_DIR="$rel"
  else
    build_frontend_release
  fi
  # The rolled-back frontend gets the nginx config (CSP etc.) of its own
  # release. Files that release does not know (e.g. newer birja-* confs)
  # stay installed.
  if [ -x "$BIRJA_RETAINED_DIR/deploy/check-nginx-config.sh" ]; then
    STEP="rollback nginx config check"
    "$BIRJA_RETAINED_DIR/deploy/check-nginx-config.sh"
  fi
  if dividend_launch_source_marker "$sha"; then
    STEP="verify staged dividend configuration before rollback writer start"
    stage_dividend_scheduler || return 1
  fi
  STEP="rollback backend"
  # shellcheck disable=SC2086 # word list on purpose; --remove-orphans removes the scheduler when the target has none
  dc up -d --wait --remove-orphans $services
  bindings --check-running
  echo "WARNING: migrations are NOT undone; the schema stays at the newer revision." >&2
  echo "Incompatible schema recovery requires a separately approved manual procedure." >&2
  swap_current "$RELEASE_DIR"
  STEP="rollback nginx install"
  "$BIRJA_RETAINED_DIR/deploy/install-nginx.sh"
  health_check
  record rollback
}

main() {
  [ -n "${BIRJA_RETAINED_DIR:-}" ] || { echo "Use /usr/local/sbin/birja-deploy (retained security bundle required)." >&2; exit 1; }
  BIRJA_TESTED_SOURCE=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["tested_source"])' "$BIRJA_RETAINED_DIR/MANIFEST.json")
  supported_ref "$REF" || { echo "unsupported deployment ref" >&2; exit 2; }
  SCRIPT_ARGS=("$@")
  if [ -f "$BIRJA_RETAINED_DIR/deploy/metal-release-stage.py" ]; then
    case "${1:-}" in
      -h|--help) ;;
      *) echo "Use the protected metals release stage or birja-deploy --metal-status." >&2; exit 2 ;;
    esac
  fi
  if [ -f "$BIRJA_RETAINED_DIR/deploy/bond-release-stage.py" ]; then
    case "${1:-}" in
      -h|--help) ;;
      *) echo "Use the protected bond release stage or birja-deploy --bond-status." >&2; exit 2 ;;
    esac
  fi
  case "${1:-}" in
    -h|--help) usage; exit 0 ;;
    "") MODE=deploy
        [ "$REF" != rollback ] || { echo "'rollback' is reserved in the deploy log, not a ref" >&2; exit 2; } ;;
    --rollback) MODE=rollback ;;
    --dividend-status) MODE=dividend-status ;;
    --start-selected-datastores) MODE=start-selected ;;
    *) usage >&2; exit 2 ;;
  esac
  trap on_err ERR
  RELEASE_DIR=""
  BUILD_TMP=""
  preflight
  case "$MODE" in
    rollback) do_rollback ;;
    dividend-status) check_running_dividends ;;
    start-selected) start_selected_datastores ;;
    *) do_deploy ;;
  esac
}

# Everything above only defines functions and variables; this block is parsed
# as one compound command before it runs and exits, so bash never reads this
# file again after the checkout rewrites it. Skipped when sourced by
# deploy/tests/.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
  exit
fi
