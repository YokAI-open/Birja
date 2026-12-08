---
phase: 30-settle-coupons-and-redemption
plan: "10"
subsystem: acceptance
tags: [postgresql, scheduler, bond, chromium, coverage]
requires:
  - phase: 30-02
    provides: Current-schema and retained-revision compatibility
  - phase: 30-04
    provides: Restricted settlement and exact logical restore
  - phase: 30-08
    provides: Signed-in bond Portfolio and comparison UI
  - phase: 30-09
    provides: Private mixed History with stable event identities
provides:
  - Compiled Chromium proof for Treasury and corporate trading and payments
  - Exact current runtime image and fresh and upgraded bootstrap evidence
  - Complete local regression accounting and required branch coverage
affects: [31-verify-recovery-and-production-trading]
tech-stack:
  added: []
  patterns: [Guarded Compose browser candidate, disjoint owned PostgreSQL test shards]
key-files:
  created:
    - frontend/e2e/bond-payments.spec.ts
    - .planning/phases/30-settle-coupons-and-redemption/30-CANDIDATE.md
  modified:
    - deploy/tests/run-stock-browser.py
    - deploy/tests/test-portfolio-browser-contracts.py
    - frontend/e2e/stock-trade-fixture.py
    - frontend/e2e/bond-trades.spec.ts
    - .github/workflows/ci.yml
    - backend/tests/test_critical_coverage_config.py
    - deploy/tests/test-ci-ops.py
    - CLAUDE.md
key-decisions:
  - "Use the same compiled Vite workspace in the default and dedicated bond suites."
  - "Use the ordinary PostgreSQL clock and restricted scheduler for posting, with only synthetic trade windows and fixture inputs."
  - "Retain exact historical recovery evidence on 0029 and keep the 0031 successor encrypted restore and rollout in Phase 31."
requirements-completed: [BOND-12, BOND-13, BOND-14, BOND-15, BOND-16, BOND-17]
completed: 2026-12-07
---

# Phase 30 Plan 10 summary

The compiled, signed-in candidate reconciled a sold-out Treasury coupon,
a corporate final coupon and principal, and the same portfolio value
before and after the normal scheduler posted exact 0031 receipts.
[Candidate record](30-CANDIDATE.md)

## Task commits

| Task | Commits | Result |
| --- | --- | --- |
| Browser candidate | `a2d3b34b`, `8946d435`, `fd3da1af` | Both bond and default suites use the compiled workspace. The exact runtime handles old routes, authenticated payouts and owned replay. |
| Required coverage | `74640d8d` | The 70-path inventory retains the existing 80% aggregate and 100% strict branch gates. |
| Local evidence and handoff | `2725a7c0`, `eef1fe60` | The retained and current fixtures reach their exact intended targets. The candidate binds Git source, image IDs, receipts and the release boundary. |

## Observed results

- Both dedicated Chromium bond journeys passed. The full selection at
  `a2d3b34b` passed 108 cases with one optional deployed-URL skip. Its
  eight obsolete fixture and display assertions were corrected. The
  compiled replay at `fd3da1af` passed all 11 selected cases, including
  the eight corrections and both bond journeys. The combined evidence
  accounts for 116 browser passes. The verified source manifest contains
  425 exact Git file hashes. Fresh and upgraded bootstrap passed on
  the original and final exact backend images.
- The normal scheduler posted $2.44 to the Treasury seller, $41.50 to
  the corporate holder and $2,000.00 principal. Total portfolio value
  stayed $10,013.47. Principal closed $2,000.00 face and retired
  $2,028.65 basis. The daily point matched the settled portfolio.
  Corporate coupon and principal kept distinct receipts at the same
  timestamp across page boundaries. The sibling and closed account
  stayed frozen as applicable. Restart preserved the original facts.
- Chromium showed the expected positions and History at 1280, 640 and
  375 CSS pixels with visible focus, reduced motion and no horizontal
  overflow. Headless viewport resize supplied the measured 200%
  reflow equivalent. Native browser zoom remains unverified.
- The initial locked backend collection exercised 4,566 distinct
  cases across six guarded shards. It passed 4,511 and identified
  55 obsolete fixtures, historical setup failures or an environment
  sensitive test. The affected replays passed, accounting for 4,567
  final cases after adding the current-head dividend policy case.
  Coverage merged to 93% overall, 100% for every required critical
  path and 100% across the new modules' 112 branches.
- All 1,499 frontend tests passed across 70 files. Vite build,
  TypeScript, ESLint, Ruff, mypy, source whitespace, the 14 runner
  contracts and the three scoped CI contracts passed.

## Deviations and remaining release work

The adjacent test fixes keep ordinary browser dividend fixtures on
0031, make the route and valuation assertions match the current
contracts, and bind tests that shell out to the exact owned database.
The retained 0013 retry and 0029 v10 dividend snapshot/replay both
passed on their explicitly pinned predecessor schemas. The stock
qualification test still validates its fixed CLI profile and uses
separately verified synthetic DB and cache clients. Its runtime
target guard is unchanged.

The full backend and browser outcomes combine the original cases with
focused passes on corrected fixtures. The [candidate record](30-CANDIDATE.md)
identifies each evidence scope and its source. Phase 31 owns the
successor encrypted restore, required hosted CI, available live
inputs and the actual production rollout. The known five closure
fixture assertions and eight source differences against the retained
0029 release preflight stay recorded and enforced.

## Self-Check: PASSED

Both created artifacts and all task commits exist. The final candidate
manifest verified against Git, its browser resources were removed, and
the exact-image bootstrap cleanup passed. The original guarded pair is
available to the orchestrator. Shared phase tracking remains under the
orchestrator's ownership.
