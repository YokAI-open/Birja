---
phase: 34-reconcile-metal-holdings-and-history
reviewed: 2026-12-10T22:34:19Z
depth: standard
diff_base: f77d26f3aee1b1173768242306409874652d1393
initial_reviewed_commit: d92a8a6cce97c91e2d8d5602283e3fd97d340715
reviewed_commit: 90c2b7dcef964138064b23e145ae0108c041d5ba
files_reviewed: 80
files_reviewed_list:
  - .github/workflows/ci.yml
  - CLAUDE.md
  - backend/alembic/sql/0033_portfolio_daily_metal_values.sql
  - backend/alembic/versions/0033_portfolio_daily_metal_values.py
  - backend/app/api/v2/history.py
  - backend/app/db/dev_bootstrap.py
  - backend/app/db/metal_bootstrap.py
  - backend/app/db/portfolio_bootstrap.py
  - backend/app/db/portfolio_migrate.py
  - backend/app/db/schema_contract.py
  - backend/app/models/__init__.py
  - backend/app/models/portfolio_daily_value.py
  - backend/app/schemas/event_history.py
  - backend/app/schemas/portfolio.py
  - backend/app/schemas/portfolio_daily_values.py
  - backend/app/services/event_history.py
  - backend/app/services/metal_valuation.py
  - backend/app/services/portfolio.py
  - backend/app/services/portfolio_daily_values.py
  - backend/app/services/portfolio_math.py
  - backend/app/tasks/stock_dividend_activation.py
  - backend/tests/test_bond_event_history.py
  - backend/tests/test_bond_payments.py
  - backend/tests/test_bond_portfolio_valuation.py
  - backend/tests/test_critical_coverage_config.py
  - backend/tests/test_dev_bootstrap.py
  - backend/tests/test_dividend_authority.py
  - backend/tests/test_event_history_api.py
  - backend/tests/test_event_history_cursor.py
  - backend/tests/test_metal_daily_portfolio.py
  - backend/tests/test_metal_daily_schema.py
  - backend/tests/test_metal_event_history.py
  - backend/tests/test_metal_portfolio_closure.py
  - backend/tests/test_metal_portfolio_compatibility.py
  - backend/tests/test_metal_scheduler.py
  - backend/tests/test_metal_schema.py
  - backend/tests/test_metal_successor.py
  - backend/tests/test_metal_valuation.py
  - backend/tests/test_migrations.py
  - backend/tests/test_portfolio_closure_critical.py
  - backend/tests/test_portfolio_daily_api.py
  - backend/tests/test_portfolio_dividend_authority.py
  - backend/tests/test_portfolio_dividends.py
  - backend/tests/test_portfolio_math.py
  - backend/tests/test_portfolio_migrate.py
  - backend/tests/test_portfolio_schema_admission.py
  - backend/tests/test_portfolio_splits.py
  - backend/tests/test_portfolio_strategy_lifecycle.py
  - deploy/db/bootstrap-roles.sql
  - deploy/tests/dividend-execution-fixture.py
  - deploy/tests/run-stock-browser.py
  - deploy/tests/test-dev-bootstrap.py
  - deploy/tests/test-portfolio-browser-contracts.py
  - deploy/tests/test-portfolio-validation-contracts.py
  - frontend/e2e/metal-portfolio.spec.ts
  - frontend/e2e/metal-price-fixture.py
  - frontend/e2e/metal-trades.spec.ts
  - frontend/e2e/native-zoom.ts
  - frontend/e2e/stock-trade-fixture.py
  - frontend/src/api/eventHistory.test.ts
  - frontend/src/api/eventHistory.ts
  - frontend/src/api/history.test.ts
  - frontend/src/api/history.ts
  - frontend/src/api/portfolio.test.ts
  - frontend/src/api/portfolio.ts
  - frontend/src/api/portfolioValueHistory.test.ts
  - frontend/src/api/portfolioValueHistory.ts
  - frontend/src/components/HistoryEventDetails.test.tsx
  - frontend/src/components/HistoryEventDetails.tsx
  - frontend/src/components/PortfolioAllocation.tsx
  - frontend/src/components/PortfolioFreshness.tsx
  - frontend/src/components/PortfolioHoldings.tsx
  - frontend/src/hooks/usePortfolio.test.tsx
  - frontend/src/hooks/usePortfolio.ts
  - frontend/src/hooks/usePortfolioOverview.test.tsx
  - frontend/src/hooks/usePortfolioOverview.ts
  - frontend/src/pages/HistoryPage.test.tsx
  - frontend/src/pages/HistoryPage.tsx
  - frontend/src/pages/PortfolioPage.test.tsx
  - frontend/src/pages/PortfolioPage.tsx
findings:
  critical: 0
  warning: 1
  info: 0
  total: 1
resolved_findings:
  critical: 4
  warning: 2
status: issues_found
---

# Phase 34 Code Review

## Narrative Findings (AI reviewer)

The initial app review found two blockers. Follow-up found a shared-clock failure in the combined suite, a populated-upgrade startup refusal, an overly privileged daily-history read and an ineffective filter assertion. All have corrective commits. The remaining allocation warning is defensive.

## Resolved Critical Issues

### CR-01 · BLOCKER · An admitted metal price can invalidate the whole Portfolio response

**File** `frontend/src/api/portfolio.ts:359` and `frontend/src/api/portfolio.ts:419`

A daily close such as `1500.0000000000` has no significant digits beyond ledger scale. The source parser's Decimal equality admits it, normalization to USD per troy ounce multiplies by `Decimal(1)`, and the ordinary collector keeps the coefficient and scale. The database accepts the exact value and the valuation exposes that scale through the existing plain Money serializer. Both parser checks use `stockFixed`, which accepts at most nine fractional digits. The detail view rejects the whole snapshot. Overview calls the same parser and rejects the whole list on any affected portfolio.

The evidence path runs through `backend/app/services/metal_daily.py:190`, `backend/app/services/metal_qualification.py:192`, `backend/app/tasks/metal_scheduler.py:274`, `backend/alembic/sql/0032_metal_trading.sql:41`, `backend/app/services/metal_valuation.py:97`, and `backend/app/schemas/trades.py:13`. Independent Decimal and JavaScript checks confirmed preservation of the accepted scale and rejection by the portfolio regex.

**Fix** Serialize the current metal midpoint at the already enforced eight-digit scale. Keep the immutable observation and receipt unchanged. Add an owned detail and overview regression with a collector-admissible reference that has more than nine fractional digits and only trailing zeroes after its significant digits. Assert the exact cents and an intact mixed portfolio response.

**Resolution** `6be6b51ac992396bd127bf98bc9e098acf9a8db5` normalizes exactly at the projection. Three independent assertions passed for maximum allowed price precision, original observation preservation and the two exclusive deadline cases. The new PostgreSQL regression checks both wire shapes against the exact normalized strings and the preserved original observation.

### CR-02 · BLOCKER · Empty downgrade does not restore 0032 scheduler authority

**File** `backend/alembic/versions/0033_portfolio_daily_metal_values.py:50`

0033 authorization revokes the scheduler's column INSERT on the retained daily aggregate and USAGE on its identity sequence in `backend/app/db/portfolio_bootstrap.py:925`. The downgrade allows an empty child table and drops the new append function and child table. The two retained privileges stay revoked, which leaves an unauthorized ACL at revision 0032. The predecessor checks require the pinned ACL, and its normal capture operation still uses the direct INSERT. A fully authorized 0033 can have an empty child table before its first qualifying metal capture, including after any cash-only captures. The existing downgrade test in `backend/tests/test_metal_daily_schema.py:111` skips 0033 authorization between upgrade and downgrade.

**Fix** Restore the exact 0032 INSERT columns and sequence access when downgrading an authorized 0033. Detect that authority before dropping the new function or table, and preserve the original permissions on a migration-only 0033. Update the migration source pin. Exercise bootstrap and ordinary scheduler capture after an authorized empty downgrade, while retaining the existing populated-child refusal and preauthorization round trip.

**Resolution** `4f0e7903a47003dee4873068f21a89c0401c6db5` restores the two permissions only for the exact authorized 0033 profile. The migration locks the retained parent before the child, refuses unknown authority without changing either table, and preserves earlier ungranted states. The corrected migration and unchanged SQL matched both source pins. The executor reported seven isolated PostgreSQL tests passing, including checked 0032 migration and runtime admission, restricted legacy capture, populated child refusal and partial grant refusal.

### CR-03 · BLOCKER · The combined browser suite tests expiry while a valid mark remains

**File** `frontend/e2e/metal-price-fixture.py:26` and `frontend/e2e/metal-trades.spec.ts:344`

The required Chromium run executes the new portfolio journey before the retained metal trade journey. The portfolio journey publishes newer WorldSpotRate marks in the same disposable database. The retained journey advanced to December 12 at 04:00 UTC and expected all older marks to be expired. The newly authored December 11 close was already available at that time and remains valid through December 13 at 04:00 UTC.

**Fix and resolution** `16e70c29f83dc7878387fd2b61216bf79bca8689` advances the retained expiry lane to December 14 at 04:00 UTC, the exclusive deadline after the latest authored fixture day. Playwright test discovery confirmed the execution order. The full compiled run belongs to the phase verification record.

### CR-04 · BLOCKER · Populated 0014 upgrades could not finish 0033 role bootstrap

**File** `backend/app/db/portfolio_bootstrap.py:742` and `deploy/db/bootstrap-roles.sql:514` before correction

The normal compiled startup migrated a populated 0014 fixture to 0033, then rejected the inherited 0014 authority fingerprint. Both historically permitted default-privilege states can accompany that fingerprint. Neither exact pair was admitted by the new 0033 preflight. The ordinary dev bootstrap therefore exited before serving, and the canonical SQL carried the same omission.

**Fix and resolution** `90c2b7dcef964138064b23e145ae0108c041d5ba` admits only those two pairs, including for an empty pregrant downgrade. The final 0033 role fingerprint is unchanged and the migration restores predecessor write grants only from a fully authorized 0033. The executor reported four real PostgreSQL checks passing across both default profiles, with the original Decimal balances preserved. Independent verification confirmed matching predicates and both source hashes. The integrated fix matches the reviewed correction tree for the affected files.

## Resolved Warnings

### WR-02 · WARNING · The daily History browser comparison used the synthetic admin role

**File** `frontend/e2e/metal-price-fixture.py:199`

The compiled browser's daily endpoint fell through to the synthetic backend's owner connection. That route could still return expected points if the application role lost a read grant. The direct read-only SQL evidence already used the restricted app identity.

**Fix and resolution** `f54f5fa00ef407b26a7b8b14a68c9e28e0aa6714` adds the exact daily GET endpoint to the restricted app pool. All 15 runner contract tests passed after the harness corrections.

### WR-03 · WARNING · The Metals filter assertion matched text the crypto row never rendered

**File** `frontend/e2e/metal-portfolio.spec.ts:357` at `16e70c29`

The original assertion searched for Bought Bitcoin. The retained crypto row uses Buy and BTC. The assertion could pass while every row remained visible.

**Fix and resolution** `b27c1c2a48db28955be455d9623e987b5c54a7a0` requires all four sibling events and the BTC row before filtering, then exactly the Gold fill afterward. The same check applies at 375px and native 200% zoom. This commit also waits for actionable order controls and checks the actual alphabetical detail order. `be9181c0` uses the established Stock and Crypto submission interactions while retaining keyboard coverage for the new metal ticket and History controls.

## Warnings

### WR-01 · WARNING · The append boundary trusts the supplied metal allocation

**File** `backend/alembic/sql/0033_portfolio_daily_metal_values.sql:158`

The sole normal writer derives allocation correctly from the unrounded portfolio total. The append calculates value, gain and return independently from the pinned observation. It validates allocation presence and its database range, so a future scheduler defect could silently freeze an in-range allocation that contradicts the captured gross and denominator. For example, 75 percent would pass when the captured metal gross is $50 and the complete portfolio total is $100. This is a defense-in-depth concern. The review found no normal scheduler path that produces such a mismatch.

**Fix** If hardening the append boundary, check compatibility with the raw metal gross and the parent total's half-cent interval. Another option is to pass an exact denominator, bind it to the retained aggregate, and validate allocation with the same half-even rule. Include sub-cent cases because percentage calculation uses the unrounded portfolio total.
