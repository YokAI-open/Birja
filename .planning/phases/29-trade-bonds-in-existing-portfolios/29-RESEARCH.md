# Phase 29 — Trade bonds in existing portfolios

**Researched** 2026-12-06. **Confidence** High for verified repository contracts and the Phase 28 evidence. Medium for the proposed implementation until the isolated candidate runs.

<user_constraints>
## User Constraints

- **D-01:** Use qualified nominal fixed-coupon U.S. Treasury and reviewed corporate USD issues. Show source, observation date and modeled price per $100 face where the price informs a trade.
- **D-02:** Preview a valid face lot with clean cash amount, accrued interest, any applicable coupon adjustment and exact virtual USD cash change. Block unresolved entitlement windows. Use zero fees and added spread, with immediate settlement and sale proceeds.
- **D-03:** Requalify from current terms, source evidence, clock and eligibility on preview and fill. Changed terms, price, portfolio or eligibility require a fresh preview and separate confirmation.
- **D-04:** Use the existing selected owned portfolio and its shared stock, crypto and bond cash limit. Commit cash, position and a recoverable receipt atomically. Replay the exact authorized request without duplicate effects and refuse a different payload or portfolio under the same key.
- **D-05:** Use the existing Markets and ticket workspaces with the current Birja design system. Show the portfolio selector once, prioritize bond identity, price and the available action, and preserve the signed-in portfolio target through preview and receipt.

Phase 30 handles coupon and maturity credits, portfolio bond valuation and
History. Phase 31 handles release CI, recovery and acceptance on the serving
production version. Phase 29 already needs a safe migration, retained fill
evidence and a production-shaped candidate test.
</user_constraints>

## Summary

Build one end-to-end buy and sell lane for the reviewed Treasury and Northern
Trust issues. Reuse shared account, holding, trade and order-key constraints.
Version bond terms, observations, availability and exact receipt evidence
independently of stock ownership and execution facts. The first bond write
must leave the existing portfolio and History screens functional. The
qualification proof from Dec 6 is historical and cannot activate today’s
runtime. [VERIFIED: Phase 28 qualification, Trade model, schemas and readers]

## Architectural Responsibility Map

| Capability | Primary tier | Boundary |
|---|---|---|
| Issue data, calendar, current version | Restricted publisher and PostgreSQL | Admit normalized, scoped Phase 28 shapes. Atomically publish one cohort at a time. |
| Search, preview, confirm, receipt | Authenticated API and services | Reuse an existing owned portfolio. Server computes money and eligibility. |
| Fill, lot, basis and retry authority | PostgreSQL transaction | Serialize against the same portfolio cash row and enforce the global user key. |
| Trade workflow | React | Reuse portfolio target fencing and query client. Display server results and an explicit confirm action. |
| Legacy Portfolio and History | Existing read services | Keep current typed contracts and incomplete totals until Phase 30 adds native bond views. |

## Storage and migration

- Use an additive migrator-owned `0030` revision from `0029`. Allow `coins.asset_class='bond'` only with null Kraken mapping. Keep the existing stock-catalog symbol guard and stock/crypto IDs. Use a short reserved internal uppercase registry symbol such as `BOND1` or `BOND2` and a separate stable public issue key from Phase 28. Do not equate issuer, stock symbol and bond issue. Create bond issue, immutable normalized input versions and immutable per-fill facts, with composite owner/instrument foreign keys to the shared trade and one facts row per fill. Account and holding money checks remain authoritative. [VERIFIED: models/price.py, models/trade.py, models/user.py, Phase 28 input shape]
- **Required compatibility change.** The inherited `stock_fill_integrity` deferred trigger on shared trades calls the 0017 function `check_stock_fill_integrity()`. Only crypto presently escapes the stock facts and movement checks. A bond trade will otherwise fail on commit. Add the narrow bond escape for a bond trade carrying no stock adjuncts, keep the stock path intact and add bond-only paired deferred checks on trade and facts. Reject mismatched or orphan facts and unpaired bond fills at commit. Use the existing active-portfolio finance guards, DB immutability and `SELECT, INSERT` only for receipt facts. Retain the exact preflight and ACL checks. [VERIFIED: alembic/versions/0013_stock_execution.py, alembic/sql/0017_stock_portfolio.sql, alembic/sql/0026_stock_catalog_execution.sql]
- Update new-revision admission and bootstrap through `portfolio_bootstrap.py` current revision, hashes, preflight and grants, `portfolio_migrate.py` fixed source hashes and finite predecessor/successor revision set, `dev_bootstrap.migration_objects`, `_authorize_portfolios`, and `schema_contract.require_schema` consumer mapping. Preserve historical `0029` admission with explicit sets where still supported. `stock_dividend_activation._REVISION` and `stock_catalog_import` enumerate exact revisions. Admit 0030 only after preserving successor-specific exact schema, launch date, grants and stock behavior. Keep the prior 0029 proof as a predecessor lane. [VERIFIED: named files and functions]
- Run a populated PostgreSQL predecessor migration and a fresh restricted candidate boot. Use exact current app and scheduler privileges. Verify pre-existing balances and rows, scheduled dividend policy, retained receipts, and signed-in endpoint operation. Refuse downgrade with bond financial rows or retained evidence. Release-specific backup projections, CI rollout and real host checks remain Phase 31, with a recorded 0030 handoff. [VERIFIED: existing sealed schema/recovery patterns]

## Admission and market rules

1. **Current source entry point.** Reuse `ReplayIssue`, terms revision hash and benchmark checks in `app/tasks/bond_qualification.py` and the pure `qualify_issue()` service. Extract a reusable one-issue validation boundary as needed. The archival replay requires both cohorts at its recorded as-of. A production-shaped candidate must load a separately published current version through the same admission path. Use a protected CLI under the existing authenticated migrator or equivalent narrow publisher to publish one reviewed cohort atomically. No HTTP write endpoint or public-provider request in the order transaction. Persist active input by stable issue and keep previous published input versions immutable. Same-version import is a no-op, invalid or partial input leaves the other issue untouched. Test an update after boot with no restart. [VERIFIED: Phase 28 replay and collection, existing restricted migration workflow]
2. **Operating path.** Keep collector, HQM numeric verification and normalization outside the API. Document executable collection/normalization/review/publish commands and how the normal runtime consumes an accepted input, including a finite stale or missing reason. Reuse Phase 28’s current/previous CMT month option as needed. Daily CMT uses the verified `18:00 America/New_York` publication clock, one eligible publication-slot grace and seven-calendar-day cap. Monthly HQM uses tenth following-month publication business slot, two slots grace and 50 calendar days. Apply terms and use-review validity independently. Never derive freshness from download time or fixed archived dates. Derive reviewed future calendar coverage from current official material and block with precise reasons outside coverage. Candidate test loads deterministic admitted records through the ordinary publication mechanism; archive replay is separate evidence. Phase 31 should bind actual refreshed source versions and automate/operationalize recurrent readiness. [VERIFIED: Phase 28 qualification cadence, calendar, and purpose bounds]
3. **Order session recommendation.** Publish a Birja simulator policy `09:30–16:00 America/New_York`, start-inclusive and end-exclusive on reviewed U.S. fixed-income market dates. Use a versioned SIFMA U.S. holiday/early-close calendar to remove full closures and shorten session, for example 2026-12-24 and 2026-12-31 close at 14:00 ET and 2027-01-01 closed. Request clock is server-authoritative UTC. An absent coverage date yields an unavailable reason, with next-open displayed only when verified. SIFMA supplies recommendations for government and corporate bonds, so label regular hours as Birja simulator policy. Keep order windows separate from provider publication times, New York bank/Fed payment days, and issue-specific contractual entitlement. [CITED: SIFMA holiday recommendations and official announcement]
4. **Entitlement.** Retain Phase 28 nominal and actual cash dates and ownership cutoffs. The existing `hold_from_cutoff_to_payment` path refuses both sides during uncertain adjustment windows. Preserve actual post-lock fill eligibility time and signed face/after-basis facts for later cutoff replay. Preserve per-issue contractual cutoffs, including a conservative simulation-only Treasury hold grounded in the reviewed payment convention. Use eligible date, source and individual issue status together. [VERIFIED: Phase 28 terms, services/bond_qualification.py]

## Exact cash and durable confirmation

- Use the existing `accounts.id` lock on the authenticated owned active root. Crypto `trading.execute` locks account first then holding. Curated stocks `stock_trading.execute` and catalog stocks `stock_catalog_trading._execute_once` acquire their stock gates before that same row; closure's SQL acquires stock gates before `FOR UPDATE` on the same row. Bond writer/publisher may serialize a stable bond issue using a single namespaced transaction advisory lock; acquire it before the account/holding when needed. The publisher uses the issue lock without consulting account rows. Bond paths never take stock locks. Read/apply under the locks and use a server time sampled after any waits. Recompute just before recording a fill, including ownership, eligibility, price and exact execution inputs. Avoid `transaction_timestamp()` for post-lock checks. [VERIFIED: named transaction functions and 0023 closure SQL] [CITED: PostgreSQL 18 explicit locking]
- Bind a short-lived authenticated confirmation lease to owned portfolio, issue, side, canonical face, exact displayed cash/price economics, input-generation digest, terms calendar/model revision, valuation date and applicable authority deadline. Use the existing server HMAC preview lease pattern with versioned bond domain separation. Cap the lease by session close, source/terms horizon and any earlier relevant eligibility change. On any mismatch return re-preview-required or a displayable refusal without changing funds or position. Never confirm the replacement automatically. [VERIFIED: stock_catalog_trading.PreviewLease and current Phase 28 qualification boundary]
- Compute clean and dirty USD from unrounded `Decimal` per $100 times face/100. Round dirty cash once to cents with existing `q2` half-even. Display rounded clean cash and accrued as dirty minus displayed clean so the preview reconciles to cents. Record exact accrued and clean amounts separately. Generic shared trade stores `quantity=input_value=face`, `input_kind='quantity'`, zero fee, and q8 per-$1 clean mid and dirty execution price; exact retained per-$100 strings and model input are the bond cash reconstruction authority. Never recompute cents from the rounded generic columns. Reuse `cost_basis_after`: buy adds actual cents spent, partial sale removes proportional basis (rounded once), full exit resets basis to zero. Require a positive supported lot, and a partial sale must leave a valid tradable lot or zero to avoid trapping a corporate holding below its minimum. Test face boundaries and finite NUMERIC range. [VERIFIED: Phase 28 price math and trade_math helpers] [Recommended monetary projection]
- Use `find_user_trade`, `require_same_order` and unique `(user_id,idempotency_key)`. Match asset lane, portfolio, face, side and original canonical confirmation digest. For an already-authorized identical intent, return the persisted facts before rechecking mutable terms, market or quote inputs. Recheck active ownership before replay. A transport retry or lost response retains the original intent and key; later edits/new confirmed preview use a new key. Every duplicate-key race rolls back then re-reads in a fresh transaction, so different portfolios and stocks/crypto share conflict semantics. Save exact issue and version, price source/observation date, calendar/model, original inputs, cash and face before/after, basis and executed-at in immutable trade facts, with a retained version FK. Test a read after a publisher replacement. [VERIFIED: shared Trade constraint, stock_catalog_trading.execute, lookup_receipt, _replay]
- Existing closure and the bond writer hold the same portfolio row and reject new writes to closed roots; this freezes bond face and retained fill facts. Prove concurrent close versus buy/sell by observing a serial result: a completed fill before close with evidence retained, or a closure before fill with no cash/face movement. Do not change previously issued stock closure/provenance semantics. Phase 30 needs post-lock execution facts and the closed root to apply cutoff/payment rules. [VERIFIED: portfolio_closure, 0023 SQL and generic finance guards]

## Existing read and UI contracts

- The legacy portfolio assembly gets positive holdings in one root-bracketed snapshot. `PortfolioOut`, `PortfolioOverview` and TypeScript `isPortfolio` currently allow only stock and crypto holdings and count unvalued positions from visible rows. Before any buy can create a bond holding, add a backwards-compatible optional `unvalued_bond_count` (omit when zero), computed from positive bond rows in the same snapshot. Keep existing lists and class values correct. Count missing bond marks in total unvalued count and set overall total, gains and allocations unavailable while bond face is held. Expose a single compact bond valuation reason. Preserve known cash, stock and crypto values. Use the same incomplete snapshot for new daily observations, and exercise both strict detail and overview validators plus no-bond old response. Phase 30 adds native bond holdings and values. [VERIFIED: portfolio.py, portfolio_math.py, schemas/portfolio.py, schemas/portfolios.py, api/portfolio.ts, api/portfolioOverview.ts and portfolio_daily_values.py]
- Scope Phase 29 bond receipts to the explicit order receipt path. Exclude bond rows in the SQL source of both existing `history.list_history` and `event_history.list_event_history`, before filters, seek, lookahead and page count. In event History the “all” trade branch currently has no class join and would emit a class rejected by its schema. Keep legacy result formats and cursors usable, including mixed fills and equal timestamps. Phase 30 exposes typed bond History events. [VERIFIED: API v2 History and both services]
- Add Bonds alongside existing Markets choices; separate bond search/detail state and TanStack query keys. Use the Phase 28 internal issue keys as paths and retain external identifiers only where approved coverage allows that field to be shown. Search by issuer or supported issue identifier; use the documented permissions and internal alias for any identifier not authorized for display. Reuse `PortfolioTargetBoundary` or the nested `PortfolioRoute`/target epoch pattern to carry the selected owned portfolio in `/portfolios/:portfolioId/trade/bonds/:issueId`. Mirror the scoped server order in private `/api/v2/portfolios/{portfolio_id}/...` routes. Catalog and quote listings show asset identity, coupon schedule, minimum and increment, modeled per-$100 price plus source and observation date, eligible action or reason. Do not feed bonds through stock quotes, stock chart or crypto fee UI. Use shared `apiFetch` for cookie/CSRF/no-store handling and renderer validation with decimal strings. Show signed cash change plus cash and face after in a recovered or ordinary receipt. [VERIFIED: App router, MarketsPage, stock and catalog trade ticket patterns, phase scope]
- Keep current locked Python/FastAPI/Pydantic/SQLAlchemy, PostgreSQL, Redis, React, React Query, Vite, Vitest and Playwright. No new package, paid provider or database process. Preserve the existing style with the current owner-approved `frontend-design` workflow. [VERIFIED: current package manifests and user scope]

<phase_requirements>
## Phase Requirements

| Requirement | Research support |
|---|---|
| BOND-03 | Current normalized version plus immutable executed facts and independent replay |
| BOND-04 | Reviewed cohort clocks and simulator sessions applied at preview and after locks |
| BOND-05 | Bonds on Markets, stable searchable identity, details and dated model source |
| BOND-06 | Server dirty cash preview matching displayed clean and accrued, exact lots |
| BOND-07 | Two-cohort round trip with available sale proceeds and zero fees/spread |
| BOND-08 | Intent lease, exact generations and current eligibility before confirm |
| BOND-09 | Shared account lock, atomic fill, cross-asset/race and refusal checks |
| BOND-10 | Global user key, original immutable receipt recovery and differing-intent conflict |
| BOND-11 | Owned receipt displays issue, signed cash delta and after-state from retained facts |
</phase_requirements>

## Validation Architecture

| Layer | Planned command and evidence |
|---|---|
| Existing guard | Start only the pinned isolated Compose test services with `docker compose -f docker-compose.test.yml up -d --wait`. If default ports are occupied, reuse the existing owned disposable guard that Phase 28 used, with its approved manifest/project and mapped test URLs. Run `cd backend && uv sync --offline --locked --group dev --no-group audit` if the non-audit local toolchain is missing. Configured production and dev URLs are outside test scope. |
| Model, source and launch | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_qualification.py tests/test_bond_trading.py`. Add server session, expiry, cutoff, finite lot, pro-rata basis, arithmetic and version-replacement tests. |
| Guarded API and persistence | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_trade_api.py tests/test_bond_schema.py`. Build same-root simultaneous buy cases against crypto, curated stock and catalog stock; add same-key race across a second root, a forbidden over-sell, both close outcomes, post-wait expiry and persisted historical replay. Stage real populated 0029 predecessor and compare financial/coupon policy before and after restricted migration; use actual Postgres, no mocks for transactions or cash state. Include relevant stock, crypto and portfolio guard regressions. |
| Compatibility | Add positive-bond Portfolio detail, overview and incomplete daily valuation cases; prove 0029-style response compatibility at zero holdings and SQL pre-seek history exclusion under mixed fills. Reuse prior Phase 28 tested math/sources evidence where valid. |
| Browser | `cd frontend && npm test -- src/pages/MarketsPage.test.tsx src/pages/BondTradePage.test.tsx src/api/portfolio.test.ts src/api/portfolioOverview.test.ts`. Add the `bonds` selection to `deploy/tests/run-stock-browser.py` and bounded `frontend/e2e/bond-trades.spec.ts`. Run `python3 deploy/tests/run-stock-browser.py --suite bonds` with isolated pinned services and ordinary bond publication. Act through the actual API/backend and a selected second portfolio. Prove Treasury and corporate buy/sell, receipt after dropped response, stale re-preview, portfolio switch, closed/status UI and adjacent stock/crypto read compatibility. Use the current guard for deterministic fixture time, no new public fixture route or environment clock override. |
| Candidate checkpoint | Bind exact source revision and runtime build, provision both cohorts through the real publish path, record isolated candidate API and browser test results with real SQL and controlled periods, own cash and position results. CI shipping and live-host proof remain explicitly separate. |

**Sampling.** Run affected backend or browser files for each task. Run migration,
contention and real-browser checks after integration. Keep established lint,
type and critical money coverage policy. Use allowed primary-source records
offline in ordinary tests and keep any deliberate live source evidence separate.
New files above are created by the task that tests them.

**Environment.** Docker, uv, Node 24 and npm are installed; backend locked
toolchain and browser cache were located. No services started in this research.
Frontend `node_modules` absent in this worktree; use existing lock and guarded
browser runner image building path. [VERIFIED: local tool and path probes]

## Project Constraints (from AGENTS.md)

Read shared CLAUDE rules and planned artifacts. No direct main/develop writes,
push, merge or deployment approval implied. Preserve independent GSD review and
validation steps. Use the design system and current owner-specified
`frontend-design`; keep scope and tests proportionate. Reuse ledger protection,
guarded Postgres fixtures and deterministic browser verification. Use defensive
review cases and keep provider credentials, order payloads and private records
out of research. [VERIFIED: repository and current session instructions]

## Security Domain

Existing authentication, owner-scoped dependencies, CSRF and private no-store
boundaries apply to every money endpoint. Review tampering of input/preview
identity, lost-response duplication, concurrent negative cash/face, and
authority to write or mutate admission/fill evidence. Control through server
contracts, immutable DB facts, shared row locks and existing restricted roles.
Candidate test verifies financial refusal outcomes without any real transactions.

## Sources

- [Phase 28 qualification](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md) and [verification](../28-qualify-bond-sources-and-prices/28-VERIFICATION.md) — dated curve policy, applicability and independently retained calculations.
- [SIFMA U.S. recommendations](https://www.sifma.org/resources/guidelines/holiday-schedule) and [release with scope](https://www.sifma.org/news/press-releases/sifma-issues-2026-and-2027-fixed-income-recommendations-for-full-early-holiday-closes-in-the-u-s-u-k-and-japan) — 2026/27 holiday and early-close recommendations, verified 2026-12-06.
- [PostgreSQL 18 explicit locking](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS) — row-level semantics, observed 2026-12-06.
- [Source patterns](29-PATTERNS.md) — exact local implementation anchors.
