# Phase 34 — Reconcile metal holdings and History

**Researched** — 2026-12-10

**Domain** — owned portfolio valuation, forward-only daily records and mixed event History

**Confidence** — high for checked repository contracts, medium for the implementation proposal until migration and role proofs run.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01:** Use the Phase 33 qualified WorldSpotRate daily close as the single reference for Portfolio. Bind the latest permitted value to the original UTC date and credit. Require valuation scope, a current review and the original exclusive deadline. The grandfathered display of a dated reference alone does not make it an eligible valuation. A future admitted two-sided product would use its midpoint.
- **D-02:** Compute value and gain/loss from the selected book's exact ounces and retained basis through the existing Decimal portfolio math. Keep cash and known holding values visible when a mark is missing. Incomplete totals withhold dependent gain/loss and allocations. Price absence never clears a holding, creates a zero value or includes a fabricated chart point.
- **D-03:** Capture exact metal quantity, basis, eligible value, allocation and return in the owning strategy's next forward-only daily observation. Keep the existing UTC window and first-capture semantics. Preserve existing points and chart behavior without reconstructing earlier metal detail from later holdings or prices.
- **D-04:** Add Metals to the existing Holdings and History filters and allocation where relevant. Show fill identity, buy or sell, exact troy ounces, execution time and signed USD using the original receipt facts. Retain all existing event kinds, rank ordering, filter scope and cursor compatibility for earlier assets.
- **D-05:** Use the existing owner and active-portfolio authority for reads and deletion. Closure freezes the metal holding, observed values and fill evidence alongside the original cash ledger. Closed books cannot trade, capture or expose their former activity through ordinary user routes. A sibling strategy's holdings, cash and History remain independent.
- **D-06:** Preserve Birja's single portfolio selector, compact holdings, semantic History filters and existing daily chart. Give known values priority, show one concise missing-value reason, and use compact date, basis and source credit wherever the licensed price is rendered.

### Delegated decisions

- Choose the smallest additive storage contract that preserves typed exact daily
  metal points, old aggregate rows and checked operational roles.
- Extend the existing single-statement portfolio snapshot and mixed event seek
  as appropriate. Decide the precise appended cursor rank and version through
  research of the existing compatibility checks.
- Use proportional local verification. Reuse unchanged evidence and exercise
  affected edge cases on restricted PostgreSQL and the compiled browser suite.

### Deferred ideas (out of scope)

Dedicated metal charts, new price products, historical metal backfill, hosted
successor recovery and production enablement remain outside Phase 34. Preserve
the Phase 35 release checkpoint and its exact serving-data verification.

</user_constraints>

## Summary

Phase 33 supplies immutable licensed observations, scoped fills and stable role checks on schema `0032`. Its statement deliberately projects positive metal positions as unpriced, and its mixed History excludes metals. Existing daily rows store only aggregate value, completeness, starting cash and capture time. Adding the missing behavior needs read projections and one additive daily-data migration. [VERIFIED: 33-VERIFICATION.md, backend/app/services/{portfolio,event_history,portfolio_daily_values}.py and backend/app/models/portfolio_daily_value.py]

Use the existing financial snapshot and final authority fence to value each owned metal from an admitted daily close. Append typed metal detail atomically with the first daily parent, and join immutable fills into the existing History seek. Retain the checked predecessor paths and prove closure and permissions on the same candidate schema. This approach supports current statements and future daily detail while historical chart totals retain their existing meaning. [Recommendation based on 34-CONTEXT.md and cited baseline below]

## Architectural Responsibility Map

| Capability | Primary tier | Supporting tier | Reason |
| --- | --- | --- | --- |
| Authorized metal mark, completeness, value and return | Backend financial projection | PostgreSQL snapshot and authority data | The server already composes exact marks, cash, positions and retained authority before Decimal computation. |
| First-capture daily facts and frozen retention | PostgreSQL | Existing scheduler and private read API | Parent and child rows must commit together behind stable lifecycle and date rules. |
| Filtered mixed trade history | Backend API and PostgreSQL seek | Browser query parser and rows | The server applies scope before selection and hydration. The browser validates and displays the wire contract. |
| Existing Holdings, History and charts | Browser | Owned portfolio endpoints | Presentation uses the approved Design System, current selector and supplied values. |

[Recommendation based on backend/app/services/{portfolio,event_history,portfolio_daily_values,portfolios}.py and 34-UI-SPEC.md]

## Project Constraints (from AGENTS.md)

- Read `CLAUDE.md`, the shared GSD state and the actual Phase 33 implementation. Use the existing GSD workflow and narrow code scope with no new dependencies. Preserve project approvals for publication, merge and rollout. [VERIFIED: AGENTS.md, CLAUDE.md, .codex/GSD-ADAPTER.md and active project instructions]
- Use `frontend-design` for frontend work and Birja's `design-system/birja/MASTER.md`. Keep the existing portfolio and History screens. [VERIFIED: active AGENTS instructions and 34-UI-SPEC.md]
- Money uses Decimal and exact PostgreSQL numeric columns. Keep data immutable after closure. Use existing scoped authorization, targeted tests and safe local fixtures, plus unchanged required CI and release gates. [VERIFIED: CLAUDE.md and 34-CONTEXT.md]

<phase_requirements>
## Phase Requirements

| ID | Approved behavior | Research support |
| --- | --- | --- |
| METAL-11 | Owned metal quantity, basis, value, allocation and return in the current statement and new daily observations. Known values survive unavailable marks. | Use the current financial snapshot and daily window, typed append-only child records, exact marks and incomplete semantics. |
| METAL-12 | Inspect or filter private fills with metal, side, quantity, execution time and settled USD. Earlier history and pagination survive. | Add a distinct immutable trade event and retain older rank, cursor and scoped API behavior. |
| METAL-13 | Owned holdings, cash and History stay scoped. Closing a book freezes retained metal records. | Use existing owner fences, transaction root locks and closure API. Test concurrency and inaccessible post-close routes. |

[VERIFIED: .planning/REQUIREMENTS.md and .planning/ROADMAP.md]

</phase_requirements>

## Standard Stack

| Existing pinned tool | Version | Role |
| --- | --- | --- |
| Python | 3.14 project target | Decimal accounting and tests |
| PostgreSQL image | 18.7 | Exact relational storage, migration, scoped transaction locks |
| SQLAlchemy, asyncpg, Alembic | 2.0.55, 0.32.0, 1.20.1 | Async fixed SQL projections and checked migration |
| FastAPI, Pydantic | 0.162.0, 2.14.1 | Private typed additive wire |
| React, TanStack Query | 19.3.1, 5.105.0 | Existing target-safe portfolio and History views |
| pytest, Vitest, Playwright | 9.1.1, 5.0.5, 1.64.1 | Focused and compiled browser verification |

[VERIFIED: CLAUDE.md, backend/uv.lock, frontend/package-lock.json, docker-compose.test.yml]

### Package Legitimacy Audit

No new package or provider is needed. Use the locked versions and existing image/build infrastructure. [Recommendation]

## Architecture Patterns

```mermaid
flowchart LR
    R[Owned active portfolio roots] --> F[One financial snapshot]
    M[Immutable metal observations and source review] --> F
    F --> A{Current authority and source deadline}
    A -->|Eligible| V[Exact metal valuation and combined totals]
    A -->|Unavailable| K[Known amounts and incomplete total]
    V --> D[Guarded first daily append]
    K --> D
    D --> P[Aggregate parent and typed metal facts]
    T[Scoped immutable fills] --> H[Ranked History seek and hydration]
    P --> O[Existing private chart and daily read]
    V --> S[Existing Portfolio screen]
    K --> S
    H --> Y[Existing History screen]
    C[Existing terminal closure] --> R
```

### 1. Current and forward-only valuation

- Extend `_load_portfolio_snapshots` in `backend/app/services/portfolio.py` for a finite metal-capable revision. Select the latest published observation (`published_at <= captured_at`) and original admitted review for only the owned positive metal positions. A shared bounded projection or lateral join can reuse the Phase 33 query rules. Include it in the first financial statement with owned roots, cash, quantities and basis. Keep the final clock and authority check after the asynchronous reads. Fetch current review scope/version for the same symbols in the existing recheck. If authority changed while assembling, conservatively omit the metal value and leave known amounts. A later mark may feed the next snapshot. Per-portfolio requests or substituting a later mark into old quantities would break snapshot consistency. Preserve the final owned root lock. [VERIFIED: backend/app/services/{portfolio,metal_markets,stock_valuation}.py; recommended integration]
- Require both original authority and a current non-withdrawn review which licenses the relevant valuation and display purpose for the symbol. Check the original immutable observation deadline and current review deadline strictly against the final clock. Confirm that the publication was available at capture. An eligible prior close in the original grace interval can still be used. Market view's retained display, crypto's freshness thresholds and trade's confirmation token are different contracts. Use a typed metal mark state with UTC price date, source basis and checked attribution. Suppress stale or withdrawn mark data as the current value. Only a future qualified two-sided product uses midpoint. [VERIFIED: 32-QUALIFICATION.md, backend/app/{models/metal.py,services/metal_markets.py,tasks/metal_scheduler.py,db/metal_bootstrap.py}; recommended projection]
- For a write holding the daily root lock, pin the observed review before append with a final authority read after the lock wait. If extending this with transaction advisory locks, take existing account locks before canonical ordered metal symbol locks. Review and collector paths already acquire symbol locks without an account lock, and metal confirmation acquires the account before its symbol. Re-read only authority, never financial values after the owned snapshot. Use a short bounded final step within existing scheduler limits. [VERIFIED: backend/app/{tasks/metal_scheduler.py,services/{metal_trading,portfolio,portfolio_daily_values}.py,db/metal_bootstrap.py}, backend/alembic/sql/0028_portfolio_daily_values.sql; recommendation] [CITED: https://www.postgresql.org/docs/18/explicit-locking.html]
- Extend `calculate_portfolio` class totals with metals through the same Decimal raw-value path. Keep the daily reference in `PositionInput.mid` for shared computation and describe its real basis in `metal_mark`. The current math sums raw values and detached bond cash before cents rounding, computes holding gain from raw value less basis, and nulls allocations with an incomplete or zero denominator. It already counts missing nonbond marks once. Return on an independently known position remains available when the rest of the portfolio is incomplete. A missing metal makes that class total unavailable without removing the known portion from known portfolio value. Use the existing rounded basis representation only where a display boundary requires it. Preserve persisted cost basis directly in new capture detail. [VERIFIED: backend/app/services/portfolio_math.py and backend/app/schemas/portfolio.py; recommendation]
- Preserve prior shapes: `0032` continues to project its known unpriced metal row without the new fields. Gate new metal detail and `class_values.metals` / `class_allocation_percent.metals` independently from bond capability. The strict backend and frontend holding parsers currently reject priced metal fields. Extend both finite shapes and validate valid daily mark identity, coded unavailable state, exact quantity and consistent value. BigInt wire validation in frontend compares stock, crypto and bond totals today. Extend it for metals without folding into another class or doing Number arithmetic. Keep existing trade route and one reason in the holding card. [VERIFIED: backend/app/schemas/portfolio.py, frontend/src/{api/portfolio.ts,components/PortfolioHoldings.tsx,pages/PortfolioPage.tsx}; recommendation]

### 2. One additive daily schema successor

- Use `0033` with `down_revision = "0032"`. Add one narrow relational child, e.g. `portfolio_daily_metal_values`, keyed by (`daily_value_id`, `coin_id`). It references the existing parent and exact coin. The optional admitted mark references `metal_observations(id, coin_id)` to retain the source proof. Retain captured quantity, exact cost basis, nullable value, gain/loss, allocation and percentage return using typed numeric fields and finite/scale checks. Capture known holding facts with no mark when unavailable. The SQL append boundary checks actual metal identity, at most three distinct instruments, matching ownership and valid optional-field combinations. No data backfill. Existing parents need no new column and no child rows. Downgrade explicitly refuses if it would discard captured facts. [VERIFIED: backend/app/models/{portfolio_daily_value,metal,trade}.py, backend/alembic/sql/{0028_portfolio_daily_values,0032_metal_trading}.sql, CLAUDE.md; recommendation] [CITED: https://www.postgresql.org/docs/18/datatype-numeric.html]
- A nullable JSONB column on the parent would reduce the number of schema objects but would shift typed numeric and observation-reference checks into ad hoc JSON validation. Separate direct child inserts would permit enriching captured or older parents later unless given extra guards. Use one narrow scheduler-only append function to insert the unchanged aggregate parent and typed details together. Its parameters can accept a bounded small collection of strict inputs with explicit numeric parsing before storage. Function-owned `ON CONFLICT DO NOTHING RETURNING` identifies the winning insert, and only that transaction adds children. A validation or child insert exception rolls back both. In `0033`, replace the scheduler's direct parent INSERT and sequence authority with EXECUTE for this function, keeping its existing column-level reads for daily scheduling and the active root lock. Child direct writes are unnecessary. App reads include only the new child SELECT. Keep the routine owner, fixed search path, fully qualified objects and exact restricted grant under existing bootstrap checks. Preserve the exact predecessor writer in `0032`. [VERIFIED: backend/app/db/portfolio_bootstrap.py:`PORTFOLIO_DAILY_VALUE_GRANTS_SQL`, backend/alembic/sql/0028_portfolio_daily_values.sql, backend/app/services/portfolio_daily_values.py; recommendation] [CITED: https://www.postgresql.org/docs/18/sql-insert.html] [CITED: https://www.postgresql.org/docs/18/sql-createfunction.html]
- Use the existing daily capture scheduler and its `22:00Z` to midnight UTC window, original exact owner root lock, per-root/tick bounds and first-capture key. Lock before the financial query and retain it through the complete append. A close which wins prevents capture. A capture which wins stays frozen after closure. Recheck window and authority after waits. Size validation and the array count bound belong at the append boundary. Normalize currency and percentages at the same shared boundaries and avoid duplicate rounding. Keep inherited grants and historical finance workflows. [VERIFIED: backend/app/{services/{portfolio,portfolio_daily_values}.py,tasks/portfolio_daily_values.py}, backend/alembic/sql/{0023_portfolio_closure,0028_portfolio_daily_values}.sql; recommendation]
- Add an optional bounded `metal_holdings` detail to the existing owned daily read. Omit it for earlier aggregate-only points and points without captured metal rows. Select children through the exact owner-scoped active parent set, group rows without duplicating parent days, and keep the final owned root fence. Keep the old 30-day portfolio series and `total_value=null` rule for incomplete points. The existing chart still consumes only aggregates. Children store the captured derived accounting values and their evidence reference. Later review/mark expiry cannot rewrite previously authorized daily results. Keep raw reference price and evidence identity private/internal on the daily wire. If rendering any retained marker, use its original date and attribution under retained-use scope. A withdrawal blocks use of the mark in new projections. Historical quantities, basis, signed settlements and already captured derived portfolio accounting remain frozen. [VERIFIED: 32-QUALIFICATION.md, 34-CONTEXT.md, backend/app/{schemas/portfolio_daily_values.py,services/portfolio_daily_values.py}, frontend/src/api/portfolioValueHistory.ts; recommendation]
- Inventory and guard the full successor. Required changes include `app/db/{portfolio_bootstrap,dev_bootstrap,portfolio_migrate,schema_contract,metal_bootstrap}.py` and `deploy/db/bootstrap-roles.sql`. Current metal enrollment and approval check a literal `0032`; include the two authenticated revisions finitely. Preserve `0032` in every existing consumer set when moving the current constant, including stock launch, bond payments, daily capture and market/trade. Add a separate capability where the reader/writer needs `0033` detail. Bind new Alembic source/SQL hashes, exact table/routine inventory, final and allowed incoming catalogue/ACL fingerprints, existing default ACL digest and secure search paths. Dev bootstrap and canonical SQL must each pass on fresh and populated successor, with exact predecessor access independently covered. [VERIFIED: backend/app/db/{portfolio_bootstrap,dev_bootstrap,portfolio_migrate,schema_contract,metal_bootstrap}.py, backend/app/tasks/stock_dividend_activation.py, deploy/db/bootstrap-roles.sql and 33-04-SUMMARY.md; recommendation]
- Audit exact-head test assertions separately from genuine predecessor fixtures and unsupported-sentinel `0033` cases. In particular inspect `tests/{test_migrations,test_dev_bootstrap,test_portfolio_migrate,test_portfolio_schema_admission,test_metal_schema,test_metal_successor,test_metal_portfolio_compatibility,test_portfolio_closure_critical,test_portfolio_strategy_lifecycle,test_portfolio_dividend_authority,test_portfolio_dividends,test_dividend_authority,test_portfolio_splits,test_bond_event_history,test_bond_payments,test_bond_portfolio_valuation}.py`. Move the diagnostic current-head and disposable browser/Compose pins in `deploy/tests/{test-dev-bootstrap,test-portfolio-validation-contracts,run-stock-browser,test-portfolio-browser-contracts,dividend-execution-fixture}.py` and `frontend/e2e/{metal-price-fixture,stock-trade-fixture}.py`. Keep deliberate predecessor asserts exact and test an unsupported next revision independently. The required hosted recovery job remains frozen on its historical profile during this execution. Hand Phase 35 the actual `0033` successor and its captured children, with both a populated `0032 → 0033` test and the `0031 → 0032 → 0033` route for release. Do not equate historic recovery evidence with the successor. [VERIFIED: exact code pins and 33-06/07-SUMMARY.md; recommendation]

### 3. Mixed History and closure

- Introduce the `metal_trade` discriminated event on the existing owned `/api/v2/portfolios/{portfolio_id}/event-history` route. Keep trade-only `/history` scoped to its existing crypto/stock wire. Order by `Trade.created_at` (the DB contract equates it with `MetalFillFacts.executed_at`), then appended rank 8 and retained trade ID. Add the source to the same SQL union before seek and `limit + 1`. Hydrate the selected IDs with exact scoped trade/fill/coin/observation joins. Return kind and ID, fixed XAU/XAG/XPT name and symbol, side, exact positive multiples of 0.001 troy ounce, fill UTC time and signed stored cents. If expanded details include retained execution price, join its original observation for date and scoped attribution, never the latest mark. Reject incomplete projections rather than silently dropping a row or inventing one. [VERIFIED: backend/app/services/{event_history,history}.py, backend/app/schemas/event_history.py, backend/app/api/v2/history.py and backend/alembic/sql/0032_metal_trading.sql; recommendation]
- Add rank 8 only for `asset=all|metal` with `activity=all|buy|sell`. Bind version 6 only to that new rank. Retain the existing unfiltered v3 and filtered v4 rank 1–4 encodings, v5 rank 5–7, the same timestamp precision, order, original portfolio/filter binding, strict canonical fields, size limit and exact ID range. New metal-filter cursors cannot use any of ranks 1–7. Change the legacy typed branch to select exactly crypto/stock and never implicitly includes `asset=metal`. Keep older persisted v3/v4/v5 tokens valid within their original cursor lane and prove seek continuation with tied timestamps and IDs across different ranks. Explicitly test an old cursor crossing the newly visible metal rank at a timestamp boundary. The frontend mirrors cursor rank/version checks in `frontend/src/api/history.ts`, event discrimination and filtered rows in `frontend/src/api/eventHistory.ts`, and query owner/portfolio/filter lifecycle in `useEventHistory.ts`. Preserve existing nontrade activities and all prior query keys. [VERIFIED: backend/app/services/event_history.py, backend/tests/test_event_history_cursor.py, frontend/src/{api/{history,eventHistory}.ts,hooks/useEventHistory.ts}; recommendation]
- Keep current `resolve_owned_active_portfolio` and final `validate_portfolio_read(..., final=True)` lifecycle checks. Closure already locks the owned account and sets `closed_at`. Metal executions take that account gate before booking, and daily capture takes the existing shared root lock before reading. The specialized stock closure gate only discovers stocks and should stay in place without a new lock family for metals. Test both commit orders for closure versus metal confirm and closure versus capture. Confirm a pre-close fill survives with exact cash, holdings and facts. Confirm closure-first denies reads, previews, confirmation, ordinary receipt replay and new daily capture. Validate idempotent terminal closure, sibling strategy unaffected and retained finance inspectable only through intended administrative/recovery scope. [VERIFIED: backend/app/services/{portfolio_closure,stock_ownership,history,metal_trading,portfolio,portfolios}.py, backend/alembic/sql/{0023_portfolio_closure,0028_portfolio_daily_values,0032_metal_trading}.sql; recommendation]

## Don't Hand-Roll

| Keep | Avoid |
| --- | --- |
| Existing Decimal valuation and strict wire parsing | Alternate per-metal float arithmetic or revaluing older snapshots |
| Existing market review/clock and shared ownership fences | New network provider path, cache-only authorization or crypto freshness reuse |
| Existing scheduler's capture window and parent unique key | New job, updates to old snapshots, a second child write path |
| Existing private mixed-event seek and Query lifecycle | Client filtering, offset pagination, cursor reset or second History screen |
| Existing closure API and stock lock ordering | Asset liquidation on closure or broad grants to prove captured history |

[Recommendation based on the cited architecture and 34-UI-SPEC.md]

## Runtime State Inventory

| Category | Checked state | Required change |
| --- | --- | --- |
| Stored state | Owned cash/holdings, immutable observations/fills and aggregate daily rows persist across upgrades. | Add only typed children for future captures. Retain rows, checksums and scope. No historical data updates. |
| Service config | Existing controlled metal collector and daily scheduler run through current settings. | Reuse both; review/clock requirements stay unchanged. Current-head diagnostics and browser fixtures need exact successor pins. |
| OS registrations | No new schedule is required by the existing daily task. | No new timer or service. Phase 35 owns recovery/serving qualification. |
| Secrets | Existing business API roles and test fixture authority. | No secret creation or format change for this phase. |
| Build state | Locked local runtime, finite bootstrap and browser image paths verified in Phase 33. | Rebuild the isolated candidate with the new schema, prove loaded runtime role and hashes. Reuse authenticated predecessor source. |

[VERIFIED: backend/app/tasks/{scheduler,portfolio_daily_values}.py, deploy/db/bootstrap-roles.sql, 33-CANDIDATE.md and 33-07-SUMMARY.md; recommendations]

## Common Pitfalls

- A displayable dated reference is not sufficient to value a current holding. Recheck both reviews, the original exclusive deadline, original known mark and active owner. Test withdrawal and exact expiry after a delayed authority read.
- `CURRENT_PORTFOLIO_REVISION` substitution alone removes `0032` from implicit sets and leaves the literal enrollment guard behind. Finite app, scheduler and migrator checks all need the correct schema. Role fingerprints must be measured, including empty-fresh versus populated-predecessor inputs.
- A child write on the daily row that lost the append race changes prior history. Use the winning parent insert only and prove losers and rollback leave no children. An account with no eligible mark still captures an incomplete record without a fabricated total.
- Reusing legacy rank 4 or returning v5 for a new metal event loses cursor contract compatibility. Keep ranks and old encoder bytes fixed; add explicit new capability and frontend support.
- Server wire parsers currently reject priced metal holdings and `metal_holdings` extras. Extend strict class/point validation and leave old shapes and chart consumption intact.

[VERIFIED: checked source paths above; recommendations]

## Verified Code Patterns

```text
portfolio._load_portfolio_snapshots:
  owned roots and exact financial query -> current owned-root and authority query
  -> final valued_at -> one calculate_portfolio pass -> owner-scoped response

portfolio_daily_values.capture_portfolio_daily_value:
  check expected UTC day -> lock and read exact root -> verify clock
  -> only first append wins via ON CONFLICT DO NOTHING

event_history.list_event_history:
  scoped rank union -> seek by (recorded_at, kind_rank, source_id)
  -> hydrate selected IDs -> validate_portfolio_read(..., final=True)
```

[VERIFIED: the named functions in backend/app/services/]

## Environment Availability

The tracked suite has isolated PostgreSQL 18.7 and Redis service images plus the compiled Chromium runner. The local checkout has `backend/.venv` and `frontend/node_modules`; commands reported Node 24.22.1, uv 0.13.5, Docker CLI 29.2.1 and GSD SDK 1.42.3. Phase 33 exercised those fixture entry points. Do not reuse a foreign Compose label for authority-sensitive tests. Use the repo's owned disposable fixture stack; package installation and production contact are unnecessary. [VERIFIED: local command outputs, docker-compose.test.yml and 33-CANDIDATE.md]

## Validation Architecture

Use pytest real isolated PostgreSQL/Redis, Vitest and the existing compiled Chromium runner. The filenames marked new below are execution deliverables. [VERIFIED: backend/pyproject.toml and frontend/package.json]

| Requirement | Observable assertion | Named execution checks |
| --- | --- | --- |
| METAL-11 | Same cash and quantities with exact eligible totals, returns, allocations and half-even ties. With one missing/wrong/late/revoked mark keep quantities/basis, known values and null incomplete total. Captured facts are frozen, typed, scoped and chart-compatible. | New `backend/tests/test_metal_valuation.py` and `test_metal_daily_portfolio.py`, existing `test_metal_portfolio_compatibility.py`, `test_portfolio_daily_capture.py`, `test_portfolio_daily_api.py`, `test_portfolio_daily_schema.py` and `test_bond_portfolio_valuation.py`. Frontend `src/api/portfolio.test.ts`, `src/api/portfolioValueHistory.test.ts`, `src/pages/PortfolioPage.test.tsx`. |
| METAL-12 | Real settled buy/sell sorted across mixed ranks, old cursor bytes and old token continuation, exact time tie and old/new rank filters, wrong owner/closed target. | New `backend/tests/test_metal_event_history.py`, existing `test_event_history_cursor.py`, `test_event_history_api.py`, `test_bond_event_history.py`. Frontend `src/api/eventHistory.test.ts`, `src/api/history.test.ts`, `src/hooks/useEventHistory.test.tsx`, `src/pages/HistoryPage.test.tsx`. |
| METAL-13 | Real database closure/metal order and closure/capture both serial orders, no post-close writes or former private reads, sibling unchanged, retained cash/fill/daily rows frozen. | New focused closure cases alongside `backend/tests/test_metal_trading.py`, `test_portfolio_closure_races.py` and `test_portfolio_daily_capture.py`. Existing owned closure/portfolio browser harness. |
| Runtime compatibility | Measured fresh and populated `0033` role/ACL parity, exact `0032` predecessor, former head-vs-unknown tests, no hosted ops gate weakening. | Extend `backend/tests/test_dev_bootstrap.py` and `test_portfolio_migrate.py`. Use `python3 deploy/tests/test-dev-bootstrap.py --revision 0033` with its required image argument, then execute `python3 deploy/tests/test-portfolio-browser-contracts.py` and `python3 deploy/tests/test-portfolio-validation-contracts.py` separately. |

Suggested local commands from `backend/` use `uv run --offline --locked --no-sync pytest -q` with the affected paths and existing isolated environment. Verify frontend suites from `frontend/` with `npm run test -- <paths>`, typecheck, lint and build. Extend existing `frontend/e2e/metal-trades.spec.ts` or add a clearly named spec to `deploy/tests/run-stock-browser.py` under the same compiled metals/default selectors. Add an exact `0033` built source, private PostgreSQL proof and 375px/native 200% zoom checks. Preserve existing required CI and coverage floors. Reuse Phase 33 evidence only for unchanged components and rerun affected scopes after a fix. [VERIFIED: 33-VALIDATION.md, .github/workflows/ci.yml, CLAUDE.md; recommendation]

**Independent Decimal oracle** — Buy one 0.001 ounce of each metal using the Phase 33 recorded close and basis of $3.83, $0.05 and $1.39. The resulting cash is $9,994.73. Use qualified synthetic later closes `3900.005`, `51.25`, and `1450.005` with the real capture window and source evidence. Their raw values are `3.900005`, `0.05125` and `1.450005`. Total rounds from `10000.131260` to `10000.13`, Metals value is `5.40`, Metals allocation `0.05%`, and portfolio P/L `0.13`. Gains on basis are `0.07`, `0.00`, `0.06` with percent returns `1.83%`, `2.50%`, `4.32%`. With silver unavailable, known value is `10000.08`, overall value/return/allocations are unset, and every held ounce and basis remains. Test a genuine half-even tie in addition. Use first eligible 22:00 UTC observation and verify it stays identical after later price/review movement and deletion. [VERIFIED: 33-CANDIDATE.md and Python Decimal oracle computed during this research; later prices are proposed fixtures]

**Sampling** — Per task, use the narrow case or file, preserving real authority for race and migration tests. Per wave run changed module regressions. Integrate with the required full browser suite and standard CI. Add the child-write proof, priced row parser cases, mixed History pagination and metal closure cases as test evidence in their first implementation wave. Native zoom inspection is separate from width emulation. [Recommendation]

## Security Domain

| Applicable control | Implementation evidence |
| --- | --- |
| Authentication, session and authorization | Retain private owner-target resolution and final active-account fence. Explicitly test closed/foreign reads, same owner sibling cursor, new metal filter and previous asset filter scopes. |
| Validation and immutable data | Validate fixed roster, explicit format and bounded quote/metric inputs, enforce typed PostgreSQL invariants and append transaction. Separate execution-time authority from retention of historical facts. |
| Restricted database procedures | Grant only scheduler execution for new daily append, app read on children, exact inventory/default ACL and no alternate writer, no public exposure or broad runtime grants. |
| Cryptography | Reuse existing session, receipt and source-review checks. No new cryptographic design. |

[VERIFIED: CLAUDE.md and the cited ownership, capture and schema patterns] [CITED: https://owasp.org/www-project-application-security-verification-standard/]

## Recommended plan grouping

1. **Schema and successor readiness** — checked `0033` migration, append authority, paired bootstrap fingerprints, explicit predecessor preservation and exact revision fixture checks.
2. **Portfolio valuation** — immutable mark query and final authorization, exact arithmetic and strict compatible backend model. Tests include same snapshot counts, inherited valuation and original exclusive expiry.
3. **Atomic daily capture and read** — use the new append path and owned 30-day child projection, compatibility for old points and real closure race/rollback cases.
4. **Owned metal History** — typed event, appended rank, filtered SQL seek and old continuation, retained authorship and closure evidence.
5. **Frontend and integrated acceptance** — typed portfolio/history/daily decoding, existing compact presentation, focused mocked contracts plus compiled Chromium and real SQL reconciliation of current statement, new daily point and closed sibling behavior. In parallel where file ownership allows, handle exact disposable test-head fixes in Plan 1 or a separate compatibility plan. [Recommendation]

## Sources and Metadata

- **Primary checked baseline** — repository files and local receipts cited in each section, on commit `d1f2f6974a0ab22ad277d1f2899f229af6d18242`.
- **Primary database documentation** — [PostgreSQL 18 locking](https://www.postgresql.org/docs/18/explicit-locking.html), [INSERT and RETURNING](https://www.postgresql.org/docs/18/sql-insert.html), [numeric](https://www.postgresql.org/docs/18/datatype-numeric.html), and [CREATE FUNCTION](https://www.postgresql.org/docs/18/sql-createfunction.html).
- **Research scope confidence** — high for requirements, exact baseline and arithmetic. Medium for the proposed successor until the fresh/populated catalogue and finite ACL fingerprints are measured in execution. No new source fetching, package assumption or approval is required to plan.

**Research date** — 2026-12-10. Recheck against the exact working revision if Phase 33 source or release baseline changes.
