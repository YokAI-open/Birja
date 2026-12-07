---
phase: 29-trade-bonds-in-existing-portfolios
reviewed: 2026-12-07T00:29:28Z
reviewed_source: 3a6f35c1382c109ee10d1404dedaa00d14f401b0
depth: standard
files_reviewed: 80
files_reviewed_list:
  - .github/workflows/ci.yml
  - CLAUDE.md
  - backend/alembic/sql/0030_bond_trading.sql
  - backend/alembic/versions/0030_bond_trading.py
  - backend/app/api/v2/bond_trades.py
  - backend/app/api/v2/bonds.py
  - backend/app/api/v2/router.py
  - backend/app/db/dev_bootstrap.py
  - backend/app/db/portfolio_bootstrap.py
  - backend/app/db/portfolio_migrate.py
  - backend/app/db/schema_contract.py
  - backend/app/models/__init__.py
  - backend/app/models/bond.py
  - backend/app/models/price.py
  - backend/app/schemas/bond_trades.py
  - backend/app/schemas/bonds.py
  - backend/app/schemas/portfolio.py
  - backend/app/schemas/portfolios.py
  - backend/app/services/bond_authority.py
  - backend/app/services/bond_markets.py
  - backend/app/services/bond_qualification.py
  - backend/app/services/bond_trade_math.py
  - backend/app/services/bond_trading.py
  - backend/app/services/event_history.py
  - backend/app/services/history.py
  - backend/app/services/portfolio.py
  - backend/app/services/portfolio_math.py
  - backend/app/tasks/bond_publish.py
  - backend/app/tasks/bond_qualification.py
  - backend/app/tasks/stock_catalog_import.py
  - backend/app/tasks/stock_dividend_activation.py
  - backend/tests/test_bond_history_compatibility.py
  - backend/tests/test_bond_markets_api.py
  - backend/tests/test_bond_portfolio_compatibility.py
  - backend/tests/test_bond_publish.py
  - backend/tests/test_bond_schema.py
  - backend/tests/test_bond_trade_api.py
  - backend/tests/test_bond_trade_math.py
  - backend/tests/test_bond_trading.py
  - backend/tests/test_critical_coverage_config.py
  - backend/tests/test_dev_bootstrap.py
  - backend/tests/test_dividend_authority.py
  - backend/tests/test_migrations.py
  - backend/tests/test_portfolio_closure_critical.py
  - backend/tests/test_portfolio_dividend_authority.py
  - backend/tests/test_portfolio_dividends.py
  - backend/tests/test_portfolio_migrate.py
  - backend/tests/test_portfolio_schema_admission.py
  - backend/tests/test_portfolio_splits.py
  - backend/tests/test_portfolio_strategy_lifecycle.py
  - deploy/BOND-INPUTS.md
  - deploy/db/bootstrap-roles.sql
  - deploy/tests/run-stock-browser.py
  - deploy/tests/test-ci-ops.py
  - deploy/tests/test-dev-bootstrap.py
  - deploy/tests/test-portfolio-browser-contracts.py
  - deploy/tests/test-portfolio-validation-contracts.py
  - frontend/e2e/bond-trades.spec.ts
  - frontend/e2e/stock-trade-fixture.py
  - frontend/src/App.test.tsx
  - frontend/src/App.tsx
  - frontend/src/api/bonds.test.ts
  - frontend/src/api/bonds.ts
  - frontend/src/api/portfolio.test.ts
  - frontend/src/api/portfolio.ts
  - frontend/src/api/portfolioOverview.test.ts
  - frontend/src/api/portfolioOverview.ts
  - frontend/src/hooks/useBondTrade.test.tsx
  - frontend/src/hooks/useBondTrade.ts
  - frontend/src/hooks/usePortfolio.ts
  - frontend/src/pages/BondTradePage.test.tsx
  - frontend/src/pages/BondTradePage.tsx
  - frontend/src/pages/MarketsPage.test.tsx
  - frontend/src/pages/MarketsPage.tsx
  - frontend/src/pages/PortfolioPage.test.tsx
  - frontend/src/pages/PortfolioPage.tsx
  - frontend/src/pages/PortfoliosPage.test.tsx
  - frontend/src/pages/PortfoliosPage.tsx
  - frontend/src/pages/markets.css
  - frontend/src/pages/tradeWorkspace.css
findings:
  critical: 0
  warning: 0
  info: 0
  total: 0
status: clean
---

# Phase 29 Code Review Report

The initial review covered source changes from `664a3952` through `cbd5a07b`, including the 0030 migration and role grants, input publication, shared-cash settlement, receipt recovery, Markets, and the legacy readers. The follow-up review verified both findings at `3a6f35c1`. No open findings remain.

The CI coverage change preserves the aggregate and critical branch thresholds. Phase 31 owns successor recovery work for the retained 0029 fixtures.

## Narrative Findings (AI reviewer)

### Resolved findings

#### WR-01 — Resolved by `19d9c959` · A definitive no-fill response trapped an attempt in recovery

**File** `frontend/src/hooks/useBondTrade.ts:75`

The original client warning arose because the hook recognized `matured` while the qualification service emits `terms_matured`. An unfilled confirmation retried after maturity could keep the ticket in recovery. Other definitive qualification reasons outside the frontend list had the same problem.

**Verified fix** Confirmation now returns `not_filled` for authoritative refusals after rollback. The client clears recovery only after it accepts that response for the current original attempt. Ambiguous results retain the original key and payload. The server checks for a committed receipt under the shared-cash lock before evaluating current market conditions. The added API and UI regressions cover retry after a missing receipt and verify cash and holdings match their pre-order values.

#### WR-02 — Resolved by `3a6f35c1` · Markets could offer Trade after the verified order window ended

**File** `frontend/src/pages/MarketsPage.tsx:330`

The original client warning arose because the Markets detail response omitted the cutoff and relied on periodic polling. The Trade link could stay visible after the ticket already refused previews.

**Verified fix** The response carries the authoritative cutoff. Markets uses a monotonic timer anchored to the start of the request, hides the Trade link at the cutoff, and refreshes the selected issue. The server independently checks the deadline before booking and commit. The clock-controlled UI regression verifies timely removal of Trade despite device clock skew and confirms the refreshed closing mark stays visible.

---

Reviewed by `gsd-code-reviewer`.
