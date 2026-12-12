---
phase: 35-verify-recovery-and-production-metal-trading
plan: "04"
subsystem: browser-and-scheduler-verification
tags: [metals, playwright, compose, postgresql, scheduler]
requires:
  - phase: 35-03
    provides: Shared execution eligibility and read-only scheduler readiness
provides:
  - Compiled six-fill evidence with exact cash, stale and repriced refusals, shared cash contention and receipt replay
  - Real scheduler restarts with a spent slot preserved and a distinct completed day collected
affects: [35-05, 35-06, 35-08]
tech-stack:
  added: []
  patterns: [guarded Compose scheduler, isolated HTTP boundary, exact-cent history reconciliation]
key-files:
  created: []
  modified:
    - frontend/e2e/metal-trades.spec.ts
    - frontend/e2e/metal-portfolio.spec.ts
    - frontend/e2e/metal-price-fixture.py
    - deploy/tests/run-stock-browser.py
    - deploy/tests/test-portfolio-browser-contracts.py
key-decisions:
  - "Compete the metal confirmation with a stable modeled Treasury confirmation in an independent owned portfolio."
  - "Verify the actual Compose scheduler process using a fixture-only clock and transport, with the production flag checked independently from synthetic configuration."
requirements-completed: []
requirements-advanced: [METAL-14, METAL-16]
duration: 12min
completed: 2026-12-11
---

# Phase 35 Plan 04 compiled metals proof

The compiled checkout reconciles six signed-in fills for gold, silver and
platinum to their exact receipts, cash, holdings and private History. A
separate owned strategy verifies that simultaneous metal and Treasury
confirmations cannot spend the same $10,000 cash twice. The fixture-backed
ordinary scheduler starts three times on the same disposable database and
reports the original and later UTC observations through shared readiness.

## Verification

- The first compiled run passed the Chromium mobile and native 200% zoom
  case. The replay passed both affected Chromium cases for mixed Portfolio
  and History, closure, six fills, contention and refusal. Exact before and
  after facts show six fills, $10,000.00 ending cash, zero metal quantities
  and no writes to the untouched strategy. The stale preview returned
  `price_expired`, its prior confirmation returned `preview_expired`, and
  the repriced confirmation returned `preview_changed`. Both failed paths
  preserved the ledger. Replay returned the original receipt.
- In the measured race one metal fill reduced $10,000.00 to $4,251.30. The
  Treasury order returned `insufficient_cash` and no second event appeared.
- The real scheduler service admitted three December 9 marks with one
  attempt. On restart it retained that slot and every readiness fact, with
  zero outbound attempts and zero new marks. A later permitted UTC window
  recorded three December 14 marks with one attempt. The container and
  image identities matched across the three starts, with distinct start
  timestamps and the same PostgreSQL container. The empty admission report
  refused readiness before the first publication. Each successful report
  used `0033`, all three eligible WorldSpotRate marks and a valid next slot.
- All 16 browser runner contracts passed. The production Compose contract,
  frontend ESLint and typecheck, Prettier, Python compilation and diff
  checks passed. The runner removed its disposable resources.

## Evidence

The synthetic replay is in `/tmp/birja-phase09-browser-is5z7dgg`. The
recorded Git base is `92fa036e` and all 458 runtime source digests in the
candidate manifest match the committed bytes at `5910e2d2`.

| Record | SHA-256 |
| --- | --- |
| `metal-candidate.json` | `80dcab2c8c7f99843c51eced6e32362bea47093c151a74d59eb769f78febc0c6` |
| `metal-settlement.json` | `2274b9c2473e60269149e1dcdbe8a1fe540200ee926d8583e51554c9674b9731` |
| `metal-portfolio-settlement.json` | `aafb7d87b434e0004c4dcd0c24e6ef3f3b6faca9c7e0899dc4db164a2024a353` |
| `metal-native-zoom.json` from `/tmp/birja-phase09-browser-7yc2ms_e` | `e8c158ef48a054f80d3961da61e23633874874cb56ef33c5768ffdd8b5d13a2e` |

| Task | Commit |
| --- | --- |
| 35-04-01 Compiled orders and shared cash | `479bf3c1` |
| 35-04-02 Compiled scheduler restart | `5910e2d2` |

## Deviations

- The first trading run revealed a bond History value serialized with eight
  decimal places. The test compares exact cents while preserving each
  endpoint’s existing representation. It checks the losing route’s actual
  refusal based on which confirmation won.
- The adjacent Portfolio test sent its keyboard activation before the
  closure control finished loading. The test now waits for the enabled
  control and still requires focus on the review action. The affected
  compiled replay passed.

The ordinary full hosted run on the release source and the actual-host
preflight remain execution steps for METAL-14 and METAL-16.

## Self-Check: PASSED

Both task commits and their checked source files are present. The
retained browser result, exact ledger and three scheduler boot receipts
match this summary.
