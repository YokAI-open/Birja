---
phase: 31-verify-recovery-and-production-trading
plan: "08"
subsystem: bonds-production
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Published Birja v0.12.0 and authenticated main CI recovery artifact
provides:
  - Exact live production migration from 0029 to 0031 and both bond category admissions
  - Independent encrypted restores of the frozen predecessor and live successor
key-files:
  created: [.planning/phases/31-verify-recovery-and-production-trading/31-PRODUCTION.md]
requirements-completed: []
completed: 2026-12-08
---

# Phase 31 Plan 08 — Deploy and recover the bond release

Birja `v0.12.0` serves from main commit `13282395af9888544911f512c0e032499e08accc`
on schema `0031`. The guarded migration and independent encrypted restores
of both `0029` and `0031` passed. The production scheduler completed a live
cycle and admitted the verified Treasury and Northern Trust notes. [Production evidence](31-PRODUCTION.md)

All nine public smoke checks passed. The origin script reported two outdated
checks and the separate host Minecraft listener. Direct checks of Birja's
restricted TLS roles, current login refusal and loopback limiter passed.
The smoke script itself has an open follow-up. [Smoke results](31-PRODUCTION.md#smoke-results-and-follow-up)

Plan 31-09 still needs four owner-authorized virtual fills, signed Portfolio
and History reconciliation, the scheduled review and source renewal, and
an independent restore containing the verified fills.
