---
phase: 29-trade-bonds-in-existing-portfolios
plan: "06"
subsystem: bond-trading
tags: [fastapi, postgresql, sqlalchemy, decimal, bonds]
requires:
  - phase: 29-trade-bonds-in-existing-portfolios/29-01
    provides: Revision 0030, restricted application role, and retained bond fill facts
  - phase: 29-trade-bonds-in-existing-portfolios/29-03
    provides: Published bond source versions, eligibility assessment, and shared issue locks
provides:
  - Exact bond lot projections, shared USD cash settlement, and immutable receipts
  - Scoped v2 bond context, preview, confirm, and receipt routes
affects: [29-07, 29-08, 30, 31]
tech-stack:
  added: []
  patterns: [short signed preview, issue and account serialization, immutable exact receipt]
key-files:
  created:
    - backend/app/services/bond_trade_math.py
    - backend/app/services/bond_trading.py
    - backend/app/schemas/bond_trades.py
    - backend/app/api/v2/bond_trades.py
    - backend/tests/test_bond_trade_math.py
    - backend/tests/test_bond_trading.py
    - backend/tests/test_bond_trade_api.py
  modified:
    - backend/app/api/v2/router.py
key-decisions:
  - Price and balance projections use Decimal arithmetic with a half-even cents boundary.
  - The preview signature expires within 45 seconds and earlier authoritative boundaries govern when applicable.
  - New orders lock the bond issue before the existing account cash row. Existing receipts come from immutable facts.
requirements-completed: [BOND-03, BOND-04, BOND-06, BOND-07, BOND-08, BOND-09, BOND-10, BOND-11]
duration: 20min
completed: 2026-12-06
---

# Phase 29 Plan 06 — Exact bond orders and receipts

**Signed-in users can preview and fill a reviewed Treasury or corporate bond buy or sell in a selected portfolio. Settlement shares the portfolio cash row with crypto and stocks, and recovery returns the exact original price and amounts.**

## Task commits

| Task | RED | GREEN | Result |
|---|---|---|---|
| 29-06-01 | `bfbc3def` | `3ba98c4b` | Exact lot, cash, face, and basis projections |
| 29-06-02 | `b753e59e` | `5db4cd64` | Shared cash settlement and persistent receipt recovery |
| 29-06-03 | `8d5340c9` | `763c4c5a` | Private v2 endpoints and final regression coverage |

Each RED commit failed on its planned behavior before the corresponding implementation.

## Transactions and receipts

- Cash, face, basis, the generic ledger trade, and the original bond price facts commit together. The authoritative clock and price are checked after lock waits. Exact clean cents plus displayed accrued interest equal total cents. Partial sales remove a proportional share of basis and full exits zero the basis.
- Confirm accepts a signed preview of the same selected portfolio, issue, side, normalized face, current terms and model, input version, and projected economics. The originally confirmed order can be recovered after later source replacement or market closure. A conflicting user-wide idempotency key leaves both portfolios unchanged.
- Treasury and corporate test orders run through the restricted application role with read-only privileges on issue and source version rows. Actual PostgreSQL fixtures cover competing publication, portfolio closure, concurrent instruments on the shared cash row, and concurrent claim of one user key across two portfolios.

## API handoff

The base is `/api/v2/portfolios/{portfolio_id}/bonds/{issue_key}/trade`. Each route requires a signed-in owner of the selected active portfolio and returns private, no-store responses. POST routes require the existing CSRF token.

| Route | Request | Response |
|---|---|---|
| GET base | Path selects the strategy and issue | `portfolio_id`, `bond` (the established BondMarketOut), `cash`, `held_face`, `valid_until` |
| POST `/preview` | `side`, `face` | Execution details, `preview_token`, `valid_until` |
| POST `/confirm` | `side`, `face`, `preview_token`, `idempotency_key` | Receipt with HTTP 201 on fill or HTTP 200 on exact replay |
| GET `/receipts/{idempotency_key}` | UUID in path | Original receipt, or HTTP 404 with `detail.code: receipt_not_found` |

Execution details include `portfolio_id`, `issue_key`, `issuer`, `side`, `face`, `clean_amount`, `accrued_interest`, `total`, `cash_before`, `cash_delta`, `cash_after`, `face_before`, `face_after`, and `price`. Receipt metadata adds `trade_id`, `idempotency_key`, and `executed_at`. Prices identify `price_kind: modeled`, `model_version`, `source_id`, `observed_on`, and `valuation_date`, and carry `clean_per_100`, `dirty_per_100`, and `accrued_per_100`. Money and face use Decimal strings. A changed or expired preview returns HTTP 409 with `preview_changed` or `preview_expired`, requiring a fresh preview and user confirmation. Invalid or insufficient quantities and balances return HTTP 422 with their refusal code.

## Verification

| Check | Result |
|---|---|
| Lot arithmetic and bond qualification suite | 54 passed |
| Bond transaction and adjacent curated-stock and catalog trade suites | 46 passed |
| Final bond arithmetic, transaction, and authenticated HTTP suites | 42 passed in 35.73s |
| Strict scoped branch coverage | 100% in both critical services, covering 196 statements and 42 branches |
| Ruff and format checks | All eight files passed |
| mypy and Git whitespace checks | All five source modules passed and the diff was clean |

Database and Redis tests used guarded, digest-pinned disposable fixtures. The 0030 HTTP tests authenticate through the usual v2 sign-in flow, exercise both bond cohorts through buy and sell, and verify exact original receipts after the source version changes. No provider data was used.

## Deviations

- **Rule 1 — Close the last expiry window.** Confirmation samples the authoritative clock again after PostgreSQL checks deferred trade facts and immediately before commit. The expiry regression verifies that this late refusal discards both settlement and receipt.
- **Rule 3 — Run coverage on an independent test pair.** The final verification used a second guarded database and Redis pair, leaving the shared Phase 29 fixtures available for adjacent work. Existing package locks and coverage policy were preserved.

## Next plan handoff

Plan 07 can wire the client to the scoped routes above. Plan 08 can use the same paths in browser integration and recover an interrupted confirmation by its original key. Phase 30 adds bond values to portfolio reads, eligible coupon and maturity cash flows, and bond History. Phase 31 verifies recovery and production trading.

## Self-Check: PASSED
