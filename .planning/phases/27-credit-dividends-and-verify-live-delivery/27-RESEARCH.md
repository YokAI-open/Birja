# Phase 27 — Credit dividends and verify live delivery research

**Researched** 2026-12-05 against local source `6650a47`

**Confidence** High for retained code and test entry points. Live availability
and the first real payable event require current operational evidence.

<user_constraints>

## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01:** Use the fixed production activation day in America/New_York as the
  inclusive earliest payable date. Use verified ownership and processed splits
  at the cutoff, including qualifying pre-launch purchases and sales after
  cutoff. Purchases at or after cutoff contribute zero shares.
- **D-02:** Credit exact rounded gross USD and record immutable History in one
  transaction. Resume eligible overdue work after a temporary interruption.
  Duplicates, concurrent scheduling, retry and restore preserve one credit.
- **D-03:** In the existing portfolio's private History, show the stock,
  cutoff, payable date, eligible shares, rate and credit. The selected
  portfolio's cash, total value and return reflect the amount once.
- **D-04:** Append verified corrections linked to the original. Hold uncertain
  corrections and unaffordable debits for reconciliation. Freeze closed
  portfolios and preserve each portfolio's independent ledger and History.
- **D-05:** Verify with isolated PostgreSQL, browser and restore checks and
  required release CI. Confirm current coverage and real event ingestion on
  the deployed version. Verify the first eligible due real credit when it
  occurs. Record it as pending if launch has no eligible due position.

### Deferred scope

Taxes, automatic reinvestment, payouts payable before launch, special or
noncash distributions, paid subscriptions and unrelated stock features.

</user_constraints>

## Summary

The current scheduler already dispatches a bounded dividend worker and the
restricted PostgreSQL routines already update cash with immutable payment or
correction rows. These rows drive the mixed History response. Phase 26 adds a
separate default-off posting switch and an eligibility projection before any
cash write. Its qualification receipt remains pending. [VERIFIED: `backend/app/tasks/{scheduler,dividends}.py`, `backend/alembic/sql/0026_stock_catalog_actions.sql`, Phase 26 candidate and live qualification]

Use a reviewed Alembic successor to connect the Phase 26 current observation,
verified ownership and a fixed protected production date to the existing
locked transaction. Preserve exact replay, ledger and History contracts. Put
the successor through the same-source recovery and hosted CI path, then use
collection with posting disabled to verify current production inputs before
activation. [Recommendation grounded in the affected entry points below.]

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Rationale |
|---|---|---|---|
| Current terms, grant and cohort proof | Backend action collector | PostgreSQL | Verify exact source terms and retain immutable observations and current coverage. |
| Due work and retry | Dedicated scheduler | PostgreSQL | Cycle through retained pages within existing budgets. PostgreSQL decides whether a candidate may write. |
| Launch policy, cash, correction and deduplication | PostgreSQL | Backend service | Derive the date and evidence from protected state and make the validation and economic effects atomic. |
| Private History and Portfolio | API | Browser | Scope against the owner and selected active portfolio, serialize exact amounts, and format existing detail fields. |
| Release, backup, restore and live observation | Retained ops / CI | PostgreSQL | Rehearse exact source, image, schema and recovery tooling together. Live outcomes use deployed evidence. |

## Project Constraints (from AGENTS.md)

- Follow `CLAUDE.md` for fixed-point money, migration immutability, retained
  role boundaries, test coverage, review and git flow.
- Continue the active GSD milestone and preserve Phase 26 evidence. Carry
  the current provider qualification into the delivery checkpoint.
- Use `frontend-design` and Birja's established design system for any
  needed interface changes. Extend existing History behavior in place.
- Use owned synthetic test stacks with HTTP-boundary fixtures and existing
  defensive tests. Keep private operational evidence out of committed files.
  [VERIFIED: session AGENTS.md, CLAUDE.md, GSD adapter and Phase 27 context]

<phase_requirements>

## Phase Requirements

| ID | Outcome | Established entry point |
|---|---|---|
| DIV-09 | Due credit atomic with immutable History, exact once and catch-up | `run_dividend_cycle` → `process_dividend` → restricted `apply_stock_dividend` |
| DIV-10 | Correct portfolio facts, cash and return | v2 `history.events`, event schemas, `HistoryEventDetails`, existing portfolio valuation |
| DIV-11 | Linked verified adjustments, held cases and frozen roots | Existing payment and decision tables, `record_stock_dividend_hold`, portfolio lifecycle |
| DIV-12 | Isolated end-to-end, PostgreSQL and verified restore, required CI | Dividend tests and existing browser and successor recovery runners |
| DIV-13 | Current production coverage, real event ingestion and first eligible credit | Scoped Phase 26 receipts, `stock_action_status`, retained deployment and read-only verification |

</phase_requirements>

## Standard Stack

Reuse Alembic 1.20.1, SQLAlchemy 2.0.55, FastAPI 0.162.0, asyncpg and the
existing pinned PostgreSQL and Redis images. The backend runs Python 3.14.
Use existing React, TanStack Query, pytest 9.1.1 and Playwright 1.64.1. No
dependency or provider changes are required by the identified implementation
path. [VERIFIED: `backend/uv.lock`, `backend/pyproject.toml`, `frontend/package.json`, `docker-compose.test.yml`, `deploy/tests/run-portfolio-validation.py`]

## Architecture Patterns

```mermaid
flowchart LR
  Source[Private action source] --> Collector[Bounded action collection]
  Collector --> Proof[Current scope, completed sweep and retained observations]
  Books[Ownership journal and entitlements] --> Proof
  Proof --> Worker[Due candidate worker]
  Launch[Protected launch date] --> SQL[Restricted locked cash transaction]
  Worker --> SQL
  SQL --> Ledger[Payment or linked correction with portfolio cash]
  SQL --> Hold[Refusal or explicit held decision]
  Ledger --> API[Owner-scoped History and Portfolio API]
  API --> Page[Existing History and Portfolio screens]
```

### Locked cash transition

1. `backend/alembic/versions/0028_portfolio_daily_values.py` is the current
   Alembic head. The existing dividend functions are defined in 0014,
   adapted for portfolio ownership in `0017_dividend_portfolio.sql` and
   replaced by `backend/alembic/sql/0026_stock_catalog_actions.sql`. Add
   successor `0029` after `0028`. Preserve the exact retained revision
   files. [VERIFIED: Alembic revision chain and functions]
2. `dividend_launch_eligibility` in `corporate_actions.py` derives the
   typed `DividendLaunchProof` and active-root snapshots. It verifies a
   completed coverage witness and economic revision, uses an advancing
   database clock, verifies historical quantities and then compares the
   proof again. Its launch predicate is the inclusive lower payable-date
   bound. Its output can still be before payable date. It locks all
   relevant roots for projection, so keep that read bounded and avoid
   nesting it inside the current transaction-owning `_invoke`. The SQL
   effect holds the relevant target root. [VERIFIED: `corporate_actions.py`, `dividends.py`]
3. Keep economic revision and current observation identities independent.
   `_revision_observation` binds event, source, revision, current admission
   generation and check time. Observation-only rollover also requires a
   later exact REST observation, no mutation and the completed known sweep
   identity. Validate the current reviewed terms, cutoff/calendar generation,
   policy and replay completion, instrument and listing IDs, source/account
   identity, observation and effective expiry. The current featured rights
   check matches the revision generation. The shared catalog context also
   matches the revision generation to current coverage. Introduce a
   dividend-specific successor path that proves rollover while preserving
   original revision, entitlement and history. Preserve the checks for
   splits, trade finalizers and operator resolution that share the existing
   catalog context. A bare current generation ID or an economic revision
   timestamp supplies insufficient evidence. [VERIFIED: `corporate_actions.py`, `0026_stock_catalog_actions.sql`, Phase 26 Plan 05 summary]
4. Preserve catalog scope lock ordering from `_action_gate` and
   `lock_catalog_action_scope`, then instrument transaction lock and active
   portfolio row lock. Read authority after waits. Re-read and compare its
   identity after immediate constraints with a fresh `clock_timestamp()`
   as the final business validation before commit. Bind the actual date to
   a protected, persistent value under the operator/migrator boundary. A
   singleton date installed via the guarded release path is a small option.
   Keep the Compose date and DB value equal at startup or refuse posting.
   The payable-date predicate is `launch_date <= payable_date` and
   `payable_date <= (clock_timestamp() AT TIME ZONE 'America/New_York')::date`.
   Use persisted proof rows and an independently checked scope at both SQL
   reads. A setting copied into the call may select an expected identity.
   Its acceptance depends on the protected records. [VERIFIED: `stock_catalog_actions.py`, `stock_catalog_actions.sql` under 0026, `dividends.py`] [CITED: https://www.postgresql.org/docs/18/transaction-iso.html] [CITED: https://www.postgresql.org/docs/18/functions-datetime.html]
5. Preserve one original per event and portfolio, exact revision and
   entitlement replay, half-even cent arithmetic, original lineage,
   cumulative applied amounts and `held_unaffordable` retry after funding.
   Maintain the restricted scheduler-only execution surfaces. Where the
   signature changes, retire the predecessor write grant on 0029 so every
   live posting invocation uses launch policy and fresh proof. Existing
   paid replay can return the immutable receipt with zero new cash. A hold
   is a separate no-cash decision for a paid anchor. Do not lose that path
   when a cancellation or ambiguity has no eligible replacement snapshot.
   [VERIFIED: `0026_stock_catalog_actions.sql`, `0017_dividend_portfolio.sql`, `test_dividend_scheduler.py`] [CITED: https://www.postgresql.org/docs/18/sql-createfunction.html]

### Worker and History reuse

- `run_dividend_cycle` has separate verified and existing-payment keysets,
  a 100-candidate cap, 40-second deadline and retry at wrap/restart. Keep
  progress positional and durable ledger state authoritative. Discovery
  should skip work before launch and before the NY payable date. A refusal
  advances bounded discovery and permits later re-evaluation after source
  recovery. Run through `amain` and the direct worker with the independent
  posting switch and existing personal-collection check. Replace the Phase
  26 unconditional production refusal only with a successor-compatible
  activation check. Test a malformed or mismatched date, disabled and
  collection-only settings, eventual due catch-up and required calendar
  coverage during renewed ingestion. [VERIFIED: `backend/app/core/config.py`, `backend/app/tasks/{scheduler,dividends}.py`, `docker-compose.prod.yml`]
- `backend/app/api/v2/history.py` checks the active owned route target;
  `services/event_history.py` serializes immutable fields through
  `schemas/event_history.py`. `frontend/src/components/HistoryEventDetails.tsx`
  already shows the cutoff, payable date, shares, rate and credited amount,
  and follows the original reference for corrections. Verify the existing
  `HistoryPage.tsx` grouping and active-target isolation. `portfolio.py`
  takes live cash from the selected account and passes it into valuation.
  Use the current complete-valuation rules for total and return and verify
  the exact persisted balance increase. Reuse the read path and styles.
  [VERIFIED: named files and `frontend/e2e/dividends-history.spec.ts`]

## Runtime State Inventory

| Category | Observed state and phase action |
|---|---|
| Stored data | Preserve immutable 0028 ownership, entitlements, original payments, corrections and daily values. Bind a new launch policy and current authority at 0029. Exact predecessor reads and archive restore need regression proof. |
| Live service configuration | The recorded `ad67c34` deployment couples action refresh to cash posting. Deploy the independent switch off before applying renewed action grants. Keep the existing private access constraint. |
| OS-registered state | A retained renewal job and backup/restore timers already exist. Verify compatible selected tooling and successful isolated recovery before relying on renewed scopes. A later successful restore did not diagnose the earlier failure. |
| Secrets and environment | Existing Compose settings map `STOCK_DIVIDEND_LAUNCH_DATE` and `STOCK_DIVIDEND_POSTING_ENABLED`. Set the fixed date at actual cutover and keep the provider configuration in private custody. |
| Build and release artifacts | `deploy-recovery-v9` payload 8 covers 0028. Keep its exact immutable archive/source profiles and introduce an exact reviewed successor profile for 0029. Bind backup, restore, deploy, schema preflight and CI to its own tested receipt. |

[VERIFIED: Phase 26 live/candidate receipts, Phase 24 recovery contract, `deploy/RUNBOOK.md`, `deploy/backup-snapshot.py`, Compose]

## Recovery and rollout findings

- `backend/app/db/portfolio_bootstrap.py` and `schema_contract.py` pin schema
  fingerprints and ACL by revision. Preserve 0028 for explicitly compatible
  consumers when advancing `CURRENT_PORTFOLIO_REVISION`. Retain the daily
  consumer on 0028 and the qualified successor. Update `deploy/backup-snapshot.py`,
  `backup-manifest.sql`, `verify-restore.py`, `recovery-bundle.sh`, `deploy.sh`,
  `deploy-entrypoint.sh`, `smoke-prod.sh` and `run-portfolio-validation.py`
  where their hardcoded source, schema, payload and readback manifests bind
  the changed contract. An accepted restore checks launch date, exact cash,
  original/correction rows, entitlement and proof data, sequences and a
  rerun with zero duplicate cash. [VERIFIED: named schema/ops files]
- Existing `--phase 24 --suite recovery-successor` stages are image
  transition, retained round trip, encrypted 0028 cold restore, restricted
  roles, upgraded TLS, fresh TLS and selected rollback. Phase 27 needs new
  `--phase 27` runner support for the successor. Qualify against the exact
  released 0028 origin selected from the current host and repository.
  Preserve the 0028 archival profile and maintain one archive through all
  successor stages. Authenticate its receipt with
  `--verify-successor-receipt` and the tested SHA. After first candidate
  writer start, retain the candidate ledger and recover using compatible
  tested source and its matching archive. [VERIFIED: runner, CI ops job, `deploy/RUNBOOK.md`]
- Finish isolated Phase 26 source qualification for both stock cohorts
  before activating posting. The December 5 record found an active paper
  account and expired actions/reference/catalog actions, a December 4
  NYSE mapping 404, Nasdaq and CAT matching December 4, and NYSE material
  labelled December 5. Treat live evidence as pending until a reproducible
  qualifying current receipt exists. Stage the new scheduler with posting
  off before applying reviewed renewal; validate deployed collection,
  retained source/event evidence, bounded refresh and catch-up. Check the
  exact CI-produced archive and restricted recovery before switch-on.
  [VERIFIED: `26-LIVE-QUALIFICATION.md`, `26-06-PLAN.md`, runbook]
- Observe through the private read-only operator path and existing scoped
  History on the deployed version. Compare one eligible due event's credit
  with retained quantity, rate, cash delta and matching History reference.
  Where no position qualifies, record the first-credit verification as
  pending and monitor the existing normal schedule. Synthetic funds and
  fixture events belong in disposable qualification. [VERIFIED: DIV-13,
  `backend/app/tasks/stock_action_status.py`, Phase 26 ops findings]

## Validation Architecture

Use the existing pinned test infrastructure. CLI presence was checked for
Docker 29.2.1, uv 0.13.5, Node 24.22.1 and npm 11.19.1. Actual stack and
production readiness require implementation-time preflight. Use an owned
disposable Docker/test environment with isolated service/socket identities,
including for tests that inspect Docker and apply role fixtures. The Phase
26 proof documents why unique database ports alone are insufficient.
[VERIFIED: local CLI versions and `26-CANDIDATE.md`]

| Requirement | Fast evidence | Integrated or release evidence |
|---|---|---|
| DIV-09 | `(cd backend && uv run --locked pytest -q tests/test_dividend_launch_eligibility.py tests/test_dividend_scheduler.py tests/test_dividend_payments.py)` | Extend the 0029 restricted PostgreSQL successor for post-wait expiry, exact once, overdue retries, immutable launch date and NY boundary. The separate `bash deploy/tests/test-db-operations.sh --dividend-sql` mode is a retained 0014 diagnostic. |
| DIV-10 | `(cd frontend && npm run test -- src/components/HistoryEventDetails.test.tsx src/pages/HistoryPage.test.tsx)` and backend `tests/test_event_history_api.py` | `python3 deploy/tests/run-stock-browser.py --suite dividends`, including complete portfolio value and return. |
| DIV-11 | `(cd backend && uv run --locked pytest -q tests/test_dividend_corrections.py tests/test_dividend_concurrency.py tests/test_dividend_waits.py tests/test_portfolio_dividend_authority.py)` | Restricted successive corrections, uncertain and unaffordable holds, funded retry, closed or unrelated portfolio and two-cohort fixtures. |
| DIV-12 | `python3 deploy/tests/run-portfolio-validation.py --phase 27 --suite recovery-successor --preflight` after adding successor support | Run the same command without `--preflight` and verify the receipt against the exact candidate. Required hosted CI verifies the full application and recovery. |
| DIV-13 | Inspect exact schema, effective switch, configured date, `python -m app.tasks.stock_action_status featured` and `python -m app.tasks.stock_action_status catalog --coin-id "$selected_coin_id"` under production read-only scope | Check both live cohort receipts, deployed ingestion and one matching cash/History event. Record first credit verification as pending when no position qualifies. |

### Wave 0 Gaps

- Extend existing restricted PostgreSQL fixtures to create the successor
  persistent launch binding and current approved evidence for both cohorts.
  Cover inclusive launch day, a date earlier than launch, New York day
  boundaries, expired/replaced evidence after waiting, and replay across
  observation-only renewal with existing anchors. Preserve the existing
  `--dividend-sql` 0014 route. The successor and current browser fixtures
  need realistic Phase 26 proof and the new protected posting path.
- Move current-head migration grants and assertion fixtures to 0029 while
  preserving intentional 0028 daily-value and archive lanes. The ordinary
  dev fresh/upgrade image check is an unconditional CI step and uses the
  current revision. [VERIFIED: backend/tests/test_migrations.py,
  backend/tests/test_portfolio_daily_schema.py, deploy/tests/test-dev-bootstrap.py,
  .github/workflows/ci.yml]
- Adapt `frontend/e2e/dividends-history.spec.ts` and
  `deploy/tests/dividend-execution-fixture.py` to process a real synthetic
  due event through the normal scheduler and link to selected portfolio
  ownership and value. Include late purchase, post-cutoff sale, an unrelated
  portfolio and closure/held cases. Extend the existing suite and fixtures.
- Add and verify the successor runner, current-source fixture and profile
  before authenticating a 0029 receipt. Keep 0028 scripts and profile
  verification available for existing archives. Assert normal deployment
  preflight refusals for incompatible images, dates and manifests in CI.
  Prove an accepted replay of selected saved work after posting-off
  restore, using fresh synthetic coverage and the archived launch date.
  Compare the saved receipt IDs and exact ledger counts and cash before
  and after the replay.

The isolated tests can prove behavior and deployment compatibility.
Availability of current private live inputs and the next eligible due
payment requires operational observation. [VERIFIED: available suites and
phase requirement DIV-13]

## Security Domain

| Boundary | Defensive acceptance |
|---|---|
| Scheduler → finance | Validate retained evidence and protected launch date inside PostgreSQL after locks. Restrict execution and grant no app or scheduler direct financial mutations. Keep function `search_path` fixed. |
| Ledger → History | Authorize selected portfolio and original reference on every request. Show exact immutable financial strings and keep private proof and secrets out of public evidence. |
| Production → restore | Verify same-source image, manifest, ACL and routing fingerprints. Use isolated restore and retain the current ledger across rollback. |

[VERIFIED: existing role, transaction and custody contracts] [CITED: https://www.postgresql.org/docs/18/sql-createfunction.html]

## Open evidence

- The earliest successful future activation date and first real qualifying
  due position depend on the verified release and source coverage. Use the
  actual New York date and preserve it across restarts and restore.
- Phase 26 recorded an earlier guarded restore failure with limited detail.
  Keep that evidence as recorded and use exact current compatible archive
  verification to qualify production delivery.
- Source interruptions can outlast the reviewed calendar, admission or
  journal window. Demonstrate catch-up once valid proof resumes. Retain a
  specific hold for historical cutoffs outside current verified evidence.
  [VERIFIED: Phase 26 status and current calendar/coverage validators]

## Sources

- [Phase 26 handoff and evidence](../26-restore-verified-dividend-coverage-and-eligibility/26-CANDIDATE.md)
- [Phase 26 live qualification](../26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)
- [Current restricted SQL](../../../backend/alembic/sql/0026_stock_catalog_actions.sql)
- [Launch eligibility and current scope](../../../backend/app/services/corporate_actions.py)
- [Existing private History detail component](../../../frontend/src/components/HistoryEventDetails.tsx)
- [Pinned successor recovery runner](../../../deploy/tests/run-portfolio-validation.py)
- [PostgreSQL 18 transaction isolation](https://www.postgresql.org/docs/18/transaction-iso.html)
- [PostgreSQL 18 clock and timezone functions](https://www.postgresql.org/docs/18/functions-datetime.html)
- [PostgreSQL 18 function security and grants](https://www.postgresql.org/docs/18/sql-createfunction.html)
