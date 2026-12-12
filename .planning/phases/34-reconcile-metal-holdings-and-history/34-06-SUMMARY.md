---
phase: 34-reconcile-metal-holdings-and-history
plan: "06"
subsystem: testing
tags: [metals, portfolio, history, postgres, playwright, schema-0033]
requires:
  - phase: 34-05
    provides: Exact private Portfolio and mark expiry behavior
  - phase: 34-08
    provides: Finite successor compatibility and startup diagnostics
  - phase: 34-09
    provides: Metals filter and immutable fill details in History
provides:
  - Source-bound compiled candidate and immutable accounting evidence
  - Fresh and populated 0033 bootstrap proof on the same backend image
  - Default browser coverage for metal expiry, mixed History and strategy closure
affects: [35-verify-recovery-and-production-metal-trading]
tech-stack:
  added: []
  patterns: [guarded disposable Compose, real restricted PostgreSQL roles, native Chromium zoom]
key-files:
  created:
    - frontend/e2e/metal-portfolio.spec.ts
    - frontend/e2e/native-zoom.ts
    - .planning/phases/34-reconcile-metal-holdings-and-history/34-CANDIDATE.md
  modified:
    - deploy/tests/run-stock-browser.py
    - frontend/e2e/metal-price-fixture.py
    - .github/workflows/ci.yml
key-decisions:
  - Preserve the full default hosted suite and add the metal Portfolio journey to both normal and Metals selectors.
  - Retain the independent 0031 hosted recovery profile and qualify the exact 0033 profile in Phase 35.
requirements-completed: [METAL-11, METAL-12, METAL-13]
duration: 30m 22s
completed: 2026-12-10
---

# Phase 34 Plan 06 — Compiled metal Portfolio and History verification

**Owned metal fills, current and daily valuation, private mixed History and terminal closure reconciled through the compiled application and restricted `0033` PostgreSQL roles.**

## Verification

- All 34 Chromium cases passed in the normal `all` composition across the six selected files. The browser run took 599.4 seconds. The isolated resources were cleaned.
- The same backend image passed fresh and populated `0033` startup. The populated upgrade preserved cash, holdings, the original BTC fill and its earlier daily aggregate. The exact runtime read and scheduler append roles were verified.
- The new browser case recorded `$10,000.13` complete value and `$10,000.08` known value after Silver expired without a refetch. It retained two daily parents, six exact child rows and five original metal fills through closure. The selected owner received private `404` responses for the closed strategy and the sibling's mixed History was unchanged.
- I inspected the real `375px` and native `200%` Chromium captures. The filter and disclosure were keyboard reachable and displayed readable cash and original fill values without horizontal clipping.
- The focused owned PostgreSQL and Redis run passed 267 cases. The new critical valuation module had 100% branch coverage. All 15 browser-runner contracts and 51 portfolio-validation contracts passed. Whole-tree lint, formatting and types passed for both applications. The 1,538 earlier frontend unit results still apply to unchanged application source.
- Source, image and receipt hashes are in [34-CANDIDATE.md](34-CANDIDATE.md). Required hosted CI and serving recovery are Phase 35 deliverables.

## Task commits

1. Advance owned role and runtime fixtures to `0033`. `3a6d3104` covered the failing predecessor assertion. `355f0669` advanced the exact roles and same-image startup invocation.
2. Measure the owned browser path. `11734dab` added the missing selector check and `4076cfe0` wired the journey. `a9b2e5c8`, `f54f5fa0`, `16e70c29`, `b27c1c2a` and `be9181c0` stabilized its type boundary, role identity, expiry, filter and existing ticket interactions.
3. Measure the named candidate and preserve the coverage gate. `25870f10` proved the missing coverage path and `b2e91117` added the exact mirrored requirement. The candidate record identifies the reviewed source and its evidence.

## Deviations from plan

- [Rule 1] The Portfolio wire response could stringify an admitted quote with excess trailing precision. `6be6b51a` preserves the quote's numeric value and emits the canonical eight-place representation accepted by the client.
- [Rule 1] An empty `0033` downgrade lost predecessor scheduler grants. `67c4a26a` and `4f0e7903` measure and restore only the runtime-authorized predecessor write path.
- [Rule 3] The first normal compiled startup rejected the existing populated `0014` fixture before Chromium launched. `30f961bb`, `09a1e15c` and `90c2b7dc` preserve the two measured legacy ACL pairs while maintaining the final `0033` fingerprint. Both predecessor profiles and the normal populated test setup passed.
- [Rule 3] The first isolated Chromium diagnosis pressed a mixed-stock submit button before the UI admitted the quote. The journey uses the established stock and crypto click paths after actionable previews and keeps keyboard operation for the metal ticket, History filter and disclosure.

## Execution notes

- Started at 2026-12-10T22:16:09Z.
- Completed at 2026-12-10T22:46:31Z.
- All three tasks completed. Phase state and roadmap updates are owned by the phase orchestrator.
- Independent review is in [34-REVIEW.md](34-REVIEW.md). Its remaining defensive allocation observation is recorded for follow-up.

## Self-Check: PASSED

All named files and commits exist. The owned evidence checksums match, all
455 browser source hashes match the tested tree, and the task commits
removed no tracked files.
