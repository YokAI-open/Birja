---
phase: 30-settle-coupons-and-redemption
reviewed: 2026-12-07T10:52:00Z
depth: standard
diff_base: e1603ca5d87a67a1884c2d1414875925490a33b8
reviewed_source: 59d5ee1a8ee9339cb72f9f1773071e3fd737362b
files_reviewed: 110
files_reviewed_list:
  - .github/workflows/ci.yml
  - backend/alembic/sql/0031_bond_payments.sql
  - backend/alembic/versions/0031_bond_payments.py
  - backend/app/api/v2/history.py
  - backend/app/api/v2/portfolios.py
  - backend/app/db/dev_bootstrap.py
  - backend/app/db/portfolio_bootstrap.py
  - backend/app/db/portfolio_migrate.py
  - backend/app/db/schema_contract.py
  - backend/app/models/__init__.py
  - backend/app/models/bond_payment.py
  - backend/app/schemas/event_history.py
  - backend/app/schemas/portfolio.py
  - backend/app/schemas/portfolios.py
  - backend/app/services/bond_markets.py
  - backend/app/services/bond_payment_rules.py
  - backend/app/services/bond_qualification.py
  - backend/app/services/event_history.py
  - backend/app/services/portfolio.py
  - backend/app/services/portfolio_math.py
  - backend/app/tasks/bond_payments.py
  - backend/app/tasks/bond_publish.py
  - backend/app/tasks/scheduler.py
  - backend/app/tasks/stock_catalog_import.py
  - backend/app/tasks/stock_dividend_activation.py
  - backend/tests/bond_payment_fixtures.py
  - backend/tests/guard.py
  - backend/tests/test_bond_event_history.py
  - backend/tests/test_bond_history_compatibility.py
  - backend/tests/test_bond_markets_api.py
  - backend/tests/test_bond_payment_rules.py
  - backend/tests/test_bond_payment_scheduler.py
  - backend/tests/test_bond_payment_schema.py
  - backend/tests/test_bond_payments.py
  - backend/tests/test_bond_portfolio_compatibility.py
  - backend/tests/test_bond_portfolio_valuation.py
  - backend/tests/test_bond_publish.py
  - backend/tests/test_bond_trade_api.py
  - backend/tests/test_bond_trading.py
  - backend/tests/test_configured0008_migration.py
  - backend/tests/test_conftest_guard.py
  - backend/tests/test_critical_coverage_config.py
  - backend/tests/test_deploy_collation.py
  - backend/tests/test_dev_bootstrap.py
  - backend/tests/test_dividend_authority.py
  - backend/tests/test_dividend_launch_policy.py
  - backend/tests/test_dividend_launch_recovery.py
  - backend/tests/test_event_history.py
  - backend/tests/test_event_history_api.py
  - backend/tests/test_event_history_cursor.py
  - backend/tests/test_migrations.py
  - backend/tests/test_portfolio_api.py
  - backend/tests/test_portfolio_closure_critical.py
  - backend/tests/test_portfolio_dividend_authority.py
  - backend/tests/test_portfolio_dividends.py
  - backend/tests/test_portfolio_management_grants.py
  - backend/tests/test_portfolio_math.py
  - backend/tests/test_portfolio_migrate.py
  - backend/tests/test_portfolio_overview.py
  - backend/tests/test_portfolio_routes.py
  - backend/tests/test_portfolio_schema_admission.py
  - backend/tests/test_portfolio_service.py
  - backend/tests/test_portfolio_splits.py
  - backend/tests/test_portfolio_strategy_lifecycle.py
  - backend/tests/test_portfolio_valuation.py
  - backend/tests/test_scheduler.py
  - backend/tests/test_scheduler_loop.py
  - backend/tests/test_stock_action_migrations.py
  - backend/tests/test_stock_action_qualification.py
  - backend/tests/test_stock_catalog_event_history.py
  - backend/tests/test_stock_catalog_valuation.py
  - backend/tests/test_stock_migrations.py
  - backend/tests/test_stock_valuation.py
  - deploy/db/bootstrap-roles.sql
  - deploy/tests/dividend-execution-fixture.py
  - deploy/tests/run-stock-browser.py
  - deploy/tests/test-ci-ops.py
  - deploy/tests/test-dev-bootstrap.py
  - deploy/tests/test-portfolio-browser-contracts.py
  - deploy/tests/test-portfolio-validation-contracts.py
  - frontend/e2e/bond-payments.spec.ts
  - frontend/e2e/bond-trades.spec.ts
  - frontend/e2e/portfolio-strategies.spec.ts
  - frontend/e2e/stock-trade-fixture.py
  - frontend/src/api/eventHistory.test.ts
  - frontend/src/api/eventHistory.ts
  - frontend/src/api/history.test.ts
  - frontend/src/api/history.ts
  - frontend/src/api/portfolio.test.ts
  - frontend/src/api/portfolio.ts
  - frontend/src/api/portfolioOverview.test.ts
  - frontend/src/api/portfolioOverview.ts
  - frontend/src/components/HistoryEventDetails.test.tsx
  - frontend/src/components/HistoryEventDetails.tsx
  - frontend/src/components/PortfolioAllocation.tsx
  - frontend/src/components/PortfolioHoldings.tsx
  - frontend/src/components/PortfolioValueSparkline.test.tsx
  - frontend/src/hooks/portfolioValuation.test.tsx
  - frontend/src/hooks/useEventHistory.test.tsx
  - frontend/src/hooks/usePortfolio.ts
  - frontend/src/hooks/usePortfolioOverview.test.tsx
  - frontend/src/pages/HistoryPage.test.tsx
  - frontend/src/pages/HistoryPage.tsx
  - frontend/src/pages/PortfolioPage.test.tsx
  - frontend/src/pages/PortfolioPage.tsx
  - frontend/src/pages/PortfoliosPage.test.tsx
  - frontend/src/pages/PortfoliosPage.tsx
  - frontend/src/pages/historyWorkspace.css
  - frontend/src/pages/portfolioWorkspace.css
  - frontend/src/test/portfolioFixtures.ts
findings:
  critical: 4
  warning: 0
  info: 0
  total: 4
status: issues_found
---

# Phase 30 code review

The review traced the 0031 schema and role changes, contractual publication and settlement, owned Portfolio and History reads, client validation, and CI and fixture changes. Scope includes the retained 0030 readers and the 0029 dividend fixture. The three hosted release and production outcomes remain Phase 31 work as described in the [candidate record](30-CANDIDATE.md).

## Narrative findings

### CR-01 · BLOCKER · An active corporate downgrade leaves the preceding quote tradable

**Files** `backend/app/services/bond_markets.py:183`, `backend/app/services/bond_payment_rules.py:92`, `backend/app/services/bond_qualification.py:336`

A terms-only review can record a loss of high-grade status and renew the same economic fingerprint. The pricing path checks that fingerprint and the new review deadline, then uses the earlier quote packet's high-grade review. The previous quote can still authorize buys and sells through its deadline. The owned snapshot also consumes this pricing decision. A synthetic probe using the existing corporate quote and a validated successor review reported `open` with `high_grade=False`.

**Fix** Read the current retained contract's reviewed standing for order and mark admission. Apply that check at both quote publication and market readback. Keep the approved cash schedule usable through the independent payment check. Test that a valid retained quote loses order eligibility while a due verified coupon remains payable.

### CR-02 · BLOCKER · A resolved hold can revive a pre-hold preview

**Files** `backend/app/services/bond_trading.py:104`, `backend/app/services/bond_trading.py:355`, `backend/app/tasks/bond_publish.py:234`

The confirmation signature binds the retained price version and projected amounts. A contract-only hold and matching resolution advance the review head while preserving the original price version and identical book and order values. When this transition fits within the preview TTL, a confirmation can validate the original preview after the hold. BOND-08 requires a new preview after an eligibility change. The same signature fields permit a still-live 0030 preview to cross the addition of the 0031 contract authority.

**Fix** Include the current contract review identity in the 0031 signature. Keep the explicit 0030 path and the existing committed-receipt replay path. Test refusal of the old preview after hold resolution followed by a fresh preview and successful confirmation.

### CR-03 · BLOCKER · A verified loss of outstanding status leaves prior payment authority active

**Files** `backend/app/services/bond_qualification.py:336`, `backend/app/tasks/bond_publish.py:208`, `backend/alembic/sql/0031_bond_payments.sql:209`

A current operator review can report that an issue is no longer outstanding before its previously recorded final payment. The terms validator raises `terms_unsupported` before publication reads or updates the existing head. The normalized new standing evidence is discarded, and the previous head remains effective. A pending coupon can still settle against that head until the older review expires. An unresolved early termination requires the BOND-15 hold and a retained review record.

**Fix** Validate the operator input's identity, provenance, schedule and review clock before classifying a confirmed early loss of outstanding status. Persist that disposition as a hold under the issue lock. Keep ordinary post-maturity review admissible for catch-up and preserve receipt replay. Test refused new trading and settlement during the hold, plus unaffected sibling activity.

### CR-04 · BLOCKER · Portfolio totals can disagree with the exact emitted mark

**Files** `backend/app/services/portfolio_math.py:97`, `frontend/src/api/portfolio.ts:341`, `frontend/src/api/portfolio.ts:401`

The model publishes up to 64 significant digits. The backend multiplies the mark by face in a 64-digit context before rounding to cents. The client multiplies the emitted decimals exactly and rejects the whole response when the result differs. A pure synthetic case with $2,000 face and a per-unit mark infinitesimally above 0.9900025 yields $1,980.00 in the backend and $1,980.01 from the emitted facts. The trade calculation already uses guard precision for the same multiplication.

**Fix** Keep sufficient precision across marked-value multiplication and aggregation until the final cents quantization. Add the half-cent boundary to the portfolio calculator and decoder regressions.

## Verification notes

The report uses source tracing and two isolated pure checks for the active corporate review and exact-decimal boundary. Applied fixes should repeat the affected role, trade and valuation paths together with the relevant strict coverage checks. The recorded browser and backend campaigns cover a specific source and test configuration. [Candidate evidence](30-CANDIDATE.md)
