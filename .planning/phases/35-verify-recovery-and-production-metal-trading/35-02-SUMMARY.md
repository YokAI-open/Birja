---
phase: 35-verify-recovery-and-production-metal-trading
plan: "02"
subsystem: recovery
tags: [postgresql, metals, restic, migrations, api]
requires:
  - phase: 35-01
    provides: Exact v12 recovery profile and retained 0031 and 0032 sources
  - phase: 35-05
    provides: Verified complete v12 package and isolated staging
provides:
  - Populated 0031-through-current and direct native 0032 upgrade witnesses
  - Encrypted 0033 restore and original private receipt replay evidence
affects: [35-06, 35-08, 35-09]
tech-stack:
  added: []
  patterns: [source-bound runtime builds, guarded TLS migrations, exact restic snapshot replay]
key-files:
  created: [deploy/tests/metal-recovery-fixture.py, deploy/tests/test-metal-recovery.py]
  modified: []
key-decisions:
  - "Compare all existing ledger rows and identities and account for exactly three coin sequence allocations at each roster upsert."
  - "Use only restricted runtime identities for the private replay after authenticating the quarantined clone and restoring its grants."
requirements-completed: []
requirements-advanced: [METAL-15]
duration: 24min
completed: 2026-12-11
---

# Phase 35 Plan 02 populated metals recovery

Both populated origins reached `0033` through the checked migrator. The
encrypted restore matched the original PostgreSQL ledger, typed daily data,
and private receipts. Three original confirmations replayed with zero
additional ledger effects after the scheduled observation changed.

## Verification

- The combined `--upgrades --cold-restore` runner completed against PostgreSQL
  18.7 and the pinned disposable Redis image. Each origin retained the stock,
  crypto, bond, dividend, and closed strategy records, and captured three
  active and one frozen metal daily rows through the restricted scheduler.
- The legacy source was `13282395af9888544911f512c0e032499e08accc`, runtime
  `sha256:c2cb58e7cfb1d3d510ccf40036ba8ee2b9dafd4c725ccec8625e226d5d805fbf`.
  Its checked transitions to `0032` and `0033` took 3.40 and 3.54 seconds.
- The native `0032` source was `05df1ca318834c0a4b3cb0244eb0cf9c2d48fb94`,
  runtime `sha256:02fc6a366da1d12e5a5a71531b3491dc534dca38d458663778749ff4a23c84f4`.
  Its direct checked transition to `0033` took 3.45 seconds.
- The selected `0033` source was `1ad4fd0273693f92b4c253046bb9953bf6d5e3fe`,
  runtime `sha256:5f727b54f2a259ed936594d8512fbed2674b0f82a946ea80e8df44c77004e214`.
  The verified v12 toolkit SHA-256 was
  `0ff4d4f90f585a36cc69c6be94f53028deb2acaaceb5dfd20e3c2c46dbc6d535`.
  The independently checked restic snapshot was
  `956fde7b28ab06eeb5637ccfd64d8b58f77bb214844e4c7a6314bf5d70272df3`.
- The restore compared 55 canonical database tables and 36 identity
  sequences. Canonical SHA-256 was
  `94fcb690ef8251c85db5afc8cf71ea249ba31a24bc1cecde0db10715a26c5288`.
  The manifest and dump bytes were identical to the named snapshot. The
  original private Portfolio and History projection SHA-256 was
  `11d82aa746a2b5df665ea0054971facca161b66739339149076d37447436094d`.
- The separate real PostgreSQL metal schema, daily schema and successor suite
  passed 19 tests. The snapshot contract suite passed five tests. Python
  compilation, focused Ruff checks and Git diff whitespace checks passed.

## Task commits

1. `efeea596` verifies both populated upgrade paths and typed daily capture.
2. `198bae5e` verifies encrypted restore, exact private reads and receipt replay.

## Execution adjustments

- The seeder acquires Birja's existing stock gate and binds exact fixture
  parameters. The history witness uses the same recorded time for the legacy
  fill and its quote. This preserves the production accounting and chronology
  checks while exercising the retained financial rows.
- The checked migrator's metal roster upsert advances the coin sequence by
  three at each transition. The witness verifies the exact advance, retains
  existing instrument identities, and compares every other prior sequence.
- The candidate consumes its role bootstrap SQL directly from the verified
  staged package. The clone's private replay uses the app and scheduler TLS
  identities after the quarantined comparison and regrant. It rejects a
  different snapshot ID and compares the source and clone again after replay.

Plan 35-06 can call `execute(archive, archive_sha, upgrades=True,
cold_restore=True)` from `deploy/tests/test-metal-recovery.py`. It returns
the two named migration witnesses, the current source binding, the toolkit
digest, and the separate snapshot and replay receipts. The hosted release job
still needs to run this on its exact release candidate for METAL-15.

## Self-Check: PASSED

Both task commits and their two fixture files are present. The integrated
runner exited zero and emitted both origin receipts and the cold restore with
three preserved originals and zero additional ledger effects.
