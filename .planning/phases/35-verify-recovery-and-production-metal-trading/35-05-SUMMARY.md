---
phase: 35-verify-recovery-and-production-metal-trading
plan: "05"
subsystem: production-cutover-and-recovery
tags: [metals, rollout, recovery, provenance]
requires:
  - phase: 35-01
    provides: Exact v12 recovery profile and retained v11 source
  - phase: 35-03
    provides: Common eligibility and bounded collector command
provides:
  - Exact release preparation and separately routed candidate cutover
  - Durable source/day/slot ownership and scoped serving evidence verifier
  - Verified release-shaped v12 package and owned staged receipt
affects: [35-02, 35-06, 35-08, 35-09]
tech-stack:
  added: []
  patterns: [protected operation receipt, isolated Compose candidate, durable slot claim]
key-files:
  created:
    - deploy/metal-release-stage.py
    - deploy/tests/test-metal-cutover-contracts.py
  modified:
    - deploy/deploy-entrypoint.sh
    - deploy/deploy.sh
    - deploy/backup-snapshot.py
    - deploy/verify-restore.py
    - deploy/RUNBOOK.md
key-decisions:
  - Keep the existing retained writer boundary and route the isolated candidate in a separate project until admission.
  - Keep provider attempts independent of candidate volumes and hold uncertain days against further collection.
requirements-completed: []
requirements-advanced: [METAL-15, METAL-16]
duration: 19min
completed: 2026-12-11
---

# Phase 35 Plan 05 selected metals cutover summary

The selected metals supervisor binds preparation to the measured host,
tested main release, checked v12 archive, active predecessor and requested
volume identities. It stages the exact frozen copy in its own Compose
project and calls the existing checked migrator and common readiness rule.
Provider attempts remain spent across discarded copies and retry. The
retained writer marker precedes any serving route change, and the readiness
check runs again before opening writers on the verified candidate ledger.

The private serving verifier matches six normal confirmation and replay
receipts, their scoped History rows, and the live ledger. Completion also
requires a later accepted collection event and the independently restored
snapshot of the same selected release.

## Verification

- Seven focused metals cutover cases, 27 existing selected-cutover cases,
  five metals snapshot cases, and five retained bond snapshot cases passed.
  The candidate projection was rendered using the real Compose CLI with
  isolated fixture values. All 126 legacy deploy compatibility assertions
  passed. Python and shell syntax and whitespace checks passed.
- Packaged the actual locked restic binary and signed provenance and the
  pinned PostgreSQL image from exact source `1ad4fd02`. Verified the v12
  archive and staged it into the owned test host with the package image
  digest and no pull fallback. The prior v12 build was rejected when checked
  as v11.
- The final archive is
  `/tmp/birja-backup-test-phase35-package.5JUyyE/recovery.tar.gz` with SHA-256
  `0ff4d4f90f585a36cc69c6be94f53028deb2acaaceb5dfd20e3c2c46dbc6d535`.
  Its stage is under the same directory's `host` path. Package evidence is
  from the isolated release-shaped test. Actual hosted release and production
  readiness remain gated by the downstream plans.

## Task commits

| Task | Red | Implementation |
| --- | --- | --- |
| 35-05-01 | `31326466` | `11192fea` |
| 35-05-02 | `9884794f` | `21df9cb1`, `1ad4fd02` |
| 35-05-03 | `f520dbb4` | `0ede0413` |

## Deviations from plan

- The compatibility fixture required the existing `v0.7.0` tag. Imported
  the exact tag from the local checkout to run the original checks.
- The previously approved public restic test artifacts had been removed
  from the temporary cache. The orchestrator reverified the published
  signature and exact approved checksums and restored the isolated test
  cache. The final package rehearsal used those exact bytes.
- The v12 staged predecessor profile admits the retained v11 `0031` source.
  An observed `0032` serving predecessor fails before fencing until its
  exact recovery profile is qualified. Plan 35-02 separately verifies the
  populated `0032` upgrade path in isolation.

## Self-Check: PASSED

All declared implementation files and task commits exist. The owned package
and staged inventory retain their exact verified identity. METAL-15 and
METAL-16 remain pending their hosted and production outcomes.
