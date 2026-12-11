---
phase: 34-reconcile-metal-holdings-and-history
plan: "03"
subsystem: portfolio-history
tags: [postgresql, fastapi, money, metals, daily-valuation]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Plan 01's atomic database routine, Plan 02's locked snapshot and Plan 04's private mixed History
provides:
  - Immutable first daily observations with exact metal valuations
  - Optional typed metal facts on the existing private daily API
  - Real commit-order proof for metal confirmations, daily captures and portfolio closure
affects: [34-05, 34-06]
tech-stack:
  added: []
  patterns: [typed JSONB append, ordered owned history hydration, terminal root serialization]
key-files:
  created:
    - backend/tests/test_metal_daily_portfolio.py
    - backend/tests/test_metal_portfolio_closure.py
  modified:
    - backend/app/services/portfolio_daily_values.py
    - backend/app/schemas/portfolio_daily_values.py
    - backend/tests/test_portfolio_daily_api.py
key-decisions:
  - Keep the existing UTC capture window and use the exact locked statement on revision 0033.
  - Retry after the effective mark deadline crosses the final write check.
  - Keep the aggregate shape when a daily point has no metal children.
requirements-completed: [METAL-11, METAL-13]
duration: 14min
completed: 2026-12-10
---

# Phase 34 Plan 03 · Daily metal values and terminal ownership

**The first daily capture freezes exact metal quantities, cost bases and eligible derived values. Active owners can read them through the existing 30-day portfolio series.**

## Capture and read contract

The existing scheduler keeps the 22:00 UTC inclusive to 00:00 UTC exclusive window. On 0033 it holds the active portfolio root followed by the canonical metal symbol locks, then sends one exact valuation to the checked database append. The final time check defers a capture if its previously eligible metal mark reaches its effective deadline. The next attempt can record an incomplete snapshot using fresh authority. The first successful parent and child set wins under concurrency. Genuine 0032 callers still use the aggregate append.

`GET /api/v2/portfolios/value-history` gains an optional `metal_holdings` array with one to three entries ordered by the existing roster. Each entry supplies `symbol`, exact decimal strings for `quantity` and `cost_basis`, nullable `current_value`, `unrealized_pl`, `unrealized_pl_percent`, `allocation_percent` and `unavailable_reason`. Quantities and bases retain eight decimal places, and money, returns and allocations retain two. Unvalued entries retain their quantity and basis. Known gains and returns survive an incomplete total and allocation remains null. Historical and child-free points omit the array. Observation and review identities remain internal. Later quote or source-review changes leave the previously captured projection intact.

The read scopes the parent and children to owned active portfolios in a single ordered query. The existing final active-owner fence still governs the response. A closed portfolio disappears from the daily collection, and its original fills, selected portfolio and mixed History return the existing private refusal.

## Verification

- 20 scheduler and existing daily capture tests passed on disposable PostgreSQL and Redis. Proof includes complete and incomplete metal captures, a one-winner concurrent append, atomic refusal of an inconsistent captured amount, distinct owners, review expiry and UTC rollover.
- 9 daily capture and API tests passed on a separate disposable PostgreSQL and Redis pair, including the 30-day bounds, independently owned children, a closure during hydration, an unchanged response after source withdrawal, exact 0032 aggregate append/read and 0027 daily refusal.
- All four public closure race cases passed on another disposable PostgreSQL and Redis pair. The close-first cases froze the existing cash, holdings, receipts and daily ledger before the queued writer resumed. The writer-first cases retained one valid fill or capture before closure. The active sibling ledger stayed identical, and ordinary access to the closed target returned the private refusal.
- All 26 existing metal trading and closure race regressions passed in their isolated PostgreSQL and Redis run.
- Targeted mypy and Ruff checks passed.

## Task commits

1. Daily writer and accounting proof · `0441583e` RED and `a3a53566` GREEN.
2. Exact private API projection · `149ff444` RED and `f299fcda` GREEN.
3. Closure verification against existing production entry points · `6c1b0d5a`.

## Execution notes

The ownership proof uses ordinary public preview, confirmation, receipt, Portfolio, daily and mixed History endpoints. The fixture observes PostgreSQL waiters using the existing daily root routine and account lock queries. Synthetic quote publication stays within an isolated test transport. The closure task was a verification-only extension and passed without application changes.

- Worktree started at 2026-12-10T21:44:58Z.
- Verification finished at 2026-12-10T21:59:00Z.
- Application and test execution changes cover three tasks and five source or test files.

## Self-Check: PASSED

All five task commits and six plan files are present. Git whitespace validation, Ruff formatting and lint passed.
