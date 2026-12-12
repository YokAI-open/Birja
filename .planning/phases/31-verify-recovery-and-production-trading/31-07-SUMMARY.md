---
phase: 31-verify-recovery-and-production-trading
plan: "07"
subsystem: bonds-release
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Reviewed local source and seven-stage v11 recovery qualification
provides:
  - Published Birja v0.12.0 and synchronized develop
  - Independently authenticated main CI recovery artifact for the protected 0031 rollout
key-files:
  created: [.planning/phases/31-verify-recovery-and-production-trading/31-RELEASE.md]
requirements-completed: []
completed: 2026-12-08
---

# Phase 31 Plan 07 — Verify and publish the bond release

Birja `v0.12.0` was published from main commit
`13282395af9888544911f512c0e032499e08accc`. All six checks passed on that
actual source. The downloaded v11/payload 10 artifact independently passed
source, checksum, image, lockfile and seven-stage verification. [Release](https://github.com/YokAI-open/Birja/releases/tag/v0.12.0) ·
[Verification record](31-RELEASE.md)

| Stage | Verified evidence |
| --- | --- |
| Feature integration | PR #67, successful run `47922218662`, develop merge `11498fb22a0cb7c9c9ca6556be78a74d829fd3e7` |
| Release promotion | PR #68, successful run `48006639463`, main merge `13282395af9888544911f512c0e032499e08accc` |
| Main recovery and publication | Successful push run `48038011344`, artifact `16158678350`, verified tag `v0.12.0` |
| Back-merge | PR #69, successful run `48051642447` attempt 2, develop merge `398ff523c36425251d2028ec254b254c1deb41cb` |

The hosted fixture corrections covered private staging permissions,
retained image binding names and browser sign-out synchronization. The
back-merge retry corrected a runner Docker startup failure on the same
commit. The plan retained all six gates and the exact recovery proof.

Plan 31-08 uses the verified artifact for the authorized production
preflight and single-lock cutover. Plan 31-09 verifies the real-source
simulated round trips on the serving host.
