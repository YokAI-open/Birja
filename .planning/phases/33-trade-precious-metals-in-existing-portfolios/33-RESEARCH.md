# Phase 33 — Trade precious metals in existing portfolios

**Researched** — 2026-12-10

**Domain** — Daily reference collection, portfolio settlement, and isolated acceptance

**Confidence** — HIGH for implementation and verification strategy, MEDIUM for the provider's future format and publication cadence

<user_constraints>

## User Constraints (from CONTEXT.md)

### Locked Decisions

### Price and availability

- **D-01:** Use the qualified WorldSpotRate completed-day USD close for XAU, XAG and XPT. Preserve the authored UTC date, exact source and price basis, plus a visible WorldSpotRate and CC BY 4.0 link where its values appear.
- **D-02:** Reuse the qualified previous-UTC-day, completed row, non-carry and expiry rules. Use the same price for buy and sell, with zero fees and added spread. Keep an authorized dated price visible when orders are blocked and give the actual reason once.
- **D-03:** Run shared collection in the existing scheduler. Enforce at most two attempts per UTC day across all three metals, including across restart or competing workers. Preserve admitted price and its deadline, report delayed publication and source-review expiry, and bound the growing full-history download.

### Orders and ledger

- **D-04:** Trade positive multiples of 0.001 troy ounce with exact Decimal USD and the existing cash rounding rule. Reject zero-cent orders. Use only the selected owned active portfolio's shared cash and available quantity, with immediate proceeds and exactly one ledger update per fill.
- **D-05:** Scope previews and idempotent confirmation to the original owner, portfolio, metal, side and quantity. Recheck executable price evidence and eligibility after the shared ledger lock. Show a fresh preview and require a new confirmation when evidence changes.
- **D-06:** Recover the immutable original receipt through the same portfolio without booking a second trade. The result keeps quantity, price, price basis, observation date and clock, settled USD, resulting cash and quantity even after market data changes.

### Interface

- **D-07:** Add Metals to the existing Markets split view and reuse Birja's trade workspace. Keep one portfolio selector and one primary action at each stage. Show the unit, actionable availability, source and exact cash without duplicate portfolio labels or speculative chart content.
- **D-08:** Until Phase 34 integrates valuation and History, represent any omitted metal value as incomplete and preserve all existing portfolio routes, cash and asset behavior. Phase 33 acceptance verifies all six buy and sell cases in an isolated candidate.

### Delegated decisions

- Select the narrowest durable scheduler state and PostgreSQL representation
  compatible with cross-asset locking, restart and later exact recovery.
- Choose the transport bound from the documented file format and measured row
  width. Prefer a documented scoped download if one exists for the same data.
- Extend existing UI components where semantics match and keep asset-specific
  price explanations and order behavior separate.

### Deferred ideas

Enriched Portfolio and History views belong to Phase 34. Production
activation and recovery belong to Phase 35. Charts and additional price
sources remain deferred. Confirmed fills in the Phase 33 candidate use
the versioned daily pricing contract.

</user_constraints>

## Summary

Reuse the existing portfolio ledger. Add the three asset-scoped instrument identities, durable daily collection slots, immutable accepted daily observations, and immutable fill facts with a new additive revision `0032`. Preserve the exact historic `0031` contracts and explicitly admit the successor where existing capabilities require it. Use the same locked account row as the crypto, stock, and bond services. [VERIFIED: backend/app/models/{price,trade}.py, backend/app/services/{trading,stock_trading,bond_trading}.py, backend/app/db/schema_contract.py] [Recommendation based on 33-CONTEXT.md]

WorldSpotRate documents a growing daily USD OHLC CSV for its own completed UTC days and credits app use under CC BY 4.0. Its documentation links the complete file and documents currency selection elsewhere. It lists no date-window parameter or equivalent scoped final-day USD OHLC download. Use the exact qualified route, a fixed **2 MiB** streaming limit with an **80%** warning, and two calendar slots in the existing scheduler. [CITED: https://worldspotrate.com/data/] [VERIFIED: 32-QUALIFICATION.md, production download handoff] [Recommendation]

The acceptance test must exercise the built application, actual private API, restricted PostgreSQL roles, and the same scheduler publication path with deterministic provider fixtures. Preserve earlier asset routes and keep metal-containing portfolios visibly incomplete until full valuation is implemented. [VERIFIED: .planning/ROADMAP.md, 33-UI-SPEC.md, deploy/tests/run-stock-browser.py] [Recommendation]

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Rationale |
|---|---|---|---|
| Collect, qualify, publish, and report a daily mark | Existing scheduler | PostgreSQL | Scheduled API I/O with durable global attempt reservations and accepted quote facts. Use the current scheduler process. [VERIFIED: backend/app/tasks/scheduler.py, 32-QUALIFICATION.md] |
| Markets and trade context | FastAPI | PostgreSQL | Read stable instrument identity, admitted mark, eligibility, and owned-book context. [VERIFIED: backend/app/api/v2/{bonds,bond_trades}.py] |
| Preview, submit, and recover a receipt | FastAPI service | PostgreSQL | The service binds confirmation and rechecks under the shared ledger lock. PostgreSQL enforces role, integrity, and retry invariants. [VERIFIED: backend/app/services/{bond_trading,trade_idempotency}.py, backend/alembic/sql/0030_bond_trading.sql] |
| Discovery layout and trade interaction | React client | FastAPI | Existing workspace owns selection, focus, exact display, and request recovery. Use `33-UI-SPEC.md`. [VERIFIED: frontend/src/{App.tsx,pages/MarketsPage.tsx,pages/BondTradePage.tsx,hooks/useBondTrade.ts}] |
| Temporary valuation completeness | Portfolio projection | React client | Keep known values and shared cash. Make omitted positive metal exposure count as incomplete in all active projections. [VERIFIED: backend/app/services/{portfolio,portfolio_math}.py, frontend/src/api/portfolio.ts] [Recommendation] |

## Project Constraints (from AGENTS.md)

- Read all shared rules in `CLAUDE.md`, the active four planning documents, and relevant Phase 32/33 records. Use GSD with its adapter, retain research, checks and verification, and preserve planning history. The existing project and authorization remain authoritative. [VERIFIED: AGENTS.md, .codex/GSD-ADAPTER.md]
- Use `frontend-design` as the sole frontend/design skill. Follow `design-system/birja/MASTER.md`, its applicable page specs, and the approved Phase 33 contract. [VERIFIED: AGENTS.md, 33-UI-SPEC.md]
- Keep defensive review focused on repository validation and existing isolated checks. Keep implementation and verification proportionate. Reuse scoped passing evidence, preserve 80% overall and 100% critical money/authorization coverage, and keep the usual merge and deployment authorization. [VERIFIED: AGENTS.md, CLAUDE.md, .github/workflows/ci.yml]
- Store money in `Decimal` and PostgreSQL `NUMERIC`, send monetary amounts as JSON strings, use explicit half-even cents, bind SQL parameters, preserve CSRF/cookie auth and least-privilege app/scheduler roles. Runtime writes come through migrations and transactional services. [VERIFIED: CLAUDE.md]
- Preserve the exact committed predecessor revisions, promote only source/role inventories measured in isolation, and use existing local scripts and dependency locks. [VERIFIED: CLAUDE.md, backend/app/db/{portfolio_migrate,schema_contract}.py]

<phase_requirements>

## Phase Requirements

| ID | Behavior | Research support |
|---|---|---|
| METAL-03 | Three visible metals with permitted price, basis, date, and availability | Private Markets read model, explicit allowed display vs. order states and UTC-date UI. |
| METAL-04 | One bounded scheduler budget, advancing data and review expiry, restart-compatible state | Shared durable UTC/day slots, bounded licensed pull, transactional publish, structured status. |
| METAL-05 | Exact fractional buy and sell preview in selected portfolio | Owned-active v2 route, fixed quantity granularity, exact projection. |
| METAL-06 | Approved daily reference both ways, zero added commission/spread, immediate proceeds | One exact half-even cash movement inside existing account ledger. |
| METAL-07 | After-lock eligibility and input recheck, fresh review on changes | Quote-version and deadline binding, reread and fence under lock. |
| METAL-08 | Single shared cash; fill only on valid owned active book and available position | Existing account row lock, immutable DB facts, atomic cash/holding/trade transaction. |
| METAL-09 | Idempotent original result and reject changed request/book | User-wide retry key plus original order/preview checks, stored receipt replay. |
| METAL-10 | Reproduce all receipt fields, including exact source/date and results | Retained observation and fill facts tied to the same canonical trade ID. |

[VERIFIED: .planning/REQUIREMENTS.md and .planning/ROADMAP.md]

</phase_requirements>

## Standard Stack

| Existing stack | Pinned version | Use |
|---|---|---|
| Python, stdlib `csv`, `datetime`, `decimal`, `hmac` | Python 3.14; local venv 3.14.9 | Bounded CSV decoding, UTC dates, exact math, reuse preview-signing pattern. [VERIFIED: backend/pyproject.toml and local python probe] |
| HTTPX, FastAPI, Pydantic | 0.28.1, 0.162.0, 2.14.1 | Async fixed-endpoint stream and private structured API. [VERIFIED: backend/pyproject.toml] [CITED: https://www.python-httpx.org/async/#streaming-responses] |
| SQLAlchemy, asyncpg, Alembic | 2.0.55, 0.32.0, 1.20.1 | Row locking, PostgreSQL inventory/ACL and additive migration. [VERIFIED: backend/uv.lock] |
| React, TypeScript, Vite, Playwright | 19.3.1, 6.0.3, 8.3.5, 1.64.1 | Reuse existing workspace and full-stack harness. [VERIFIED: frontend/package.json] |
| pytest, pytest-asyncio, pytest-cov, Vitest | 9.1.1, 1.4.1, 7.1.0, 5.0.5 | Isolated backend/API/unit and frontend verification. [VERIFIED: backend/uv.lock, frontend/package.json] |

### Package Legitimacy Audit

Retain the current manifests and lockfiles. The phase proposes zero new packages. The package installation gate has no added dependencies to review. [Recommendation based on available stack and 33-CONTEXT.md]

## Architecture Patterns

```mermaid
flowchart LR
  S[Existing scheduler] --> R[(Reserve UTC slot and commit)]
  R --> H[Bounded licensed daily CSV GET]
  H --> Q{Final date, valid OHLC, advancing mark, active review}
  Q -->|Accepted| O[(Append admitted observations)]
  Q -->|Delayed or refused| N[Record bounded reason and keep prior deadline]
  N --> O
  O --> A[Authenticated Markets and trade context]
  A --> B[Exact owned portfolio preview]
  B --> C[Confirm in same portfolio]
  C --> L[Lock account and check original retry key]
  L -->|Replay| F[Return retained receipt]
  L -->|New| J{Post-lock quote and eligibility match}
  J -->|Changed| P[Fresh preview and explicit confirmation]
  J -->|Matches| T[(Trade, cash, holding and fill facts)]
  T --> F
```

[Recommendation based on 33-CONTEXT.md, 32-QUALIFICATION.md, and existing bond/private portfolio patterns]

### 1. Durable daily reference

- Use fixed HTTPS `GET https://worldspotrate.com/api/data/metals-daily.csv` with no credentials, redirects, proxy/environment overrides, automatic retries, cookies, or response encoding. Use a short total timeout, validate status and CSV media type, and precheck length when present. Reject the first byte over `2 * 1024 * 1024` even with no declared length. Surface `response_too_large` and approaching-limit byte count through the scheduler's bounded diagnostics. Read at most one bounded CSV per reserved slot. Preserve the narrow pure verifier and its checks from `app/services/metal_qualification.py`; keep the qualification CLI's 64 KiB cap and campaign automation separate. [VERIFIED: backend/app/tasks/metal_qualification.py, 32-QUALIFICATION.md] [CITED: https://www.python-httpx.org/async/#streaming-responses] [Recommendation]
- The publisher gives a row per final calendar day, starting 2026-11-16, with a date and twenty OHLC fields for five metals. Phase 32 measured 3,820 bytes across 24 dates. The exact raw body was unavailable for a fresh width measurement in this research environment. Size conservatively from the documented file shape: cap the parsed CSV header at 512 bytes, the cell texts at 64 bytes, and reject embedded newlines or unbounded extra columns. Conservatively allow 1,360 bytes per row including one date, 20 fields, delimiters, enclosing quotes, and CRLF. At 1,125 rows (the current 24 plus more than three years), the envelope is 1,530,512 bytes. The cap allows more than 1,540 rows at this width and should warn at 80%. Test both boundary and >3-year fixture independently. Birja enforces this format bound. Treat format changes as source errors. [CITED: https://worldspotrate.com/data/] [VERIFIED: 32-QUALIFICATION.md, backend/app/tasks/metal_qualification.py, measured arithmetic below] [Recommendation]
- A PostgreSQL reservation keyed by `(utc_day, slot)` makes `00:15Z` and `03:55Z` the two possible dispatches. Use `INSERT ... ON CONFLICT DO NOTHING RETURNING` and commit before sending. Two workers racing and a restart after reservation cannot dispatch a duplicate. From the first due time until the retry opens, use slot 1. When the retry opens, use slot 2 only if at least one of the three expected daily marks is absent, invalid, or the first attempt failed. If the first window was missed, make at most the remaining slot's request. Treat abandoned reservations as consumed. Do not retry prior UTC days, reuse a consumed slot, or run two HTTP calls simultaneously for a day; use a reservation deadline matching the total call budget to distinguish in-flight and abandoned work. Recheck UTC day and the review immediately before dispatch and again before publication. Keep the reservation durable even if parsing or publication fails. [VERIFIED: 32-QUALIFICATION.md, backend/app/tasks/scheduler.py] [CITED: https://www.postgresql.org/docs/18/sql-insert.html] [Recommendation]
- Use an explicit versioned ordinary configuration for qualified source, endpoint, purpose, terms, expiry and expected receipt fields. Keep it across rebuild/restart, separate from the campaign's temporary files. Evaluate a finite review interval `reviewed_at <= now < valid_until` and match the exact provider/basis/route. An absent, inconsistent or expired review blocks collection and new order authority. Preserve receipt provenance through independent later expiry. Do not publish a result just because the grant was valid at dispatch. Bind the post-poll result/row to its reservation, date, and currently approved review. [VERIFIED: backend/app/services/metal_qualification.py:_verify_usage, 32-QUALIFICATION.md, 33-CONTEXT.md] [Recommendation]
- Validate final as the latest distinct authored date and exactly previous UTC date as of poll completion, with the preceding date present. Preserve the qualified OHLC continuity and prior-close checks per metal. Reject a same/older revision as new evidence, unchanged or flat carry, invalid decimal or range, later UTC row, policy expiry, and request crossing into a different UTC slot date. Persist the original positive `Decimal` close, `price_date`, UTC-midnight conservative observation time, observed publication upper bound, next expected UTC midnight and exclusive deadline. The hard observation age is 52 hours and the publication grace is four hours. Keep the original order deadline. Use separate display entitlement for the last permitted dated mark, with one clear reason when execution expires. If the authorised display scope is withdrawn, hide affected prices. Admit a truly new row per healthy metal and leave a refused sibling's previous mark untouched. Expose sanitized counters and review timing rather than raw provider bodies. [VERIFIED: backend/app/tasks/metal_qualification.py:_daily_metals, backend/app/services/metal_qualification.py:_verify_daily, 32-QUALIFICATION.md] [Recommendation]
- Preserve date, mode, price basis and credit on admitted/retained display and original receipts. Render `YYYY-MM-DD` as its UTC-labelled authored date using original components or an explicit UTC formatter. Treat the observed midnight as a conservative precision bound, and the recorded publication time as Birja's verified upper bound. [CITED: https://worldspotrate.com/data/, https://creativecommons.org/licenses/by/4.0/legalcode.en] [VERIFIED: 32-QUALIFICATION.md and 33-UI-SPEC.md]

### 2. Additive persistence, restricted roles, predecessor parity

- Add `0032_metal_trading.py` and its checked SQL with `down_revision = "0031"`. Use the grouped `Coin` key `(asset_class, symbol)` with three fixed uppercase symbols and `kraken_pair IS NULL`. Provision only the three explicit metal identities through the checked migrator path, separately from schema DDL as required by `CLAUDE.md`. Preserve the existing `prices` (Kraken/fake) source contract. Add current-by-latest immutable metal observations with a controlled bounded identity and provenance, unique per instrument and authored date, one durable reservation/status table and one fill-facts table referencing scoped trade identity and exact observation/instrument. Define a data-preserving predecessor policy. If reverting the migration would drop accepted holdings/receipts, explicitly refuse that downgrade. [VERIFIED: backend/app/models/{price,trade}.py, backend/alembic/sql/0030_bond_trading.sql, CLAUDE.md] [Recommendation]
- Mirror grants/inventory and preflight in `backend/app/db/{portfolio_bootstrap,dev_bootstrap,portfolio_migrate,schema_contract}.py` and `deploy/db/bootstrap-roles.sql`. Verify exact checked migration source, table/function/sequence owners, catalog/default ACL and applied ACL on fresh and populated successor. Two finite dev revision ranges in `dev_bootstrap.py` end at `range(7, 32)`. Extend deliberately and keep predecessor proofs. Use `birja_app` read access to observations plus insert/read of fill facts, `birja_scheduler` read/append to observations and restricted reservation status updates, migrator-only enrollment of source authority and schema. Grant only necessary sequence and trigger/function privileges. Keep app quote writes, scheduler fill writes, public mutation and changing retained facts denied. [VERIFIED: listed bootstrap modules, deploy/db/bootstrap-roles.sql and 29-02-PLAN.md] [Recommendation]
- `0030`'s replaced `check_stock_fill_integrity` admits crypto/bond only to bypass deferred stock-specific facts without admitting forged stock artifacts. Extend its narrow sibling path when the new metal-specific deferred trigger requires matching immutable metal facts. Keep the open-owner check and all stock/bond invariants, prove metal facts cannot be attached to a nonmetal. Give metal ledger and facts the same immutable protections as bonds and validate scoped identity, exact price/as-of, fee, signed cents, position and basis invariants. Use the explicit half-even rule in SQL at the corresponding money boundary. `trades.mid_price` and `trades.exec_price` are already `NUMERIC(20,8)`. Require an admitted close to round-trip exactly at that scale (trailing zero precision is fine). Refuse unrepresentable input before publication and never silently persist a different execution price. [VERIFIED: backend/alembic/sql/0030_bond_trading.sql, backend/app/models/trade.py, backend/app/services/trade_math.py] [Recommendation]
- Preserving earlier capability is separate from recognizing the successor. Amend `schema_contract.SUPPORTED` so shifting `CURRENT_PORTFOLIO_REVISION` preserves explicit older `0031` entry for portfolio/daily/bond, admits successor for bond payment, and has a dedicated `metal` capability. Trace consumers in the following table for exact capability-aware changes. [VERIFIED: backend/app/db/schema_contract.py] [Recommendation]

| Existing dependency | Preserve and test on `0032` |
|---|---|
| `services/portfolio.py`, `services/event_history.py`, `services/bond_markets.py` | Exact comparisons with `0031` currently select the payment-aware projection, History ranks, and bond contract context. Preserve these behaviors on the successor, and keep the old `0030` code path meaningful. [VERIFIED: named modules] |
| `tasks/bond_publish.py`, `tasks/bond_payments.py`, `tasks/portfolio_daily_values.py` | Bond publisher has both exact admission and registered payment-contract branch. Payment and portfolio daily use schema consumers, therefore need successor authority. Exercise bonds, pending/paid amounts, daily chart semantics and History on real roles. [VERIFIED: named modules and schema_contract.py] |
| `tasks/stock_dividend_activation.py`, `tasks/stock_catalog_import.py`, guarded action/dividend bootstrap in `dev_bootstrap.py` | Extend finite admitted revisions and verify checksum/privilege parity where those paths depend on schema. Preserve stock dividend activation configuration and catalog publication without starting a live provider. [VERIFIED: named modules] |
| `docker-compose.yml`, `backend/Dockerfile`, `deploy/tests/{test-dev-bootstrap,run-stock-browser}.py`, `frontend/e2e/stock-trade-fixture.py` | The dev entrypoint migrates to current head and the backend build copies migrations. The guarded browser fixtures and bootstrap scripts hardcode `0031` at several entry points. Bind candidate checks to `0032` and keep historic fixture lanes on their appropriate predecessor. Add metals to both dedicated and default browser suites. [VERIFIED: named files] |
| `docker-compose.prod.yml`, `deploy/deploy*.sh`, `deploy/backup-snapshot.py`, retained recovery tools and CI archive stage | Keep production and predecessor recovery on their authorized release bindings. Baseline retained archive, source and role proofs are exactly `0031`. Preserve the existing `current0031` receipt/image binding and exact-revision dual-role fixtures, including `deploy/tests/dividend-execution-fixture.py` and `deploy/tests/run-portfolio-validation.py`. Keep historic checks on their bound predecessor using its retained source/images. Carry successor recovery/tooling and rollout admission forward to Phase 35. [VERIFIED: named files, .github/workflows/ci.yml, .planning/ROADMAP.md] |

### 3. Confirmation and receipt under the shared account lock

1. Serve authenticated `GET /api/v2/metals` and an explicit owned-active `/api/v2/portfolios/{portfolio_id}/metals/{symbol}/trade` context, preview, confirm, and receipt lookup. Follow v2 bond `PrivateRoute`, no-store, schema admission, typed response models, CSRF on POST, plain domain codes, and existing auth dependencies. Preserve unauthenticated/wrong-owner behavior. [VERIFIED: backend/app/api/v2/{router,bonds,bond_trades}.py] [Recommendation]
2. Build one pure projection for preview and final execution. Use exact positive `Decimal` quantity up to ledger limits in `0.001` increments, same source close for both sides, zero added spread and fees. Apply `q2(quantity * close)` once and refuse zero cents. Bound cash/quantity/basis results, check shortfall and forbid negative values. Reuse existing cost-basis calculation for the signed cash movement, making a full sell zero quantity and zero cost basis. Use exact monetary strings. [VERIFIED: backend/app/services/{trade_math,bond_trade_math,bond_trading}.py, CLAUDE.md and 33-CONTEXT.md] [CITED: https://docs.python.org/3.14/library/decimal.html] [Recommendation]
3. Bind a versioned preview token to owner, selected portfolio, metal, side, normalized quantity, immutable quote ID, price/date/basis, review revision and exclusive deadline. Reuse existing HMAC signer/key and constant-time comparison with a metal-specific version/domain. Pin it to a short maximum and the earlier quote/review expiry. Reacquire the canonical `accounts.id/user_id AND closed_at IS NULL` row `FOR UPDATE` and refresh identity state. Check the original user-wide idempotency key before current quote and availability logic. Lock/read and fence the exact executable evidence after the account lock, recompute cash, quantity and deadline, and reject a changed quote even when price alone matches. Avoid a check-then-write publication race. Use a transaction-scoped PostgreSQL advisory lock in a dedicated namespace for each fixed symbol. Confirmation takes account→metal and publication takes only ordered metal locks, with no grants to update shared registry rows. Follow `bond_authority.lock_bond_issue` for the bound advisory lock. Capture a fresh clock after waiting for both. Check deadline before committing; never hold network I/O in the transaction. [VERIFIED: backend/app/services/{bond_trading,stock_trading,trading,trade_idempotency}.py] [CITED: https://www.postgresql.org/docs/18/explicit-locking.html] [Recommendation]
4. Atomically update shared account cash, holding quantity/basis, insert normal trade and scoped metal facts. Keep the original confirmation digest and receipt cash/ounces result, resolved via immutable price evidence even after different current prices/review expiry. Use the shared `(user_id,idempotency_key)` unique race boundary; only its named constraint triggers replay logic after rollback. Return the original result or a controlled mismatched-key conflict. Allow receipt lookup only from matching authorized active portfolio and metal. Distinguish linked no-fill refusal from uncertain network result; the latter retains the original request key for recovery and never auto-confirms again. [VERIFIED: backend/app/services/{bond_trading,trade_idempotency}.py, backend/app/models/trade.py, 33-UI-SPEC.md] [Recommendation]

### 4. Discovery and compatibility before Phase 34

- Reuse `MarketsPage.tsx` and the existing list/detail, final Metals tabs order, portfolio target boundary, and trade workspace CSS. Model browser API parsing and route wiring on `frontend/src/api/bonds.ts`, `App.tsx`, `PortfolioSwitcher.tsx`, `useBondTrade.ts` and `BondTradePage.tsx`. Create a separate metal order projection/client model without bond issue search, face units, chart controls or model accrual logic. Keep only the controls in `33-UI-SPEC.md`, including exact string price, troy ounce suffix, cash or owned ounces, one primary action, and provider/licence links. Do not duplicate portfolio labels or create dynamic live quote tabs. [VERIFIED: 33-UI-SPEC.md, frontend/src/{pages,api,hooks}, design-system/birja/MASTER.md] [Recommendation]
- Handle target generation and late responses explicitly in the existing portfolio target/pending authority pattern. Preview becomes unusable after edit, switch, source state or expiry. Keep typed draft where appropriate, require a new click on a replacement and recover a lost committed response against its original book. Use stable skeletons, a single actionable reason, mobile focus/return, keyboard operation and native recorded 200% zoom where supported. [VERIFIED: 33-UI-SPEC.md, frontend/src/{pages/BondTradePage.tsx,hooks/useBondTrade.ts,components/PortfolioTargetBoundary.tsx}] [Recommendation]
- Pass actual positive metal positions through completeness without pricing them. Use a narrow unavailable metal holding with `mid`, `as_of`, current value and allocation unset. Reuse existing per-position counting and preserve known cash, nonmetal values, prior History, shared selectors and chart history. Extend strict schema/client parsers and formatter branches intentionally so an unknown `asset_class` neither breaks the page nor looks like crypto. Apply the same completeness result in overview and daily capture so a net cash change cannot create a complete-looking dip in the chart. Phase 34 adds priced valuations, chart capture and metal History. [VERIFIED: backend/app/services/{portfolio,portfolio_math}.py, backend/app/schemas/{portfolio,portfolios}.py, frontend/src/api/portfolio.ts, 33-CONTEXT.md] [Recommendation]

## Don't Hand-Roll

| Problem | Reuse |
|---|---|
| UTC calendar, qualification and exact math | Existing metal policy and parser behavior, stdlib UTC/date, Decimal arithmetic and repository `q2`/basis rules. Avoid binary floats, exchange calendars or separate daily logic for rates. [VERIFIED: backend/app/{services,tasks}/metal_qualification.py, backend/app/services/trade_math.py] |
| Persistent dispatch and receipt replay | PostgreSQL unique keys and the shared ledger `FOR UPDATE` with existing `trade_idempotency`. Avoid Redis-only reservations, a second cash table, polling from previews, or automatic re-confirmation. [VERIFIED: backend/app/services/{trading,bond_trading,trade_idempotency}.py] |
| Browsing and auth | Existing private versioned routes, portfolio picker, React market pane and guarded real browser runner. [VERIFIED: backend/app/api/v2/bond_trades.py, frontend/src/App.tsx, deploy/tests/run-stock-browser.py] |

## Runtime State Inventory

| Category | Observed baseline | Planned impact |
|---|---|---|
| Stored data | `0031` coin identities, existing portfolios and finance/activity evidence, source authority, valuation rows. [VERIFIED: backend/alembic/sql/0031_bond_payments.sql, backend/app/db/portfolio_bootstrap.py] | Additive schema and seeded instrument registry only. No backfill/reclassification of existing assets, owners, funds, trades, dividends, coupons or captures. Prove a populated successor with before/after controls. |
| Live service config | Production's checked release/config and retained recovery are outside isolated candidate scope. Dev Compose executes `dev_bootstrap --migrate`. Existing scheduler config lives in `SchedulerSettings`. [VERIFIED: docker-compose{,.prod}.yml, backend/app/tasks/scheduler.py] | Add a bounded compatible configuration contract. Keep Phase 35 cutover separate and test local scheduler and both finite role sets. No host files inspected. |
| OS registrations | Existing scheduler is a Compose service. Phase 33 has no separate systemd timer or host cron dependency in the reviewed docs. [VERIFIED: docker-compose{,.prod}.yml, .planning/ROADMAP.md] | Dispatch within current scheduler; record no new host registration needed in isolated phase. |
| Secrets / environment variables | The selected CSV is keyless. Current preview signer uses normal app settings. [VERIFIED: 32-QUALIFICATION.md, backend/app/services/bond_trading.py] | No provider secrets, no user credentials, and no new key provisioning. Inject synthetic test authority only via guarded fixtures. |
| Build artifacts / installed packages | Backend image builds from committed lock and packages Alembic SQL. Browser runner guards candidate source and containers. Predecessor recovery has its own exact source/archive binding. [VERIFIED: backend/Dockerfile, deploy/tests/run-stock-browser.py, deploy/backup-snapshot.py] | Build new test/runtime image contents with `0032`; retain predecessor evidence and defer new release recovery proof to Phase 35. |

## Common Pitfalls

| Failure mode | Early verification |
|---|---|
| CSV grows, sends wrong content or repeats the prior close | Test >3-year valid body, missing/wrong length, exact limit plus one, invalid headers, oversized cells, duplicate dates, stale/future/flat carries and expired authorization. Verify no overwrite or bumped deadline. [VERIFIED: 32-QUALIFICATION.md] |
| Retry startup and worker overlap double count the budget | Test reserve-before-dispatch, crash after commit, parallel workers, first-window missed, all-success skip, one-metal retry, and next UTC day. Assert both actual dispatch count and durable slot count. [VERIFIED: 33-CONTEXT.md] [Recommendation] |
| Valid preview becomes stale while waiting for the account or publication lock | Race a changed admitted observation and expiry under held transaction lock. Assert no trade or cash movement until another explicitly confirmed preview. [VERIFIED: 33-CONTEXT.md, backend/app/services/bond_trading.py] [Recommendation] |
| Shared `NUMERIC` silently rounds an exact price or allows a zero-cent sell | Round-trip price equality and half-even ties checked independently in Python and real PostgreSQL. [VERIFIED: backend/app/models/trade.py, backend/app/services/trade_math.py] |
| Phase 33 reports the whole portfolio as complete, or drops bond/current stock capability | Route tests in actual `0032`, including Overview, previous History, chart capture and bond payments. Check historical `0031` shape and expected roles separately. [VERIFIED: backend/app/services/{portfolio,event_history,bond_markets}.py] [Recommendation] |
| A passing preview or intercepted browser request is mistaken for actual fill readiness | Record identities and observed receipt/ledger state from the real built API and restricted DB using a synthetic provider response as the only stub. Record live operations as Phase 35. [VERIFIED: deploy/tests/run-stock-browser.py, 29-08-PLAN.md] |

## Code Examples

Reserve the single dispatch before I/O, adapted to the repository's async database access. A commit finalizes the durable reservation. [CITED: https://www.postgresql.org/docs/18/sql-insert.html]

```sql
INSERT INTO metal_collection_attempts (utc_day, slot, reserved_at)
VALUES (:utc_day, :slot, :reserved_at)
ON CONFLICT (utc_day, slot) DO NOTHING
RETURNING utc_day, slot;
```

Use the shared cents function with precision sufficient for a quantity multiplied by a price. The fixed source record, checked separately, remains exact. [VERIFIED: backend/app/services/trade_math.py] [CITED: https://docs.python.org/3.14/library/decimal.html]

```python
with localcontext(prec=50):
    gross = q2(quantity * eligible_close)
    if gross <= 0:
        raise TradeRefused("zero_cent_order", "This quantity settles to less than one cent.")
    cash_delta = -gross if side == "buy" else gross
```

## Assumptions Log and Open Questions

- The CSV width is a conservative enforced envelope based on the documented fields and Phase 32's 64-character numeric field bound. This research verified current documentation and the qualified packet. Fresh raw bytes were unavailable through the web tool and shell DNS. Establish current exact widths at the next authorized live-proof window if useful. Phase 33 verification uses the isolated application and a test transport. [VERIFIED: research fetch results, backend/app/tasks/metal_qualification.py and 32-QUALIFICATION.md] [CITED: https://worldspotrate.com/data/]
- The publisher says daily after midnight UTC and publishes no minute-specific guarantee in the reviewed policy. `00:15Z`, `03:55Z`, grace, aging and oversize response are explicit Birja behavior. Test clean and late publication with a fixed clock; Phase 35 measures actual candidate operation. [CITED: https://worldspotrate.com/data/] [VERIFIED: 32-QUALIFICATION.md]
- The checked source review expires on `2027-01-09T13:42:31.598464Z`, from `32-QUALIFICATION-INPUTS.json`. Use its recorded approved scope when wiring the dated runtime contract. Test its exclusive boundary and later renewal separately from the already admitted quote/fill rights. Populate isolated execution with explicit qualified fixtures and refuse in runtime if the review is absent or outdated. [VERIFIED: backend/app/services/metal_qualification.py, 32-QUALIFICATION.md and 32-QUALIFICATION-INPUTS.json]

## Environment Availability

| Dependency | Evidence | Phase execution |
|---|---|---|
| Python/uv and backend venv | Python 3.14.9 in the isolated worktree venv, uv 0.13.5. [VERIFIED: local version probes] | Use the locked offline `uv run --offline --locked --no-sync` commands when venv contains the required groups. |
| Node/npm | v24.22.1 and npm 11.19.1 in the planning shell. No worktree `frontend/node_modules` recorded here. [VERIFIED: local version/path probes] | Use existing lock and guarded built runner. No new dependency decisions. |
| Docker/Compose and datastores | CLIs Docker 29.2.1 / Compose v5.0.0 available. The project fixture pins PostgreSQL 18.7 and Redis 8.10.3. Daemon/datastore availability remains for execution. [VERIFIED: local version probes] | Use the current runner's uniquely owned disposable network, database and Redis. Establish actual daemon and candidate availability at execution. |
| External data | Latest official product docs available. Exact live CSV access in planning shell unavailable. [VERIFIED: web and local read probes] | Use checked Phase 32 measurements and isolated deterministic fixtures. No live dependency in automated tests. |

## Validation Architecture

**Framework and configuration** — pytest 9.1.1 with pytest-asyncio and branch coverage in `backend/pyproject.toml`, Vitest 5.0.5 plus Playwright 1.64.1 in `frontend/`, and real Compose/browser fixtures in `deploy/tests`. Existing GSD config enables Nyquist validation. [VERIFIED: current lockfiles, .planning/config.json and .github/workflows/ci.yml]

| Requirement | Observable assertion | Phase command / test artifact |
|---|---|---|
| METAL-03 | Three instruments; UTC date in two browser zones; display entitlement distinct from order eligibility; stable selection and one attribution | `cd frontend && npm run test -- src/pages/MarketsPage.test.tsx` plus proposed `frontend/e2e/metal-trades.spec.ts`. Markets tests exist; new coverage Wave 0. |
| METAL-04 | 2 MiB stream cap and warning, two attempts under competing workers/restart, no expired review/late publication, admission advances independently | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_metal_qualification.py tests/test_metal_scheduler.py`. Qualification suite exists; scheduler matrix and real role fixture Wave 0. |
| METAL-05, METAL-06 | Exact `0.001` buy and sell preview and actual six fills; independently computed cash amounts, receipt labels, immediate reuse in same book, zero commission | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_metal_trade_math.py tests/test_metal_trade_api.py`, followed by proposed `python3 deploy/tests/run-stock-browser.py --suite metals`. New test files and suite selector Wave 0. |
| METAL-07 | Different quote identity or expiry after lock changes nothing. Require explicit second confirm. Portfolio switch and lost response preserve original authority | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_metal_trading.py tests/test_metal_trade_api.py` and real PG plus Playwright refusal/recovery paths. New tests Wave 0. |
| METAL-08 | Crypto/stock/bond/metal shared account contention permits at most the affordable subset. Real database proof includes cross-asset key collisions, deletion, insufficient cash/ounces, malformed quantity, zero-cent and oversight of incomplete valuation | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_metal_trading.py tests/test_portfolio_valuation.py tests/test_portfolio_stock_trading.py tests/test_portfolio_strategy_lifecycle.py`. Verify financial concurrency under both scoped roles in PostgreSQL. Add focused Wave 0 tests. |
| METAL-09, METAL-10 | Duplicate returns exact original cash and ounces after newer quote, review expiry, reconnect and restart. Inconsistent payload, book, user and symbol refuse. Check retained records and six trade results via independent query | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_metal_trade_api.py tests/test_metal_trading.py` plus `--suite metals` real-browser confirmation loss. Wave 0. |
| Compatibility | Fresh and populated `0031→0032` with same earlier identities/rows/cash, exact role ACL/fingerprints, stock/bond/dividend admin, closure, existing History and valuations; explicit unknown or partial schema refusal | `docker build --target test-builder -t birja-backend-test:phase33-0032 backend` then `python3 deploy/tests/test-dev-bootstrap.py --image birja-backend-test:phase33-0032` after adding the `0032` lane. Run existing `python3 deploy/tests/test-portfolio-browser-contracts.py`, `python3 deploy/tests/test-portfolio-validation-contracts.py`, and active `--suite bonds` / `--suite catalog` lanes. |

[VERIFIED: baseline `.github/workflows/ci.yml`, `deploy/tests/{test-dev-bootstrap,test-portfolio-browser-contracts,test-portfolio-validation-contracts,run-stock-browser}.py`, `backend/tests/`, `frontend/package.json` and `29-08-PLAN.md`. Proposed artifacts are labelled Wave 0.]

**Wave 0 gaps**

- Add narrow tests per row above, including the missing candidate migration/grants, provider/restart, financial/API and full-stack browser lanes. Reuse existing composing/role guard and authenticated fixture setup. Reuse actual code, app, scheduler and PG; fixture only the external HTTP response/clock, name the temporary stack and use known synthetic identities. [Recommendation]
- Independent oracle with Phase 32 recorded sample and fixed UTC time: `0.001` XAU at 3832.465 gives $3.83, XAG at 46.9825 gives $0.05, XPT at 1390.015 gives $1.39. From $10,000.00 buys leave $9,994.73 with one `0.001` holding each. Matched sells return $10,000.00 and zero quantity/basis. The browser case should also use another strategy so its difference from untouched cash is visible. Accumulate an exact half-even tie separately. [VERIFIED: 32-QUALIFICATION.md, 33-UI-SPEC.md and independent decimal arithmetic]
- Test real Postgres fresh and populated `0031→0032` in a similarly restricted candidate with before/after cash, active/closed records, fills, quote authorities, dividends, coupon/principal and names anchored to synthetic seed. Verify exact candidate source and image IDs and actual app/scheduler test roles. Include direct scoped table/function inventory verification and deny inappropriate operations via benign isolated checks. [Recommendation]

**Sampling** — Per task run the focused quick command in the table and relevant lint/type check. Each merged wave uses the affected module suites. The integrated gate runs the real metals Browser and DB paths, existing backend and frontend suites, scoped cross-asset continuity, and the current thresholds and gates. Extend the existing 100% critical include list for new money/trade/auth code and preserve 80% overall. Run native 200% in a real browser as specified by Phase 33. Record equivalent reflow separately if the environment cannot set native zoom. [VERIFIED: CLAUDE.md, 33-UI-SPEC.md, .github/workflows/ci.yml, 29-08-PLAN.md] [Recommendation]

### Proposed plan grouping

1. Add `0032`, model constraints/invariants, exact authority and populated predecessor migration fixtures. [VERIFIED: `29-01-PLAN.md`, `29-02-PLAN.md`]
2. Implement qualified bounded scheduler collection, PostgreSQL reservations and publish logic, read-model state and provider contract tests. [VERIFIED: `32-QUALIFICATION.md`, `backend/app/tasks/scheduler.py`]
3. Implement exact trade math, persistence, API, post-lock reprice and immutable retry/receipt tests. [VERIFIED: `29-06-PLAN.md`, `backend/app/api/v2/bond_trades.py`]
4. Carry forward predecessor consumers, incomplete interim projection, and actual restricted-admission compatibility. [VERIFIED: `29-04-PLAN.md`, `backend/app/db/schema_contract.py`]
5. Implement Markets and ticket in the approved design with typed API, target-safe reconciliation and focused browser-facing tests. [VERIFIED: `33-UI-SPEC.md`, `frontend/src/pages/MarketsPage.tsx`]
6. Run isolated real browser and data acceptance, scoped review and phase verification using combined exact candidate evidence. [VERIFIED: `29-08-PLAN.md`, `deploy/tests/run-stock-browser.py`]

## Security Domain

| Applicable control (OWASP ASVS 5.0) | Phase evidence |
|---|---|
| V2 validation and business logic | Finite fixed-point input, exact size/range checks before mutation, scope token, bounded source, refusal without financial effect. |
| V3 web frontend and V4 API | Existing authenticated private routes and CSRF, trusted attribution URLs, escaped text, typed exact money strings. |
| V6 authentication, V7 session, V8 authorization | Reuse established app auth/session. Lock and recheck selected owned active book, non-disclosing receipt lookup, narrow repo-authority grants. |
| V11 cryptography, V12 secure communication, V16 logging | Reuse preview HMAC and TLS transport, no supplier secrets, sanitized counters and correlation IDs. |

[CITED: https://github.com/OWASP/ASVS/tree/v5.0.0/5.0/en] [VERIFIED: CLAUDE.md, backend/app/api/v2/bond_trades.py and backend/app/services/bond_trading.py] [Recommendations from repo threat boundaries]

| Boundary | Risk | Defensive proof |
|---|---|---|
| WorldSpotRate → scheduler | stale data, unexpected payload, excess bytes or retries | Qualified exact route, enforced time and size, durable UTC slots, source and expiry checked after poll. Use benign fixture refusals. |
| Scheduler → observations | wrong provenance or overwrite | Scope and role controls, immutable instrument/date admission, no app write access, preserve last good deadline. |
| Browser → owned ledger | wrong book, stale confirmation, double spend, replay identity mismatch | Cookie/CSRF, scoped HMAC and authority, account serialization plus original immutable receipt. Verify benign wrong-owner and conflict outcomes with zero state change. |
| Migration → restricted runtime | silently disabled existing lane or elevated authority | Exact `0031` and `0032` manifests, check both bootstrap variants and real backend/scheduler roles, prove nonmetal compatibility. |

## Sources and Metadata

- [Phase 33 context](33-CONTEXT.md), [UI specification](33-UI-SPEC.md), [requirements](../../REQUIREMENTS.md), [roadmap](../../ROADMAP.md), [Phase 32 qualification](../32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md), [verification](../32-qualify-precious-metal-sources-and-prices/32-VERIFICATION.md) and [v1.8 architecture](../../research/v1.8/ARCHITECTURE.md).
- [WorldSpotRate daily dataset and licence](https://worldspotrate.com/data/), [composite methodology](https://worldspotrate.com/methodology/), [general site terms, amended 2026-11-19](https://worldspotrate.com/terms/), and [CC BY 4.0 legal code](https://creativecommons.org/licenses/by/4.0/legalcode.en). Reading scope is the qualified daily dataset.
- [PostgreSQL insert and conflict behavior](https://www.postgresql.org/docs/18/sql-insert.html), [row-level locks](https://www.postgresql.org/docs/18/explicit-locking.html), [HTTPX streaming](https://www.python-httpx.org/async/#streaming-responses), [Python Decimal](https://docs.python.org/3.14/library/decimal.html), and [OWASP ASVS 5.0](https://github.com/OWASP/ASVS/tree/v5.0.0/5.0/en). Context7 tooling and CLI were unavailable, so framework mechanics were checked against first-party docs and the locked repository implementation. [VERIFIED: tool and CLI discovery]
- High confidence in existing stack and architecture. Medium confidence in future source width/time because it is outside Birja's control. Recheck provider product and review at execution and Phase 35 activation, and use the persisted policy rather than a newer implied entitlement. [VERIFIED: 32-QUALIFICATION.md; recommendation]
