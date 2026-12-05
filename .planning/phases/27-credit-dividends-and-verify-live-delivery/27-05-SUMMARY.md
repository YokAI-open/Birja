---
phase: 27-credit-dividends-and-verify-live-delivery
plan: "05"
subsystem: release-validation
tags: [dividends, postgresql, ci, recovery, tls]
requires:
  - phase: 27-02
    provides: Protected dividend worker and activation client
  - phase: 27-04
    provides: Exact 0029 backup and no-ACL restore with retained 0028 source
provides:
  - Verified staged and running 0029 dividend activation checks
  - Authenticated same-archive CI and recovery qualification for 0029
affects: [27-06]
tech-stack:
  added: []
  patterns: [exact release recovery receipts, owned Compose fixtures]
key-files:
  created:
    - .planning/phases/27-credit-dividends-and-verify-live-delivery/27-CANDIDATE.md
    - .planning/phases/27-credit-dividends-and-verify-live-delivery/27-REVIEW.md
  modified:
    - deploy/deploy.sh
    - deploy/tests/run-portfolio-validation.py
    - deploy/tests/test-stock-catalog-finance-recovery.sh
    - .github/workflows/ci.yml
    - deploy/RUNBOOK.md
key-decisions:
  - Verify the disabled scheduler before startup and require completed release, datastore binding and image identity for running status.
  - Retain held uncertainty only while the matching paid correction is unresolved.
  - Authenticate the owned recovery Compose project, container identities and loopback ports before connecting the paid replay fixture.
requirements-completed: []
duration: 153 min from first task commit including recovery runs
completed: 2026-12-05
---

# Phase 27 Plan 05 — Exact dividend release qualification

The 0029 release verifies the staged scheduler before app startup and
rechecks the selected source, datastore binding and actual scheduler image
before reporting running activation. Required CI verifies the same
encrypted archive through seven synthetic recovery stages.

| Task | Result | Commits |
|---|---|---|
| 27-05-01 | Pinned schema/source compatibility and checked staged and running dividend state. | `b23391c`, `f34c703`, `683012f` |
| 27-05-02 | Added the exact CI and recovery suite, preserved retained fixtures, and corrected the paid replay and dev checks. | `e6a384f`, `e6da0e4`, `31e228f`, `d110b6f`, `12ad69c` |
| 27-05-03 | Independently reviewed paid correction and deployment behavior and measured the final release candidate. | `08ef02f`, `9b6c9a2`, `edfd090` |

## Deviations

- Review found that an unresolved paid correction could lose its
  reconciliation entry when the revised payable date predated launch or
  the ex-date left the verified calendar horizon. The worker and
  restricted SQL now record one linked review hold with zero financial
  effect and preserve a previously applied decision. Repinned the exact
  production and quarantine authorities from PostgreSQL.
- The 0029 launch check now verifies the completed deployment, actual
  selected datastore mounts and running image ID before accepting the
  scheduler readback. The existing deploy contract exercises each
  refusal.
- Updated the old catalog browser fixture, the production-config probe
  and the zero-share legacy test to assert the 0029 behavior. Kept the
  restricted retained-schema checks intact.
- The initial campaign was interrupted before the paid replay after
  rendered Compose retained the existing developer network name.
  The final suite uses a dedicated project-owned bridge and authenticates
  both localhost publications. It leaves the ordinary backend fixture on
  its original ports. The first receipt remains partial.
- The second campaign reached the detached retained client after the
  legacy 0014 ledger passed. Added the missing v10 consumer profile and
  verified the retained clients and remaining stage entry points using a
  copy of that exact archive before the final clean run.

## Evidence

See [Candidate](27-CANDIDATE.md) for the exact archive, source, image
and measured local results. DIV-12 has complete local evidence. Required
hosted CI and the DIV-13 live proof are Plan 27-06 work.

## Self-Check

Passed. The exact candidate, review, archived receipt and every listed commit were verified.
