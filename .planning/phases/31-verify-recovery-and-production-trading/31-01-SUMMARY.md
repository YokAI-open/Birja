---
phase: 31-verify-recovery-and-production-trading
plan: "01"
subsystem: database-recovery
tags: [postgresql, bond-ledger, backup, recovery]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Exact 0031 settlement authority and logical-restore catalogue
  - phase: 27-credit-dividends-and-verify-live-delivery
    provides: Bound dividend start policy and retained 0029 proof
provides:
  - Canonical snapshot of 50 ledger tables and 35 identity positions at 0031
  - Exact source and no-ACL clone authority fingerprints
  - Source-profile and SQL compatibility proof against released 0029
affects: [31-02, 31-03, 31-04, 31-06]
tech-stack:
  added: []
  patterns: [exported PostgreSQL snapshot, finite revision profiles, isolated no-ACL logical restore]
key-files:
  created: [deploy/tests/test-bond-snapshot-contracts.py]
  modified: [deploy/backup-snapshot.py, deploy/backup-manifest.sql, backend/tests/test_bond_payment_schema.py]
key-decisions:
  - Revision 0031 is the bond snapshot successor to 0029. Revision 0030 is migration-only.
  - The seven new tables include five identity tails and retain the accepted dividend policy.
requirements-completed: [BOND-18]
duration: approximately 20 min
completed: 2026-12-07
---

# Phase 31 Plan 01 — Exact 0031 snapshot contract

**One exported PostgreSQL snapshot now captures the inherited crypto and stock ledger, dividend launch policy, bond contracts, fills, settlement receipts and identities. The restore consumer can compare those facts against an independently restored clone.**

## Task commits

| Task | Red | Green |
| --- | --- | --- |
| Define the canonical 0031 ledger inventory | `ed16fd4d` | `aa4a7021` |
| Authenticate real snapshot evidence and historical boundaries | `11c76bac` | `2f982a6b` |

## Verification

- All four standalone bond snapshot contract tests passed. The released 0029 source at `c558d7d4deb2e13d005013033c6ae74d3ddffe4e` produced byte-identical manifest and schema guard SQL. The exact 0029 and 0031 profiles each refused the other source tree. The 0031 inventory matches the DDL and includes 50 tables and 35 identity positions.
- All six `test_bond_payment_schema.py` tests passed in 63.08 seconds on the guarded PostgreSQL and Redis pair, using the existing locked dependencies offline. The new case migrated a funded portfolio with a booked crypto buy and a bound dividend launch date from 0029 through 0030 to 0031. It preserved the pre-upgrade ledger and added real 0031 principal settlement through the scheduler role. The snapshot validated its archive digest, seven bond table hashes and identity evidence. An independent no-owner, no-ACL logical restore matched the catalogue, all row hashes, financial totals, identity positions and dividend launch policy.
- The populated case refused a zero receipt count paired with a populated digest, a missing identity position or authority routine, and an omitted dividend launch observation. It also checked that the normal and quarantined authority profiles cannot substitute for each other. Ruff formatting and lint passed for the backend test module. `git diff --check` passed.
- The released dividend policy and its original/correction replay proof remain in [Plan 27-04](../27-credit-dividends-and-verify-live-delivery/27-04-SUMMARY.md). This plan extends the snapshot contract. Plan 31-03 still owns the versioned restore consumer and Plan 31-06 owns the integrated encrypted replay required for BOND-18 closure.

## Observed fingerprints

| Evidence | SHA-256 |
| --- | --- |
| Canonical schema, source and clone | `60e5f4634be2730110d5768967955fe60acc9425962fb559b5b39ab73a491196` |
| Catalogue, source and clone | `fa810f30547da86f6c1aea81f058644cb47cd7c7310411cc5191b3bff9849b5c` |
| Normal runtime authority | `53b81eceb6338dffc226a1271b8fd50d839f4e5cf12d986cbeed91870e3bb7c6` |
| Quarantined authority | `e8b99b5545535a98765473b106e987724ab33c46a17436c0a944f7e266ec4b83` |
| Normal ACL | `780155d8a526785da4d9280f2fd6f0dd33ae1c2288c4a5f29d350c7d15ee5fb7` |
| Quarantined ACL and effective default ACL in both databases | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |

Both authority profiles contain 39 routines. The clone uses the inherited default function visibility normalization plus the fingerprints above. The source and clone each reported zero mismatched bond identities or fills. Bond issues, input versions, contract reviews, obligations and payment receipts have owned identity sequences. Fill facts and contract heads use existing trade and issue keys.

## Historical checks and consumer handoff

The exact 0029 profile has 42 pinned files. Nine of those paths differ at the 0031 source: `backend/app/db/dev_bootstrap.py`, `portfolio_bootstrap.py`, `portfolio_migrate.py`, `schema_contract.py`, `backend/app/models/__init__.py`, `price.py`, `backend/app/tasks/stock_dividend_activation.py`, `scheduler.py` and `deploy/db/bootstrap-roles.sql`. The 0031 profile pins those nine current contents and 15 new bond files for 57 entries. Later plans must bind any revised pinned paths to the current source profile and preserve the historical map.

The earlier Phase 29 aggregate reported these five `test_portfolio_smoke_image.py` errors while resolving exact historical fixtures:

- `CurrentImageContracts.test_prepared14_requires_explicit_diagnostic_and_preimport_authority`
- `CurrentImageContracts.test_program_admits_schema_before_application_imports_and_wires_roles`
- `FreshAuthority.test_fresh_program_migrates_directly_to_current_and_uses_real_roles`
- `FreshAuthority.test_legacy14_oracle_retains_every_old_financial_column_and_tail`
- `FreshAuthority.test_upgraded_program_preserves_complete_before_rows_and_identity_tails`

All five passed in the current `test-ci-ops.py` run with their existing assertions and finite compatible-source selection. The aggregate ran 119 checks with one error in `PortfolioValidation.test_old_released_schema_inventory_and_current_successor_remain_distinct`, where the consumer inventory stops before 0031. Plan 31-03 owns the corresponding v11 package and validation change. Use payload version 10 and authenticated revision 0031, preserve the inherited exact 0029 source and v10 package, compare `bond_invalid` and `dividend_launch_policy` alongside the existing accounting and authority fields, then recheck the published preflight and grants after quarantine.

## Deviations from plan

- **[Rule 3] Complete the recovery fixture’s initialization journal.** The generic portfolio matrix seeds records without a journal for some users. The recovery test uses a genuine `initialize_portfolio` call before booking the synthetic crypto buy and migrating, so strict retained accounting checks apply to valid fixture state. The original matrix and manifest requirements are preserved.

## Isolated test fixture

The guarded project `birja-dividend-recovery-phase31-vno8ahx1` remains available to the following plans. Its private manifest is `/tmp/birja-backup-test-phase31-vno8ahx1/dividend-replay-compose.json`. The guard verifies container identity, composition, pinned images and dynamic loopback ports before admitting tests. PostgreSQL and Redis use temporary in-memory storage, with current loopback ports 32850 and 32851. Use the existing synthetic fixture connections and rerun the guard before reuse. The test removed its uniquely named clone and reset the disposable database to the current migration head.

```bash
cd /tmp/birja-bonds-v17.cfXLQoZk/source/backend
export BIRJA_DIVIDEND_TEST_COMPOSE=/tmp/birja-backup-test-phase31-vno8ahx1/dividend-replay-compose.json
export BIRJA_DIVIDEND_TEST_PROJECT=birja-dividend-recovery-phase31-vno8ahx1
export TEST_DATABASE_URL=postgresql+asyncpg://birja_test:test@127.0.0.1:32850/birja_test
export TEST_REDIS_URL=redis://:test@127.0.0.1:32851/0
export UV_CACHE_DIR=/tmp/birja-backup-test-phase31-vno8ahx1/uv
uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py
```

## Self-Check: PASSED

All four planned files exist, all four task commits are ancestors of the plan head and the task commits contain no file deletions.
