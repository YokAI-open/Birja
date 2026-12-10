---
phase: 34-reconcile-metal-holdings-and-history
plan: "02"
subsystem: portfolio
tags: [postgresql, decimal, portfolio, precious-metals, valuation]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Exact 0033 role admission and guarded daily metal detail from plans 01 and 07
provides:
  - One scoped financial snapshot for licensed current and daily metal valuation
  - Exact observation identity, current review revision and exclusive valuation deadline
  - Metal class totals and allocations through shared Decimal arithmetic
  - Typed owned holding facts for daily append
affects: [portfolio-history, portfolio-ui, phase-35-recovery]
tech-stack:
  added: []
  patterns: [bounded lateral observation projection, final authority and ownership check]
key-files:
  created:
    - backend/app/services/metal_valuation.py
    - backend/tests/test_metal_valuation.py
  modified:
    - backend/app/services/portfolio_math.py
    - backend/app/services/portfolio.py
    - backend/app/schemas/portfolio.py
    - backend/tests/test_metal_portfolio_compatibility.py
    - backend/tests/test_portfolio_math.py
key-decisions:
  - Acquire metal symbol locks in roster order after locking the daily account root and checking the schema so the selected rows remain eligible through append.
  - Keep the current review revision on unavailable public marks so consumers can discard older price evidence.
  - Carry the original database quantity and basis separately from the public presentation figures.
requirements-completed: [METAL-11, METAL-13]
duration: 17min
completed: 2026-12-10
---

# Phase 34 Plan 02 — Licensed portfolio valuation

**Portfolio detail, overview and daily capture use the same owned amounts and licensed metal mark under the final valuation clock.**

## Task commits

| Task | Regression test | Implementation |
|---|---|---|
| Licensed marks and Metals arithmetic | `b3e593ad` | `28968e85` |
| Owned current and daily statements | `3471127c` | `1cf54a31` |

## Results

- PostgreSQL selects the latest observation published at the financial snapshot clock for each owned metal position. The final statement rechecks active owned portfolios and reads the current review revision. The original and current reviews both must permit display and valuation.
- A valued response carries its original UTC `price_date`, licensed source and attribution, `observation_id`, current `review_revision`, and UTC `valid_until` set to the earlier quote or current review deadline. Unavailable marks keep the current review revision when one exists. Their price, observation ID and deadline are null.
- Detail and overview expose the same `metal_mark`, `class_values.metals` and `class_allocation_percent.metals` on 0033. The 0032 shape keeps the unpriced metal row with these keys omitted. Incomplete statements show the known amount and keep independent holding figures when those holdings still have qualified prices.
- The daily snapshot carries exact `coin_id`, `quantity`, `cost_basis`, calculated amounts, available observation and review IDs, and the unavailable reason through `PortfolioSnapshot.metal_holdings`. The same exclusive final clock is recorded in `PortfolioSnapshot.valued_at`.

## Verification

- The Task 1 focused suite passed 37 tests with 100% branch coverage on `app.services.metal_valuation`.
- All 68 tests across the two focused suites passed in disposable PostgreSQL and Redis. Branch coverage remained at 100% on `app.services.metal_valuation` with all eight branches exercised.
- The 0033 app-role detail and overview returned the same $10,000.23 value and $5.40 Metals subtotal. Both used three SQL statements. The real cases covered the same symbol in separate asset classes, the final withdrawal and expiry boundary, publication between reads, foreign and closed portfolio requests, and exact scheduler capture. The 0032 compatibility case preserved its output and original daily append.
- Scoped Ruff lint and formatting and mypy passed.

## Execution notes

The first daily capture fixture used a sub-cent cost basis that the existing PostgreSQL cents constraint correctly refused. The corrected test asserts preservation of the database's eight-place Decimal representation of a valid cents amount. Daily symbol locks run before the first financial statement to keep observation publication and review changes outside the window between capture and append. The verification used isolated PostgreSQL and Redis and existing test roles.

## Self-Check: PASSED

All seven declared code and test files and all four task commits are present in the plan worktree. The exact base is an ancestor and Git diff validation passed.
