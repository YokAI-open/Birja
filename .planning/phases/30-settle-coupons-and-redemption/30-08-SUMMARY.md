---
phase: 30-settle-coupons-and-redemption
plan: "08"
subsystem: portfolio-ui
tags: [bonds, portfolio, allocation, daily-values, react, vitest]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Validated owned 0031 detail and comparison data from Plan 07
provides:
  - Bond holding cards with USD face, cost, dated modeled marks and pending cash
  - Consistent complete and known-only portfolio totals with retained daily gaps
affects: [portfolio, portfolio-comparison, candidate-verification]
tech-stack:
  added: []
  patterns: [existing portfolio controls, contractual calendar dates, server-valued cash]
key-files:
  created: []
  modified:
    - frontend/src/components/PortfolioHoldings.tsx
    - frontend/src/components/PortfolioAllocation.tsx
    - frontend/src/pages/PortfolioPage.tsx
    - frontend/src/pages/PortfoliosPage.tsx
    - frontend/src/pages/portfolioWorkspace.css
key-decisions:
  - Show held payments inside their holding card and sold-out coupons in one pending cash group.
  - Display the server total without adding pending principal to it again.
  - Format effective dates as contractual calendar days so a browser timezone cannot shift them.
requirements-completed: [BOND-16]
duration: 7min
completed: 2026-12-07
---

# Phase 30 Plan 08 — Show bond holdings and payments

**Portfolio and comparison show bond face, cost, modeled value and eligible
pending cash through the existing owned workspaces.**

## Task commits

| Scope | Commit |
|---|---|
| Portfolio display regressions | `296fa5fe` |
| Bond allocation, position cards and pending cash | `d29a928b` |
| Comparison copy and recorded value regressions | `369c77d4` |

## Verification

- Portfolio passed all 54 tests. Checks include date and amount on each
  co-due payment, an owned trade link only for an eligible position,
  an expired price with visible face and cost, a sold-out coupon and
  removal of pending amounts when a refresh shows the settled cash.
- The combined Portfolio, comparison and daily chart run passed 72 tests.
  Complete and incomplete comparison cards keep their own cash and return
  and remain separately reachable by keyboard. The chart compares an older
  $9,980.12 observation with a new $10,041.50 observation and preserves the
  intervening unknown day. Previously stored values are read as received.
- TypeScript, ESLint, scoped Prettier and Git whitespace checks passed.
  The Bond allocation uses a two-column mobile grid and expands to four
  columns on wider screens. The existing native holding details remains
  focusable. Built-browser layout and interaction checks belong to Plan 10.

## Candidate handoff

- Select value `bond` in the existing **Filter holdings** control.
  The bond holding heading uses the issue name as returned by the API.
- Held rows are grouped under the accessible label **Pending payments
  for {issue name}**. They contain **Coupon due** or **Principal due**,
  the calendar date and the exact payment amount. An eligible owned
  holding uses the existing bond route and the name **Trade {issue name}**.
- Entirely sold issues with verified unpaid coupons use the **Pending
  bond cash** region. After posting, the **Cash** region contains the
  credited money and the pending row disappears. Portfolio comparison
  presents the same server total and cash.
- The Phase 29 exclusion copy remains only for retained 0030 responses.
  On 0031, unresolved prices or payments are shown with the incomplete
  value treatment. The client never recomputes the statement from UI rows.

## Deviations

No scope changes. The modeled details retain the pricing precision in
the amount titles while using the existing USD display format.

## Self-Check: PASSED

Both task commits are present, all scoped files exist and the plan diff
has no removals. The phase orchestrator owns the shared roadmap and state.
