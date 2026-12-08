---
phase: 31-verify-recovery-and-production-trading
plan: "03"
subsystem: bond-recovery-archive
tags: [bonds, recovery, postgresql, archive, cutover]
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Exact 0031 snapshot evidence, PostgreSQL grants and pinned runtime sources from Plans 01 and 02
provides:
  - An explicit v11 recovery archive with the retained 0029 source
  - Side-by-side staging and guarded selection of the verified v11 recovery package
  - Exact 0031 evidence comparison and reviewed grants in the isolated restore clone
affects: [31-04, 31-05, 31-06]
tech-stack:
  added: []
  patterns: [Finite archive profiles, protected staged activation, no-ACL recovery verification]
key-files:
  created: []
  modified: [deploy/recovery-bundle.sh, deploy/backup-snapshot.py, deploy/verify-restore.py, deploy/tests/portfolio-sources.py, deploy/tests/portfolio-retained-sources.json, deploy/tests/test-portfolio-recovery-contracts.py, deploy/tests/test-stock-recovery-contracts.py]
key-decisions:
  - Preserve the independently authenticated 0029 recovery format and keep 0030 as an intermediate migration only.
  - Bind the new recovery pointer to the held operation lock, verified 0031 transition, protected backup configuration and both selected volumes.
  - Compare the no-ACL clone with the archived bond and inherited financial evidence before applying fixed 0031 runtime grants.
requirements-completed: [BOND-18, BOND-19]
duration: 12min
completed: 2026-12-07
---

# Phase 31 Plan 03 — Bond Recovery Archive and Restore

**Recovery v11 binds the 0031 bond schema to its archive, preserves the released 0029 predecessor and checks the isolated clone before restoring runtime authority.**

## Task commits

| Task | Failing tests | Implementation |
| --- | --- | --- |
| Separate and stage the successor archive | `ed7a57ff` | `26507484` |
| Compare 0031 evidence before reconstructing grants | `829fac7d` | `dad78803` |

## Archive and maintenance handoff

- `deploy/recovery-bundle.sh package-v11` emits `deploy-recovery-v11`, payload `10`, revision `0031` with the exact patched Linux amd64 PostgreSQL image and explicit package members. Older packages keep their original identities. In particular, `package-v10` uses payload `9` and revision `0029`. The v11 retained `portfolio0029` object verifies release `c558d7d4deb2e13d005013033c6ae74d3ddffe4e`, archive SHA-256 `840cbc2837ca25eb225205569da3e940f9c90e083bd1c5104324ad34c67569c4`, app tree `40945d8611bda2ca3fb2a1097e21cd4b14d8e456` and Alembic tree `6adf5f15afc817e08aeeca08034ba70c1d631ad7`. Its authority is read from the authenticated release.
- `verify-restore.py bundle stage --archive FILE --sha SHA --require-profile deploy-recovery-v11` authenticates and installs immutable bytes under `recovery/releases/SHA`, reporting `staged=true archive_sha256=SHA`. The original v10 selection and all stable wrappers remain intact during staging. Reuse verifies the staged directory and image again. Existing installer commands continue to handle older profiles.
- The maintenance supervisor can call `activate_staged(archive, sha, previous_sha=..., source_root=..., transition=..., inherited_fd=...)`. The `inherited_fd` is the string-valued descriptor for the held `/var/lock/birja-deploy.lock`. The `transition` must contain `source_release` (the measured 40-hex source commit), `source_revision` (`0031`), `serving_ready` and `writes_may_have_started` (both true), `volumes` (the measured `pgdata` and `redisdata` records), and `backup_config_sha256` (from `backup.config_digest(config)`). The helper rechecks the staged bytes, trusted image, compatible source, exact predecessor and protected bindings and backup config before atomically selecting v11. An exact completed activation can be verified again. Synthetic runs use the guarded fixture root with `operation.lock` and `backup.env` beside it.
- Restore compares the 50 canonical table projections, financial and lifecycle evidence, 35 identity positions, 0031 catalogue and 39 routine authorities, `bond_invalid` and the inherited `dividend_launch_policy`. It normalizes PostgreSQL's expected `PUBLIC EXECUTE` defaults and rejects other extra authority before applying the fixed quarantine and normal grant SQL from Plan 01. The same canonical evidence is checked again after the reviewed grants.

## Verification

- Passed 21 portfolio recovery contracts, 25 stock recovery contracts, six restore-safety contracts, four bond snapshot contracts and all 119 CI operations contracts. Ten stock recovery cases requiring additional opt-in fixtures were skipped by the stock contract command. Shell syntax and Git diff checks also passed.
- The actual restore consumer loaded a populated synthetic 0031 dump using `pg_restore --no-acl` in the owned Phase 31 PostgreSQL stack. It verified equality, financial invariants and all identity positions after the fixed normal grants, checked all 39 authority routines and confirmed the temporary clone was removed. A wider snapshot test rerun ended after producing that dump. The focused real consumer check and the original Plan 01 schema verification provide the relevant evidence.

## Deviations and remaining verification

- The five historical exact-source errors were already covered by Plan 01. This plan fixed the remaining CI operations contract by admitting 0031 in the recovery source inventory and tested the released 0029 authority independently. No historical pins were replaced.
- Plans 31-04 and 31-05 supply the authenticated production witness and staging helper listed in the v11 package inventory. Plan 31-06 will assemble the final v11 source and run the complete encrypted Restic rehearsal. The local clone result verifies the consumer and records no production or same-archive Restic result.

## Self-Check: PASSED

The seven planned source and test files and all four task commits are present on the phase branch. The scoped changes contain no tracked deletions.
