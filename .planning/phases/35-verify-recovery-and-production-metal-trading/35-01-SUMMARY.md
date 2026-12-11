---
phase: 35-verify-recovery-and-production-metal-trading
plan: "01"
subsystem: recovery
tags: [postgresql, backup, restore, metals]
requires:
  - phase: 34
    provides: Exact schema 0033 authority and typed metal daily records
provides:
  - Separate exact-source v12 package and activation profile
  - Exact retained source bindings for 0031 and the 0032 migration fixture
  - Metals-aware canonical state and independent 0033 restore validation
affects: [35-02, 35-05, 35-06]
tech-stack:
  added: []
  patterns: [source-bound tools, canonical database parity, restricted quarantine]
key-files:
  created: [deploy/tests/test-metal-snapshot-contracts.py]
  modified:
    - deploy/recovery-bundle.sh
    - deploy/backup-snapshot.py
    - deploy/backup-manifest.sql
    - deploy/verify-restore.py
    - deploy/tests/portfolio-sources.py
    - deploy/tests/portfolio-retained-sources.json
    - deploy/tests/test-bond-snapshot-contracts.py
key-decisions:
  - "Keep the latest package on v12 and the original v11 archive bound to its retained source."
  - "Authenticate the empty ACL and default pair inside the no-ACL recovery path before fixed grants."
requirements-completed: []
requirements-advanced: [METAL-15]
duration: 16min
completed: 2026-12-11
---

# Phase 35 Plan 01 recovery profile summary

The v12 tooling validates exact schema `0033` rows, identity sequences and
role authority. It requires the complete release inventory and the tested
Git app, Alembic and production Compose sources before staging and
activation. The retained v11 reader remains tied to its exact `0031` source.
The `0032` source exists for the populated upgrade fixture.

## Verification

- Five new metals contracts, five retained Bond contracts and 12 source
  fixture contracts passed. The stock recovery check passed all 25 offline
  cases and recorded its ten PostgreSQL-only skips. Shell syntax, Python
  compilation and diff whitespace checks passed.
- Owned PostgreSQL 18.7 used image
  `sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b`
  and the locked test-builder with current app and migration sources mounted
  read-only. Source and no-ACL restore matched all 55 canonical tables,
  36 sequence states and 44 function identities. The fixture had two
  same-day reservations, one admitted observation and two typed child rows
  keyed to one daily record. Restricted grants restored exact parity.
- The measured schema hash was
  `75c7dbb042731b980e60df057f3e45f7e8f6547fce09eb4c1bc02327187030b5`.
  The source and quarantine authority hashes are pinned in the producer.
  The measured source catalogue and ACL matched the existing 0033 bootstrap
  pins. The temporary, internal test network and database were removed.
- Two existing CI fixture cases passed after importing the exact historical
  `v0.3.1` tag from the local main checkout. The broader CI contract suite
  still has a pre-existing assertion for 70 critical paths where the
  unchanged CI file lists 74. Plan 35-06 owns the CI fixture expectation.

## Task commits

| Task | Red | Green |
| --- | --- | --- |
| Source and package identity | `81fc0dd8` | `03c64f2e` |
| Canonical state and restore authority | `7f8ff02b` | `ac576bee` |

## Deviations from plan

- The historical Bond tests previously ran the current metals checkout as
  the old `0031` source. The repaired test setup selects exact original and
  replay-fix source revisions and keeps the original dispatch refusal and
  predecessor byte comparisons.
- The normal `0033` preflight refused the no-ACL clone. The recovery reader
  permits only the measured empty ACL/default pair after the equivalent
  quarantined state is independently validated. Normal application and
  migration admission use their existing preflight.

## Next dependencies

Plan 35-05 implements the selected metals supervisor required by the v12
inventory. Plan 35-02 observes both populated upgrades and encrypted snapshot
replay. Plan 35-06 qualifies the complete current-source hosted campaign.
METAL-15 remains pending those proofs.

## Self-Check: PASSED

Both task pairs exist on the milestone branch and all listed implementation
and test files are present.
