---
phase: 30-settle-coupons-and-redemption
plan: "06"
subsystem: portfolio-history
tags: [bonds, history, postgresql, pagination, decimal]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Retained bond fills, current contractual receipts and the owned portfolio fence
provides:
  - Private V2 bond buy, sell, coupon and principal events
  - Scope-bound pagination across all supported history events
affects: [history-decoder, history-ui, isolated-candidate]
tech-stack:
  added: []
  patterns: [immutable projections, versioned tuple cursor, exact decimal wire]
key-files:
  created:
    - backend/tests/test_bond_event_history.py
  modified:
    - backend/app/services/event_history.py
    - backend/app/schemas/event_history.py
    - backend/app/api/v2/history.py
key-decisions:
  - Add ranks 5–7 while preserving ranks 1–4 and cursor encodings 3 and 4.
  - Bind the new bond paths to the admitted 0031 revision and the selected active portfolio.
  - Render contractual events only from posted receipts and preserve the original trade price facts.
requirements-completed: [BOND-17]
duration: 16min
completed: 2026-12-07
---

# Phase 30 Plan 06 — Read bond trades and contractual cash in History

**The existing private History API pages exact bond fills, coupons and
principal alongside stock and crypto activity.**

## Task commits

| Scope | Commit |
|---|---|
| Guarded bond History RED | `f77809f8` |
| Exact private V2 events and cursor | `25e111c2` |
| Retained and current compatibility | `f15581ae` |

## Wire contract for Plan 09

`GET /api/v2/portfolios/{portfolio_id}/event-history` accepts
`asset=bond` and `activity=coupon|principal`, alongside its existing
filters. Buy and Sell work with Bonds. An incompatible filter pair returns
an empty page. The response is still `{items, next_cursor}`.

All three bond kinds have `asset_type: "bond"`, `id`, `recorded_at`,
`effective_on`, `symbol`, `name`, `issue_key`, `face` and `cash_delta`.
The stable lowercase issue key distinguishes identical issuer names. Face
represents whole USD nominal. Amounts and face are decimal strings.
`recorded_at` is canonical UTC with six fractional digits. `effective_on`
is the New York execution date for a fill or the retained contractual date
for a receipt.

- `bond_trade` has `side`, `filled_at` and `price`. Its price contains
  `price_kind: "modeled"`, `model_version` (`treasury_cmt_ytm_v1` or
  `corporate_hqm_spot_v1`), `clean_per_100`, `accrued_per_100`,
  `dirty_per_100`, `source_id`, `source_version` and `observed_on`.
  Unit prices retain the model's full precision. Buy cash is negative,
  sell cash is positive. Both reconcile to the locked dirty price.
- `coupon` has `coupon_percent`, the annual rate as a decimal string.
  Cash is the qualifying face multiplied by half the annual rate and
  rounded to cents. The face is retained at the cutoff even after a sale.
- `principal` has `retired_cost_basis`. Cash is the eligible face at par.
  Its ID and row are distinct from the final coupon even at the same time.

Server order is descending `(recorded_at, kind_rank, source_id)`. Ranks
5, 6 and 7 identify bond trade, coupon and principal. Only these boundaries
use cursor version 5, bound to the same portfolio and filters. A mixed page
can continue with a former v3/v4 boundary. The original trade-only V2
route, V1 retirement behavior, and previous stock/crypto shapes remain
compatible. Retained 0030 readers use the former projection.

## Verification

- Task 1 passed 153 guarded PostgreSQL and cursor codec tests. The
  authenticated scheduler credited the retained corporate coupon of $41.50
  and principal of $2,000.00 in separate same-time rows. It also posted the
  Treasury seller's $2.44 coupon after all face was sold.
- Task 2 passed 276 tests in 234.60 seconds on the isolated stack.
  The signed-in private API paged equal-time bond, stock and crypto rows,
  preserved existing continuations, distinguished two stable issues with
  the same name and applied the requested filters. Closed and foreign
  targets were refused. A sibling received an empty page and refused the
  previous target's cursor. Existing catalog event identities passed on
  their retained revision. The prior V1 behavior was verified through HTTP.
- The final eight affected tests included rejection of a bond cursor on
  retained 0030, the private trade-history cursor errors, and the original
  full-projection guard. Combined branch coverage was 100% across
  `app/services/event_history.py`, `app/schemas/event_history.py` and
  `app/api/v2/history.py` with 467 statements and 202 branches.
  The isolated History reports do not measure the whole-suite threshold.
- Ruff, formatting, mypy on all 169 app source files and Git whitespace
  checks passed. The original loopback pair remains available.

The retained 0030 test uses its actual application grants. An unsupported
revision label exists only inside its test transaction, which rolls back.
The ordinary V2 route uses the stored predecessor shape without querying
0031 payment tables. The release recovery campaign remains in Phase 31.

## Self-Check: PASSED

All scoped files and task commits exist. No tracked files were removed.
The phase orchestrator owns the shared phase status and roadmap.
