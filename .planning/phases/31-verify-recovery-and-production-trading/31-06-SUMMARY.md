---
phase: 31-verify-recovery-and-production-trading
plan: "06"
subsystem: bond-recovery-qualification
tags: [bonds, postgresql, restic, tls, ci]
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Verified v11 staging, the exact-image bond witness, and the protected cutover supervisor from Plans 03 through 05
provides:
  - Complete local same-archive qualification for schema 0031 and the retained 0029 predecessor
  - Required CI staging and bounded import of the exact source-bound hosted recovery proof
affects: [31-07, 31-08, 31-09]
tech-stack:
  added: []
  patterns: [Source-bound recovery receipt, encrypted fixture restore, restricted TLS roles]
key-files:
  created: [.planning/phases/31-verify-recovery-and-production-trading/31-CANDIDATE.md]
  modified: [.github/workflows/ci.yml, CLAUDE.md, backend/tests/test_dividend_launch_recovery.py, deploy/tests/run-portfolio-validation.py, deploy/tests/ops-fixtures.py, deploy/tests/portfolio-smoke.py, deploy/tests/selected-cutover.py, deploy/tests/test-ci-ops.py, deploy/tests/test-db-config.sh, deploy/tests/test-portfolio-recovery-contracts.py, deploy/tests/test-portfolio-validation-contracts.py, deploy/tests/test-rollback-db-security.sh, deploy/tests/test-stock-catalog-finance-recovery.sh]
key-decisions:
  - Preserve the seven required recovery stages and every retained revision while qualifying the v11 payload and the 0031 runtime.
  - Keep historic rollback tooling on an authenticated staged v11 path inside the owned fixture and exercise the real v10 to v11 activation in the bond cutover.
  - Bind the complete source, image and datastore evidence to the exact hosted ops run for import during the release workflow.
requirements-completed: [BOND-18, BOND-19]
duration: 60min
completed: 2026-12-07
---

# Phase 31 Plan 06 — Same-archive bond recovery qualification

The clean `be53100bba3c15446c5d8259a4ff7f08d8f48b7b` checkout passed all
seven local stages and independent receipt verification on a single v11
archive. The production-shaped synthetic test proved Treasury and corporate
fills, coupon and principal posting, rollback behavior, and immutable replay
over restricted TLS. [Candidate evidence](31-CANDIDATE.md)

## Tasks and commits

| Task | Commit | Outcome |
| --- | --- | --- |
| 31-06-01 | `36321f76` | Integrated the 0031 recovery graph, exact 0029 predecessor, real locked cutover, and verified encrypted restores. |
| 31-06-02 | `1e893fa1` | Added the required ops contract commands and source-bound archive/receipt staging. |
| 31-06-01 follow-up | `4050619b` | Isolated preflight ports and provided the production-shaped app settings through synthetic credentials. |
| 31-06-01 follow-up | `4bbf1eec` | Preserved the finite preflight project guard and its existing contract. |
| 31-06-01 follow-up | `be53100b` | Replayed the existing stock-dividend and retained rollback cases with verified v11 tooling. |
| 31-06-03 | `90e9fabf` | Recorded the complete verified candidate at its exact tested source and tree. |

## Verification

- The final invocation ran from 14:47:50 through 15:47:34 UTC. The preflight
  passed 176 guarded tests. The seven source-authenticated stages exited
  successfully, followed by the independent receipt verifier.
- The frozen predecessor was recovered with its separately packaged retained
  v10 tooling and paid stock-dividend ledger. The supervisor copied PostgreSQL
  and Redis by bytes before migration, admitted both reviewed bond categories
  and the scheduler, and selected staged v11 after validated serving.
- The real scheduler wrote three payments totaling `$2,043.94`. A fresh
  0031 clone restored the selected archive and replayed seven fills and three
  payments immutably. A restart used the same selected route. The cold,
  upgraded TLS and fresh TLS authority digests all matched.
- The same archive passed historical selected `0008` rollback and `0014`
  refusal and recovery, preserving the original volumes and the authorized
  roles. The operational stage cleaned its owned resources.
- The 120 CI contracts, 48 runner contracts, 21 portfolio recovery
  contracts, 16 selected-cutover contracts, four bond snapshot contracts
  and eight bond witness contracts passed. The stock-dividend paid/correction
  replay passed with both v10 and v11. The upgrade, fresh TLS and role leaves
  were also verified separately before the final clean run.

The independent verifier returned archive SHA-256
`1cfcb9a20e2dcb42cbeb1af0ba8d1c1c5c976d3d24cb16d25642fc5f3660c818`
and receipt SHA-256
`52c0ef7a5771a7d5d0ecfb10bde27f4b11a5d4e43c6cde10439ddf82f2689ba1`.

## Deviations from plan

- **Rule 3, fixture startup.** The historical migration client needed
  its synthetic app settings and readable fixture certificate. An existing
  service already held the fixed test port, so Phase 31 preflight now uses
  the existing owned-stack guard and dynamically assigned loopback ports.
  The legacy project and port contracts remain enforced. The clean preflight
  passed all 176 tests.
- **Rule 1, retained fixture compatibility.** The original 0029 deployment
  validator stays in the retained lane. The 0031 child verifies the same
  staged posting posture through its own restricted scheduler. The existing
  dividend fixture explicitly admits both exact archive tuples, keeping its
  database revision and saved paid/corrected receipt assertions. The retained
  selected-cutover fixture now relocates the refactored installer and uses
  verified v11 staging bytes within its private host. The production installer
  and activation requirements were preserved.
- Superseded serial attempts were retained as incomplete diagnostics. The
  final receipt comes from one complete clean-source campaign and its own
  archive and witness identities.

## Final reviewed qualification

After the cutover review, the clean `2a6cf55b6ab5074cb59118a1de587a0744332d28` checkout
passed the complete local preflight, seven-stage archive campaign and
independent receipt verification. The final archive SHA-256 is
`c5923f08c17656b73e25f033db0f2afd202fa2ba62ee245b8a5e1176d68e824a` and the receipt SHA-256 is
`6edbd6bf5c57d0185656acb061317ea994c11cb6e99ed93f5802a4be8a5a9d52`. [Reviewed candidate](31-CANDIDATE.md) ·
[Review fixes](31-REVIEW-FIX.md)

## Release readiness

The local BOND-18 evidence and BOND-19 CI wiring are ready for Plan 07.
Hosted CI evidence and the production preflight and acceptance are tracked
by Plans 07 through 09.

## Self-Check: PASSED

All task commits and recorded files exist. The local receipt matches its
verified SHA-256, the tested commit, and the complete seven-stage verdict.
