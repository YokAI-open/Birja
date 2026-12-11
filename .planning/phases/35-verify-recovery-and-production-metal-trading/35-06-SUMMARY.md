---
phase: 35-verify-recovery-and-production-metal-trading
plan: "06"
subsystem: hosted-release-qualification
tags: [metals, ci, postgresql, restic, recovery, cutover]
requires:
  - phase: 35-02
    provides: Populated migrations, canonical encrypted restore and private replay
  - phase: 35-04
    provides: Compiled browser and owned scheduler acceptance
  - phase: 35-05
    provides: Retained supervisor and exact v12 release tooling
provides:
  - Required hosted recovery and six-case browser verification
  - Exact source, image, archive, snapshot and run evidence for the next release gates
affects: [35-07, 35-08, 35-09]
tech-stack:
  added: []
  patterns: [authenticated serial recovery, locked writer transition, distinct historical profile]
key-files:
  created:
    - .planning/phases/35-verify-recovery-and-production-metal-trading/35-LOCAL-QUALIFICATION.md
  modified:
    - .github/workflows/ci.yml
    - deploy/tests/run-portfolio-validation.py
    - deploy/tests/ops-fixtures.py
    - deploy/metal-release-stage.py
    - deploy/bond-release-stage.py
key-decisions:
  - Verify the immutable historical 0031 toolkit separately from the active v12 archive and the encrypted data snapshot.
  - Reserve four minutes in the cutover window for predecessor recovery and permit bounded predecessor-only recovery after an interrupted request.
requirements-completed: []
requirements-advanced: [METAL-14, METAL-15, METAL-16]
duration: 92min
completed: 2026-12-11
---

# Phase 35 Plan 06 hosted recovery qualification

Required CI now assembles exact `0033` recovery evidence from both populated
origins and the separate encrypted snapshot. The receipt binds the active
v12 archive, historical v11 lane, checked images, source and run. The same
hosted workflow keeps compiled metal trading and all six required checks.

## Task commits

| Change | Commit |
| --- | --- |
| Integrate the exact serial campaign and receipt | `d4499af2` |
| Require the receipt and artifacts in hosted CI | `33a6a6bd` |
| Use the owned exact preflight namespace | `a34d17e9` |
| Restore authenticated original routing before writer intent | `344f9b8a` |
| Keep the historical recovery profile and time-bound the selected controller | `4fadf657`, `b57bd118`, `1bce6f0f` |
| Complete interrupted original-writer recovery and read current serving readiness | `6e83f71a`, `c2ba9439` |

## Verification

The Phase 35 campaign validates each stage against the same tested source,
image identities and toolkit bytes. It refuses receipt omissions, local
run substitutions, and an encrypted snapshot without the matching restore
and replay measurements. The hosted release and production constraints
remain in Plans 35-07 through 35-09.

Eight operations passed in the exact local serial rehearsal. The final
rollback exited before Docker because an existing historical Git tag was
missing from the isolated clone. With the verified tag imported, the exact
ninth-stage replay passed separately on the same source and archives. The
local serial receipt retains its incomplete status. Hosted ops still
requires all nine operations and the final bound evidence in one run.

The independent review found a mismatch between the routed config and the
predecessor backup fingerprint, a late eligibility trap near writer intent,
deadline and interrupted recovery errors, stale readiness readback and a
historical packaging mismatch. The corresponding controller and fixture
changes preserve the exact original selection before writer intent and keep
the selected ledger after intent. The current controller checks, real
legacy rollback and production handoff report different measured scopes.
[Local qualification](35-LOCAL-QUALIFICATION.md) · [Independent review](35-REVIEW.md)

## Deviations

- The historical recovery wrapper requires `--output`. Its inventory does
  not carry a tested-source field. The runner authenticates the complete
  embedded source, checks it out at its pinned commit, and compares each
  core packaged member against the immutable source bytes. Current v12
  continues to require the tested source explicitly.
- The retained preflight now uses the suite's restricted fixture namespace.
  The candidate controller journals its route change while the predecessor
  can still be recovered, checks actual eligibility on the selected
  datastores, and persists the writer marker before starting any app writer.

## Self-Check: PASSED

The task commits, current CI profile, controller tests, review and local
qualification records exist. Requirements with hosted or serving evidence
remain pending.
