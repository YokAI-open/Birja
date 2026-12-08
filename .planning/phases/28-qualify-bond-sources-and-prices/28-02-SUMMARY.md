---
phase: 28-qualify-bond-sources-and-prices
plan: "02"
subsystem: bonds
tags: [bonds, treasury, hqm, replay]
dependency-graph:
  requires:
    - phase: 28-01
      provides: Immutable reviewed terms, eligibility and Decimal price rules
  provides:
    - Bounded anonymous Treasury source collector and deterministic offline replay
    - Qualified Treasury and corporate terms and reproducible model-price evidence
  affects: [29-trade-bonds-in-existing-portfolios, 31-verify-recovery-and-production-trading]
tech-stack:
  added: []
  patterns: [strict versioned input, hash-bound source receipt, separate live collection and offline replay]
key-files:
  created:
    - backend/app/tasks/bond_qualification.py
    - .planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md
    - .planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json
  modified:
    - backend/tests/test_bond_qualification.py
key-decisions:
  - Admit the Treasury December 3 daily CMT and November HQM EOM observations at the recorded evaluation time under independent expiry rules.
  - Use the issuer's filed terms and retain credit-review eligibility without retaining the rating report or values.
patterns-established:
  - Both live collection and offline replay emit a machine-readable receipt. Freshness uses the observed dates and explicit clocks.
requirements-completed: [BOND-01, BOND-02]
duration: 15min
completed: 2026-12-06
---

# Phase 28 Plan 02 Summary

The bounded public campaign qualified one affordable Treasury note and one
affordable corporate note. Two isolated replays of the exact evidence
reproduced both model prices and matched an independent cash-flow calculation.

## Performance and results

- Started 2026-12-06 19:35 UTC. Two tasks complete.
- The approved collector returned four HTTP 200 responses in four attempts.
  Both auction APIs returned the matching finalized Treasury issue. The
  official November MSPD report and corporate November issuer filing
  established outstanding status for the selected issues.
- The retained Treasury CMT observation was dated December 3. The corporate
  HQM month was November. The reviewed source scopes, workbook coordinates,
  dates and versions are recorded in the qualification evidence.
- Treasury 91282CRQ6 modeled clean price was $99.95979370 per $100 and
  minimum dirty cash was $100.66. Northern Trust US665859AY02 modeled clean
  was $95.69712148 per $100 and minimum dirty cash was $1,917.86.

## Verification

| Check | Result |
|---|---|
| Task 1 RED | The focused tests failed on the missing CLI module before implementation. |
| Locked isolated bond tests | 27 passed across both waves. The tests used the owned disposable Postgres and Redis pair, including the repository's existing guards. |
| Static checks | Ruff lint and format across both qualification modules and their tests passed. Strict mypy passed on both modules. |
| Two final local replays | The loopback-only namespaces yielded identical complete bytes. Input SHA-256 `a963fe962657af567cb3ba437876dc2ed651989c0efc162ee3d547a2297bd4ff`. Output SHA-256 `2edcd05ba6aa266ebf446569ca159879636f4c91ad6b41cddf914c156b59bba6`. |
| Independent reference | Both clean, dirty and accrued prices matched to eight places. Both minimum purchase amounts matched to cents. |
| Observed-data expiration boundaries | December 7 23:00 UTC refused Treasury while corporate still qualified. December 16 23:00 UTC also refused corporate. |

[Qualification receipt and replay procedure](28-QUALIFICATION.md) ·
[Exact normalized inputs](28-QUALIFICATION-INPUTS.json)

## Task commits

| Task | Commit |
|---|---|
| 28-02-01 RED | `6217ce89` — Specify source collection and deterministic replay |
| 28-02-01 GREEN | `9f3a45e9` — Collect reviewed bond inputs and replay local evidence |
| 28-02-02 | `7a93c190` — Qualify both bond issues against public Treasury inputs |

## Deviations and issues

- The existing backend environment was already synchronized from the locked
  runtime and development groups. The optional audit group needed an
  uncached wheel and was outside the focused verification. Using the locked
  interpreter directly avoided another dependency synchronization.
- The supplemental issue-specific MSPD API lookup returned 404. The manual
  primary-source review recovered exact outstanding amounts from the official
  published PDF. The bounded four-source collector itself completed on the
  first attempt at each endpoint.

## Next phase

Phase 29 can consume the pure admission contract for terms, pricing and
source labels. Source freshness and issue eligibility require review at the
intended execution time. Phase 31 can invoke the same rule for preflight
against the actual serving configuration.

## Self-Check: PASSED

Both task artifacts and the three task commits are present on the feature
branch. The accepted bundle digest matches the qualification receipt.
