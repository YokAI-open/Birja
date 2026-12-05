# Stock data admission procedure

No provider permission has been established. This packet prepares local review;
it authorizes no signup, contact, agreement, payment, private API call or production
change. Stocks remain disabled. Phase7/8 do not enable stock trading.

## Review packet and custody

Before any activation, the owner approves the exact reviewed source commit,
test/role/TLS/image evidence, provider account, products, twenty instrument IDs,
deployment scope and bounded verification request count/time/response size.
Record approved operations and expiry separately from technical evidence.
A working key is not permission. Missing products remain independently denied.

For EACH product (`reference`, `quotes`, `actions`, `status`, `calendar`) record:

| Evidence | Required review |
| --- | --- |
| Access | Account/subscription and exact endpoint/feed coverage |
| Purposes | Separately verified collection, display, derived and retention rights |
| Scope | application=birja, audience=authenticated-users, exact account/server IDs, feed=iex or the status scope below |
| Terms | Secure evidence reference, reviewed version, reviewer/time and validity interval |
| Fields | Only reviewed fields; quotes require bid/ask/event_at/symbol |
| Attribution | Exact permitted public text, including the visible IEX prices label |
| Quota | requests_per_minute, symbols_per_request, max_response_bytes, retention_seconds |
| Cost | Free access and actual bounded request budget; no automatic paid fallback |

`reference` requires symbol/name/exchange/provider_asset_id; `actions` requires
event_id/revision/symbol/event_type/effective_date; `status` requires
symbol/status/event_at; `calendar` requires exchange/session_date/opens_at/closes_at.
Reference metadata independently reviewed from SEC/public sources does not grant
quote/action/status rights. Additional fields need explicit review, not guessing.
Evidence fixtures and domain validation cannot determine legal permission.

For the Phase 18 simulator, prepare a new `status` generation with
`scope.feed=nasdaq-rss` for Nasdaq Trader’s public reported-halt feed. The same
admission purposes, expiry, scope and quota review apply. Keep the `symbol`,
`status` and `event_at` fields. In the reported mode, `event_at` is the HTTP
publication timestamp. Advancing the admission generation prevents old
observations from carrying over. Reported halts block trading, and the ticket
explains that reports can be delayed or incomplete. An absent, invalid or stale
report cannot admit a new fill. Existing Alpaca `status` rows retain their IEX
stream semantics. Changing this product does not activate stock trading by itself.

Keep original contracts/reviewer records outside source control. DB evidence_ref
points to the private review record; store no keys or raw contract text in JSON.
Provider SecretStr keys go only in the scheduler's private env. The API receives
only nonsecret configuration and read-only admission access. Never paste/log
keys, DSNs, private terms or personal account information. Preserve off-server
custody under the existing recovery policy. No runtime admin HTTP endpoint exists.

## Calendar authority

Only migrator-owned `stock_data_admissions.calendar` establishes calendar review
authority. `stock_sessions` has derived dates/bounds and
calendar_admission_generation only; scheduler/app cannot create/renew authority.
Both runtime roles have SELECT-only admission access (verified in Plan07-04).

Calendar JSON includes exactly these semantic values (other metadata confers no
rights): exchanges=[XNYS,XNAS], nonblank version, sources with official HTTPS NYSE
and Nasdaq URLs, review_valid_until as aware UTC, coverage_start/coverage_end as
ISO dates, and overrides as a bounded array. Review expiry is no later than
reviewed_at+24h. Coverage is within45days before/90days after the review date and
must include the current date. Runtime cannot roll that horizon forward.
Each override names exchange/date/state/source. State is closed (null bounds) or
shortened (aware UTC bounds on that date, New York09:30 opening and earlier than
16:00 close). Provenance must match that exchange's official HTTPS host. Duplicate
exchange/date entries, unsupported/conflicting overrides or malformed/expired
review evidence deny admission. Review the actual referenced official content;
host validation alone does not prove that a closure announcement is authentic.
Every review renewal or override update increments generation. The operator
command `python -m app.tasks.stock_calendar_renew inspect` reports the
current generation and predecessor digest. Run this from the full tested
application checkout with the private `BIRJA_CATALOG_DATABASE_URL`,
`DATABASE_SSL_CA_FILE`, `STOCK_DATA_ACCOUNT` and `STOCK_DATA_SERVER`.
These are the same verified migrator settings as the catalog imports.
Prepare the packet with two
fresh official calendar checks and matching private evidence files. Use
`review --packet <file> --nyse-evidence <file> --nasdaq-evidence <file>`
to validate them. Then use `apply` with the same inputs and
`--expected-packet-sha <digest>`. It publishes the reviewed authority and
its matching derived sessions in one database transaction. Run a renewal
before expiry, including on weekends. Take a second official look when
either venue changes its advertised sessions.

## Operator inspection and prepared import

Run only after owner approval, from a private operator shell with history/logging
controls. Load MIGRATOR_DATABASE_URL from protected migrator credentials using
the existing verified-TLS connection procedure; never pass it on a command line.
STOCK_EVIDENCE_FILE is a mode0600 private JSON packet pathname. It contains all
ProductAdmission fields except id; ISO UTC timestamps represent reviewed_at,
valid_from and valid_until. No runtime settings contain this administrative DSN
or file. Do not set these variables in API/scheduler containers.

Read-only inspection through the existing TLS-aware SQLAlchemy connection:

```python
from sqlalchemy import select
from app.models.stock import StockDataAdmission
# `session` is the operator's existing verified-TLS session; do not print rows.
rows = (await session.execute(select(
    StockDataAdmission.product, StockDataAdmission.state,
    StockDataAdmission.generation, StockDataAdmission.valid_until,
))).all()
# Inspect only these sanitized product/state/generation/expiry values privately.
```

The following import function is executable inside an operator-owned async
session constructed from MIGRATOR_DATABASE_URL and the existing
`app.db.connection.database_ssl_context` verified-TLS connect_args. It performs
no connection itself, never grants roles, and deliberately defaults to ROLLBACK.
The approved operator supplies `now` from datetime.now(UTC) immediately before
validation; no fixture date establishes current authority.

```python
import json
import os
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from sqlalchemy import select
from app.models.stock import StockDataAdmission
from app.services.stock_admission import ProductAdmission, evaluate_admission

async def import_packet(session, now, *, apply=False, account, server):
    packet = json.loads(Path(os.environ['STOCK_EVIDENCE_FILE']).read_text())
    allowed = {f.name for f in fields(ProductAdmission)}
    if set(packet) != allowed:
        raise ValueError('evidence packet field mismatch')
    for key in ('reviewed_at', 'valid_from', 'valid_until'):
        packet[key] = datetime.fromisoformat(packet[key])
    async with session.begin():
        row = (await session.execute(select(StockDataAdmission)
            .where(StockDataAdmission.product == packet['product'])
            .with_for_update())).scalar_one()  # SELECT ... FOR UPDATE
        # Missing row fails: seed/create denied evidence only as a separately
        # reviewed migrator operation. No opportunistic runtime row creation.
        if packet['generation'] != row.generation + 1:
            raise ValueError('stale administrative generation')
        candidate = ProductAdmission(**packet)
        if not isinstance(candidate.scope, dict):
            raise ValueError('invalid evidence scope')
        feed = candidate.scope.get('feed', 'iex')
        for purpose in ('collection', 'display', 'derived', 'retention'):
            decision = evaluate_admission(candidate, candidate.product, purpose,
                now, account=account, server=server, feed=feed)
            if getattr(candidate, purpose + '_allowed') and not decision.allowed:
                raise ValueError('evidence dry-run denied')
        for key, value in packet.items():
            if key != 'product':
                setattr(row, key, value)
        await session.flush()
        if not apply:
            await session.rollback()  # ROLLBACK: default rehearsal, no writes
        # COMMIT only on successful exit with apply=True and exact owner scope.
```

Initial denied rows do not require provider permission and must be explicitly
created by the migrator before import. For each product use a bound ORM insert
inside one approved transaction: `session.add(StockDataAdmission(product=product,
state='denied', generation=1))`. Unique constraints reject duplicate creation;
never delete/reinsert to reset generation. Initial approved import uses generation2.

Concrete connection wrapper for the import function above (operator-only; the
default call still rolls back). `MIGRATOR_DATABASE_SSL_CA_FILE` is the protected
reviewed CA pathname; scope variables must match the exact approved deployment.
Do not invoke this wrapper until the owner approves the administrative scope.

```python
from datetime import UTC
from types import SimpleNamespace
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.db.connection import database_connect_args

async def rehearse():
    config = SimpleNamespace(env='prod',
        database_url=os.environ['MIGRATOR_DATABASE_URL'],
        database_ssl_ca_file=os.environ['MIGRATOR_DATABASE_SSL_CA_FILE'])
    engine = create_async_engine(config.database_url, echo=False,
        hide_parameters=True, connect_args=database_connect_args(config, migration=True))
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await import_packet(session, datetime.now(UTC), apply=False,
                account=os.environ['STOCK_DATA_ACCOUNT'],
                server=os.environ['STOCK_DATA_SERVER'])
    finally:
        await engine.dispose()
# An approved operator may call asyncio.run(rehearse()) from a private script.
# Applying the reviewed packet requires a separately approved apply=True change.
```

For restrictive changes/revocation lock the same product with FOR UPDATE and use:

```sql
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SELECT generation FROM stock_data_admissions WHERE product = :'product' FOR UPDATE;
UPDATE stock_data_admissions SET state = 'revoked',
  generation = generation + 1,
  collection_allowed = false, display_allowed = false,
  derived_allowed = false, retention_allowed = false
WHERE product = :'product';
-- Require exactly one updated row; otherwise ROLLBACK and investigate.
ROLLBACK; -- Default rehearsal. COMMIT requires the approved actual operation.
```

Use the existing private verified-TLS psql environment for the SQL example;
`:product` is a bound psql variable, never SQL string interpolation. Import,
restrictive field changes, review renewal and revoke all advance generation.
App/scheduler must never receive these operations/credentials. A denied retention
decision also forbids reusing previously stored values; approved deletion/cleanup
policy is separate and cannot silently erase financial evidence.

Quote disclosure now additionally requires current retention permission and a
strict age below quota.retention_seconds measured from the immutable accepted
collected_at. An equal/older source observation cannot renew that timestamp.
The existing response admission.valid_until is conservatively shortened to the
earliest retained-value deadline among disclosed quotes; the client spends full
transport time against it and purges all provider values at that deadline.
This is an exposure control, not deletion or a storage-rights attestation.

Before actual activation, independently verified rights must cover retained
database and encrypted recovery copies for their actual lifetimes, or an
explicitly approved and verified privileged cleanup process must satisfy every
storage deadline. Stopped/failed collectors do not suspend those obligations.
Until that prerequisite is met, keep activation disabled. No app/scheduler DELETE
grant or new deletion job is added here; no financial evidence may be erased.

## Expanded catalog admission on revisions 0026 and 0027

Use the restricted migrator and verified database TLS settings for the exact
release. Set `BIRJA_CATALOG_DATABASE_URL` and `DATABASE_SSL_CA_FILE` in a private
operator environment. Set the reviewed `STOCK_DATA_ACCOUNT`,
`STOCK_DATA_SERVER` and, for asset lookup, `ALPACA_ASSET_ENVIRONMENT`.
Keep these values and all evidence under the existing private custody policy.

Prepare a mode-0600 JSON file with `version: 1` and `admissions` containing
1–32 reviewed records. Each record contains `artifact`, a private evidence
`reference`, aware UTC `reviewed_at` and `valid_until`, field-to-purpose
`fields` and artifact-specific `scope`. The importer refuses expired windows,
missing purposes, fixture inputs and overlapping current quote or financial
scope. An optional `revoke_ids` array names up to 32 current live admission
IDs for an explicitly approved replacement. Old records keep their original
evidence and receive a revocation timestamp.

| Artifact | Scope and reviewed purpose |
| --- | --- |
| `nasdaqlisted`, `otherlisted`, `openfigi_nyse`, `openfigi`, `issuer_exception` | Use a dated scope for each artifact. Retain the exact normalized directory or classification fields and collection, internal use, derived use, storage and backup purposes. Include display for ticker, exchange, name and class fields. Directory scope is empty, except for explicitly reviewed issuer retirements. `openfigi_nyse` requires revision 0027 and is used with the Nasdaq Listed roster and official comparison evidence. |
| `alpaca_assets` | Supply `provider` and `units` matching exact active listing targets, account, server, environment and window. A grant covers at most two distinct-exchange targets and the existing command consumes the grant on its first attempt, including failed attempts. |
| `alpaca_iex_quotes` | Supply reviewed account/server, `iex`, USD, approved exchanges and request bounds for transient display and cache of symbol, bid, ask and source time. |
| `catalog_execution`, `catalog_mark`, `catalog_halt`, `catalog_actions` | Set the exact current `catalog_id` and `listing_id` as canonical strings, mapped `provider_asset_id`, account/server and feed. Scope execution and marks to `iex`, halts to `nasdaq-rss`, and actions to `alpaca-corporate-actions`. Retain the separate reviewed collection/use, storage and backup for each artifact. |

Reviewed `catalog_mark` grants can limit use of a mark in a durable private
portfolio aggregate. Set `durable_derived_use` to `false` to exclude the mark
from that aggregate, or `durable_derived_backup` to `false` if the aggregate
cannot be included in backups. Put these optional JSON booleans in the exact
listing packet's `scope` or the bulk enrollment packet's `mark_limits`. Either
restriction makes the daily observation incomplete while the current statement
continues using the existing mark permissions and quote retention deadline.
Omit the fields when the reviewed derivation, storage and backup purposes apply
to the aggregate. Other catalog artifacts retain their own purpose fields.

`catalog_actions` also requires `all_us_replay_ingress: true`,
`replay_region: "us"`, and `known_id_recheck: true`. Supply `rest_symbols`
with the mapped provider symbol and any reviewed same-issue former aliases.
Use dates for `history_start` and `future_through`, and a UTC timestamp for
`mutation_start`. The reviewed window must cover the financial journal start.
Set explicit positive `requests_per_minute` (up to 200),
`symbols_per_request` (up to 8 and at least the reviewed symbol count),
and `max_response_bytes` (up to 262144).

Run review before asking for application approval. Use `empty` for the first
catalog and the current generation ID thereafter. These commands run from
the backend directory with the release's Python environment.

```sh
python -m app.tasks.stock_catalog_import admit "$packet" --expect-generation "$generation"
python -m app.tasks.stock_catalog_import admit "$packet" --expect-generation "$generation" \
  --apply --expected-packet-sha "$approved_sha256"
```

The default review rolls back. It reports only the packet SHA-256 and counts.
Apply requires approval of those exact bytes and revalidates the generation
and scopes under the catalog lock. The apply receipt lists admission IDs in
packet order. Reconcile those IDs privately to the approved products. Keep
calendar prerequisites in the separate `stock_data_admissions.calendar`
procedure above.

Apply reviewed directory and classification rights before publishing an
admitted manifest. Stage the approved exact asset targets for the new
generation, then admit the mapped listing scopes and promote the exact
current listing for execution. The eligibility checks reject the earlier
listing version. A verified rename or refresh can update the same issue and
financial binding, keeping existing holdings and original History links.

For the 0027 OpenFIGI NYSE source, use the same-date Nasdaq Listed,
NYSE Pillar and CAT inputs. CAT supplies the NYSE primary comparison.
Nasdaq Listed supplies the Nasdaq primary roster, with Pillar as the
class comparison and CAT test flags used for additional test keys.
Capture reusable mapping fields with
`app.tasks.stock_catalog_reference_capture` and its private restart cursor.
Pass the captured mappings to `app.tasks.stock_catalog_reference_inventory`.
Keep incomplete reconciliation private and record unresolved issues.
The live publisher requires a complete manifest.

Capture the two account-scoped Alpaca asset inventories with
`app.services.stock_catalog_asset_inventory --output <new-private-directory>`.
Supply their original bytes and captured timestamps to
`app.tasks.stock_catalog_enroll`. Read the review digest and ordered
continuation, then apply that exact bounded batch. Repeat under the validated
catalog generation until the continuation is empty. A new generation changes
listing versions. Publish and enroll before the regular session so a refresh
does not interrupt trading. Confirm the resulting selected and held cycles
under the account's available quota.
Keep catalog discovery available within its separate rights while a listing
waits for renewed quote, mark, status, execution or action scope.

## Recurring action source review

Use the private operator shell and verified PostgreSQL TLS described above.
The status command uses the existing restricted operator connection
`BIRJA_CATALOG_DATABASE_URL` and `DATABASE_SSL_CA_FILE`. Supply the deployed
nonsecret `STOCK_DATA_ACCOUNT`, `STOCK_DATA_SERVER` and `STOCK_ACTIONS_*`
controls used by the scheduler. Those include its enable flag, coverage
start, segment size, polling interval and source freshness threshold.
Keep the operator connection outside the API and scheduler containers.

```sh
python -m app.tasks.stock_action_status featured
python -m app.tasks.stock_action_status catalog --coin-id "$selected_coin_id"
python -m app.tasks.stock_action_status catalog --limit 20
python -m app.tasks.stock_action_status catalog --after "$next_after" --limit 20
```

Each invocation reads one cohort in a read-only PostgreSQL transaction,
with a 30-second timeout and no provider requests. The featured cohort has
20 instruments. A catalog page has up to 20 stable coin IDs and includes
bound instruments with incomplete, missing or expired coverage. Continue
from the returned `next_after` only when it is present.

The report separates the limiting admission deadline, source freshness,
retained lease deadline, last completed interval and latest attempt. A
completed quiet interval has zero recorded observations. A recent attempt,
including an advancing partial attempt, leaves that interval unchanged.
When progress stops for the configured polling/freshness threshold, the
activity reports `stalled`. Configured dispatch readiness describes the
reviewed prerequisites. Process and timer liveness come from the monitored
operator schedule.

In the candidate schedule, run every 15 minutes, including weekends. Check
the featured cohort and at most one catalog page or selected issue per
run. Keep the next catalog cursor across runs and prioritize selected or
affected issues when reviewing an expiry. Record the safe start and end
times, checked cohort and IDs, disposition and reason. Alert the responsible
operator on a missed or failed check, observation stall, denied or expired
scope or an expiring authority. Keep the default six-hour review lead or
set the approved lead with `--review-lead-hours` (1–48). Inspect promptly
after a missed or failed run. Allow one retry of a transient failure at the
next scheduled check. Stop a retry on stale predecessors, expired packets or
loss of authority.

For renewal, collect fresh private review evidence for the same account,
server, issuers, capabilities and retention scope. Use the existing featured
dry-run and predecessor generation check before applying the exact approved
replacement. Use calendar `inspect`, `review --packet … --nyse-evidence …
--nasdaq-evidence …`, then `apply` with the same files and
`--expected-packet-sha`. Review the calendar before its limiting expiry on
weekends as well as trading days. Apply and verify its derived sessions in
the same transaction.

For a corroborated catalog issue, use the exact `stock_catalog_import admit`
review and digest-bound apply above. Carry `dividend_evidence` into the
renewed listing scope with freshly reviewed terms, exact event identity,
private proof reference and applicable validity bounds. Bulk enrollment
regenerates this scope and drops `dividend_evidence`. Match any
`revoke_ids` to still-current grants only. An expired predecessor remains
retained with its original expired window. The reviewed replacement always
has its own validity and authority.

After replacement, let the bounded collector exhaust discovery and exact
known-ID rechecks and complete replay under the new authority. Confirm the
new scope publishes completed coverage, the expected historical origin and
the retained event/revision and entitlement. A fresh grant alone is
insufficient evidence of source recovery. New cash posting requires the
Phase 27 cash authority and rollout.

The read-only first-renewal evidence and isolated replacement rehearsal are
recorded in [the Phase 26 renewal report](../.planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-RENEWAL-REHEARSAL.md).
Phase 27 can adopt the recurrence through the separately authorized
release and operator procedure. Any scheduled apply requires a still-valid
reviewed packet, existing apply approval and an exact predecessor.

The production candidate routes catalog quote demand, outcomes and display
values through the private `catalog-quote-redis` service. It disables AOF
and periodic snapshots and keeps its data directory on tmpfs. Account quota,
authentication and curated stock state keep using the existing Redis
service. An unavailable catalog cache stops its refresh work and there is
no production fallback to the persistent instance. Previously admitted
durable facts retain their independent database and backup scope.

## Positive/negative rehearsal and later activation

Run `cd backend && uv run pytest tests/test_stock_admission.py
tests/test_config_scheduler.py tests/test_config_prices.py -q` locally. In an
approved operator dry-run, evaluate each actual candidate for every requested
purpose. Verify denial with replace(candidate, state='revoked'), expired
valid_until, missing purpose, wrong scope/feed and expected_generation mismatch.
Never print the candidate/raw evidence; record only safe decision/reason,
generation, expiry and approved attribution. Verify runtime SELECT-only authority
with the existing isolated actual TLS role proof, not production write probes.

Collection must check current committed evidence before fetch, reload after I/O
before storage, and bind persisted derived values to generation. API reads reload
current evidence and fresh UTC after awaited work, then synchronously project
without another await; quote/review/session lifetime bounds reach the client.
No cached approval can outlive expiry or revocation. Plan07-09/10 wire these
boundaries; Plan07-13 proves actual persisted restricted-TLS consumers.

Keep STOCK_DATA_ENABLED=false until the final concrete checkpoint approves actual
rights/account scope and bounded private observation. Enabled scheduler settings
require both keys, IEX only,60–120s polling, bounded retries/response bytes and a
maximum20s stock cycle. The cycle budget includes all work/backoff; request retry
arithmetic is only a preliminary bound. API settings cannot load provider keys.
No alternate SIP/delayed/fake stock provider is configurable, including production.
Successful technical checks do not authorize provider agreements or deployment.
