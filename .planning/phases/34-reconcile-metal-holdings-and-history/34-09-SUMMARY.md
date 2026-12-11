---
phase: 34-reconcile-metal-holdings-and-history
plan: "09"
subsystem: portfolio-history
tags: [react, typescript, history, metals, cursors]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Plan 04's private metal fill projection and rank-8 cursor
provides:
  - Exact validation and display of original metal fills in private History
  - Metals and trade-side filters with the existing portfolio and pagination controls
affects: [34-06]
tech-stack:
  added: []
  patterns: [exact integer arithmetic, native disclosure, portfolio-scoped query]
key-files:
  created: []
  modified:
    - frontend/src/api/history.ts
    - frontend/src/api/history.test.ts
    - frontend/src/api/eventHistory.ts
    - frontend/src/api/eventHistory.test.ts
    - frontend/src/pages/HistoryPage.tsx
    - frontend/src/pages/HistoryPage.test.tsx
    - frontend/src/components/HistoryEventDetails.tsx
    - frontend/src/components/HistoryEventDetails.test.tsx
key-decisions:
  - Keep the existing private History query and native row disclosure for metal fills.
  - Show the retained daily reference date in UTC and the original execution in the user's local time.
requirements-completed: [METAL-12, METAL-13]
duration: 8min
completed: 2026-12-10
---

# Phase 34 Plan 09 Summary

The existing History page shows each metal buy and sell with its exact troy ounces, signed USD settlement and original local execution time. The Metals filter works with All activity, Buy and Sell. The row disclosure shows the retained price per troy ounce, its UTC reference date and linked WorldSpotRate attribution.

The client validates the original fill and price chronology, reconciles the signed settlement with exact half-even arithmetic, and accepts canonical version 6 cursors scoped to the current portfolio and filters. Earlier cursor formats and event types use their existing paths.

## Verification

- 171 tests passed across the two History API modules, the History hook, the page and the event details component.
- The page test exercises tab focus, the native Metals select, disclosure, keyboard activation of Load more, the original timestamp, signed amounts, filtering by side and navigation to a sibling portfolio. Existing tests also cover unavailable portfolios, loss of a portfolio while an update is pending, empty states and failed-page retry.
- The frontend's full ESLint, TypeScript and Prettier checks passed. Git whitespace validation passed.
- Compiled browser acceptance belongs to Plan 34-06. It can select Metals through the `Filter assets` combobox and open the native summary for a row such as `Bought Gold`. The unrounded quantity, exact UTC time attribute and linked retained daily reference are available in that flow.

## Task commits

1. Exact metal History wire and canonical cursor (`393eafb5` RED, `17af493d` GREEN).
2. Metals filter and retained fill disclosure (`863a0eaa` RED, `7df88e87` GREEN).

## Deviations

Both tasks stayed within the planned files and existing dependencies.

## Self-check

Passed. All eight planned source and test files and all four task commits are present.
