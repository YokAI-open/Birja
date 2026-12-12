---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "03"
subsystem: portfolio-trading
tags: [postgresql, fastapi, metals, decimal, idempotency]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Schema 0032, exact daily reference, symbol locks and the private market read model
provides:
  - Exact fractional metal preview and settlement against owned portfolio cash
  - Retained same-order replay and private original receipt retrieval
  - Verified concurrent crypto, stock, bond and metal cash behavior
affects: [metal-ticket, exact-candidate-verification, metal-history]
tech-stack:
  added: []
  patterns: [domain-separated preview signatures, shared cash row lock, immutable order receipts]
key-files:
  created: [backend/app/services/metal_trade_math.py, backend/app/services/metal_trading.py, backend/app/schemas/metal_trades.py, backend/app/api/v2/metal_trades.py, backend/tests/test_metal_trade_math.py, backend/tests/test_metal_trading.py, backend/tests/test_metal_trade_api.py]
  modified: [backend/app/api/v2/router.py]
key-decisions:
  - Normalize equivalent quantity strings to the exact 0.001 troy-ounce increment.
  - Settle the signed cash movement at the daily close with half-even cents and zero commission.
  - Bind the preview to the quote, review, owned book, balances, side, quantity and deadline.
  - Resolve a matching retained confirmation before evaluating the current market.
requirements-completed: [METAL-05, METAL-06, METAL-07, METAL-08, METAL-09, METAL-10]
duration: 15min
completed: 2026-12-10
---

# Phase 33 Plan 03 — Private metal orders and original receipts

Gold, silver and platinum use the selected portfolio's existing cash ledger. Confirming a scoped preview moves cash and ounces once, and the original receipt remains available to the active portfolio after quote or source review changes.

## Task commits

| Task | Verification description | Implementation |
|---|---|---|
| 33-03-01 | `a602c554` | `5e54c5f0` |
| 33-03-02 | `5d1e414a` | `a8309f50` |
| 33-03-03 | `a963b3ba` | `cbb454f2` |

## Runtime contracts

All paths use the prefix `/api/v2/portfolios/{portfolio_id}/metals/{symbol}/trade` and private no-store responses. POST requests require the existing CSRF check.

| Operation | Exact contract |
|---|---|
| GET context | `portfolio_id`, Plan 02 `metal` market result, `cash` and `held_quantity` |
| POST `/preview` | Takes `side` and plain decimal-string `quantity`. Returns the common execution fields plus `preview_token`, `as_of` and exclusive `valid_until`. |
| POST `/confirm` | Takes the same request plus the original `preview_token` and UUID `idempotency_key`. Returns 201 for a new fill or 200 with the identical receipt for a matching replay. |
| GET `/receipts/{idempotency_key}` | Retrieves the same receipt for the active owned portfolio and requested metal. A missing or differently scoped receipt returns 404. |

The common fields are `portfolio_id`, `symbol`, `name`, `side`, `quantity`, `cash_before`, signed `cash_delta`, `cash_after`, `quantity_before`, `quantity_after` and the Plan 02 `mark`. A receipt adds `trade_id`, `idempotency_key` and `executed_at`. Identifiers and amounts serialize as strings. Cash uses two decimal places. Quantities use three, including `0.000`. The admitted mark retains the exact price text and original source clocks.

The service locks the active account and then the metal symbol before rechecking the signed scope. The 45-second preview window is capped at the quote and review deadline. Proceeds are immediately available in the same portfolio. The existing user-wide retry constraint resolves concurrent requests that reached different portfolio or instrument locks.

Known confirmation refusals carry `detail.outcome=not_filled`. A changed quote, review or balance returns `preview_changed` if an active deadline still permits a fresh preview. An exceeded or shortened deadline returns `preview_expired`. Source ineligibility uses the market state code. A missing original receipt and an uncertain server result have no no-fill outcome. Input and balance refusals use 422. A reused key with a different intent or preview returns 409. Portfolio ownership and schema admission use the existing private dependencies.

## Verification

- **44 passed** in the isolated PostgreSQL and Redis stack using the locked Python environment. Tests exercised the normal private API and the restricted application role.
- **100% line and branch coverage** for `metal_trade_math.py`, `metal_trading.py` and `api/v2/metal_trades.py`. Ruff lint and format passed for all eight edited Python files. Mypy passed for the five application files.
- The private endpoint covered all six buys and sells. At the qualified reference, `0.001` XAU, XAG and XPT settled for exactly $3.83, $0.05 and $1.39. The three sold positions returned to zero ounces with the exact original mark in each receipt.
- PostgreSQL tests covered competing crypto, stock and bond orders at the affordability boundary, simultaneous same-key confirmations in two portfolios, a new scheduled quote during the account wait, authority replacement, an earlier deadline, expiry after the deferred checks, atomic rollback after an unrelated constraint error, closure and read-only recovery after review withdrawal.
- The coverage command was `uv run --offline --locked --no-sync pytest -q tests/test_metal_trading.py tests/test_metal_trade_math.py tests/test_metal_trade_api.py --cov=app.services.metal_trading --cov=app.services.metal_trade_math --cov=app.api.v2.metal_trades --cov-branch --cov-report=term-missing --cov-fail-under=100`.

## Execution notes

The long predecessor regression and this plan shared one guarded test stack. Plan 07 released its initial broad run before this plan's focused transaction and API tests acquired the serialized stack. The API routes, persistence shape and financial policies follow the planned contract.

## Self-Check: PASSED

All eight source and test files, the six task commits, the verified exact wire contract and the coverage evidence are present.
