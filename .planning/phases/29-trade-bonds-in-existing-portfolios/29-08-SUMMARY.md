---
phase: 29-trade-bonds-in-existing-portfolios
plan: "08"
subsystem: verification
tags: [bonds, playwright, postgres, receipts, coverage]
requires:
  - phase: 29-03
    provides: Signed-in bond discovery and restricted publication on revision 0030
  - phase: 29-06
    provides: Shared cash, immutable bond facts and scoped receipt lookup
  - phase: 29-07
    provides: Markets discovery and the signed-in bond ticket
provides:
  - Four actual browser-driven virtual bond fills on the isolated 0030 candidate
  - Repricing, closed and expired input refusal, and recovery of the original committed receipt
  - Strict CI branch coverage for bond transaction logic and exact candidate evidence
affects: [30, 31]
tech-stack:
  added: []
  patterns: [guarded compiled browser verification, restricted fixture publisher, exact receipt reconciliation]
key-files:
  created:
    - frontend/e2e/bond-trades.spec.ts
    - .planning/phases/29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md
  modified:
    - deploy/tests/run-stock-browser.py
    - deploy/tests/test-portfolio-browser-contracts.py
    - frontend/e2e/stock-trade-fixture.py
    - .github/workflows/ci.yml
    - CLAUDE.md
    - backend/tests/test_critical_coverage_config.py
    - deploy/tests/test-ci-ops.py
key-decisions:
  - "Use the existing disposable browser wrapper and report the restricted PostgreSQL proof alongside it."
  - "Record measured 1280-to-640 CSS-pixel reflow and the native browser zoom limitation."
requirements-completed: [BOND-03, BOND-04, BOND-05, BOND-06, BOND-07, BOND-08, BOND-09, BOND-10, BOND-11]
duration: 25 min
completed: 2026-12-07
---

# Phase 29 Plan 08 Summary

The compiled browser bought and sold a Treasury and a corporate bond through
the existing portfolio picker, reconciled exact cash and face, and recovered
the original receipt after losing the server's confirmation response.

## Task commits

| Task | Commit | Result |
| --- | --- | --- |
| 29-08-01 RED | `feb96510` | Runner contract requires the dedicated and default bond browser journey. |
| 29-08-01 GREEN | `a5f95f17` | Guarded fixture, compiled browser and successful four-fill journey. |
| 29-08-02 | `31b9e2c8` | Exact candidate, responsive evidence and strict coverage entries. |

## Verification

- 99 focused locked backend tests passed on the disposable PostgreSQL pair.
  Bond trading and lot math reached 100% strict branch coverage. The restricted
  `birja_app` and `birja_migrator` proof is paired with the isolated browser's
  development session at revision 0030.
- All 13 runner contracts, all three fixed-inventory coverage tests and both
  scoped CI gate contracts passed. The frontend type check, scoped lint and
  formatting, and Vite production build passed. Vite reported the existing
  chunk-size warning.
- The dedicated Chromium suite passed twice. It proved real Treasury and
  corporate buy/sell through the ordinary selected-portfolio paths, current
  fixture input publication, invalid-lot rejection, closed and expired state,
  exact repricing rejection and post-commit response-loss recovery. The
  sibling balance stayed unchanged, and the legacy Portfolio and History paths
  and BTC/AAPL discovery stayed usable. The runner verified cleanup of its
  disposable resources.
- `python3 deploy/tests/run-stock-browser.py --suite catalog` passed all eight
  adjacent Chromium tests on 0030, including a catalog stock buy and sell,
  repricing, replay, and dividend/split behavior. Its local log is
  `/tmp/birja-phase09-browser-l7qvx952/browser-catalog.log`. Cleanup passed.
- The three measured widths passed without horizontal overflow, and the
  receipt heading received focus after keyboard activation and recovery.
  Native browser zoom remains unverified. Exact commands, values, runtime
  scope and screenshot measurements are in the [candidate record](29-CANDIDATE.md).

## Deviations and remaining release work

- The linked worktree's restrictive file modes initially kept the nonroot
  test container from reading public fixtures. The existing read-only bind
  inputs were made readable locally without changing tracked modes. The
  browser assertion now waits for the selected portfolio and React's radio
  state before filling the ticket.
- Extended the two existing verification inventories to enforce the exact
  two new coverage paths while preserving the previous 65 paths and both
  thresholds. The aggregate CI operations check has five unrelated failures
  against the retained closure fixtures' source pins.
- The retained Phase 27 `0029` recovery preflight still rejects the eight
  changed pinned files on the current checkout. Phase 30 owns coupons,
  maturity, bond valuation and bond History. Phase 31 owns successor encrypted
  recovery and production verification. This plan's receipts are local.

## Recheck after code review

The built Chromium run repeated all four fills on `3a6f35c1` after the two
review fixes. The final image and receipt digests and width-equivalent
reflow screenshots are in the [candidate record](29-CANDIDATE.md).
The affected backend suite passed 54 tests with the 100% two-module gate.
The full frontend suite passed 1,479 tests, TypeScript and ESLint.

## Self-Check: PASSED

Verified the scoped task commits, the bound candidate and all seven selected
local receipt files. The orchestrator owns the shared phase status.
