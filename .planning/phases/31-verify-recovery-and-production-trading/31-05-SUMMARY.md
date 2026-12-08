---
phase: 31-verify-recovery-and-production-trading
plan: "05"
subsystem: bond-production-cutover
tags: [bonds, postgresql, redis, recovery, release]
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Exact v10 and v11 recovery packages, bond admission and scheduler evidence
provides:
  - Protected 0031 preflight and single-lock selected-datastore cutover
  - Read-only serving diagnostics and maintenance and live receipt verification
affects: [31-06, 31-07, 31-08, 31-09]
tech-stack:
  added: []
  patterns: [Retained manifests, same-operation lock, durable writer boundary]
key-files:
  created: [deploy/bond-release-stage.py]
  modified: [deploy/deploy-entrypoint.sh, deploy/deploy.sh, deploy/configure-db.sh, deploy/smoke-prod.sh, deploy/tests/test-selected-cutover-contracts.py, deploy/tests/test-deploy-compatibility.sh, deploy/RUNBOOK.md, deploy/BOND-INPUTS.md]
key-decisions:
  - Preserve the finite historical 0029 launcher and require the protected supervisor for first 0031 writer startup.
  - Mark the first possible writer durably and restrict subsequent recovery to the exact selected 0031 route.
  - Replace one retained manifest reference when switching the backup sources to v11, preserving the original v10 archive and custody inventory.
requirements-completed: [BOND-18, BOND-19, BOND-20]
duration: 25min
completed: 2026-12-07
---

# Phase 31 Plan 05 — Protected Bond Release Cutover

**The protected 0031 supervisor binds the live rollout to the exact hosted archive, freezes and independently verifies the prior ledger, and keeps one lock through selected-copy admission, writer startup and v11 recovery activation.**

| Task | Failing tests | Implementation |
| --- | --- | --- |
| 31-05-01 Protect source, hosted proof, live inputs and predecessor routing | `3287d1c7` | `b2adcd4a` |
| 31-05-02 Preserve the frozen original and promote under one lock | `35c57ac2` | `16759900` |
| 31-05-03 Verify serving health, the review trigger and locked-down receipts | — | `9006216c` |

## Verification

- All 16 selected-cutover contracts passed. They cover exact host request fields, benign prewriter and postwriter refusals, ordered handoffs, the cold-copy mount contract and exact Decimal portfolio and History evidence. The retained installer and its full historical deploy compatibility suite also passed.
- The already-local authorized PostgreSQL runtime copied two disposable synthetic directory pairs through the real `cold_copy_pair`. The targets had different initial modes and the sources used PostgreSQL/Redis UIDs 70 and 65532. The copy verified both original and target file contents and ownership while the originals were mounted read-only. Source-tree whitespace checks, Python compilation and shell syntax checks passed.
- The production lane requires verified old recovery and ops manifests, the clean exact main checkout and its hosted receipt, protected reviewed packet hashes, matching old effective stock/private configuration and separate TLS app/scheduler/migrator logins. Its normal backup, restore, configure and activation handoffs preserve the verified inherited descriptor. It records exact source, frozen snapshot and canonical state, both measured copies, candidate admission, a conservative possible-writer marker, running readiness and successor backup binding. Stock dividend activation and the ordinary crypto/daily settings retain their existing posture.
- The real serving check reads the installed scheduler's PID1-bound completed cycle and read-only admitted issue status. Maintenance and live receipt commands authenticate the selected `0031` config and v11 recovery binding. The live verifier compares the actual owned ledger with the four confirmed fills, validates signed-in History and replay evidence, and requires current daily timer and post-action restore evidence.

## Handoff

- Plan 31-06 imports `supervise(driver, record)` from `deploy/bond-release-stage.py`. The driver supplies `assert_lock()`, `save(record)`, the ordered `prepare`, `fence`, `verify_original`, `copy_original`, `migrate`, `admit`, `start_writers`, `verify_serving`, `select_recovery` calls and the guarded `recover_original` and `resume` branches. Each stage receives the current evidence and returns its own JSON-safe evidence. The owned rehearsal can reuse `cold_copy_pair` with two verified original/candidate path pairs and the exact local PostgreSQL image ID. Production has no synthetic CLI switch.
- The protected source preflight calls `run-portfolio-validation.py --phase 31 --suite recovery-successor --verify-successor-receipt SHA --receipt-dir /etc/birja/bond-inputs/ci --hosted-run-id ID`. The successor runner must authenticate the imported run and exact commit and return exactly the `recovery.tar.gz` SHA-256 and canonical `status.json` SHA-256. The private request binds both digests before downtime.
- Plan 31-06 still exercises the same supervisor in the full isolated populated `0029→0030→0031` encrypted campaign and publishes the hosted receipt. Plans 31-08 and 31-09 still establish actual-host preflight, cutover, recurring review and live trading evidence. Plan 05 performed no actual production or provider operations.

## Deviations from Plan

- [Rule 3] The archived 0029 shell regression selected the current working branch when preparing the synthetic old source. The 0031 authority files then correctly failed the historical exact-source check. The fixture now uses the authenticated `c558d7d4` historical source. Historical assertions continue to check the same migrations, staging flags and refusal conditions.

## Self-Check: PASSED

The requested source, shell, test and runbook changes and all five task commits are present on the phase branch. Scope checks found no deletions or unrelated source changes.
