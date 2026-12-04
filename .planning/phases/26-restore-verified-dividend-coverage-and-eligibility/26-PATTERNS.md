# Phase 26 — Restore verified dividend coverage and eligibility

- **Mapped** 2026-12-04 against `bc03af9`
- **Scope** DIV-06, DIV-07, DIV-08 and the Phase 26 posting boundary
- **Coverage** 13 existing implementation and operator files with reuse anchors

## File Classification

| Candidate file | Role | Data flow | Closest existing analog | Match |
|---|---|---|---|---|
| `backend/app/core/config.py` | config | transform | `SchedulerSettings._check_action_policy`, lines 335–385 | exact |
| `.env.example` | config | transform | Disabled action flag and empty reviewed baseline, lines 75–84 | exact |
| `docker-compose.yml` | config | transform | Explicit scheduler environment mapping, lines 141–149 | exact |
| `docker-compose.prod.yml` | config | transform | Explicit production scheduler environment mapping, lines 210–218 | exact |
| `backend/app/tasks/scheduler.py` | service | batch | Independent loop registration and personal access check, lines 450–480 | exact |
| `backend/app/tasks/dividends.py` | service | batch | Early return before any cursor, database read or effect, lines 92–105 | exact |
| `backend/app/services/alpaca_actions.py` | service | request-response, streaming | `fetch_action_snapshot`, `recheck_action_ids`, `replay_action_mutations`, lines 734–827 and 1036–1107 | exact |
| `backend/app/services/corporate_action_rules.py` | utility | transform | `classify_action` and `dividend_cutoff`, lines 99–165 and 201–227 | exact |
| `backend/app/tasks/stock_actions.py` | service | batch | Featured `_refresh` and catalog `_publish_catalog_action_window`, lines 112–491 and 704–811 | exact |
| `backend/app/services/stock_catalog_actions.py` | service | CRUD | `load_catalog_action_authority`, lines 71–228 | exact |
| `backend/app/services/corporate_actions.py` | service | CRUD, transform | `persist_action_batch`, `latest_verified_entitlements`, `derive_dividend_entitlements`, lines 380–735 and 1062–1325 | exact |
| `backend/app/services/stock_ownership.py` | service | transform | `reconstruct_stock_quantity`, lines 886–969 | exact |
| `deploy/STOCK-DATA-ADMISSION.md` | operator runbook | batch, file I/O | Calendar renewal, private inspection and catalog admission, lines 52–107 and 231–337 | exact |

These are reuse locations. `backend/app/services/stock_ownership.py` already implements the quantity algorithm. Keep the existing private access, worker and durable stores. The restricted SQL and database models below provide contracts to test against.

| Candidate test files | Role | Data flow |
|---|---|---|
| `backend/tests/test_config_scheduler.py`, `backend/tests/test_scheduler.py`, `backend/tests/test_dividend_scheduler.py` | test | settings transform and isolated batch |
| `backend/tests/test_alpaca_actions.py`, `backend/tests/test_corporate_action_rules.py` | test | HTTP request-response, streaming and transform |
| `backend/tests/test_stock_action_monitoring.py`, `backend/tests/test_stock_admission.py`, `backend/tests/test_stock_sessions.py` | test | batch, durable CRUD and transform |
| `backend/tests/test_stock_ownership.py`, `backend/tests/test_corporate_actions.py`, `backend/tests/test_stock_catalog_sql_actions.py`, `backend/tests/test_portfolio_dividend_first_buy.py` | test | historical transform and restricted PostgreSQL requests |

## Pattern Assignments

### Personal access and separate ingestion and posting

- **Existing gate.** `backend/app/services/access_list.py:16–32,41–54` reads a bounded allowlist and, under a configured pinned owner, compares it with the singleton owner email. The request guard also checks the owner ID. Keep both paths and their existing behavior. The scheduler checks the collection guard before action and dividend work in `backend/app/tasks/scheduler.py:450–480`.
- **Independent dispatch and worker checks.** `backend/app/tasks/scheduler.py:435–480` puts both loops under `stock_actions_enabled`. Use the separate opt-in registration at lines 495–511 as the dispatch analog. `backend/app/tasks/dividends.py:92–105` shows the worker's pre-database guard. The worker currently uses the action flag, so enabling ingestion can reach `record_dividend_hold` and `process_dividend` at lines 117–140. Apply the posting guard before either path. Follow the scheduler-only settings and explicit Compose mapping in the classification table for a default-off posting setting. Qualification uses the existing action loop, which still processes supported splits.

```python
# backend/app/tasks/dividends.py:98–99
if not settings.stock_actions_enabled:
    return CycleResult("ok")
```

The existing test harnesses are `backend/tests/test_config_scheduler.py:24–52` for clean settings construction, `backend/tests/test_scheduler.py:45–142` for loop registration and widened-allowlist refusal, and `backend/tests/test_dividend_scheduler.py:43–53,199–219` for a due retained target and disabled worker. Combine the two latter patterns in an isolated due case. Verify source progress or the entitlement snapshot and check that cash, payments, adjustments/decisions and History are unchanged while posting is disabled.

### Shared source normalization and immutable evidence on both stock paths

- **Adapter and proof.** Reuse `backend/app/services/alpaca_actions.py:217–312` for bounded Decimal/date/UUID parsing, lines 698–731 for REST page exhaustion and missing-ID classification, and lines 1001–1033 for finite replay completion. `backend/app/tasks/stock_actions.py:278–319` sends the featured cohort through the same snapshot, separate ID recheck and replay adapter used by catalog work at lines 911–966.
- **Featured wiring.** `backend/app/services/alpaca_actions.py:359–440` allows the fixture's literal ordinary subtype only for catalog and currently sets `dates_verified` only after a catalog calendar match. Extend the shared verification path with the featured mapping and admitted calendar. The featured mapping provides coin, symbol, provider asset and exchange in `backend/app/services/stock_quote_rules.py:45–51,113–124`. Catalog also checks exact binding and dated approved aliases in `backend/app/services/stock_catalog_actions.py:31–68,71–129`. Keep the cohort bound and treat conflicting identities as held.
- **Verified facts.** `backend/app/services/corporate_action_rules.py:99–165` is the ordinary USD classification contract. It requires verified identity and dates, exact positive rate, consistent ex/record/payable dates, ordinary classification, and explicit false foreign/special/due-bill flags. Blank currency and absent terms remain unresolved. Wire interpretation must follow reviewed source semantics and evidence for the specific event. The catalog fixture's explicit `sub_type` and `due_bills` fields are synthetic. Store the source and retained verification facts through `backend/app/services/corporate_actions.py:450–501,537–556,663–705`. The unique provider/product/event key in `backend/app/models/corporate_action.py:75–94` keeps stable source identity.

```python
# backend/app/services/corporate_actions.py:542–547
source = StockActionSource(
    event_id=event.id,
    provider="alpaca",
    product="actions",
    provider_event_id=action.provider_event_id,
)
```

Copy the HTTP-boundary fixture setup from `backend/tests/test_stock_action_monitoring.py:982–1046` for both paths and assert retained facts, source identity and current revision in PostgreSQL. `backend/tests/test_alpaca_actions.py:167–208` covers blank currency, incomplete facts and known-ID absences. `backend/tests/test_corporate_actions.py:48–71,369–413` covers cross-instrument ID rejection and inclusive replay without rewind. `backend/tests/test_stock_catalog_financial_actions.py:260–346` supplies the exact-scope refusal and post-effect proof-loss rollback analogs.

### Durable coverage, effective deadlines and renewed evidence

- **Resume and publish.** The featured path stores policy key, window and segment, page continuation, replay frontier and reason with accepted observations in `backend/app/tasks/stock_actions.py:340–394`. It rechecks admission and checkpoint equality before publishing at lines 409–445. Catalog binds durable work to listing/admission/calendar/journal/alias policy at lines 503–621 and revalidates the checkpoint and authority under the publication transaction at lines 704–811. The adapter returns its current token on incomplete REST at `backend/app/services/alpaca_actions.py:725–731`. A confirmed rejected or obsolete cursor needs a bounded restart from the affected retained safe boundary with observation deduplication.
- **Deadlines and status.** Featured publication takes the minimum of source health, action/reference/calendar admission and reviewed calendar deadline at `backend/app/tasks/stock_actions.py:423–445`. Catalog authority intersects the binding, calendar and alias deadlines in `backend/app/services/stock_catalog_actions.py:137–154,199–224` and applies source freshness at `backend/app/tasks/stock_actions.py:777–811`. `StockActionState` and `StockCatalogActionCoverage` already hold the publication and observation fields in `backend/app/models/corporate_action.py:184–224` and `backend/app/models/stock_catalog_finance.py:149–186`. Report the completed frontier, current-check time and effective deadline separately from the last attempt and its reason. Catalog can update `observed_at` on incomplete work. A scheduler heartbeat reports process liveness only. A complete empty traversal with its REST and replay witnesses can report a quiet period. Incomplete work, timeout, lost authority and missing known IDs need their own outcomes. Operator inspection should report expiry even when the scheduler dispatches no work.
- **Bounded quota.** `backend/app/tasks/stock_scheduler.py:50–85` takes the lower admitted/configured cap and atomically reserves account attempts across products. Reuse `backend/app/tasks/stock_actions.py:84–106,1033–1115` for purpose checking, exclusive cycle leasing and shared featured/catalog budgeting. Require separately reviewed all-US replay ingress. Keep the existing catalog cohort selection in `backend/app/services/stock_catalog_actions.py:231–372` and known-ID bounds in `backend/app/tasks/stock_actions.py:247–259,873–887`.
- **Unchanged terms after renewal.** `backend/app/services/corporate_actions.py:158–177,557–615,695–705` separates term comparison, replay deduplication, applied split protection and immutable observations. The featured identical-terms branch adds an observation in the new generation and keeps the previous revision. The catalog path binds the admission and listing to normalized terms. The SQL featured authority at `backend/alembic/sql/0026_stock_catalog_actions.sql:265–270` requires the revision's generation as well as current monitoring evidence for verified payment. Re-observe the same terms under the renewed grant and prove the current evidence authorizes the same economic event at the handoff. Preserve old revisions, original payment anchors and applied split revisions. Renewed evidence and a changed distribution need distinct treatment.

```python
# backend/app/tasks/stock_actions.py:1003–1010
complete = rest_complete and replay_complete and known_complete
progress = {
    "policy_key": policy_key,
    "target_until": window.target.isoformat(),
    "next_date": next_date.isoformat(),
    "continuation": page_token,
    "replay_at": frontier.isoformat(),
    "replay_end": next_replay_end.isoformat(),
}
```

`backend/tests/test_stock_action_monitoring.py:344–441,1206–1216,1290–1325,1362–1408,1461–1523,1568–1594` supplies exact-page resume, failed replay, shared quota, deadline, process restart, replay frontier and post-I/O authority-loss tests. The renewal test at lines 796–878 deliberately returns no retained known ID. Add the positive unchanged-terms case for both paths and the stale old-generation refusal. `backend/tests/test_alpaca_actions.py:495–523` supplies a completed empty replay. `backend/tests/test_stock_admission.py:121–171,297–345` proves distinct replay permission and bounded calendar expiry. `backend/tests/test_stock_sessions.py:395–466` shows fresh checks for unchanged calendar terms and transactional publication.

### Fixed payable launch boundary and historical quantity

- **Independent dates.** Follow settings construction in `backend/app/core/config.py:439–441` and the explicit scheduler environment pattern. Use a fixed New York civil date in strict ISO form, with the actual production date configured at Phase 27 activation. Compare the verified payable date with the launch date inclusively for the eligibility handoff. Hold the handoff if either value is missing. `backend/app/tasks/dividends.py:30–46` demonstrates querying the latest active-root candidate and comparing payable date to New York's current date for due payment. Preserve the independence of that due condition, event cutoff and existing UTC coverage start. Cover the launch day boundary and rebuilding settings after restart.
- **Verified history.** `backend/app/services/corporate_action_rules.py:201–227` derives the exclusive regular-session open from the admitted calendar and the announced ex-date. `backend/app/services/corporate_actions.py:1142–1224` selects candidate portfolios from historical movements, prior snapshots and current holdings, follows the instrument-to-root lock order and checks current proof. Keep lower as well as upper coverage bounds at the handoff. Match the restricted SQL span checks in `backend/alembic/sql/0026_stock_catalog_actions.sql:347–377`. Reuse processed split epochs and their unresolved-split hold at `backend/app/services/corporate_actions.py:1225–1268` and the ownership journal selection below.
- **Snapshot and handoff.** `backend/app/services/corporate_actions.py:1037–1096,1269–1325` exposes the version, revision, owner, cutoff, unit epoch, movement watermark and fingerprint. Latest eligible snapshot selection is only one part of verifying current authority. Keep historical entitlement snapshots for verified pre-launch events even when the launch filter excludes them from the handoff. Existing fill gates check whether passed dividend actions are resolved by entitlement or proven never-ownership in `backend/alembic/sql/0024_stock_halt_snapshot.sql:48–80` and `backend/alembic/sql/0026_stock_catalog_execution.sql:250–275`. This preserves later trading eligibility.

```python
# backend/app/services/stock_ownership.py:954–966
selected = [
    row
    for row in rows
    if row.economic_at < cutoff.cutoff
    or (
        row.economic_at == cutoff.cutoff
        and row.cause_kind == "split"
        and row.unit_epoch <= units
    )
]
quantity = sum(
    (row.quantity for row in selected if row.portfolio_id == portfolio_id), Decimal(0)
)
```

`backend/tests/test_stock_ownership.py:326–413` proves exclusive cutoff, sold-out history and split units. `backend/tests/test_corporate_actions.py:576–624,777–797,830–876` supplies derivation patterns for supported split order, late buys, departed sellers, monitor recovery and immutable snapshots. `backend/tests/test_portfolio_dividend_first_buy.py:165–213` supplies refusal controls for unresolved existing ownership and incomplete historical coverage. Add a launch-excluded event that keeps the historical entitlement and allows a later trade once all existing trade gates pass. Extend the derivation checks with before/on/after payables, New York midnight versus UTC, and a fresh settings instance.

### Reviewed renewal, isolated qualification and tested-source release

- **Operator renewal.** Follow the safe inspection projection in `deploy/STOCK-DATA-ADMISSION.md:86–107` and the reviewed featured import in the same file at lines 109–215. Reuse `backend/app/tasks/stock_calendar_renew.py:223–311` and the runbook at lines 71–84 for inspect/review/apply with predecessor and packet digests. Catalog renewal uses the reviewed scopes documented at `deploy/STOCK-DATA-ADMISSION.md:231–337` and the existing import and enrollment entry points `backend/app/tasks/stock_catalog_import.py:461–527` and `backend/app/tasks/stock_catalog_enroll.py:719–785`. Inspect the earliest effective expiry, a missed or failed renewal, and successful recovery on disposable state under the existing custody rules. The scheduler consumes committed rights. Renewal stays with the reviewed migrator path.
- **Representative source qualification.** Reuse the bounded campaign and receipt form in `.planning/phases/21-verify-release-and-activate-stock-trading/21-LIVE-QUALIFICATION.md:24–53,63–92,113–121`. Record the reviewed scope, separate replay permission, exact targets, elapsed window, attempt limits and sanitized result for one featured stock and one currently supported catalog issue, in a disposable store with posting disabled. For each, the receipt needs a real retained ordinary USD dividend with stable instrument and event IDs, rate, dates, current revision and verification reference. Prior ORCL envelope success or protocol EOF alone leaves Phase 26 event qualification pending.
- **Isolated tests and release.** `backend/tests/conftest.py:40–95`, `backend/tests/guard.py:10–26` and `docker-compose.test.yml` provide guarded real PostgreSQL and Redis with Alembic head. Use HTTP mocks for deterministic tests and the restricted-role refusal checks in `backend/tests/test_portfolio_dividend_authority.py:447–468`. Follow the tested-source receipt in `.planning/phases/25-finish-the-trading-flows-and-verify-the-integrated-app/25-CANDIDATE.md:117–145`, retaining source commit/tree, CI checkout, required checks and matching recovery digests. `.github/workflows/ci.yml:397–409` aggregates the required CI jobs. `deploy/RUNBOOK.md:301–326` binds retained deployment tooling to the exact tested source and separate live approval. Phase 27 owns production activation and the first credit receipt.

## Shared Patterns

- Current scope comes from the same authorized account, server, instrument and purpose before source I/O and after waits. Use bounded attempts and safe decision reasons. Keep provider payloads, private evidence and personal identifiers in existing private custody.
- Persist accepted progress with observations and publish coverage from the completed stage. Use UTC for instants, explicit New York civil dates for launch and payable policy, and exact Decimal rates and quantities.
- Keep reviewed admission, monitoring freshness, verified ownership and payout permission independently testable. Phase 26 provides a current eligibility handoff with cash posting disabled.

## No Analog Found

| Phase behavior | Existing substrate | Gap for planning |
|---|---|---|
| Fixed New York launch-date floor | Scheduler settings and existing New York due-date predicate | Existing policy has no configurable inclusive payable-date floor. |
| Operational quiet/partial/stalled and impending-expiry status | Durable stages, current frontier and sanitized private admission inspection | Existing aggregate cycle status and heartbeat do not express all these states. |
| Both stock paths qualified using current live ordinary USD records | Phase 21 measurement receipt and existing PostgreSQL collectors | Current provider access, required wire facts, sustainable limits and the first renewal failure cause remain unverified. |

## Metadata

Search scope covered scheduler tasks, corporate-action/stock services and models,
retained SQL contracts, targeted backend tests and the existing release and
operator receipts. References were checked against this checkout. The map uses
static inspection and reports no runtime test or live qualification result.
