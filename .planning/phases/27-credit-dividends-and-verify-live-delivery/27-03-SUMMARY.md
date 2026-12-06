---
phase: 27-credit-dividends-and-verify-live-delivery
plan: "03"
subsystem: portfolio-history
tags: [postgresql, dividends, portfolio-ownership, playwright]
requires:
  - phase: 27-02
    provides: Launch-bound due selection and the restricted dividend worker
provides:
  - Authenticated exact dividend History and portfolio reconciliation
  - Launch-day browser evidence across eligible, late and closed portfolios
  - No new payment or History record for zero eligible shares
affects: [27-04, 27-05, 27-06]
tech-stack:
  added: []
  patterns: [immutable payment lineage, owned portfolio read, owned browser integration]
key-files:
  created: []
  modified:
    - backend/tests/test_portfolio_scoped_history.py
    - backend/tests/test_stock_catalog_event_history.py
    - backend/tests/test_dividend_launch_authority.py
    - backend/alembic/sql/0029_stock_dividend_launch.sql
    - backend/app/tasks/dividends.py
    - deploy/tests/dividend-execution-fixture.py
    - frontend/e2e/dividends-history.spec.ts
key-decisions:
  - "Reconcile visible dividends through the existing private History and Portfolio components."
  - "Require positive eligible quantity for a first payment. Preserve positive-share credits rounded to zero and allow verified corrections to existing payments."
  - "Use the migration-installed role grants and fixed New York date in the owned browser stack."
requirements-completed: [DIV-10]
duration: approximately 28 min
completed: 2026-12-05
---

# Phase 27 Plan 03 — Private History and Portfolio reconciliation

The selected portfolio shows the exact dividend proceeds and the verified
terms. The current value and return reflect the credited cash once, and
linked corrections retain their private original. The launch-day browser
scenario matches a $0.25 credit and a $10,200.25 portfolio after a real
post-cutoff sale. The late-purchase and closed accounts keep their balances.

## Execution

| Task | Result | Commits |
| --- | --- | --- |
| 27-03-01 | Verified selected-portfolio exact-cent cash, fixed marks, return, off-page original lineage and the current catalog terms | `d33bc7c` |
| 27-03-02 | Verified the normal restricted worker, launch-day and prelaunch processing, browser cash and History, replay and linked corrections | `586ab57`, `11bf51a`, `dff40e7` |

## Verification

- 80 distinct isolated PostgreSQL History cases passed across one 79-pass
  run and the focused serialized-date correction. Both stock cohorts
  passed on the current schema.
- The final 82-case launch, restricted cash, scheduler and compatibility
  run passed. Checks include preserved positive-share rounded-zero
  payments and a zero-quantity correction to a prior original.
- The affected 35-case PostgreSQL run measured all 63 statements and 16
  branches in `backend/app/tasks/dividends.py`.
- All 41 existing History component tests and 12 browser harness
  contracts passed. Frontend lint, typecheck, Prettier and focused
  Python lint passed.
- All six distinct dividend browser journeys passed on the same
  application sources across the four passing scenarios in the full run
  and the isolated two-case rerun. The latter used dedicated artifact
  directories and corrected the split fixture's admission read.
  Local receipts are `2703-browser-final.log` and
  `2703-browser-focused-final.log` in the dividend staging directory.

The isolated browser campaign built local source layers using cached
locked runtime dependencies. The release image build and complete
browser suite remain part of Plan 27-05. The retained revision 0014
fixture program is byte-identical to the predecessor.

## Deviations

- **[Rule 1]** The new browser case found a misleading zero-dollar
  original on a late-buy-only root. The scheduler skips unanchored
  zero-share snapshots, and the locked 0029 authority refuses a first
  payment for zero eligible shares. Linked corrections and prior
  originals remain immutable. The refreshed catalogue digest is
  `65595ae1350323537a0f5eeb864c3911f04273048c19436ac6380bf88aa238db`.
- **[Rule 3]** The browser fixture binds the launch date as the
  authenticated migrator and records reviewed synthetic facts and
  completed observations before using the restricted worker. The
  pagination fixture batches its 28 events within the existing
  reviewed-scope size limit.
- **[Rule 3]** Verified catalog projection by extending the existing
  current two-cohort renewal test. The retained catalog History
  compatibility case continues to use its explicit 0026 lane.

## Release follow-up

The separate catalog Playwright lane reaches the retained fixture's schema
guard and requires 0029 admission and launch-bound action evidence in
`frontend/e2e/stock-trade-fixture.py`. Plan 27-05 owns complete release
integration. Current real-source qualification remains a Phase 26 delivery
prerequisite.

## Self-Check: PASSED
