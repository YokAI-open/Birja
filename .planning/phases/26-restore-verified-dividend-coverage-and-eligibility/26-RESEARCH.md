# Phase 26 — Restore verified dividend coverage and eligibility

**Researched** 2026-12-04

**Domain** Corporate-action source qualification, durable coverage, historical dividend eligibility

**Confidence** HIGH for repository behavior and the published protocol. MEDIUM for the proposed renewal and eligibility changes. Live evidence is pending.

<user_constraints>

## User Constraints (from CONTEXT.md)

### Locked Decisions

#### Source and coverage

- **D-01:** Cover verified ordinary USD cash dividends on featured and supported
  US catalog stocks under Birja's existing private access and provider scope.
  Retain source and stable event and instrument identities with dates, rate
  and revision. Withhold affected candidates when evidence is unavailable,
  stale, incomplete or contradictory.
- **D-02:** Make source and admission expiry and stalled updates observable.
  Keep refresh within authorized scope and quota, distinguish a successful
  check with no events from a failure, and resume bounded work from saved
  progress after interruption.

#### Launch and ownership

- **D-03:** Use the configured New York launch date as the inclusive lower
  payable-date bound. Keep it stable across restart. Use a date controlled
  in the release and production configuration so Phase 27 can set the
  actual activation day.
- **D-04:** Determine eligible quantity at the verified cutoff using recorded
  ownership and processed splits. Preserve qualifying pre-launch purchases
  and shares sold after cutoff. Shares bought at or after cutoff contribute
  zero to that payment.

#### Phase boundary

- **D-05:** Hand eligibility to Phase 27. Phase 26 qualification and tests
  verify ingestion and eligibility without posting a production credit.

### Deferred Ideas (OUT OF SCOPE)

Actual credits, History, corrections and first viable production payment
belong to Phase 27. Historical payments payable before launch, special or
noncash distributions, paid subscriptions and unrelated stock features
stay outside this milestone.

</user_constraints>

## Summary

Use the existing Alpaca REST and finite all-US mutation replay, both under current admitted scope. The 2026-12-04 read-only v0.10.0 (`ad67c34`) observation had stock actions and the personal collection gate enabled. Featured action and reference grants and the catalog action scopes expired on 2026-12-01 at 22:30 CET. Coverage was stale, with zero retained dividend events, entitlements and payments reported for the baseline. The first one-off renewal timer elapsed and its service exited 1. This establishes the outage and a failed renewal attempt. The service failure reason, current access, measured coverage and sustainable quota remain open. [VERIFIED: `.planning/PROJECT.md`, `.planning/STATE.md`, Phase 26 read-only baseline supplied by orchestrator]

Phase 10 proved isolated accounting and History. Phase 20 proved catalog action and financial identity behavior using admitted fixtures. Phase 21 obtained an ORCL range and a separate known ID, and obtained normal EOF for an all-US 30-second replay containing no frames. Reported limits were 200 for REST and 20 for replay in that measurement. The owner attested to expanded Alpaca scope on November 25. These are dated receipts. Phase 26 needs two classifiable real dividend events under current authority and measured bounded refresh of the affected cohort. [VERIFIED: `10-VERIFICATION.md`, `20-VERIFICATION.md`, `21-LIVE-QUALIFICATION.md`]

**Primary recommendation** — Keep the existing event, coverage and ownership tables. Plan an independent posting gate first, then qualify the wire-to-revision mapping for both stock paths, make renewal and refresh completion inspectable and retryable, and expose launch-filtered, current eligibility for Phase 27. [Recommendation grounded in `backend/app/tasks/scheduler.py`, `backend/app/tasks/stock_actions.py`, `backend/app/services/corporate_actions.py` and `26-CONTEXT.md`]

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Responsibility and evidence |
|---|---|---|---|
| Personal access and approved collection scope | Operator and migrator | Scheduler | Keep renewals bound to the exact account, server, field purposes and expiry. The scheduler evaluates the personal allowlist and current committed rights. [VERIFIED: `deploy/STOCK-DATA-ADMISSION.md`, `backend/app/services/access_list.py`, `backend/app/tasks/scheduler.py`] |
| REST discovery, known IDs and bounded replay | Dedicated scheduler | Alpaca Market Data, quota Redis | Reuse the bounded adapter and shared attempt reserve, and distinguish validated empty completion from incomplete work. [VERIFIED: `backend/app/services/alpaca_actions.py`, `backend/app/tasks/{stock_actions,stock_scheduler}.py`] |
| Identity, revisions and progress | PostgreSQL | Action persistence service | Retain stable issue and event identity, immutable observations, current revision, proof epoch and resume state. [VERIFIED: `backend/app/models/{corporate_action,stock_catalog_finance}.py`] |
| Launch policy and eligible quantity | Scheduler/domain services | PostgreSQL | Compare the verified payable date with a fixed release date and reconstruct ownership with the admitted exchange cutoff and applied split epochs. [VERIFIED: `26-CONTEXT.md`, `backend/app/services/{corporate_actions,stock_ownership}.py`] |
| Operational status | Private operator command and existing scheduler logs | PostgreSQL | Combine latest completed source frontier and effective deadlines with sanitized run outcomes. Keep payable facts and personal identifiers in private custody. [Recommendation grounded in `deploy/STOCK-DATA-ADMISSION.md`, `backend/app/models/{stock,corporate_action,stock_catalog_finance}.py`] |

<phase_requirements>

## Phase Requirements

| ID | Description | Research support |
|---|---|---|
| DIV-06 | Eligible portfolios can receive ordinary USD cash dividends from verified corporate-action announcements for featured stocks and supported US catalog listings. Processing retains the stable instrument and event identity, rate, dates, source and latest revision, with live qualification for a featured stock and a catalog stock. | Bind normalized Alpaca facts to both retained instrument paths and qualify one verified live ordinary USD event for each. |
| DIV-07 | The service detects impending source expiry and stalled corporate-action updates. It refreshes coverage within current authorized scope and quota, resumes from saved progress after interruptions, and withholds new credits when evidence is stale, incomplete or contradictory. Operators can distinguish a quiet period from a stalled source. | Reuse the durable phase markers and authority checks, add failure and quiet-window observations, and rehearse reviewed renewal before expiry. |
| DIV-08 | Dividends are eligible for launch if their verified payable date is on or after the configured production launch date in America/New_York. The date survives restart. Verified historical ownership and processed splits determine quantity at the event cutoff, even for pre-launch purchases and positions sold after the cutoff. Purchases on or after the cutoff earn no shares for that payment. | Reuse immutable ownership movements and split epochs under the verified ex-date cutoff, and apply an explicit payable-date filter without posting. |

[VERIFIED: `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md`, `26-CONTEXT.md`]

</phase_requirements>

## Project Constraints (from AGENTS.md)

- Read and follow `CLAUDE.md` in full, the active project, requirements, roadmap and state, and the relevant phase records. Use GSD and `.codex/GSD-ADAPTER.md` from the repo root. Preserve shared `.planning` history and the research, plan, verification and review gates. Preserve the existing permission rules around branch merges, pushes and release operations. [VERIFIED: `AGENTS.md`, `CLAUDE.md`, `.codex/GSD-ADAPTER.md`]
- Use the smallest runnable backend change and the existing scheduler. Use Decimal, aware UTC, bound SQL, existing DB transactions and lock order, restricted roles, and the isolated real PostgreSQL and Redis suite with HTTP mocks. Supply exact, proportionate regressions and retain required CI and financial coverage. Keep migrations immutable and create a reviewed successor if a schema or SQL authority change is needed. [VERIFIED: `CLAUDE.md`, `.github/workflows/ci.yml`]
- Keep reviews defensive, observations sanitized and tests isolated. Apply repository frontend guidance if the scope eventually touches the UI. Phase 26 is a backend and operator phase. Keep Claude configuration intact during tool maintenance and preserve the project’s delegation rules. [VERIFIED: `AGENTS.md`, `26-CONTEXT.md`]

## Standard Stack

| Use | Existing stack |
|---|---|
| Source client | Python 3.14 and locked `httpx` 0.28.1. Use the existing fixed-host, TLS client and exact Decimal decoder. [VERIFIED: `backend/pyproject.toml`, `backend/uv.lock`, `backend/app/services/alpaca_actions.py`] |
| Policy and time | Locked `pydantic-settings` 2.16.1, Pydantic 2.14.1, `date`, `datetime`, `ZoneInfo` and the existing admitted session builder. [VERIFIED: `backend/uv.lock`, `backend/app/core/config.py`, `backend/app/services/stock_sessions.py`] |
| Durable storage and quotas | PostgreSQL and locked SQLAlchemy 2.0.55 with `asyncpg` 0.32.0. Redis client 8.1.0 for leases and the shared request budget. [VERIFIED: `backend/uv.lock`, `docker-compose.test.yml`, `backend/app/tasks/stock_scheduler.py`] |
| Validation | Pytest 9.1.1, pytest-asyncio 1.4.1 and respx 0.23.1 in the locked backend environment. [VERIFIED: `backend/uv.lock`, `backend/tests/conftest.py`] |

Use `uv sync --locked` for the established backend toolchain. This approach requires no new package installation beyond existing locked dependencies. [VERIFIED: `CLAUDE.md`, `backend/uv.lock`]

## Architecture Patterns

```mermaid
flowchart LR
  A[Reviewed private admission and current listing] --> B{Personal access and effective authority current?}
  B -- No --> H[Withhold eligibility and report reason]
  B -- Yes --> C[Alpaca REST pages, known IDs, and finite US replay]
  C --> D{Complete validated coverage for exact scope?}
  D -- Partial --> E[PostgreSQL observations and resume state]
  E --> C
  D -- Yes --> F[Current revision and scoped coverage in PostgreSQL]
  F --> G{Verified terms, cutoff and launch policy?}
  G -- No --> H
  G -- Yes --> J[Ownership journal and processed splits]
  J --> K[Versioned eligibility for Phase 27]
```

[VERIFIED: `backend/app/tasks/stock_actions.py`, `backend/app/services/{corporate_actions,stock_ownership}.py`, `26-CONTEXT.md`]

### 1. Prove the source contract for both instrument paths

- Use `GET /v1/corporate-actions` for inclusive `process_date` discovery and `ids` requests separately. Bind a page token to its original symbols, query, inclusive segment and scope. Use `data_quality=all` in the admitted collector so incomplete rows can be recognized and held. Even the default `complete` view can contain incomplete processed events. Alpaca explicitly disclaims creation timeliness. A complete response proves that the requested traversal finished. It leaves future or delayed provider announcements possible. [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1]
- The market-data SSE endpoint is a separate `v1beta1` capability. It documents insert, update and delete emissions with per-emission ULIDs, inclusive replay by time or ID and a past terminal bound. US filtering applies to the envelope region and the published request parameters offer region and type filters. Use the current finite `region=us` replay only with all-US ingress explicitly admitted. Retain observations only for mapped, reviewed targets. A timestamp-bounded replay needs a normal terminal close and complete frames. An ID-bounded replay needs its expected terminal emission. Deduplicate the inclusive overlap by mutation ULID and keep the corporate-action UUID as the provider event ID. The public reference supplies no confirmed retention depth for Birja or assurance that a fresh credentials check will pass. [CITED: https://docs.alpaca.markets/us/reference/subscribetocorporateactionseventssse] [VERIFIED: `backend/app/services/alpaca_actions.py`, `backend/app/services/stock_admission.py`]
- The public cash-dividend schema declares corporate-action UUID, symbol, CUSIP, rate, process date, ex-date and `foreign` and `special` flags. Record date, payable date, due-bill dates and currency need observation-level validation. Empty currency can be ambiguous. The documented cash-dividend `sub_type` enumerates `interest` and `return_of_capital`. It does not specify a literal ordinary marker or an explicit no-due-bills boolean. The current classifier requires verified identity and dates, explicit ordinary USD terms, both negative flags, verified absence of due bills, and a positive rate with `ex_date <= record_date <= payable_date`. Keep unknown values pending verification. Use currently authorized source semantics and, where needed to disambiguate exact events, corroboration from the issuer or listing exchange for the distribution, currency and dates. Bind the verification reference and selected normalized/evidence fields into existing typed facts or the revision JSON and approved field purposes. A generic cash-dividend group or fixture-style `ordinary`/`due_bills:false` fields alone cannot establish what the real wire returns. [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1] [VERIFIED: `backend/app/services/{alpaca_actions,corporate_action_rules}.py`]
- The featured path has a concrete wiring gap. `_normalize` only computes the verified calendar cutoff for catalog authorities. It only accepts literal `ordinary` and the explicit `due_bills` fallback in the catalog branch. Current featured network observations therefore cannot establish `supported_dividend` through this path. Supply the verified featured mapping and current calendar to the shared bounded normalization/verification path. Make source interpretation explicit and test real-contract-shaped reviewed fixtures for both paths, including cases with limited terms. Keep the existing featured 20-symbol admission policy intact. [VERIFIED: `backend/app/services/alpaca_actions.py`, `backend/app/tasks/stock_actions.py`, `backend/app/services/corporate_action_rules.py`]
- Bind featured events to `coin_id`, the current admitted provider asset, symbol and exchange. Bind catalog events to the permanent `coin_id`/catalog issue plus the exact listing, provider asset, current admission and approved former symbol/dated window. Check positive evidence for instrument identity, including source identifiers such as reviewed CUSIP/ISIN if needed to resolve reuse or ambiguity. Retain the stable local event and `(provider, product, provider_event_id)` relationship. Hold conflicting IDs/aliases and known-ID absences for the affected instrument. Preserve the existing immutable event history and the replay rule preventing an old emission from rewinding a newer revision. [VERIFIED: `backend/app/services/{stock_catalog_actions,corporate_actions,stock_quote_rules}.py`, `backend/app/models/{corporate_action,stock_catalog_finance}.py`] [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1]
- On reviewed admission renewal, re-observe unchanged ordinary USD economics under current exact issue, listing/provider, terms and verified cutoff. Keep the original revision, the exact revision list used by any existing resolution, entitlement and accounting anchors. Bind the fresh immutable observation and generation to the fully completed collector scope and retain strict split and hold semantics. A newer uncertainty still reopens the existing hold. The Phase 26 eligibility boundary may validate this observation proof, while the retained cash SQL requires the revision generation and exact catalog term admission. In Phase 27 an immutable authoritative successor is required before activating observation-only rollover for cash, with featured/catalog parity, restricted-role and exact recovery proof. [VERIFIED: `backend/app/services/corporate_actions.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`, `backend/alembic/sql/0026_stock_catalog_execution.sql`]

### 2. Recover bounded coverage and make renewal visible

- Keep the payout loop off independently of corporate-action ingestion. `scheduler.amain` currently adds both loops under `stock_actions_enabled` and runs both under the same personal-stock check. `run_dividend_cycle` can already reach the restricted cash procedure. Use safe default-off posting control at job dispatch and the worker entry point, or run the real source path in an isolated action-only qualification environment with payout disabled. Reuse scoped gates and transactions. `apply_due_actions` still governs the established split behavior. In an observation-only qualification, use an isolated target and assert no payment, correction or cash changes. [VERIFIED: `backend/app/tasks/{scheduler,stock_actions,dividends}.py`, `backend/app/services/{corporate_actions,dividends}.py`]
- Keep discovery, known-ID rechecks and replay in the dedicated scheduler. The existing PostgreSQL state records target, segment, token, replay frontier, epoch and proof key. Persist observations and their accepted progress together, re-read authority after I/O and before publication, and mark coverage current only when every required stage is complete within its scope. Bind continuation to account/server, stable instrument cohort, query/window and relevant authority. If a continuation is rejected or no longer matches, restart the affected segment from its durable proven boundary and use immutable deduplication. Retain the original journal origin across renewal/restart. Revalidate under new grants, listing versions or calendar generation before extending fresh proof. A successful empty window can advance coverage. A timeout, exhaustion, revoked scope, disputed identity, or missing event keeps the affected interval unproved. [VERIFIED: `backend/app/tasks/stock_actions.py`, `backend/app/services/{alpaca_actions,stock_catalog_actions,corporate_actions}.py`]
- Keep `checked_at`, last completed `covered_until`, and effective `valid_until` separate from the most recent attempt or partial observation. Report expiring/current grant, quiet completed window, progressing reconciliation, stalled/expired coverage and stable refusal reasons using source counts, elapsed window, attempts, admissions and effective deadlines. A changing `observed_at` during partial catalog work and the scheduler's generic liveness heartbeat cannot prove coverage. Expose status when no eligible scheduler work is dispatched. A small private status command and structured outcomes from the existing scheduler can use current scope and state tables. [VERIFIED: `backend/app/tasks/{scheduler,stock_actions}.py`, `backend/app/models/{corporate_action,stock_catalog_finance}.py`]
- Refresh data under active consent and quota separately from changing admission. For reviewed renewals reuse featured packet validation/generation, catalog import or enrollment review/apply, and the calendar's `stock_calendar_renew inspect`, `review`, `apply` workflow with predecessor/packet checks. Keep admin credentials outside the scheduler. Check upcoming expiry of featured action/reference/calendar and exact catalog grants, listing/generation/alias prerequisites and verified calendar. Recover the first failed renewal only from the actual service's sanitized status, unit inputs and logs when authorized. The checked-in `deploy/systemd` records only the backup timer/service. Rehearse a repeatable schedule ahead of expiry, failure visibility and bounded retries with no unauthorized rollover. A schedule can reapply valid reviewed evidence only within its provenance and expiry. Preserve the existing access fail-closed behavior when a review lapses. [VERIFIED: `deploy/STOCK-DATA-ADMISSION.md`, `deploy/RUNBOOK.md`, `deploy/systemd`, `backend/app/tasks/{stock_calendar_renew,stock_catalog_import,stock_catalog_enroll}.py`]
- Use `ActionBudget` and the shared account-attempt reserve. Respect the lower current admitted, configured and observed rate limits and reset controls. Count every request attempt, including failed attempts. Avoid scanning every supported listing each minute. Use the existing bounded cohort with selected subjects, active holdings and historical owners who have sold. Prioritize remaining in-progress work and applicable financial obligations, and verify quota fairness when featured and catalog both run. Exercise repeated scheduled cycles because calendar/generation changes can invalidate policy keys. Test a stalled known-ID segment and document safe bounded recovery for oversized/over-aged windows. The code currently has a hard `1000` known-ID maximum and fails closed at the cap. A quota or horizon beyond the supported bound is a measured capacity issue, handled with a bounded retained keyset or a narrower verified scope if encountered. [VERIFIED: `backend/app/tasks/{stock_actions,stock_scheduler}.py`, `backend/app/services/{stock_catalog_actions,alpaca_actions}.py`] [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1]

### 3. Reuse the journal and separate anticipated eligibility from verification

- Treat the verified ex-date as the trade eligibility boundary. SEC Investor.gov describes buying before the ex-date as qualifying and buying on or after it as ineligible. FINRA's ordinary rule uses the record date for a business day when timely information is available and has exceptions for non-delivery days, large distributions and late information. Keep the announced ex-date and an independently admitted exchange session. Birja's regular-session-only model uses the exclusive regular-session open of that ex-date, with the exact UTC instant derived from the verified NYSE/Nasdaq calendar. Do not infer the ex-date from a fixed record-date offset, process date or payable date. [CITED: https://www.investor.gov/introduction-investing/investing-basics/glossary/ex-dividend-dates-when-are-you-entitled-stock-and] [CITED: https://www.finra.org/rules-guidance/rulebooks/finra-rules/11140] [CITED: https://www.nyse.com/trade/hours-calendars] [CITED: https://www.nasdaq.com/market-activity/stock-market-holiday-schedule] [VERIFIED: `backend/app/services/{corporate_action_rules,stock_ownership}.py`]
- Store a strict ISO `YYYY-MM-DD` launch value in release-controlled scheduler configuration and pass the same fixed New York civil date through container restarts. An absent value leaves launch eligibility disabled. Hold missing or contradictory payable dates. Compare `payable_date >= launch_date` inclusively and keep any due-today test separate for Phase 27. Leave the existing UTC coverage start and journal origin independent of launch. A dividend can pass this filter with an earlier ex-date. Preserve valid historical evidence and previously persisted immutable snapshots. [Recommendation grounded in `26-CONTEXT.md`, `backend/app/core/config.py`, `backend/app/tasks/dividends.py`]
- Apply the launch filter when preparing the payable candidate handoff. Keep the underlying entitlement derivation available for verified pre-launch events. Current featured and catalog fill authority checks use the existence of an entitlement for an action whose cutoff passed, with a specific exception for a proven never-owner. Skipping those historical snapshots at ingestion can leave an existing owner's later trade blocked. Verify launch-excluded events have no payable authorization and preserve the existing resolved-action trading decision. [VERIFIED: `backend/alembic/sql/{0024_stock_halt_snapshot,0026_stock_catalog_execution}.sql`, `backend/tests/test_portfolio_dividend_first_buy.py`]
- `derive_dividend_entitlements` discovers active portfolios from retained movements, prior snapshots and holdings. It validates the instrument and owner roots and reconstructs quantity from movements at `economic_at < cutoff` plus supported same-boundary split handling. A sold-out active portfolio may qualify. Purchase at or after cutoff contributes zero. Keep pre-launch movements, split applications and prior revisions. Use only a compatible, processed unit epoch. Hold unresolved splits, missing baselines, invalid future or unavailable sessions and ambiguous same-boundary order. Check that the coverage **starts** before cutoff and extends through it. The existing calendar review allows at most 45 days of lookback at review. If a launch or overdue candidate falls outside available verified historical calendar or replay evidence, report the gap. Do not move the launch bound or infer historical authority. [VERIFIED: `backend/app/services/{corporate_actions,stock_ownership,stock_sessions}.py`, `deploy/STOCK-DATA-ADMISSION.md`, `backend/alembic/sql/0026_stock_catalog_actions.sql`]
- A verified upcoming announcement is still awaiting a historical eligibility decision until the cutoff passes and conclusive coverage and journal evidence exist. The existing `latest_verified_entitlements` selects active-root latest snapshots matching the current revision. It does not itself revalidate freshness, launch policy, admission or coverage. Have the Phase 26 handoff distinguish forecast/held/launch-excluded candidates from current verified eligibility, with event ID, revision, effective scope, cutoff/rule, portfolio identity, unit epoch, movement watermark and fingerprint. Use authorized current state when issuing that handoff and require the Phase 27 payment boundary to recheck the same inputs after waits. Its SQL already checks New York due date and several current authority predicates. It currently has no launch lower bound. If Phase 27 changes SQL authority, use an immutable successor migration and the affected recovery tests. [VERIFIED: `backend/app/services/corporate_actions.py`, `backend/app/tasks/dividends.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`, `26-CONTEXT.md`]

### Component responsibilities

| Existing file or table | Phase 26 planning target |
|---|---|
| `backend/app/services/alpaca_actions.py`, `corporate_action_rules.py` | Reuse bounded REST and replay. Feed both paths exact instrument, economic terms and calendar proof. Retain only admitted fields. |
| `backend/app/tasks/stock_actions.py`, `backend/app/services/stock_catalog_actions.py`, `stock_admission.py` | Retain cohort authority, progress and current coverage. Surface its completion and renewal outcomes. |
| `backend/app/core/config.py`, `.env.example`, `docker-compose.yml`, `docker-compose.prod.yml`, `backend/app/tasks/{scheduler,dividends}.py` | Define the fixed launch value and source/payment isolation. Trace all scheduler entry points and config reconstruction on restart. |
| `backend/app/services/{corporate_actions,stock_ownership}.py`, `stock_action_events`, `stock_action_revisions`, `stock_action_observations`, `stock_action_state`, `stock_catalog_action_coverage`, `stock_dividend_entitlements` | Keep all durable identity/revision/journal facts and existing state/staged continuation. Use existing reason and coverage fields plus private logs/operator output for observability. |
| `deploy/STOCK-DATA-ADMISSION.md` and existing reviewed import/renewal tools | Make recurring pre-expiry inspection, authorized renewal, bounded resume and sanitized receipt reproducible. |

The recommended Phase 26 plan adds no table, schema migration or new worker service. Existing revision JSON and durable state can carry scoped evidence and progress. Validate that evidence representation and existing grants suffice before spending a migration. Keep legacy `0026` authority bytes and previously posted money/history intact. [Recommendation grounded in `backend/app/models/{corporate_action,stock_catalog_finance}.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`, `CLAUDE.md`]

## Don't Hand-Roll

| Problem | Reuse |
|---|---|
| Daily windows, reconnect and dedup | `fetch_action_snapshot`, `recheck_action_ids`, `replay_action_mutations`, `ActionBudget` and existing PostgreSQL staged continuation. [VERIFIED: `backend/app/services/alpaca_actions.py`, `backend/app/tasks/stock_actions.py`] |
| Exchange time, penny arithmetic and ownership | `build_sessions`, `dividend_cutoff`, `reconstruct_stock_quantity` and the existing Phase 27 accounting kernel. [VERIFIED: `backend/app/services/{stock_sessions,corporate_action_rules,stock_ownership,dividends}.py`] |
| Renewal and published scope | Migrator packet and digest/generation guards, existing calendar scopes and catalog-owned binding. [VERIFIED: `deploy/STOCK-DATA-ADMISSION.md`] |

## Common Pitfalls

| Pitfall | Verification that should catch it |
|---|---|
| Treat 200/empty replay, parser fixture or connection as complete economic evidence | Require one real source event per stock path with corroborated terms. Test missing values, finite replay terminal, and zero observations on a legitimately complete quiet window. [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1] [VERIFIED: `backend/tests/{test_alpaca_actions,test_stock_action_monitoring}.py`] |
| Scope-wide reset on every renewal or rebuilding eligibility from current balances | Restart partial segments under the unchanged policy and explicitly rehearse changed grant/calendar/listing, safe re-observation, preserved journal origin and sold inventory. [VERIFIED: `backend/app/tasks/stock_actions.py`, `backend/app/services/{corporate_actions,stock_ownership}.py`] |
| Requalifying source silently triggers credits | Prove effective posting-disabled configuration at the scheduler and worker entry points. Assert no changes to payment rows, corrections, History and cash in the isolated end-to-end Phase 26 scenario. [VERIFIED: `backend/app/tasks/{scheduler,dividends}.py`, `26-CONTEXT.md`] |
| Turning a currently clean scan into proof about missing historical coverage | Keep authority expiry, completed frontier and observations distinct, and fail closed for a cutoff outside the proven interval. [VERIFIED: `backend/app/tasks/stock_actions.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`] |

## Code Examples

The proposed date predicate takes an already validated provider/issuer civil date. A missing fixed date leaves the payment handoff disabled. `verified_payable_date` represents a verified event fact only after the eligibility service checks scope and lineage. [Recommendation grounded in `26-CONTEXT.md`, `backend/app/tasks/dividends.py`]

```python
if launch_date is None or verified_payable_date is None:
    return False
return verified_payable_date >= launch_date
```

Use the existing durable historical quantity API inside the instrument's transaction after verifying launch and coverage. [VERIFIED: `backend/app/services/{corporate_actions,stock_ownership}.py`]

```python
snapshot = await reconstruct_stock_quantity(db, root.id, event.coin_id, cutoff, units)
```

## State of the Art

- Alpaca deprecated the older market-data announcements API in October 2024 in favor of the structured `v1` REST resource. Its backward-compatibility statement concerns the REST API interface. The independently documented data replay `v1beta1` and its granted rights still need qualification. Keep Birja's existing REST and finite replay, with dated evidence for actual ingress and coverage. [CITED: https://docs.alpaca.markets/us/v1.1/changelog/deprecate-the-old-announcements-endpoint] [CITED: https://docs.alpaca.markets/us/reference/subscribetocorporateactionseventssse]

## Assumptions Log

No unverified provider behavior is required for implementation defaults. The provider terms, evidence completeness and host observations listed below remain validation gaps. The chosen design keeps affected candidates held while these facts are unresolved.

## Planning decisions

- Plans 26-01 and 26-05 separate posting at both entry points and use the fixed New York civil payable-date bound only for launch handoff. Phase 27 supplies the production date and revalidates the candidate at the restricted cash boundary.
- Plan 26-02 uses bounded typed corroboration under the existing reviewed admissions and immutable event lineage. The existing private operator and restricted SQL reconciliation apply to a supported prospective correction after a hold. Later or insufficient evidence remains held with prior facts intact. Plan 26-05 rechecks that historical disposition before eligibility.
- Plan 26-03 uses a frozen known-ID membership digest, deterministic bounded chunks, durable accepted-page witnesses and exact continuation. It withholds proof until the entire fixed set is exhausted. A complete terminal replay witness can carry across same-target REST-only cycles under the exact unchanged scope. Qualification invokes the action collector directly after a zero-HTTP feasibility check and includes its separately authorized terminal replay proof within the 24 total, four replay and eight-per-cycle caps.
- Plan 26-04 uses the exact catalog `stock_catalog_import admit` path for corroborated scope so fresh reviewed per-event proof survives replacement. It rehearses calendar review/apply, unchanged re-observation and repeatable read-only warnings before expiry.
- Plan 26-06 verifies the current independently authorized REST and replay capabilities and requires a real ordinary USD event for each path. The catalog event must be retained after its actual journal origin, or qualify under a genuinely retained, currently authorized prior binding and journal evidence. A disposable store and source-only entry point bound the run.

## Pending live evidence

The explicit Plan 26-06 checkpoint records current account/server, admitted field purposes, exact target identities, effective expiry, quota and replay access. It also records two actual corroborated ordinary USD events, complete bounded coverage and the diagnosed cause of the one-off renewal failure from authorized sanitized evidence. Prior Phase 21 measurements and the December 4 read-only host observation are dated inputs. Availability and the exact missing prerequisite remain pending until checked. [Phase 21 live qualification](../21-verify-release-and-activate-stock-trading/21-LIVE-QUALIFICATION.md) · [Current admission runbook](../../../deploy/STOCK-DATA-ADMISSION.md)

## Environment Availability

| Dependency | Observation in this worktree | Planning consequence |
|---|---|---|
| Python and uv | uv 0.13.5 available, system Python 3.12.3, preinstalled managed CPython 3.14.9 verified by path. Default uv cache path is read-only in this session. [VERIFIED: local CLI probes] | Use the installed 3.14 runtime, a writable project-local/environment-specific cache when needed, and `uv sync --locked`. |
| Docker Compose, PostgreSQL and Redis | Docker CLI 29.2.1 / Compose v5.0.0 available. Docker daemon socket permission denied in this researcher session. The required stack was inspected only. [VERIFIED: `docker --version`, `docker compose version`, `docker info`, `docker-compose.test.yml`] | Run real isolated tests with a working Docker test environment or equivalent hosted CI. A DB substitute cannot supply financial evidence. |
| Alpaca and reviewed private grants | Public docs reviewed. No real API call, private credentials inspection or production access used. [VERIFIED: research scope and Phase 26 dispatch] | Credentialed ingestion and live evidence stay conditional on current rights and an authorized qualification environment. |

## Validation Architecture

Use the existing isolated Compose stack on loopback `55432` for PostgreSQL and `56379` for Redis, with `ENV=test` and `backend/tests/guard.py` enforcement through `conftest.py`. Use existing fixtures, the actual Alembic head and restricted-role checks. Run HTTP mocks against the adapter. The commands below are planning checks and were not executed as part of this research. [VERIFIED: `docker-compose.test.yml`, `backend/pyproject.toml`, `backend/tests/{conftest,guard}.py`, `.github/workflows/ci.yml`]

```bash
docker compose -f docker-compose.test.yml up -d --wait
cd backend
uv sync --locked
uv run pytest -q tests/test_alpaca_actions.py tests/test_corporate_action_rules.py
uv run pytest -q tests/test_stock_action_monitoring.py tests/test_stock_admission.py tests/test_stock_sessions.py
uv run pytest -q tests/test_corporate_actions.py tests/test_stock_ownership.py tests/test_stock_catalog_financial_actions.py
uv run pytest -q tests/test_stock_catalog_sql_actions.py tests/test_portfolio_dividend_authority.py tests/test_dividend_waits.py tests/test_dividend_scheduler.py
uv run pytest -q tests/test_config_scheduler.py tests/test_scheduler.py
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest --cov=app --cov-branch --cov-fail-under=80
```

From repo root after the isolated run, stop and remove only the owned test stack with `docker compose -f docker-compose.test.yml down -v`. For the full backend CI gate, also run the exact critical-module coverage command in `.github/workflows/ci.yml` with its 100% threshold. Use file or node selectors per task, run the affected slice after related tasks, and use required CI at release/integration. [VERIFIED: `CLAUDE.md`, `.github/workflows/ci.yml`]

| Req | Existing test anchors | Add specific regression |
|---|---|---|
| DIV-06 | `test_alpaca_actions.py`, `test_corporate_action_rules.py`, `test_stock_action_monitoring.py::test_catalog_action_parser_verifies_explicit_dates_and_keeps_missing_terms_held`, `test_corporate_actions.py::test_ingest_source_identity_cannot_cross_instruments`, `test_stock_catalog_financial_actions.py` | Route reviewed wire-shaped ordinary USD cases through the real featured and catalog collectors into Postgres revisions and matching current entitlement handoff. Assert stable issue/event identity and exact Decimal/date/field evidence. Exercise partial and ambiguous terms, empty currency, wrong issue, explicit delete versus missing known ID, repeated/reordered mutation and renewal with otherwise equal terms. |
| DIV-07 | `test_stock_action_monitoring.py::test_eight_attempt_rest_bound_resumes_token_after_process_restart`, `::test_catalog_action_window_resumes_exact_page_and_proves_coverage`, `::test_catalog_renewed_review_rechecks_retained_event_id`, `::test_catalog_action_quota_is_bounded_without_starving_legacy_scope`, `test_stock_sessions.py` | Use isolated Postgres/Redis and HTTP stubs to show empty yet fully completed coverage versus failed, partial or timed-out windows, stable progress across process/worker restart, interruption during replay and token rejection recovery, impending effective expiry, changed admission before publication and independent monitored scopes. Rehearse the operator renewal schedule/status and first failure recovery using disposable state, plus post-renewal proof without rewriting the journal or widening scope. |
| DIV-08 | `test_stock_ownership.py::test_reconstruction_exclusive_cutoff`, `::test_reconstruction_sold_out_retains_past_entitlement`, `::test_reconstruction_split_units_and_immutable_replay`, `test_corporate_actions.py::test_entitlement_historical_quantity_and_idempotent_snapshot`, `::test_entitlement_verified_split_unit_order` | Run an isolated ingestion-to-eligibility case with payable date one day before, on and after a fixed New York launch date, through restart and a New York/UTC date boundary. Assert historical pre-launch buy, sale after cutoff, zero-at/after-cutoff buy, processed split units, stale/incomplete/ambiguous refusal, and closed or unrelated owner isolation. Confirm the pre-launch exclusion preserves the retained fact and resolved trading decision. |
| D-05 | `test_scheduler.py::test_independent_stock_loops`, `::test_personal_stock_loops_pause_when_another_address_is_listed`, `test_dividend_scheduler.py::test_disabled_cycle_never_opens_database` | Enable source collection, leave posting disabled, and supply a due, otherwise usable eligibility case. Assert a scheduler tick performs the action path and that both scheduler dispatch and worker refuse posting. Compare cash and payment/decision/History rows before and after. Keep existing accounting tests as Phase 27 regression anchors. |
| DIV-06/07 live | Phase 21 report gives a dated qualified predecessor and no fresh live Phase 26 result. | Use a separately authorized bounded private read against the existing scope, with a disposable database for writes and posting disabled. Evidence needs real action records for both paths. Never use a fixture payout as live evidence. |

Wave 0 can extend the existing files and fixtures. There is no new framework or shared fixture required by this research. Proposed tests target the gaps in the table. `test_portfolio_dividend_first_buy.py` is an additional focused regression if changing how an unresolved action affects the first stock order. [VERIFIED: `backend/tests`, `backend/tests/test_portfolio_dividend_first_buy.py`]

### Conditional live evidence

Under current reviewed scope, use one featured stock and one genuinely supported catalog issue, such as ORCL only if the binding and grants still apply. Use the lower authorized and measured limits. Capture the effective expiry and the bounded discovery/replay/recheck window, full completion or the exact cause of partial work, HTTP outcomes, quota observations and sanitized internal IDs. For each eligible source event require real retained provider/event and instrument linkage, exact USD rate, process/ex/record/payable dates, current revision and normalized classification with supporting evidence. The research accepts a recent historical ordinary event for source qualification where authorized. Production due ownership is not required for this source proof. Record the authenticated deployed ingestion and first real qualifying credit separately in Phase 27. If credentialed sources are currently unavailable, report the specific conditional live test as pending. [VERIFIED: `26-CONTEXT.md`, `.planning/ROADMAP.md`, `21-LIVE-QUALIFICATION.md`, `deploy/STOCK-DATA-ADMISSION.md`] [CITED: https://docs.alpaca.markets/us/reference/corporateactions-1]

## Security Domain

| ASVS 5.0 area | Applies | Phase control |
|---|---|---|
| V2 Validation and Business Logic / V4 API and Web Service | Yes | Fixed endpoint and authorized queries, bounded parsed fields, exact dates/Decimals, source/request limits and separate current eligibility and cash conditions. |
| V8 Authorization / V13 Configuration | Yes | Preserve personal owner collection, exact current scope, migrator-only reviewed renewal, scheduler-only provider secrets, safe default-off payment dispatch and portfolio boundary. |
| V9 Self-contained Tokens and V7 Session Management | Existing web path | No phase session change. Preserve normal owner/portfolio and allowlist guards. |
| V11 Cryptography / V12 Secure Communication / V14 Data Protection / V16 Security Logging | Existing controls apply | Preserve TLS, restricted-role grants, approved retention and backup scope, safe outcomes with no secrets, identifiers for end users or raw provider payloads in shared logs. |

[CITED: https://asvs.owasp.org/downloads/] [VERIFIED: `AGENTS.md`, `CLAUDE.md`, `deploy/STOCK-DATA-ADMISSION.md`, `backend/app/services/{access_list,alpaca_actions,corporate_actions}.py`, `backend/app/tasks/scheduler.py`]

| Threat pattern | Control |
|---|---|
| Unlinked ticker reuse or contradictory source data changes ownership (tampering) | Stable issue, approved aliases and source IDs, event revision lineage, action/journal locks, final authority validation and a hold on contradictions. |
| Stalled or incomplete source appears current (tampering/denial of service) | Record completed coverage separately, keep proof bounded by the earliest effective expiry, reserve attempts and resume the same durable work. |
| Source renewal activates the existing payment worker (elevation of privilege) | Independent posting control, isolated qualification and assertions that financial rows and cash are untouched. |

[VERIFIED: `backend/app/tasks/{stock_actions,dividends,scheduler}.py`, `backend/app/services/{corporate_actions,stock_catalog_actions}.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`]

## Sources

- [Alpaca Market Data corporate actions REST](https://docs.alpaca.markets/us/reference/corporateactions-1), [finite mutation replay](https://docs.alpaca.markets/us/reference/subscribetocorporateactionseventssse) and [REST migration changelog](https://docs.alpaca.markets/us/v1.1/changelog/deprecate-the-old-announcements-endpoint). Reviewed 2026-12-04. Context7 MCP and CLI were unavailable. Official references supplied the protocol evidence.
- [SEC Investor.gov ex-date treatment](https://www.investor.gov/introduction-investing/investing-basics/glossary/ex-dividend-dates-when-are-you-entitled-stock-and), [current FINRA 11140](https://www.finra.org/rules-guidance/rulebooks/finra-rules/11140), [NYSE sessions](https://www.nyse.com/trade/hours-calendars) and [Nasdaq sessions](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule). Reviewed 2026-12-04.
- [Phase 8 ownership and corporate actions](../08-corporate-action-safe-ownership/08-VERIFICATION.md), [Phase 9 source audit](../09-whole-share-trading-and-combined-portfolio/09-SOURCE-AUDIT.md), [Phase 10 isolated cash and History](../10-dividend-cash-and-event-history/10-VERIFICATION.md), [Phase 20 catalog verification](../20-trade-and-value-stocks-from-search/20-VERIFICATION.md), [Phase 21 live qualification](../21-verify-release-and-activate-stock-trading/21-LIVE-QUALIFICATION.md), [Current admission runbook](../../../deploy/STOCK-DATA-ADMISSION.md), and [milestone baseline](../../PROJECT.md#current-milestone-v16-live-stock-dividends).

## Metadata

- **Stack and existing contracts** HIGH. Source code, lockfile, tested paths and primary documentation were inspected.
- **Architecture and pitfalls** HIGH for existing behavior. MEDIUM for the smallest end-to-end requalification change until the exact private wire shape, repeatable renewal and measured latency are known.
- **Live coverage and renewal failure cause** Pending. Qualify against current scope immediately before credentialed execution. Public protocol findings reviewed 2026-12-04. Recheck before any later change to source integration.
