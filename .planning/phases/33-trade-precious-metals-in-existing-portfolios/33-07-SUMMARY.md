---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "07"
subsystem: regression-and-recovery-tests
tags: [postgresql, schema-admission, recovery, bonds, dividends]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Exact 0032 migration and restricted admission from Plans 01 and 04
provides:
  - Current-head finance and authority regression coverage on 0032
  - Authenticated retained 0029 dividend and 0031 bond logical restores
  - Finite current and predecessor dev diagnostics
affects: [33-06, 35, portfolio-recovery]
tech-stack:
  added: []
  patterns: [finite schema fixtures, checksum-bound historical source]
key-files:
  modified:
    - backend/tests/test_portfolio_schema_admission.py
    - backend/tests/test_bond_payment_schema.py
    - backend/tests/test_dividend_launch_recovery.py
    - deploy/tests/test-portfolio-validation-contracts.py
key-decisions:
  - The current test head is 0032 and 0033 is a distinct unsupported sentinel.
  - Local predecessor replays share the tested Git archive for release source 13282395af9888544911f512c0e032499e08accc.
requirements-completed: [METAL-04, METAL-08, METAL-09]
duration: 10min
completed: 2026-12-10
---

# Phase 33 Plan 07 — Current and retained recovery fixtures

Current finance and authority tests now exercise PostgreSQL schema `0032`. The historical recovery tests reconstruct the exact producer and verifier for their `0029` and `0031` snapshots.

## Task commits

| Task | Commit |
| --- | --- |
| Current-head finance fixtures and finite predecessor admission | `5c599901` |
| Historical snapshot tools and exact dev diagnostics | `d27ac1e5` |

## Verified behavior

- The pre-implementation reproduction confirmed that the old unsupported sentinel `0032` had become an admitted inventory. Current closure, dividend, portfolio ownership and drift checks now use the actual successor. Explicit earlier bond, History and dividend fixtures retain their measured revisions. Unknown `0033` exercises refusal separately.
- The fixed local archive comes from Git commit `13282395af9888544911f512c0e032499e08accc`. Its SHA-256 is `ab0bb3a8492503df028432c64f69a7f4504e6c5befb3323e77fe447369faa53d`. The checksum is checked before extracting regular files and directories into a pytest-owned temporary tree. Both snapshot tests load the checked historical tools using an explicit root. Corrupt bytes are refused before creating the extraction directory.
- The `0031` bond clone preserves launch policy, principal settlement, exact trade and receipt counts, and the original scoped recovery evidence. The `0029` dividend clone preserves its original credit and correction, the `$101.50` final cash oracle, and idempotent restricted replay.
- The dev diagnostic contract compiles and checks default `0032` and explicit `0031`, refuses `0033`, and verifies the existing role and staging assertions.

## Verification

| Check | Result |
| --- | --- |
| Current fixtures and exact targeted checks for catalogue admission, stock splits, entitlements, dividend replay and retained bond refusal | 17 passed |
| Real retained PostgreSQL schema, snapshots, separate logical clones and archive tamper refusal | 8 passed |
| `python3 deploy/tests/test-portfolio-validation-contracts.py` | 51 passed |
| Scoped Ruff lint and format across all 12 changed backend test files | Passed |

The broader 196-case fixture batch was interrupted after 65 passing cases to share the isolated stack with the trade executor. The targeted batch exercised the remaining changed expectations. The complete integration suite belongs to Plan 33-06.

## Release dependency

Phase 35 verifies the exact current `0032` source, the required hosted ops job and same-archive encrypted recovery. The tests in this plan preserve the historical restoration evidence with the original authenticated authority.

## Self-Check: PASSED

Both task commits and every planned test file are present. The corrupted-archive, finite main and historical schema, and real clone checks passed. The working tree contains only declared test and summary edits.
