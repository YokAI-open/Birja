---
phase: 29-trade-bonds-in-existing-portfolios
plan: "02"
subsystem: database
tags: [postgres, alembic, dividends, stock-catalog, bonds, scheduler]
requires:
  - phase: 29-01
    provides: Exact schema 0030, restricted role fingerprints and paired bond fill evidence
provides:
  - Exact ordinary bootstrap and read admission on schema 0030
  - Existing dividend, catalog and daily scheduler compatibility on schema 0030
affects: [29-03, 29-06, 29-08, 31]
tech-stack:
  added: []
  patterns: [finite revision admission, pinned effective ACL, isolated PostgreSQL proof]
key-files:
  created: []
  modified:
    - deploy/db/bootstrap-roles.sql
    - deploy/tests/test-dev-bootstrap.py
    - deploy/tests/test-portfolio-validation-contracts.py
    - backend/app/tasks/stock_dividend_activation.py
    - backend/app/tasks/stock_catalog_import.py
    - backend/tests/test_bond_schema.py
key-decisions:
  - "Admit 0030 alongside reviewed 0029 dividend activation and existing catalog revisions."
  - "Keep the exact recovery source pins and exercise the preflight dispatch contract independently."
patterns-established:
  - "Advance current head assertions while explicitly exercising retained predecessors."
requirements-completed: [BOND-03, BOND-07, BOND-09]
duration: 31 min
completed: 2026-12-06
---

# Phase 29 Plan 02 Summary

The ordinary 0030 bootstrap grants the exact bond read and receipt permissions
and preserves existing portfolio, stock, dividend and scheduler behavior.

## Performance

- Started 2026-12-06T22:02:37Z and completed 2026-12-06T22:33:32Z.
- 31 min elapsed. Three tasks and 14 owned files.

## Outcomes

- Added 0030 catalogue and ACL fingerprints to role provisioning. The app
  reads issues and input versions and can insert immutable fill facts. The
  0029 predecessor ACL and existing retained grant profiles remain admitted.
- Checked the actual retained dividend launch date after a populated
  0029→0030 migration. Restricted scheduler readback reported ready and
  authenticated migrator readback still admitted the catalog entry points.
- Exercised a daily capture under `birja_scheduler` on 0030. It persisted
  four active portfolios, preserved the exact cash-only valuation and
  excluded the closed portfolio.

## Task commits

| Task | Commit | Result |
|---|---|---|
| 29-02-01 | `5ea56461` | Exact runtime roles and stock authority |
| 29-02-02 | `835b4dbd` | Current migration and closure authority checks |
| 29-02-03 | `47f17fb9` | Current finance and scheduler checks |

## Verification

- 47 deployment harness contract tests passed.
- Built pinned test-builder image `birja-backend-test:phase29-0030`
  with image ID `sha256:58aaf168ff12b143fe47253461b8422ea8e381f78fd5ec1738c86739dcd667cc`.
  Both fresh and populated development diagnostics passed. The populated lane
  also validated explicit 0024 and 0025 stages and kept original balances.
  The diagnostic verified least-privilege bond grants and removed both
  owned Compose projects.
- 38 bond schema, dividend activation, catalog publisher and catalog API
  tests passed.
- 277 development, finite migration, schema admission, closure and migration
  tests passed. The existing runpy entrypoint warning remains nonblocking.
- 114 strategy, dividend, split, bond schema, scheduler and stock-trading
  tests passed. A second pinned disposable pair allowed the independent
  verification to run concurrently and was removed when it finished.
- Changed backend files passed scoped Ruff and format checks. Both changed
  runtime modules passed mypy.

## Retained recovery boundary

The dispatch unit now asserts the real preflight still invokes retained
source authentication while isolating that dependency from its synthetic
command tests. The recovery scripts, archive pins and Phase 27 workflow
checks retain exact-source verification. The existing GitHub recovery job
requires the Phase 27 0029 profile. That profile matches the pre-migration
source at `664a3952` and rejects the current 0030 checkout because eight
pinned source files changed across Plans 29-01 and 29-02. Phase 31 owns the
release recovery proof and 0030 source binding. The Plan 02 test results refer
to local 0030 runtime verification.

## Handoff

Plan 29-03 can use the 0030 authority from Plan 29-01 and the same original
guarded backend pair recorded in that summary. The orchestrator owns shared
phase tracking.

## Self-Check: PASSED
