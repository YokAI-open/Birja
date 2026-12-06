---
phase: 26-restore-verified-dividend-coverage-and-eligibility
plan: "05"
subsystem: dividend-eligibility
tags: [postgresql, dividends, source-coverage, ownership]
requires:
  - phase: 26-01
    provides: Fixed New York civil launch date
  - phase: 26-02
    provides: Reviewed terms and exact known-ID observations
  - phase: 26-03
    provides: Completed source coverage for featured and catalog stocks
  - phase: 26-04
    provides: Exact coverage fingerprints and reviewed renewal rehearsal
provides:
  - Historical entitlement validation against both coverage bounds and ordered stock movements
  - Proof-bound internal launch eligibility for Phase 27
affects: [26-06, 27]
tech-stack:
  added: []
  patterns: [immutable snapshots, transaction-scoped verification]
key-files:
  created:
    - backend/tests/test_dividend_launch_eligibility.py
  modified:
    - backend/app/services/corporate_actions.py
    - backend/app/tasks/stock_actions.py
    - backend/tests/test_corporate_actions.py
key-decisions:
  - "Keep an immutable revision and entitlement when new reviewed source evidence confirms the same event and ownership."
  - "Apply the inclusive payable-date lower bound in the internal launch handoff."
  - "Require a versioned completed coverage witness before projecting a launch candidate."
requirements-completed: [DIV-06, DIV-07, DIV-08]
duration: approximately 31 min
completed: 2026-12-05
---

# Phase 26 Plan 05 — Historical ownership and launch eligibility

The internal dividend handoff verifies ordinary USD dividends for featured
and catalog stocks against the current source, exact exchange cutoff and
immutable ownership history. The fixed launch date controls which verified
historical entitlements can become launch candidates.

## Execution

| Task | Result | Commits |
|---|---|---|
| 26-05-01 | Verified both coverage bounds, the current monitored scope, operator resolution and processed movement history before retaining eligible shares | `c6dcfdd`, `684ec24` |
| 26-05-02 | Added an internal, typed launch eligibility result sourced from the verified event and latest active-root snapshots | `1c6667a`, `965889d` |

## Verification

- The historical ownership and restricted first-buy regression group passed
  181 tests. A follow-up check passed 17 targeted tests after the final
  featured admission and monitored-state comparison was made atomic.
- All four source and eligibility cases passed. The first pair uses
  mock HTTP and isolated PostgreSQL to
  complete both cohorts through the real collector. They cover a forecast,
  launch date inclusivity, settings reload, a sale after the cutoff, a buy
  at the cutoff and exclusion of zero shares. Economic and History records
  match before and after the eligible handoff with posting disabled.
- The reviewed renewal tests apply the existing restricted operator
  resolution before the cutoff. The replacement scope completes and the
  original revision, resolution, positive quantity, entitlement ID and
  entitlement fingerprint remain usable. A mismatched generation or catalog
  identity, coverage starting after cutoff, missing completion or newer
  uncertainty holds the event. Both unchanged stock fill finalizers accept
  the preceding eligible portfolio in rollback-only transactions under the
  restricted app role. The existing restricted cash procedure refuses both
  older-generation inputs without changing cash or payments.
- Three catalog monitor loss cases passed. Disappearing authority rolls back
  both dividend entitlement and split effects with the existing refusal.
- All 37 dividend scheduler and portfolio posting regression tests passed.
- Ruff lint and format checks, mypy for both source modules and
  `git diff --check` passed.

## Execution adjustments

- The completed witness now retains `segment_days` so eligibility can
  recompute the actual scope fingerprint. The end-to-end collector tests
  use a nondefault segment length. Legacy snapshots can still be derived
  under the original proof contract with both interval bounds enforced.
  The launch handoff requires a completed witness from the updated collector.
- The historical cutoff test uses a synthetic featured fill at the exact
  boundary. Catalog fills in the restricted tests supply the full catalog
  quote, listing, session and status evidence.

## Phase 27 handoff

Call `dividend_launch_eligibility(db, event_id, *, launch_date, account,
server, catalog)` from a caller-owned transaction. The possible statuses
are `held`, `forecast`, `launch_excluded`, `verified_empty` and
`verified`. A positive candidate carries the immutable event, source,
revision and observation identities, current admission and monitoring
generations, exact scope and effective expiry, verified cutoff and rate,
and immutable portfolio entitlement metadata.

Phase 27 sets the actual fixed New York launch date and evaluates the daily
due predicate separately. Before crediting cash, its restricted
transaction must revalidate exact observation and scope after locks or
waits, retained entitlement and movement watermark, and current catalog
terms. An observation-only rollover needs a reviewed immutable SQL
successor with matching observation/generation, exact catalog terms,
access controls and restore verification. The existing cash procedure
continues applying its original revision-generation check. Live source
verification remains in Plan 26-06. Production settings, deployment and
activation belong to Phase 27.

## Self-Check: PASSED
