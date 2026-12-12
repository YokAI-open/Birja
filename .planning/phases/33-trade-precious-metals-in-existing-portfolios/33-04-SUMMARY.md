---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "04"
subsystem: portfolio-compatibility
tags: [postgresql, schema-admission, bonds, portfolio, metals]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Plan 01 exact 0032 migration and restricted roles
provides:
  - Prior asset capability admission on schema 0032
  - Exact current and retained dev bootstrap diagnostics
  - Interim portfolio and daily value completeness for unpriced metal holdings
affects: [metal-orders, browser-candidate, portfolio-valuation, retained-recovery]
tech-stack:
  added: []
  patterns: [finite schema capabilities, exact catalogue and ACL pins, known-value statements]
key-files:
  created:
    - backend/tests/test_metal_successor.py
    - backend/tests/test_metal_portfolio_compatibility.py
  modified:
    - backend/app/services/bond_markets.py
    - backend/app/services/event_history.py
    - backend/app/services/portfolio.py
    - backend/app/tasks/bond_publish.py
    - backend/app/tasks/stock_dividend_activation.py
    - backend/app/tasks/stock_catalog_import.py
    - deploy/db/bootstrap-roles.sql
    - deploy/tests/test-dev-bootstrap.py
    - frontend/e2e/stock-trade-fixture.py
    - frontend/src/api/portfolio.ts
    - frontend/src/components/PortfolioHoldings.tsx
key-decisions:
  - Runtime bond contract, payment and History support follows the finite bond payment capability.
  - A positive metal position contributes one missing mark and keeps its exact quantity and basis visible.
requirements-completed: [METAL-03, METAL-04, METAL-08]
duration: 14min
completed: 2026-12-10
---

# Phase 33 Plan 04 — Successor compatibility and portfolio completeness

Schema `0032` carries the existing bond, catalog, and dividend entry points forward. The private portfolio and daily capture preserve exact known amounts while a positive unpriced metal holding makes the total incomplete.

## Task commits

| Task | RED | Verified implementation |
|---|---|---|
| Existing assets and restricted startup | `735a32cf` | `2dc22293` |
| Interim metal holdings and daily values | `bf8ae534` | `4852ead2` |

## Verified behavior

- Scoped successor publication, payment and History preserve original settlement ranks, including the $2,000 principal and $41.50 coupon on the selected portfolio. An authenticated scheduler replay on `0032` adds zero receipts and leaves cash unchanged.
- The restricted migration path binds the stock dividend policy and admits the ordinary financial catalog invocation. The restricted scheduler reads the exact bound policy as `ready` on `0032`.
- A `0.001` troy-ounce Gold position of $3.83 basis adds exactly one unvalued holding. The owned statement has $1,234.56 cash and $1,334.56 of known value including Bitcoin, with no total or allocations. Daily capture persists an incomplete point and recovers a complete $1,334.56 observation after the metal holding reaches zero. The same test closes the original book with the metal holding re-seeded, verifies its retained quantity and basis, and confirms normal access still returns only the active sibling.
- The strict frontend portfolio parser admits the temporary unpriced shape and rejects foreign asset identity, a fabricated price, an invalid ounce increment and inconsistent completeness. The holding card shows the metal name, symbol, exact ounces and cost basis, with a single valuation message and no unrelated trade link.

## Verification

| Check | Result |
|---|---|
| Targeted successor, bond publication, payment scheduler and History tests | 23 passed |
| Targeted metal statements, bond valuation and History compatibility tests | 14 passed |
| Final real portfolio closure regression with metal exposure | 1 passed |
| Portfolio API and view tests | 73 passed |
| Existing browser runner contracts | 14 passed |
| Scoped Ruff, mypy, ESLint, Prettier and frontend typecheck | Passed |
| Complete canonical bootstrap in fresh and populated `0031 → 0032` disposable Docker Compose stacks | Passed |
| Explicit historical `--revision 0031` fresh and populated Docker Compose checks | Passed |

Both Docker checks used `birja-backend-test:phase33-0032`, image ID `sha256:70ffda23672e45658b5c410a5d8294b6295752b78b58877e87c0e4008eff2899`, and cleaned their isolated resources. The current diagnostic defaults to `financial_program('0032')` and selects `financial_program('0031')` explicitly. Unknown `0033` is refused. The existing browser fixture reports the actual verified revision. The candidate browser runner needs to assert `0032` for new runs.

## Deviations and remaining dependencies

- Rule 3. The full canonical SQL bootstrap initially failed the `0032` catalogue check after a successful dev migration. The `closure_identity` guard now recognizes the exact reviewed successor catalogue. It accepts the measured empty, retained `0031`, or final successor ACL states and preserves the exact historical checks. The disposable Docker runs cover the full script, including this guard and the role grant block.
- Two old tests picked `0032` as the unsupported sentinel. Those individual cases are excluded from the respective focused runs until Plan 07 sets the unknown successor sentinel. Plan 07 also owns the static dev diagnostic contract update; Phase 35 owns current-source encrypted recovery and the hosted ops proof.
- The interim holdings contract has no metal current value or historical mark. Later plans provide the private metal order interface and priced valuation.

## Self-Check: PASSED

The isolated branch contains each task commit, both regression files, and the scoped application, bootstrap and frontend changes. The test runner results and the exact verified inputs are recorded above.
