---
phase: 34-reconcile-metal-holdings-and-history
plan: "01"
subsystem: database
tags: [postgresql, alembic, metals, portfolio-valuation, daily-capture]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Checked 0032 metal instruments, source reviews, observations and fixed-symbol locking
provides:
  - Additive 0033 daily metal holding evidence and an atomic append function
  - Measured revision fingerprints and isolated upgrade, ownership and replay evidence
affects: [metal-holding-valuation, daily-capture-worker, portfolio-history, schema-admission]
tech-stack:
  added: []
  patterns: [typed evidence rows, owning root share lock, ordered symbol locks, half-even numeric rounding]
key-files:
  created:
    - backend/alembic/versions/0033_portfolio_daily_metal_values.py
    - backend/alembic/sql/0033_portfolio_daily_metal_values.sql
    - backend/tests/test_metal_daily_schema.py
  modified:
    - backend/app/models/portfolio_daily_value.py
    - backend/app/models/__init__.py
key-decisions:
  - Store metal details in an immutable child keyed by daily observation and instrument.
  - Verify valuation and display authority on both original and current reviews at capture time.
  - Recompute per-holding value and gain with exact half-even rounding while preserving allocation from the financial snapshot's unrounded denominator.
requirements-completed: [METAL-11, METAL-13]
duration: 15min
completed: 2026-12-10
---

# Phase 34 Plan 01 — Daily metal holding evidence

**Revision `0033` stores a portfolio's held-metal quantities, basis, values and exact price evidence in the same transaction as the first daily aggregate.**

## Task commits

| Task | Failing test first | Implementation |
|---|---|---|
| Typed daily metal facts and immutable evidence links | `a5b60163` | `f52fa458` |
| Checked first-capture append | `38607d35` | `463094a7` |

## Database contract

- `PortfolioDailyMetalValue` maps `public.portfolio_daily_metal_values`. Its key is `(daily_value_id, coin_id)`. Quantity in troy ounces and USD cost basis use `numeric(20,8)`. USD value and gain use `numeric(26,2)`. Return percentage uses `numeric(38,2)` and allocation percentage uses `numeric(5,2)`. All monetary or percentage results are nullable where the underlying valuation is unavailable. The exact same-coin observation and authorizing review use restrictive foreign keys. Unpriced holdings retain quantity and basis plus one of `price_missing`, `price_expired` or `review_unavailable`.
- `public.append_portfolio_daily_value(p_user bigint, p_portfolio bigint, p_day date, p_captured_at timestamptz, p_starting_cash numeric, p_total_value numeric, p_valuation_complete boolean, p_metals jsonb) RETURNS boolean` takes the owning active root share lock, verifies the capture falls on the supplied UTC day at or after 22:00 UTC and inserts against the existing unique portfolio/day key. `true` records the aggregate and every positive held-metal detail, `false` signals an existing capture or unavailable owning root, and a rejected detail on a winning insert rolls back the aggregate as well. Cash-only books can pass `[]`.
- Supply a JSON array with at most three unique roster facts. Include `coin_id`, `quantity`, `cost_basis`, `current_value`, `unrealized_pl`, `unrealized_pl_percent`, `allocation_percent`, `observation_id`, `valuation_review_revision` and `unavailable_reason`. Encode IDs as bounded positive bigint strings and numeric fields as decimal strings. Pass JSON `null` for applicable nullable fields. Use the same portfolio snapshot for the parent and all children.
- The append checks the exact owned quantity and cost basis. A priced child must use the latest published observation available at the capture clock and the latest review revision. Both the original and current reviews must authorize display and valuation, and the observation and current review remain subject to their exclusive expiry. The durable cents and returns are checked against exact half-even rounding. Allocation is calculated by the portfolio snapshot from the unrounded mixed-asset total. The database checks its bounds, excludes it for incomplete totals, and requires it for priced holdings with a complete portfolio total.
- The migration revokes access to the child and append function from PUBLIC and the app, scheduler and action operator roles. Plan 34-07 will install the final scheduler EXECUTE and app SELECT grants, and remove direct scheduler parent-write access when admitting `0033`. The scratch role proof used only the new function EXECUTE grant for `birja_scheduler`.

## Fingerprints for Plan 34-07

| File | SHA-256 |
|---|---|
| `backend/alembic/versions/0033_portfolio_daily_metal_values.py` | `f823dc128957c446626fb86996692b44f05bfa625d48a254f8400d7eff50cf05` |
| `backend/alembic/sql/0033_portfolio_daily_metal_values.sql` | `ebc328c3b4fa3c87f3fd99dfa9720ea68a5720ebae0f6362f4f2e51623653a32` |

## Verification

- All four focused tests passed on disposable PostgreSQL in 23.03 seconds. An Alembic metadata comparison on the populated `0032` predecessor identified the new child as the only added table. A pre-existing aggregate remained byte-for-byte identical through upgrade and empty downgrade. Downgrade refused once typed facts existed.
- The typed child rejected a different metal's observation, invalid quantity precision and inconsistent valuation fields. Updates and deletion of retained facts were refused. Exact Decimal fields round-tripped.
- The append accepted complete and incomplete metal captures and a cash-only capture. Wrong owner, closed root, replay and direct scheduler child deletion were refused or returned the specified no-op. Two simultaneous first captures produced one winner and one complete child set.
- Malformed details, a missing holding, missing display permission, a mismatched review, and capture just before 22:00 UTC left no new aggregate or facts. Half-even arithmetic preserved `$2.50` from `$2.505` and `$0.02` from `$0.025` before calculating percentage return from the unrounded gain.
- Ruff lint and format passed on all four touched Python files. Mypy passed on the two touched model modules. `git diff --check` passed.

## Execution notes

The role proof, upgrade and concurrent transactions ran against disposable PostgreSQL. Runtime admission and app wiring remain in the subsequent plans. No authentication gates or out-of-scope deviations arose.

## Self-Check: PASSED

All declared files, task commits, final migration hashes and focused verification results are present in the Phase 34 feature checkout.
