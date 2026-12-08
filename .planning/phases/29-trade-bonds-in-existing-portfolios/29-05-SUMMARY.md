---
phase: 29-trade-bonds-in-existing-portfolios
plan: "05"
subsystem: portfolio-ui
tags: [react, typescript, valuation, bonds]
requires:
  - phase: 29-trade-bonds-in-existing-portfolios/29-04
    provides: Exact existing-asset values and an optional unvalued bond count in scoped Portfolio responses
provides:
  - Strict decoding of the compatible Portfolio detail and overview contracts
  - An accurate incomplete valuation notice for portfolios holding bonds
affects: [29-07, 29-08, 30]
tech-stack:
  added: []
  patterns: [optional exact DTO field, scoped incomplete valuation]
key-files:
  created: []
  modified:
    - frontend/src/api/portfolio.ts
    - frontend/src/api/portfolioOverview.ts
    - frontend/src/hooks/usePortfolio.ts
    - frontend/src/pages/PortfolioPage.tsx
    - frontend/src/pages/PortfoliosPage.tsx
    - frontend/src/api/portfolio.test.ts
    - frontend/src/api/portfolioOverview.test.ts
    - frontend/src/pages/PortfolioPage.test.tsx
    - frontend/src/pages/PortfoliosPage.test.tsx
key-decisions:
  - Accept an omitted count or explicit zero consistently with existing valuation checks.
  - Use one compact bond-specific notice and suppress the empty-holdings prompt for bond-only portfolios.
requirements-completed: [BOND-07, BOND-09, BOND-11]
duration: 5min
completed: 2026-12-06
---

# Phase 29 Plan 05 — Portfolio read compatibility in the frontend

**Portfolio detail and overview preserve known cash and marked stock and crypto values while explaining incomplete valuation for bond holdings.**

## Task commits

| Task | Local commits | Result |
|---|---|---|
| 29-05-01 | `92b0d7c8`, `f389cc7a` | Strict compatible detail and overview parsers |
| 29-05-02 | `231d2458`, `47039aae` | Bond notice, truthful bond-only display and preserved projected counts |

## Behavior

- Both readers accept the optional safe nonnegative count and require the sum of unpriced visible holdings and unvalued bond holdings to match the total unavailable count. Existing amount, nullability, ownership and price timestamp rules still apply.
- The affected detail and card show “Valuation excludes bond holdings.” beside the known subtotal. The detail continues to show marked positions and preserves known cash. A bond-only portfolio omits the legacy empty-holdings prompt.
- The shared stock authority projection retains the separate bond count when it redacts a stock mark. The unsafe aggregate remains null.

## Verification

| Check | Result |
|---|---|
| Portfolio detail and overview API parser tests | 55 passed |
| Owned Portfolio detail and portfolio card tests | 64 passed |
| Adjacent stock valuation hook tests | 14 passed |
| TypeScript, scoped ESLint and Prettier, Git whitespace | Passed |

Both TDD RED commits reproduced the missing behavior. The final frontend's isolated `node_modules` was installed with `npm ci --prefer-offline --no-audit --no-fund` from the exact existing lock after an offline cache miss. The lock and the original checkout were untouched.

## Deviations

**Rule 1 — Preserve the bond count through stock mark redaction.** The existing shared projection in `frontend/src/hooks/usePortfolio.ts` recomputed the count from visible holdings alone. The narrow fix keeps the validated bond count in that recomputation. The regression proves that redaction still leaves the overall value unset and that repeating the projection keeps the count stable. The parent authorized this adjacent correction.

## Next plan handoff

The isolated frontend is ready for Plan 07. The mark and order ticket flows remain separate. Plan 08 verifies the assembled browser candidate, and Phase 30 adds bond marks to Portfolio.

## Self-Check: PASSED
