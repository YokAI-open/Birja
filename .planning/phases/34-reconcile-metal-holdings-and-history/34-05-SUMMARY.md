---
phase: 34-reconcile-metal-holdings-and-history
plan: "05"
subsystem: portfolio-ui
tags: [react, typescript, portfolio, metals, valuation]
requires:
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Plan 02's qualified Portfolio mark and Plan 03's immutable daily metal facts
provides:
  - Strict private Portfolio and daily metal wire parsing with predecessor compatibility
  - Exclusive mark expiry and shared review authority scoped to the owner, portfolio and instrument
  - Metal valuation and attribution in the existing holdings and allocation views
affects: [34-06]
tech-stack:
  added: []
  patterns: [exact integer valuation projection, shared authority with independent statements]
key-files:
  modified:
    - frontend/src/api/portfolio.ts
    - frontend/src/api/portfolioValueHistory.ts
    - frontend/src/hooks/usePortfolio.ts
    - frontend/src/hooks/usePortfolioOverview.ts
    - frontend/src/components/PortfolioAllocation.tsx
    - frontend/src/components/PortfolioFreshness.tsx
    - frontend/src/components/PortfolioHoldings.tsx
    - frontend/src/pages/PortfolioPage.tsx
key-decisions:
  - Keep private detail and overview statements independent while sharing authenticated metal mark authority per owned portfolio.
  - Use the original UTC date and a compact page-level source and license credit for priced metal holdings.
  - Treat qualified daily marks separately from intraday price freshness.
requirements-completed: [METAL-11, METAL-13]
duration: 15min
completed: 2026-12-10
---

# Phase 34 Plan 05 · Portfolio metal valuation

**The existing Portfolio shows owned metal positions with exact ounces, cost, value and return. Expired and withdrawn prices leave the known portion of the statement visible.**

## Portfolio and daily values

The private Portfolio parser checks the fixed metal roster, exact quantities and cents, permitted source and license, UTC price date, and canonical observation and review IDs. A valued mark must have an exclusive deadline after its authenticated statement time. The parser still accepts the 0032 shape, including unpriced metal rows. The daily series accepts one to three optional typed metal facts per point. Historical totals and incomplete gaps still use the existing chart contract.

Detail and overview share the advancing conservative clock and authenticated mark authority for each instrument in the owned portfolio. An expired or superseded mark loses its displayed price, value, return and allocation. It retains its quantity and cost basis. The cached projection sums the remaining raw quantities times prices and detached bond coupons before rounding to cents once. It preserves independent class values and leaves dependent totals and allocations unavailable.

The existing holdings cards and filter show Metals with the dated daily reference, complete price and cost details, and an owned trade link when eligible. Each page with displayed metal prices has one WorldSpotRate and CC BY 4.0 credit. Missing, expired and withdrawn marks have specific messages.

## Verification

- 131 focused wire, hook and route tests passed. Coverage includes legacy and additive shape, an exclusive first deadline, both stock/metal expiry orders with a detached coupon, authenticated response reordering, a conflicting equal timestamp, and a switch to an independent cash-only portfolio.
- The complete frontend suite passed all 1,538 tests across 73 files.
- Full frontend lint, TypeScript, Prettier and production build checks passed. The build reported a bundle over Vite's 500 kB warning threshold.
- Compiled browser and cross-milestone acceptance are tracked by Plan 34-06.

## Task commits

1. Strict current and daily wire parsing · `9040db32` RED, `3be8d820` GREEN, `ae0b9e39` exact basis and gain follow-up.
2. Cache deadlines and shared authority · `9e3ed345` RED, `3ee9a9de` GREEN, `1034865b` deterministic overview timer setup.
3. Portfolio holding and allocation UI · `ae20c0aa` RED and `281fd910` GREEN.

## Deviations

The existing freshness component treated a qualified daily metal price as stale under the stock and crypto refresh budget. The focused fix in `frontend/src/components/PortfolioFreshness.tsx` excludes daily marks from that budget, retains genuine incomplete and intraday warnings, and announces a daily-only portfolio accurately. The Portfolio route regression passed with this change.

The first whole-suite run exposed a test clock starting before overview ownership discovery resolved. The test now waits for authenticated query startup with real timers and advances only the bounded deadline with fake timers. The exact exclusive boundary assertion remains in place.

## Execution notes

- Started at 2026-12-10T22:00:09Z.
- Verification finished at 2026-12-10T22:14:51Z.
- Three tasks modified thirteen frontend source and test files.

## Self-Check: PASSED

All eight task commits and thirteen touched frontend files are present. Git whitespace validation passed.
