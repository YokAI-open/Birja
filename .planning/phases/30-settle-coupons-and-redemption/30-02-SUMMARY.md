---
phase: 30-settle-coupons-and-redemption
plan: "02"
subsystem: database
tags: [postgresql, alembic, dividends, stock-catalog, bonds, portfolio]
requires:
  - phase: 30-01
    provides: Exact schema 0031 and restricted coupon and principal authority
provides:
  - Ordinary runtime and stock operator compatibility on 0031
  - Existing dividend, split and portfolio closure accounting verified on 0031
  - Development bootstrap diagnostic for the 0031 app and scheduler privileges
affects: [30-10, 31]
tech-stack:
  added: []
  patterns: [finite revision admission, pinned effective ACL, isolated PostgreSQL proof]
key-files:
  created: []
  modified:
    - backend/app/tasks/stock_dividend_activation.py
    - backend/app/tasks/stock_catalog_import.py
    - backend/tests/test_dev_bootstrap.py
    - backend/tests/test_portfolio_migrate.py
    - backend/tests/test_portfolio_schema_admission.py
    - backend/tests/test_portfolio_closure_critical.py
    - backend/tests/test_portfolio_strategy_lifecycle.py
    - backend/tests/test_portfolio_dividends.py
    - backend/tests/test_portfolio_dividend_authority.py
    - backend/tests/test_dividend_authority.py
    - backend/tests/test_portfolio_splits.py
    - deploy/tests/test-dev-bootstrap.py
    - deploy/tests/test-portfolio-validation-contracts.py
key-decisions:
  - Extend only finite ordinary stock admission to the reviewed 0031 revision.
  - Preserve exact retained source pins and prior authority profiles.
requirements-completed: [BOND-14, BOND-15]
duration: 24 min
completed: 2026-12-07
---

# Phase 30 Plan 02 — Ordinary operation on schema 0031

**Schema 0031 keeps stock activation, catalog import and the existing portfolio accounting paths working with the reviewed grants.**

## Task commits

| Task | Commit | Result |
| --- | --- | --- |
| 1 | `f224b6c1` | Exact 0031 stock admission and ordinary migration or bootstrap expectations |
| 2 | `692c48f7` | Current closure, strategy, dividend and split regressions |
| 3 | `e1b31917` | Development bootstrap diagnostic and source contracts |

## Verification

- All 240 migration, dev bootstrap, finite migration command and schema admission tests passed in 21 min 6 s on the original guarded pair. The existing runpy entrypoint warning appeared. The role and migration checks applied the reviewed SQL and read PostgreSQL's actual grants.
- One targeted recheck passed for both stock entry points. The authenticated migrator admitted the financial catalog and bound the dividend launch on 0031 on the disposable database. The suite reused the preceding authorization cases and rolled back the synthetic launch transaction.
- All 146 accounting regressions passed in 12 min 47 s on a second guarded pinned pair. They include current closure, strategy, dividend and split cases and six unchanged exact 0030 bond schema cases. Pandas emitted eight timezone conversion deprecation warnings. The second pair and its private manifest were removed.
- The dev diagnostic parsed and all 47 deploy validation contract tests passed. The diagnostic checks that only the scheduler can call bond settlement and that it cannot update cash directly. Plan 10 will run the diagnostic on the built candidate in fresh and upgraded lanes.
- Ruff and format checks passed for all 11 backend edits. Mypy passed for both updated runtime modules. `git diff --check` passed.

## Current and retained revisions

| Scope | Revision and evidence |
| --- | --- |
| Ordinary application startup, role provisioning, stock admission and accounting | Current 0031. The schema-migration source inventory pins both new migration files. Unknown future inventory uses the synthetic revision 0032. |
| Stock dividend runtime | 0029 and 0030 remain expressly listed with 0031. The exact 0025 routine and authority checks in `test_dividend_authority.py` keep their own pre-launch fixture. |
| Migration and bond schema | Dev dispatch and the authenticated inventory sweep still exercise 0029 and 0030. Unchanged `test_bond_schema.py` retains its 0029 and 0030 checks. Plan 01 has the exact 0030-to-0031 populated upgrade and dedicated 0031 payment authority proofs. |
| Dev staged diagnostic | Staged 0015/0016 and 0024/0025 and the retained 0025 test program stay pinned. Plan 10 moves the current browser harness and fixture receipt together to 0031. |

## Phase 31 handoff

The required release recovery preflight still authenticates the exact Phase 27
`deploy-recovery-v10` profile for 0029 at `664a3952`. A read-only check found
eight mismatches among its 42 pinned files at this plan's source. The files are
`dev_bootstrap.py`, `portfolio_bootstrap.py`, `portfolio_migrate.py`,
`schema_contract.py`, `models/__init__.py`, `models/price.py`,
`stock_dividend_activation.py` and `bootstrap-roles.sql`.
Phase 29 also recorded five retained closure fixture source assertion
failures in the aggregate operations suite. Phase 31 owns the reviewed
0031 successor recovery proof and required release CI.
[Phase 29 release boundary](../29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md#release-boundary)

## Deviations

- Ran the independent database suites in parallel on separate guarded pairs.
  Rechecked the strengthened Task 1 test individually after its file was
  imported by the already running migration suite. The original pair stays
  available for downstream plans.

## Self-Check: PASSED
