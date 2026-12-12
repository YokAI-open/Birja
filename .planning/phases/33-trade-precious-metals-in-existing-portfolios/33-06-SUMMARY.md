---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "06"
subsystem: verification
tags: [metals, chromium, postgres, migration, ci]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Exact collection, scoped trade, metal UI and predecessor fixture contracts from Plans 01 through 05 and 07.
provides:
  - Required browser job exercises metals using the existing default all-suite invocation
  - Restricted built candidate settles six verified metal fills and recovers immutable receipts
  - Backend coverage, successor fixture and native browser evidence
tech-stack:
  added: []
  patterns: [bounded isolated Docker fixtures, independently reconciled receipts, native Chromium zoom]
key-files:
  created: [frontend/e2e/metal-price-fixture.py, frontend/e2e/metal-trades.spec.ts, .planning/phases/33-trade-precious-metals-in-existing-portfolios/33-CANDIDATE.md]
  modified: [deploy/tests/run-stock-browser.py, deploy/tests/test-portfolio-browser-contracts.py, deploy/tests/dividend-execution-fixture.py, .github/workflows/ci.yml, docker-compose.yml]
key-decisions:
  - Use the built default Chromium harness and real restricted PostgreSQL roles, with synthetic clock and controlled provider transport.
  - Keep the currently required hosted predecessor ops check intact and qualify exact successor recovery in Phase 35 before release.
requirements-completed: [METAL-03, METAL-04, METAL-05, METAL-06, METAL-07, METAL-08, METAL-09, METAL-10]
completed: 2026-12-10
---

# Phase 33 Plan 06 — Built candidate validation

The default browser runner includes metal tests in the existing required CI
job. The test drives the ordinary scheduler through a controlled HTTP
response, then uses the compiled Markets, trade and receipt screens. Scoped
PostgreSQL queries independently reconcile each resulting fill and holding.

| Task | Main commit | Verified follow-up |
| --- | --- | --- |
| 33-06-01 | `a7360504` | `05df1ca3` applies the actual successor in dividend fixtures and tests the native Chromium viewport and keyboard path. |
| 33-06-02 | `74beb449` | `f08f66f9` and `a9411beb` align explicit coverage, isolated ACL and private route inventories with the candidate. |

## Checks

- The final unfiltered Chromium run against the exact committed candidate
  recorded 118 passes and one expected production-only CSP skip. All 450
  captured source hashes matched and the owned test stack cleaned up.
- Buying and selling `0.001` troy ounce of each metal produced six distinct
  fills with $9,994.73 after the buys and $10,000.00 after the sells. The
  unrelated strategy kept $10,000.00. Lost response recovery and replay
  after expiry returned the original receipt with no duplicate fill.
- The ordinary scheduler published all three marks from one controlled GET.
  Durable reservation held after replacement. Changed and expired prices
  refused stale confirmations. Native Chromium tab zoom at 200% and the
  375px layout allowed users to reach and read the measured controls.
- Backend execution covered 4,800 registered tests with an independent
  34-case corrective rerun. Combined coverage reached 92.76% overall and
  100% across the complete critical allowlist. Frontend execution passed
  1,524 tests with 91.22% branch coverage. Static checks and build passed.
- The real `0032` bootstrap passed both from a clean database and from a
  populated predecessor. Historical recovery evidence uses pinned source.
- Independent review found a missing dev Compose environment mapping and
  stale Markets permission precedence. The fixes and their named regression
  cases passed. Later harness and route-inventory corrections were reviewed
  on `05df1ca3` with no open findings.

[Candidate and exact receipts](33-CANDIDATE.md) · [Code review](33-REVIEW.md)

## Scope and deviations

The local runner uses bounded disposable temporary filesystems for build and
fixture output. The original host disk reservation blocked nonroot writes.
The focused backend correction ran on a separate guarded database pair.
Earlier standalone scratch receipts were cleaned up after their hashes and
results were checked. The final candidate notes record the successor-bound
browser proof and sanitized backend results.

The required hosted ops job retains its historical source binding. Phase 35
qualifies the current source, exact same-archive recovery and production
preflight before the successor is eligible for release.
