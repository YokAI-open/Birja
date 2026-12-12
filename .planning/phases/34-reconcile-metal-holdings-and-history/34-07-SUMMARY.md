---
phase: 34-reconcile-metal-holdings-and-history
plan: "07"
subsystem: database
tags: [postgresql, alembic, startup, role-grants, precious-metals]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Typed daily metal facts and guarded append migration from 34-01
provides:
  - Exact 0033 schema admission for checked migration, dev bootstrap, and canonical role setup
  - App read access to daily metal facts and scheduler append through one guarded routine
  - Preserved finite 0032 metal review and inherited financial authority
affects: [daily-capture-worker, portfolio-history, release-verification, phase-35-recovery]
tech-stack:
  added: []
  patterns: [finite catalogue and grant digests, independently checked role bootstrap]
key-files:
  created: []
  modified:
    - backend/app/db/portfolio_bootstrap.py
    - backend/app/db/dev_bootstrap.py
    - backend/app/db/portfolio_migrate.py
    - backend/app/db/schema_contract.py
    - backend/app/db/metal_bootstrap.py
    - backend/app/tasks/stock_dividend_activation.py
    - deploy/db/bootstrap-roles.sql
    - backend/tests/test_migrations.py
    - backend/tests/test_dev_bootstrap.py
    - backend/tests/test_portfolio_migrate.py
    - backend/tests/test_metal_schema.py
    - backend/tests/test_metal_successor.py
key-decisions:
  - Restrict daily metal capture admission to the exact final 0033 catalogue and privileges.
  - Retain the independent 0032 consumer and role contracts alongside 0033.
  - Admit only measured incoming relation and default privilege pairs to 0033 grant installation.
requirements-completed: [METAL-11, METAL-13]
duration: 13min
completed: 2026-12-10
---

# Phase 34 Plan 07 — Checked startup and role grants

**Fresh and populated databases reach the same restricted 0033 role contract. Existing metal enrollment, approved source reviews, stock dividend activation and bond payment workflows pass on both 0032 and 0033.**

## Task commits

| Task | Regression test | Implementation |
|---|---|---|
| Pin the 0033 revision and exact grants | `c616050f` | `cfe9bda3` |
| Wire checked migration and dev bootstrap | `5c1e8ce9` | `9d70ff62` |
| Carry source review and inherited financial roles forward | `65c29dac` | `63bca5b4` |

## Fingerprints

| Contract | SHA-256 |
|---|---|
| `backend/alembic/versions/0033_portfolio_daily_metal_values.py` | `f823dc128957c446626fb86996692b44f05bfa625d48a254f8400d7eff50cf05` |
| `backend/alembic/sql/0033_portfolio_daily_metal_values.sql` | `ebc328c3b4fa3c87f3fd99dfa9720ea68a5720ebae0f6362f4f2e51623653a32` |
| 0033 PostgreSQL catalogue | `96266035dd8faaf85c6dc90c7d7fa744399fd512815b88c85b3a1c688bbda66c` |
| Final 0033 ACL | `577f9331dcecfb0a4eea0cc1d2f522c56a5686878692eb08e03d53776c36c8e2` |
| Final migrator default ACL | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |

The exact input ACLs are the restricted fresh grant profile, 0031 grants carried through additive DDL, 0032 grants carried through additive DDL, and the final 0033 grant profile for retry. The fresh profile admits the measured PostgreSQL built-in or private defaults. The migrated and already-final profiles require private defaults. Both grant paths reject incomplete privileges.

`metal_daily` requires the final 0033 contract. The existing `portfolio`, `portfolio_daily`, `bond`, `bond_payment` and `metal` consumers retain their previously admitted revisions and add 0033. The app can read `public.portfolio_daily_metal_values`. The scheduler retains scoped parent lookups and the root lock and can execute `public.append_portfolio_daily_value(bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb)`. Its parent INSERT and parent identity sequence USAGE are revoked on 0033. App and scheduler have no direct child write privileges.

## Verification

- Six disposable PostgreSQL checks passed for the canonical bootstrap on fresh, populated 0031 and populated 0032 inputs, the current permission matrix, Alembic head and ORM schema parity.
- Seventy scoped dev bootstrap and checked migration tests passed. The checked migration used a real Alembic child and authenticated migrator twice on fresh and populated 0032 databases. The dev grant authorizer installed matching final privileges after each run. Populated economic rows and daily values survived the retries, and startup enrolled the three-symbol roster. Three additional focused startup and privilege checks passed.
- Sixteen disposable PostgreSQL tests passed for the source-review paths, finite roster enrollment, dividend binding and scheduler readiness, stock catalog and bond publication, bond coupon and principal amounts and History pagination. This batch also verified the full canonical script with initial, 0031, 0032 and already-final grants and confirmed that removing one final grant caused both bootstrap paths to refuse the altered authority.
- Ruff lint and formatting passed on all 11 touched Python files. Mypy passed on all six touched application modules. Git diff validation passed.

## Execution notes

Task 2 included the finite roster-enrollment check because the checked migration command enrolls the roster before it returns. Task 3 completed the independently checked review command and dividend admission. Transport in the owned integration tests was directed to disposable PostgreSQL and Redis. No provider requests or production operations were used. The existing historical deployment and recovery profiles are preserved for Phase 35.

## Self-Check: PASSED

All declared files, task commits, pinned migration hashes and verification results are present in the Phase 34 feature checkout.
