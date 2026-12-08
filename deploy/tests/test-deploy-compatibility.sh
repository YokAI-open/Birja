#!/usr/bin/env bash
# Offline actual deploy/rollback control flow. No Docker or host config.
set -Eeuo pipefail
HERE=$(dirname "$(readlink -f "$0")")
. "$HERE/../deploy.sh"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
APP_DIR=$TMP/app
STATE_DIR=$TMP/state
DEPLOY_LOG=$STATE_DIR/deploys.log
PENDING_MARK=$STATE_DIR/deploy.pending
WEB_ROOT=$TMP/web
BIRJA_RETAINED_DIR=$TMP/retained
LOCK=$TMP/lock
mkdir -p "$APP_DIR/backend" "$STATE_DIR" "$WEB_ROOT/releases/good" "$BIRJA_RETAINED_DIR/deploy"
touch "$APP_DIR/docker-compose.prod.yml"
for name in check-nginx-config install-nginx; do
  printf '#!/bin/sh\nexit 0\n' > "$BIRJA_RETAINED_DIR/deploy/$name.sh"
  chmod 700 "$BIRJA_RETAINED_DIR/deploy/$name.sh"
done
git -C "$APP_DIR" init -q
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m old
git -C "$APP_DIR" tag v0.3.1
OLD=$(git -C "$APP_DIR" rev-parse HEAD)
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m legacy-tested
LEGACY_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
# Exercise the real authenticated source predicate, never stub it to pass.
mkdir -p "$APP_DIR/backend/alembic/versions"
cp "$HERE/../../backend/alembic/versions/0017_portfolio_ownership.py" \
  "$APP_DIR/backend/alembic/versions/0017_portfolio_ownership.py"
git -C "$APP_DIR" add backend/alembic/versions/0017_portfolio_ownership.py
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m portfolio-tested
PORTFOLIO_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
printf '\n# corrupted synthetic source\n' >> "$APP_DIR/backend/alembic/versions/0017_portfolio_ownership.py"
git -C "$APP_DIR" add backend/alembic/versions/0017_portfolio_ownership.py
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m corrupted-marker
CORRUPTED_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
git -C "$APP_DIR" checkout -q --detach "$PORTFOLIO_TESTED"
BIRJA_TESTED_SOURCE=$PORTFOLIO_TESTED
git -C "$APP_DIR" branch -f main "$PORTFOLIO_TESTED"
export BIRJA_TEST_CALLS="$TMP/calls"
mkdir "$BIRJA_RETAINED_DIR/deploy/datastores"
cat > "$BIRJA_RETAINED_DIR/deploy/datastores/build.sh" <<'DATASTORES'
#!/bin/bash
set -eu
[ "$*" = '--require-manifest' ]
printf 'build-datastores %s\n' "$*" >> "$BIRJA_TEST_CALLS"
DATASTORES
cat > "$BIRJA_RETAINED_DIR/deploy/configure-db.sh" <<'CONFIGURE'
#!/bin/sh
set -eu
[ "$*" = '--production --resume-portfolio-migration --approved-operation portfolio-migration-to-final' ]
[ "${BIRJA_BACKUP_LOCK_FD:-}" = 9 ]
[ -e "/proc/$$/fd/9" ]
printf 'configure-db %s\n' "$*" >> "$BIRJA_TEST_CALLS"
CONFIGURE
chmod 700 "$BIRJA_RETAINED_DIR/deploy/configure-db.sh"
git() { if [[ "$*" == *' fetch '* ]]; then return; fi; command git "$@"; }
event() { echo "$*" >> "$TMP/calls"; }
checkout_source() { event checkout; }
maybe_reexec() { :; }
app_services() { echo 'backend scheduler'; }
dc() {
  event "dc $*"
  case "$1 $2" in
    "exec -T") printf '%s\n' "${CANDIDATE_DB_REVISION:-0028}" ;;
    "config --format")
      printf '{"services":{"scheduler":{"environment":{"STOCK_DIVIDEND_POSTING_ENABLED":"%s"}}}}\n' "${FIXTURE_DIVIDEND_POSTING:-false}" ;;
    "run --rm")
      if [ "${FIXTURE_DIVIDEND_READBACK:-staged}" = staged ]; then
        printf '%s\n' '{"status":"disabled","revision":"0029","configured_date":null,"bound_date":null,"posting_enabled":false}'
      else
        printf '%s\n' '{"status":"ready","revision":"0029","configured_date":"2026-12-05","bound_date":"2026-12-05","posting_enabled":true}'
      fi ;;
  esac
}
bindings() { event "bindings $*"; }
build_frontend_release() { event build; RELEASE_DIR=$WEB_ROOT/releases/good; }
swap_current() { event swap; }
health_check() { event health; }
record() { event record; }
prune_releases() { event prune; }
exec 9>"$LOCK"
flock -n 9
run_case() {
  local mode=$1 revision=$2 target=$3 pending=$4 want=$5 rc=0 before
  ADMITTED_REVISION=$revision REF=$target
  printf 't %s %s v0.3.1\nt %s %s main\n' "$OLD" "$WEB_ROOT/releases/good" "$BIRJA_TESTED_SOURCE" "$WEB_ROOT/releases/good" > "$DEPLOY_LOG"
  rm -f "$PENDING_MARK"
  [ "$pending" = yes ] && echo original-pending > "$PENDING_MARK"
  : > "$TMP/calls"
  before=$(sha256sum "$DEPLOY_LOG"; if [ -e "$PENDING_MARK" ]; then sha256sum "$PENDING_MARK"; fi)
  ( set -e; "do_$mode" ) > "$TMP/output" 2>&1 || rc=$?
  if [ "$want" = refuse ]; then
    [ "$rc" != 0 ] || { echo "FAIL admitted $mode $revision $target"; return 1; }
    grep -q 'application_schema_incompatible=true' "$TMP/output"
    [ ! -s "$TMP/calls" ]
    [ "$before" = "$(sha256sum "$DEPLOY_LOG"; if [ -e "$PENDING_MARK" ]; then sha256sum "$PENDING_MARK"; fi)" ]
  elif [ "$want" = posting-refused ]; then
    [ "$rc" != 0 ] || { echo "FAIL started with a non-staged dividend configuration"; return 1; }
    grep -q 'dividend_posting_stage_required=true' "$TMP/output"
    ! grep -Eq '^dc (stop|up|build)|^configure-db |^record$' "$TMP/calls"
  elif [ "$want" = readback-refused ]; then
    [ "$rc" != 0 ] || { echo "FAIL started with an active dividend readback"; return 1; }
    grep -q '^dividend_activation_check_failed=true$' "$TMP/output"
    grep -q '^dc run --rm --no-deps -T --entrypoint python scheduler -m app.tasks.stock_dividend_activation --check$' "$TMP/calls"
    ! grep -Eq '^dc up -d --wait --remove-orphans|^record$' "$TMP/calls"
  elif [ "$want" = migration-refused ]; then
    [ "$rc" != 0 ] || { echo "FAIL started writer with an incompatible migrated revision"; return 1; }
    grep -q 'application_schema_incompatible=true' "$TMP/output"
    grep -q '^dc stop backend scheduler$' "$TMP/calls"
    grep -q '^configure-db ' "$TMP/calls"
    grep -q '^dc exec -T postgres ' "$TMP/calls"
    ! grep -q '^dc up -d --wait --remove-orphans' "$TMP/calls"
    ! grep -q '^record$' "$TMP/calls"
    [ -e "$PENDING_MARK" ]
  else
    [ "$rc" = 0 ] || { cat "$TMP/output"; return 1; }
    grep -q checkout "$TMP/calls"
    grep -q record "$TMP/calls"
    if [ "$mode" = deploy ]; then
      grep -q '^dc stop backend scheduler$' "$TMP/calls"
      grep -q '^configure-db --production --resume-portfolio-migration --approved-operation portfolio-migration-to-final$' "$TMP/calls"
      python3 - "$TMP/calls" <<'ORDER'
import sys
from pathlib import Path
calls = Path(sys.argv[1]).read_text().splitlines()
build = calls.index('build-datastores --require-manifest')
stop = calls.index('dc stop backend scheduler')
datastores = calls.index('dc up -d --wait postgres redis')
checked = calls.index('bindings --check-running', datastores)
configure = next(i for i, line in enumerate(calls) if line.startswith('configure-db '))
start = calls.index('dc up -d --wait --remove-orphans backend scheduler')
assert build < stop < datastores < checked < configure < start, calls
for probe in (i for i, line in enumerate(calls) if line.startswith('dc exec -T postgres ')):
    assert configure < probe < start, calls
ORDER
    else
      ! grep -q '^configure-db ' "$TMP/calls"
    fi
  fi
  # A separate open description cannot take the inherited operation lock.
  ( exec 8>"$LOCK"; ! flock -n 8 )
  echo "ok $mode revision=$revision target=$target pending=$pending $want"
}
for ref in v0.3.1 "$OLD" "$LEGACY_TESTED" "$CORRUPTED_TESTED" deadbeef missing ''; do
  run_case deploy 0014 "$ref" no refuse
done
git -C "$APP_DIR" branch -f main "$OLD"
run_case deploy 0014 main yes refuse
git -C "$APP_DIR" branch -f main "$PORTFOLIO_TESTED"
for revision in '' 0015 0016 0018 0019 0020 invalid 0014-bad; do
  run_case deploy "$revision" main no refuse
done
for revision in 0007 0008 0009 0010 0011 0012 0013 0014 0017; do
  run_case deploy "$revision" "$PORTFOLIO_TESTED" no pass
  run_case deploy "$revision" v0.3.1 no refuse
done
run_case deploy 0014 main no pass
# A corrupted marker refuses even if its SHA is the manifest's tested source.
BIRJA_TESTED_SOURCE=$CORRUPTED_TESTED
run_case deploy 0014 "$CORRUPTED_TESTED" no refuse
BIRJA_TESTED_SOURCE=$PORTFOLIO_TESTED
run_case rollback 0017 main no refuse
run_case rollback 0017 main yes pass
run_case rollback 0020 main yes refuse
# Retained runtime rollback remains separate from the portfolio-upgrade lane.
BIRJA_TESTED_SOURCE=$LEGACY_TESTED
git -C "$APP_DIR" checkout -q --detach "$LEGACY_TESTED"
run_case rollback 0014 main no refuse
run_case rollback 0014 main yes pass
for revision in 0007 0008 0013; do
  run_case deploy "$revision" v0.3.1 no refuse
  run_case rollback "$revision" main no pass
done
# Current closure authority is a separate authenticated candidate family. A
# familiar0017 marker alone cannot admit current0023 or migrate0020 safely.
git -C "$APP_DIR" checkout -q --detach "$PORTFOLIO_TESTED"
for name in backend/alembic/versions/0023_portfolio_closure_authority.py \
  backend/alembic/sql/0023_portfolio_closure.sql backend/app/db/portfolio_bootstrap.py \
  backend/app/db/schema_contract.py backend/app/db/portfolio_migrate.py; do
  mkdir -p "$APP_DIR/$(dirname "$name")"
  git -C "$HERE/../.." show "v0.7.0:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m closure-tested
CLOSURE_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
printf '\n-- corrupted closure authority\n' >> "$APP_DIR/backend/alembic/sql/0023_portfolio_closure.sql"
git -C "$APP_DIR" add backend/alembic/sql/0023_portfolio_closure.sql
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m closure-corrupt
CLOSURE_CORRUPT=$(git -C "$APP_DIR" rev-parse HEAD)
git -C "$APP_DIR" checkout -q --detach "$CLOSURE_TESTED"
BIRJA_TESTED_SOURCE=$CLOSURE_TESTED
for revision in 0007 0008 0014 0017 0020 0023; do
  run_case deploy "$revision" "$CLOSURE_TESTED" no pass
done
for revision in 0021 0022 invalid; do
  run_case deploy "$revision" "$CLOSURE_TESTED" no refuse
done
ADMITTED_REVISION=0023 admit_application_source "$CLOSURE_TESTED"
for revision in 0020 0023; do
  run_case deploy "$revision" "$PORTFOLIO_TESTED" no refuse
  run_case rollback "$revision" main no refuse
done
# Pending rollback selects the already-tested current source, not the older
# previous log entry. It may retain0023 with the same exact compatible app.
run_case rollback 0023 main yes pass
BIRJA_TESTED_SOURCE=$CLOSURE_CORRUPT
run_case deploy 0023 "$CLOSURE_CORRUPT" no refuse
ADMITTED_REVISION=0023
if admit_application_source "$CLOSURE_CORRUPT"; then
  echo 'FAIL corrupted successor runtime admitted'; exit 1
fi
git -C "$APP_DIR" checkout -q --detach "$CLOSURE_TESTED"
printf '\n# corrupted migration-entry authentication\n' >> "$APP_DIR/backend/app/db/portfolio_migrate.py"
git -C "$APP_DIR" add backend/app/db/portfolio_migrate.py
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m migrator-corrupt
CLOSURE_MIGRATOR_CORRUPT=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$CLOSURE_MIGRATOR_CORRUPT
run_case deploy 0023 "$CLOSURE_MIGRATOR_CORRUPT" no refuse
if admit_application_source "$CLOSURE_MIGRATOR_CORRUPT"; then
  echo 'FAIL corrupted migration authentication admitted'; exit 1
fi

git -C "$APP_DIR" checkout -q --detach "$CLOSURE_TESTED"
for name in backend/alembic/versions/0024_stock_halt_snapshot.py \
  backend/alembic/sql/0024_stock_halt_snapshot.sql backend/app/db/portfolio_bootstrap.py \
  backend/app/db/schema_contract.py backend/app/db/portfolio_migrate.py; do
  git -C "$HERE/../.." show "33b9b5fdc6f89ef810d588bd7c7b2962b2c80352:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m reported-halt-tested
HALT_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$HALT_TESTED
for revision in 0023 0024; do
  run_case deploy "$revision" "$HALT_TESTED" no pass
  ADMITTED_REVISION=$revision admit_application_source "$HALT_TESTED"
done
run_case rollback 0024 main yes pass
run_case rollback 0024 main no refuse
BIRJA_TESTED_SOURCE=$CLOSURE_TESTED
if ADMITTED_REVISION=0024 admit_application_source "$CLOSURE_TESTED"; then
  echo 'FAIL predecessor runtime admitted on 0024'; exit 1
fi

# Exercise the new exact source across the forward and pending-rollback paths.
git -C "$APP_DIR" checkout -q --detach "$HALT_TESTED"
RETAINED_0025=31cba00ca3f0c9d4214b6bb0b66892a4c81779fb
for name in backend/alembic/versions/0025_stock_catalog.py \
  backend/alembic/sql/0025_stock_catalog.sql backend/app/db/portfolio_bootstrap.py \
  backend/app/db/schema_contract.py backend/app/db/portfolio_migrate.py \
  backend/app/db/dev_bootstrap.py deploy/db/bootstrap-roles.sql; do
  mkdir -p "$APP_DIR/$(dirname "$name")"
  git -C "$HERE/../.." show "$RETAINED_0025:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-tested
CATALOG_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$CATALOG_TESTED
run_case deploy 0024 "$CATALOG_TESTED" no pass
run_case deploy 0025 "$CATALOG_TESTED" no pass
run_case rollback 0025 main yes pass
run_case rollback 0025 main no refuse
if ADMITTED_REVISION=0024 admit_application_source "$CATALOG_TESTED"; then
  echo 'FAIL catalog runtime admitted before upgrade'; exit 1
fi
BIRJA_TESTED_SOURCE=$HALT_TESTED
run_case deploy 0025 "$HALT_TESTED" no refuse
run_case rollback 0025 main yes refuse
printf '\n-- corrupted catalog contract\n' >> "$APP_DIR/backend/alembic/sql/0025_stock_catalog.sql"
git -C "$APP_DIR" add backend/alembic/sql/0025_stock_catalog.sql
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-corrupt
BIRJA_TESTED_SOURCE=$(git -C "$APP_DIR" rev-parse HEAD)
run_case deploy 0024 "$BIRJA_TESTED_SOURCE" no refuse
run_case deploy 0025 "$BIRJA_TESTED_SOURCE" no refuse

# Revision 0026 requires every current migration companion and a matching
# runtime. The 0025 fixture above continues to exercise its retained lane.
git -C "$APP_DIR" checkout -q --detach "$CATALOG_TESTED"
FINANCE_SOURCE=0f4a42f4dfec657314d2feaab1c5a539c69518b8
for name in backend/alembic/versions/0026_stock_catalog_finance.py \
  backend/alembic/sql/0026_stock_catalog_{finance,execution,actions}.sql \
  backend/app/db/{portfolio_bootstrap,portfolio_migrate,schema_contract,dev_bootstrap}.py \
  backend/app/models/{__init__,stock_catalog_finance,price}.py \
  backend/app/services/corporate_actions.py deploy/db/bootstrap-roles.sql; do
  mkdir -p "$APP_DIR/$(dirname "$name")"
  git -C "$HERE/../.." show "$FINANCE_SOURCE:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-finance-tested
FINANCE_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$FINANCE_TESTED
run_case deploy 0025 "$FINANCE_TESTED" no pass
run_case deploy 0026 "$FINANCE_TESTED" no pass
run_case rollback 0026 main yes pass
run_case rollback 0026 main no refuse
if ADMITTED_REVISION=0025 admit_application_source "$FINANCE_TESTED"; then
  echo 'FAIL catalog financial runtime admitted before upgrade'; exit 1
fi
BIRJA_TESTED_SOURCE=$CATALOG_TESTED
run_case deploy 0026 "$CATALOG_TESTED" no refuse
run_case rollback 0026 main yes refuse
BIRJA_TESTED_SOURCE=$CLOSURE_TESTED
run_case deploy 0026 "$CLOSURE_TESTED" no refuse
run_case rollback 0026 main yes refuse
run_case rollback 0023 main yes pass
printf '\n-- corrupted catalog execution contract\n' >> "$APP_DIR/backend/alembic/sql/0026_stock_catalog_execution.sql"
git -C "$APP_DIR" add backend/alembic/sql/0026_stock_catalog_execution.sql
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-finance-corrupt
BIRJA_TESTED_SOURCE=$(git -C "$APP_DIR" rev-parse HEAD)
run_case deploy 0025 "$BIRJA_TESTED_SOURCE" no refuse
run_case deploy 0026 "$BIRJA_TESTED_SOURCE" no refuse
run_case rollback 0026 main yes refuse

# The successor recognizes the original 0026 datastore for migration, then
# binds runtime and rollback to the new exact provenance constraint contract.
git -C "$APP_DIR" checkout -q --detach "$FINANCE_TESTED"
RETAINED_0027=0c26810fb0bcb15323705a38aae63b531d69b992
for name in backend/alembic/versions/0027_stock_catalog_nyse_source.py \
  backend/app/db/{portfolio_bootstrap,portfolio_migrate,schema_contract,dev_bootstrap}.py \
  backend/app/models/stock_catalog.py deploy/db/bootstrap-roles.sql; do
  git -C "$HERE/../.." show "$RETAINED_0027:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-nyse-tested
NYSE_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$NYSE_TESTED
run_case deploy 0026 "$NYSE_TESTED" no pass
run_case deploy 0027 "$NYSE_TESTED" no pass
run_case rollback 0027 main yes pass
run_case rollback 0027 main no refuse
if ADMITTED_REVISION=0026 admit_application_source "$NYSE_TESTED"; then
  echo 'FAIL NYSE catalog runtime admitted before upgrade'; exit 1
fi
BIRJA_TESTED_SOURCE=$FINANCE_TESTED
run_case deploy 0027 "$FINANCE_TESTED" no refuse
run_case rollback 0027 main yes refuse
printf '\n# corrupted provenance migration\n' >> "$APP_DIR/backend/alembic/versions/0027_stock_catalog_nyse_source.py"
git -C "$APP_DIR" add backend/alembic/versions/0027_stock_catalog_nyse_source.py
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m catalog-nyse-corrupt
BIRJA_TESTED_SOURCE=$(git -C "$APP_DIR" rev-parse HEAD)
run_case deploy 0026 "$BIRJA_TESTED_SOURCE" no refuse
run_case rollback 0027 main yes refuse

# Authenticate the exact released 0027 object from this checkout, then use it
# only on the restored original revision under its matching tooling.
command git -C "$APP_DIR" fetch -q --no-tags "$HERE/../.." "$RETAINED_0027"
BIRJA_TESTED_SOURCE=$RETAINED_0027
run_case rollback 0027 main yes pass
run_case rollback 0028 main yes refuse
run_case deploy 0028 "$RETAINED_0027" no refuse

# The 0028 candidate permits migration from its qualified 0027 predecessor.
# Its app/scheduler can start only once the selected database reaches 0028.
git -C "$APP_DIR" checkout -q --detach "$NYSE_TESTED"
RETAINED_0028=ad67c345da074258e3907082331c44721bece68a
for name in backend/alembic/sql/0028_portfolio_daily_values.sql backend/alembic/versions/0028_portfolio_daily_values.py \
  backend/app/db/{dev_bootstrap,portfolio_bootstrap,portfolio_migrate,schema_contract}.py \
  backend/app/models/{__init__,portfolio_daily_value}.py \
  backend/app/{schemas,services,tasks}/portfolio_daily_values.py deploy/db/bootstrap-roles.sql; do
  mkdir -p "$APP_DIR/$(dirname "$name")"
  git -C "$HERE/../.." show "$RETAINED_0028:$name" > "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
done
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m daily-value-tested
DAILY_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
BIRJA_TESTED_SOURCE=$DAILY_TESTED
run_case deploy 0026 "$DAILY_TESTED" no refuse
run_case deploy 0027 "$DAILY_TESTED" no pass
run_case deploy 0028 "$DAILY_TESTED" no pass
run_case deploy 0029 "$DAILY_TESTED" no refuse
CANDIDATE_DB_REVISION=0027 run_case deploy 0027 "$DAILY_TESTED" no migration-refused
run_case rollback 0027 main yes refuse
run_case rollback 0028 main yes pass
run_case deploy 0028 "$RETAINED_0027" no refuse

# The role definitions and exact SQL remain mandatory even if the manifest
# binds the source whose contents were substituted.
for name in backend/alembic/sql/0028_portfolio_daily_values.sql \
  backend/app/db/schema_contract.py deploy/db/bootstrap-roles.sql \
  backend/alembic/versions/0027_stock_catalog_nyse_source.py; do
  git -C "$APP_DIR" checkout -q --detach "$DAILY_TESTED"
  printf '\n# altered synthetic contract\n' >> "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
  git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m daily-value-corrupt
  BIRJA_TESTED_SOURCE=$(git -C "$APP_DIR" rev-parse HEAD)
  run_case deploy 0027 "$BIRJA_TESTED_SOURCE" no refuse
  run_case rollback 0028 main yes refuse
done

# 0029 stages only from the reviewed 0028 or current 0029 database, and the
# older scheduler cannot start against the new authority.
git -C "$APP_DIR" checkout -q --detach "$DAILY_TESTED"
git -C "$HERE/../.." archive c558d7d4deb2e13d005013033c6ae74d3ddffe4e backend deploy/db/bootstrap-roles.sql \
  deploy/tests/portfolio-{closure-recovery,execution}-fixture.py | tar -xf - -C "$APP_DIR"
git -C "$APP_DIR" add backend deploy/db/bootstrap-roles.sql deploy/tests/portfolio-{closure-recovery,execution}-fixture.py
git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m dividend-launch-tested
DIVIDEND_TESTED=$(git -C "$APP_DIR" rev-parse HEAD)
cp "$HERE/../backup-snapshot.py" "$BIRJA_RETAINED_DIR/deploy/backup-snapshot.py"
BIRJA_TESTED_SOURCE=$DIVIDEND_TESTED
run_case deploy 0027 "$DIVIDEND_TESTED" no refuse
CANDIDATE_DB_REVISION=0029 run_case deploy 0028 "$DIVIDEND_TESTED" no pass
CANDIDATE_DB_REVISION=0029 run_case deploy 0029 "$DIVIDEND_TESTED" no pass
CANDIDATE_DB_REVISION=0028 run_case deploy 0028 "$DIVIDEND_TESTED" no migration-refused
FIXTURE_DIVIDEND_POSTING=true run_case deploy 0028 "$DIVIDEND_TESTED" no posting-refused
CANDIDATE_DB_REVISION=0029 FIXTURE_DIVIDEND_READBACK=ready run_case deploy 0028 "$DIVIDEND_TESTED" no readback-refused
run_case rollback 0028 main yes refuse
run_case rollback 0029 main yes pass
run_case rollback 0029 main no refuse
for name in backend/alembic/sql/0029_stock_dividend_launch.sql \
  backend/app/tasks/stock_dividend_activation.py; do
  git -C "$APP_DIR" checkout -q --detach "$DIVIDEND_TESTED"
  printf '\n# altered synthetic contract\n' >> "$APP_DIR/$name"
  git -C "$APP_DIR" add "$name"
  git -C "$APP_DIR" -c user.name=Test -c user.email=test@example.invalid commit -q -m dividend-launch-corrupt
  BIRJA_TESTED_SOURCE=$(git -C "$APP_DIR" rev-parse HEAD)
  run_case deploy 0028 "$BIRJA_TESTED_SOURCE" no refuse
done

# Status accepts only the completed source, selected binding and image.
(
  git -C "$APP_DIR" checkout -q --detach "$DIVIDEND_TESTED"
  BIRJA_TESTED_SOURCE=$DIVIDEND_TESTED
  rm -f -- "$PENDING_MARK"
  printf '%s %s good main\n' '2026-12-05T00:00:00Z' "$DIVIDEND_TESTED" > "$DEPLOY_LOG"
  bindings() { [ "$*" = --check-running ] && [ "${BINDINGS_CURRENT:-yes}" = yes ]; }
  dc() {
    case "$*" in
      'ps -q scheduler') printf '%064d\n' 0 ;;
      'config --images scheduler') echo birja-fixture-scheduler ;;
      'exec -T scheduler python -m app.tasks.stock_dividend_activation --check')
        printf '%s\n' '{"status":"ready","revision":"0029","configured_date":"2026-12-05","bound_date":"2026-12-05","posting_enabled":true}' ;;
      *) return 1 ;;
    esac
  }
  docker() {
    case "$1 $2" in
      'image inspect') printf 'sha256:%064d\n' 1 ;;
      'inspect --type') printf 'sha256:%064d\n' "${LIVE_IMAGE_NUMBER:-1}" ;;
      *) return 1 ;;
    esac
  }
  check_running_dividends | grep -q '"status": "ready"'
  if LIVE_IMAGE_NUMBER=2 check_running_dividends; then exit 1; fi
  if BINDINGS_CURRENT=no check_running_dividends; then exit 1; fi
  touch "$PENDING_MARK"
  if check_running_dividends; then exit 1; fi
  rm -f -- "$PENDING_MARK"
  printf '%s %s good main\n' '2026-12-05T00:00:00Z' "$DAILY_TESTED" > "$DEPLOY_LOG"
  if check_running_dividends; then exit 1; fi
  echo 'ok running dividend readiness verifies source, binding and scheduler image'
)
