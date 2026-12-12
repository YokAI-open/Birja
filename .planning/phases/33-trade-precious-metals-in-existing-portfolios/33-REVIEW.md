---
phase: 33-trade-precious-metals-in-existing-portfolios
reviewed: 2026-12-10T17:05:38Z
depth: standard
files_reviewed: 85
files_reviewed_list:
  - .env.example
  - .github/workflows/ci.yml
  - CLAUDE.md
  - backend/alembic/sql/0032_metal_trading.sql
  - backend/alembic/versions/0032_metal_trading.py
  - backend/app/api/v2/metal_trades.py
  - backend/app/api/v2/metals.py
  - backend/app/api/v2/router.py
  - backend/app/core/config.py
  - backend/app/db/dev_bootstrap.py
  - backend/app/db/metal_bootstrap.py
  - backend/app/db/portfolio_bootstrap.py
  - backend/app/db/portfolio_migrate.py
  - backend/app/db/schema_contract.py
  - backend/app/models/__init__.py
  - backend/app/models/metal.py
  - backend/app/models/price.py
  - backend/app/schemas/metal_trades.py
  - backend/app/schemas/metals.py
  - backend/app/schemas/portfolio.py
  - backend/app/services/bond_markets.py
  - backend/app/services/event_history.py
  - backend/app/services/metal_daily.py
  - backend/app/services/metal_markets.py
  - backend/app/services/metal_trade_math.py
  - backend/app/services/metal_trading.py
  - backend/app/services/portfolio.py
  - backend/app/services/portfolio_math.py
  - backend/app/tasks/bond_publish.py
  - backend/app/tasks/metal_qualification.py
  - backend/app/tasks/metal_scheduler.py
  - backend/app/tasks/scheduler.py
  - backend/app/tasks/stock_catalog_import.py
  - backend/app/tasks/stock_dividend_activation.py
  - backend/tests/test_bond_event_history.py
  - backend/tests/test_bond_payment_schema.py
  - backend/tests/test_bond_payments.py
  - backend/tests/test_bond_portfolio_valuation.py
  - backend/tests/test_critical_coverage_config.py
  - backend/tests/test_dev_bootstrap.py
  - backend/tests/test_dividend_authority.py
  - backend/tests/test_dividend_launch_recovery.py
  - backend/tests/test_metal_daily.py
  - backend/tests/test_metal_markets_api.py
  - backend/tests/test_metal_portfolio_compatibility.py
  - backend/tests/test_metal_scheduler.py
  - backend/tests/test_metal_schema.py
  - backend/tests/test_metal_successor.py
  - backend/tests/test_metal_trade_api.py
  - backend/tests/test_metal_trade_math.py
  - backend/tests/test_metal_trading.py
  - backend/tests/test_migrations.py
  - backend/tests/test_portfolio_closure_critical.py
  - backend/tests/test_portfolio_dividend_authority.py
  - backend/tests/test_portfolio_dividends.py
  - backend/tests/test_portfolio_migrate.py
  - backend/tests/test_portfolio_routes.py
  - backend/tests/test_portfolio_schema_admission.py
  - backend/tests/test_portfolio_splits.py
  - backend/tests/test_portfolio_strategy_lifecycle.py
  - deploy/db/bootstrap-roles.sql
  - deploy/tests/dividend-execution-fixture.py
  - deploy/tests/test-dev-bootstrap.py
  - deploy/tests/run-stock-browser.py
  - deploy/tests/test-portfolio-browser-contracts.py
  - deploy/tests/test-portfolio-validation-contracts.py
  - docker-compose.yml
  - frontend/e2e/metal-price-fixture.py
  - frontend/e2e/metal-trades.spec.ts
  - frontend/e2e/stock-trade-fixture.py
  - frontend/src/App.tsx
  - frontend/src/api/metals.test.ts
  - frontend/src/api/metals.ts
  - frontend/src/api/portfolio.test.ts
  - frontend/src/api/portfolio.ts
  - frontend/src/components/PortfolioHoldings.tsx
  - frontend/src/hooks/useMetalTrade.test.tsx
  - frontend/src/hooks/useMetalTrade.ts
  - frontend/src/pages/MarketsPage.test.tsx
  - frontend/src/pages/MarketsPage.tsx
  - frontend/src/pages/MetalTradePage.test.tsx
  - frontend/src/pages/MetalTradePage.tsx
  - frontend/src/pages/PortfolioPage.test.tsx
  - frontend/src/pages/markets.css
  - frontend/src/pages/tradeWorkspace.css
findings:
  critical: 0
  warning: 0
  info: 0
  total: 0
baseline_findings:
  critical: 1
  warning: 1
status: clean
---

# Phase 33 code review

Reviewed the application, migration and regression changes in `c19e207a..41c706f6538a5d6d6a0bad7ecd7437e39b096678`. The trade service shares the existing account lock, fences the selected symbol, and binds replay to the original owner, portfolio, instrument, order and preview digest. The checked migration retains earlier ledger authority. The dated quote and receipt use exact decimal strings. The isolated browser harness and CI additions from Plan 33-06 are outside this baseline.

## Narrative findings

### CR-01 — BLOCKER — Normal Compose startup cannot enable collection (resolved)

**File** `docker-compose.yml:129`, `docker-compose.prod.yml:188`, `backend/app/core/config.py:348`, `backend/app/tasks/scheduler.py:359`

Both Compose scheduler services enumerate the variables they pass to the process. The reviewed source adds `METAL_COLLECTION_ENABLED` to application settings without forwarding it through these environments. Setting it in the project's environment file leaves the scheduler setting false. A fixture that invokes `run_metal_cycle` directly can publish prices although ordinary startup never registers the metal cycle.

**Fix** Pass the default-false flag to the development scheduler, document it in the example environment, and verify resolved Compose configuration and normal scheduler startup using the isolated transport fixture. Keep the production activation decision in Phase 35 and record the production Compose flag as part of that handoff if it is deferred.

### WR-02 — WARNING — An older market detail can supersede a newer withdrawal (resolved)

**File** `frontend/src/pages/MarketsPage.tsx:419`, `frontend/src/pages/MarketsPage.tsx:447`, `frontend/src/pages/MarketsPage.tsx:503`, `frontend/src/pages/MarketsPage.tsx:565`

The roster and the selected detail refresh independently. When a newer roster response reports a withdrawn or expired price, the selected row and its action continue using the earlier detail until that second request refreshes. The UI can display a withdrawn price or advertise a trade after it has already received evidence that the action is unavailable. The server independently refuses an ineligible confirmation.

**Fix** Choose the freshest response for the selected symbol by its server `as_of` clock, keeping its own monotonic request start for the deadline. Alternatively have a newer roster refusal immediately suppress the older detail's mark or action. Add an out-of-order polling regression using ordinary cached responses.

## Verification notes

These findings were traced from the frozen source and existing test assertions. The integrated browser and runtime results are recorded separately by Plan 33-06.

## Corrective review

- **CR-01** The development scheduler now receives `METAL_COLLECTION_ENABLED` through Compose, with false as the default. The example environment preserves the same default. The isolated browser runner verifies that its background scheduler stays disabled for metal network collection. A separate guarded fixture invokes the normal scheduler startup using an HTTP mock and the directly authenticated scheduler role. Production activation and its Compose configuration remain a Phase 35 dependency.
- **WR-02** The corrective patch `8ab2b21f829a36af8383f8970c9d592f63626cfc` entered the phase branch as `fa04acea5e0bad8acecb12bc20eec8712aee8a96`. The selection uses each symbol's newest server observation and preserves the restrictive result when responses have equal clocks. A roster withdrawal can now supersede an earlier detail.
- **Plan 33-06 harness** Reviewed `a736050488023de80800dc74a83354c62dbe4791` through `74beb449472b32a94afd3eba9adeea4e3a69db21`. The default browser selector includes the metal journey alongside stock, crypto and bond coverage. The harness mounts guarded read-only fixture inputs, uses disposable storage, and performs authenticated synthetic trades and read-only reconciliation. It renders prices at eight decimals for the test oracle. The source observation retains its original precision. The standalone contract checks passed all 15 browser-runner and 51 validation-runner cases.
- **Evidence binding** The passing compiled `--suite metals` run recorded its checkout HEAD as `fa04acea5e0bad8acecb12bc20eec8712aee8a96`. Independently compared the SHA-256 values of its 450 captured build and harness inputs with the committed files at `74beb449472b32a94afd3eba9adeea4e3a69db21`. All 450 matched. The evidence records the exact `0032` role identities, one controlled scheduler request and three admitted prices, six distinct fills, $9,994.73 after the buys and $10,000.00 after the sells. The separate strategy stayed at $10,000.00. Chromium's native tab zoom measured 200%, with no horizontal overflow in the preview at an effective 640px viewport.
- **Final source** Reviewed the test-only delta `74beb449472b32a94afd3eba9adeea4e3a69db21..05df1ca318834c0a4b3cb0244eb0cf9c2d48fb94`. The finite production route inventory adds the six reviewed metal endpoints. The exact critical-coverage allowlist includes the three metal modules. The dividend ACL test uses the owned scratch stack guard when configured and retains the original role and financial privilege assertions. The browser fixture checks `0032` and keeps the restricted scheduler identity. Native zoom now checks control bounds and confirms physical screenshot width. The earlier market, order, database role and hosted recovery contracts have no source changes in this delta.
- **Final evidence** Independently read the combined backend coverage data at the final source. Overall coverage is 93%. The complete critical allowlist reports 100% across 8,514 statements and 2,772 branches. The execution record reports 34 targeted backend tests and 18 corrected browser tests against the all-suite Compose configuration. The execution record verified the 450 final input hashes and all 14 static build hashes against the earlier full run. The review did not have a second copy of the corrected browser log to compare. Production activation and source-bound recovery remain Phase 35 dependencies.
