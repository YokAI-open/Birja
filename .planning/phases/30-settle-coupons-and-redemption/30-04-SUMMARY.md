---
phase: 30-settle-coupons-and-redemption
plan: "04"
subsystem: payments
tags: [bonds, scheduler, postgresql, coupons, principal, recovery]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Exact 0031 authority and reviewed schedules from Plans 30-01 through 30-03
provides:
  - Bounded due-work catch-up in the ordinary scheduler
  - Exact coupon and principal evidence under restricted database identities
  - Logical clone proof with the same catalogue, grants and immutable cash receipts
affects: [portfolio-daily-values, bond-history, candidate, release-recovery]
tech-stack:
  added: []
  patterns: [keyset sweep, one transaction per payment group, database-locked eligibility]
key-files:
  created:
    - backend/app/tasks/bond_payments.py
    - backend/tests/test_bond_payment_scheduler.py
    - backend/tests/test_bond_payments.py
  modified:
    - backend/app/tasks/scheduler.py
    - backend/tests/test_scheduler_loop.py
    - backend/alembic/sql/0031_bond_payments.sql
    - backend/app/db/portfolio_bootstrap.py
    - deploy/db/bootstrap-roles.sql
key-decisions:
  - Run due bond groups independently of the price feeds and before the existing daily capture on each shared cadence.
  - Advance past retriable groups within the sweep and rediscover pending groups after it wraps or the process restarts.
  - Keep the current schema fingerprint stable through logical restore with equivalent explicit check bounds.
requirements-completed: [BOND-12, BOND-13, BOND-14, BOND-15]
duration: 17min
completed: 2026-12-07
---

# Phase 30 Plan 04 — Schedule and recover contractual bond cash

**The ordinary scheduler processes bounded groups with current reviewed terms, pays a sold-out Treasury coupon and the corporate coupon and principal, and replays the original receipts after interruption and logical restore.**

## Task commits

| Scope | Commit |
| --- | --- |
| Fair sweep and cancellation RED | `4f7f2ea1` |
| Scheduler lane and predecessor regressions | `1cef0a70` |
| Exact catalogue correction for logical restore | `03f7da93` |
| Restricted payments, contention, response loss and restore proof | `d9e8894a` |

## Scheduler contract

`run_bond_payment_cycle(engine, cursor, *, page_size=8)` requires the exact
0031 bond-payment consumer before selecting due groups. Each 60-second
sweep step reads at most one page ordered by due date, issue and portfolio.
The cap is 100 groups per call, with a 20-second cycle deadline and a
two-second limit per group. It advances across actual refusals and transient
group errors and wraps on a short or empty page. Cancellation propagates
without skipping the interrupted group. Earlier successful commits remain
durable. A new process starts with an empty `BondPaymentCursor`.

The progress result distinguishes posted receipts, prior receipts, refusals,
unchanged groups and retries. The ordinary scheduler wires the lane before
optional daily capture on its existing cadence. The lane runs when capture
is disabled and when price refreshes return errors. It uses no HTTP or Redis
clients, and only the installed scheduler function decides and writes cash.

## Local verification

| Evidence | Observed result |
| --- | --- |
| Task 1 scheduler and loop | 35 guarded tests passed |
| Final payment, scheduler, schema, current source and authenticated startup | 51 guarded tests passed in 137.26 seconds |
| Critical scheduler module branch coverage | 100%, 65 statements and 8 branches |
| Deployment role SQL | Applied successfully in the owned stack. The app and scheduler authenticated separately and admitted exact 0031. |
| Deployment validation, Ruff, formatting, mypy and Git diff | 47 deployment checks passed. All scoped lint, types and whitespace checks passed. |

- Reviewed fixture terms and fills use the normal publisher and trade service.
  The Treasury holder sold after the cutoff and before the delayed scheduler
  run. The sale left zero face, and the verified cutoff fill earned exactly
  `2.44 USD` for `100` face at `4.875%`. A second portfolio reached zero
  face before cutoff and received no credit. The retained strict-cutoff test
  also passed for equal and later fill timestamps.
- The corporate maturity credited a `41.50 USD` coupon and `2,000.00 USD`
  principal on `2,000` face at `4.150%`. Both receipts have the same
  recorded instant and distinct obligations. Full face and the actual fill's
  cost basis retired atomically. Staged settlement rolled back without a
  balance, position or receipt change.
- Two contenders used authenticated scheduler connections on the same
  portfolio and issue. One simulated a lost response after commit. A fresh
  connection recovered the exact receipts. A blocked group reached its time
  limit without starving a later one, and closure committed after worklist
  selection preserved the other portfolio's frozen cash and position.
- A custom-format dump and restore into a uniquely allocated scratch database
  preserved exact catalogue, grants, cash, positions and receipts. The
  authenticated scheduler replayed the same receipt rows and changed none
  of those facts. The clone was removed by its fixture.

## Deviation and handoff

The restore test initially found one changed catalogue row. PostgreSQL
re-associated `BETWEEN` checks when recreating the contract source validity
constraint from the dump. A flat comparison chain retains the same six
bounds and the same catalogue through dump and restore. The fresh and
populated-upgrade paths, ORM, source allowlist and deployment role SQL were
checked again. The updated fingerprints and preserved original measurements
are recorded in [Plan 30-01](30-01-SUMMARY.md#current-0031-fingerprints-after-the-logical-restore-check).
Retained 0029 and 0030 fingerprints, grants and routine bodies are unchanged.

Plans 05 and 10 can use [the controlled terms and fill helpers](../../../backend/tests/bond_payment_fixtures.py)
and this plan's guarded payment flow. The isolated test pair remains
available. Phase 31 owns encrypted release recovery, required hosted CI
and acceptance on the serving host.

## Self-Check: PASSED

All planned files and task commits exist, with no tracked deletions
or unfinished implementation. The root orchestrator owns the shared phase
status and roadmap updates.
