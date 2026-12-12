---
phase: 34-reconcile-metal-holdings-and-history
plan: "08"
subsystem: verification
tags: [postgresql, alembic, startup, validation, precious-metals]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Exact 0033 startup and privileges with finite predecessor contracts from 34-07
provides:
  - Real 0033 role, lifecycle, dividend and prior financial fixture coverage
  - An owned compiled-image dev startup diagnostic with explicit 0032 and 0031 modes
affects: [phase-34-integrated-verification, phase-35-recovery]
tech-stack:
  added: []
  patterns: [exact schema pins, synthetic strategy ledger, retained source authentication]
key-files:
  created: []
  modified:
    - backend/tests/test_portfolio_schema_admission.py
    - backend/tests/test_portfolio_closure_critical.py
    - backend/tests/test_portfolio_strategy_lifecycle.py
    - backend/tests/test_portfolio_splits.py
    - backend/tests/test_dividend_authority.py
    - backend/tests/test_portfolio_dividend_authority.py
    - backend/tests/test_portfolio_dividends.py
    - backend/tests/test_bond_event_history.py
    - backend/tests/test_bond_payments.py
    - backend/tests/test_bond_portfolio_valuation.py
    - backend/tests/test_metal_scheduler.py
    - deploy/tests/test-dev-bootstrap.py
    - deploy/tests/test-portfolio-validation-contracts.py
key-decisions:
  - Install exact 0031 predecessor privileges during the populated retained 0025 ledger upgrade.
  - Advance the isolated image diagnostic with a complete synthetic 0032 cash, holding, trade and capture record.
requirements-completed: [METAL-11, METAL-12, METAL-13]
duration: 21min
completed: 2026-12-10
---

# Phase 34 Plan 08 — Current fixture and startup verification

**The actual 0033 test paths enforce the current narrow grants, while explicit historical fixtures keep their original revision, accounting data and recovery tools.**

## Task commits

| Task | Commit |
|---|---|
| Current schema admission, closure, strategy, splits and dividend authority | `ee5f32de` |
| Prior dividend and bond fixtures and metal FK cleanup | `b5e40eb3` |
| Finite diagnostic regression contract | `5cd861c6` |
| Current startup diagnostic and populated predecessor proof | `ea0b4016` |

## Audited revision pins

| Test or diagnostic | Verified contract |
|---|---|
| Portfolio schema and closure admission, strategy lifecycle, splits and current dividend fixtures | Exact 0033 installed authority. Unsafe and unsupported inputs still exercise refusal. |
| Dividend authority branches | 0029, 0030, 0031, 0032 and 0033 exercise the launch policy. The explicit 0025 setup remains a separate retained case. |
| Bond History, payment cycles and valuation | Existing retained 0030 and 0031 behavior remains in scope. Deliberate unknown-revision inputs use 0034. |
| Dev bootstrap | Current 0033 is the default. Explicit 0031 and 0032 modes select their own preflight and grants. |

The populated 0025 ledger first exercises the genuine retained consumer, then passes through installed 0031 authority before the current preflight. The 0033 image diagnostic prepares a synthetic 0032 portfolio, keeps its BTC fill, position, cash and daily aggregate exact across the normal upgrade, and verifies the successor ACL. Its app role has read-only child access. Its scheduler retains the scoped parent read and receives the append routine, with direct parent inserts, sequence access and direct child writes refused.

The 0029 dividend and 0031 bond recovery tests load their snapshot and restore tools from Git commit `13282395af9888544911f512c0e032499e08accc`. Rebuilding its `backend deploy` tar with `tar.umask=0002` returned the pinned SHA-256 `ab0bb3a8492503df028432c64f69a7f4504e6c5befb3323e77fe447369faa53d`. The loader rejects mismatched archive bytes before extraction.

## Verification

- PostgreSQL authority and lifecycle coverage for `test_portfolio_schema_admission.py`, `test_portfolio_closure_critical.py`, `test_portfolio_strategy_lifecycle.py`, `test_portfolio_splits.py` and `test_dividend_authority.py`. All 140 planned cases passed across the two owned runs. The first run verified 26 unchanged cases, and the second verified the corrected retained ledger and remaining 113 cases. The stock calendar dependency emitted eight timezone deprecation warnings.
- 63 owned PostgreSQL cases passed across `test_portfolio_dividend_authority.py`, `test_portfolio_dividends.py`, `test_bond_event_history.py`, `test_bond_payments.py`, `test_bond_portfolio_valuation.py`, the shared metal scheduler and private trade round trip fixtures, and the retained 0029/0031 restore and tamper checks.
- All 51 checks in `python3 deploy/tests/test-portfolio-validation-contracts.py` passed. Both diagnostic sources compile. The CLI refuses revision 0034 before any Docker call. Ruff lint and formatting passed on all 11 touched backend fixtures.
- Plan 34-06 owns the built-image proof using `python3 deploy/tests/test-dev-bootstrap.py --revision 0033 --image IMAGE`. The exact current-source hosted recovery gate remains in Phase 35.

## Execution notes

- The retained 0025 fixture needed a checked intermediate 0031 stage because current bootstrap requires measured incoming authority.
- The shared scheduler fixture clears the successor child rows alongside the retained metal tables in the owned test database. PostgreSQL otherwise refuses cleanup because the child references retained observations and reviews.

## Self-Check: PASSED

All declared sources and task commits exist. Verification used only owned synthetic PostgreSQL and Redis and the pinned retained source.
