---
phase: 30-settle-coupons-and-redemption
plan: "07"
subsystem: portfolio-client
tags: [bonds, portfolio, decimal, react, vitest]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Exact owned detail and comparison responses from Plan 05
provides:
  - Validated 0031 bond positions and pending contractual cash for Portfolio and comparison
  - Exact known value when stock authority expires
affects: [portfolio-ui, daily-values, candidate-verification]
tech-stack:
  added: []
  patterns: [shared exact response validation, fixed-point BigInt arithmetic]
key-files:
  created: []
  modified:
    - frontend/src/api/portfolio.ts
    - frontend/src/api/portfolioOverview.ts
    - frontend/src/hooks/usePortfolio.ts
    - frontend/src/test/portfolioFixtures.ts
key-decisions:
  - Both statement readers use the same validated representation of modeled prices, pending coupons and principal.
  - Bond counts from 0031 already include unpriced bond holdings. An unresolved amount can also belong to a sold-out issue.
  - Stock redaction preserves admitted marks and pending cash and rounds the known value once at the cent boundary.
requirements-completed: [BOND-16]
duration: 9min
completed: 2026-12-07
---

# Phase 30 Plan 07 — Decode and preserve owned bond values

**Portfolio and comparison accept full-precision modeled marks and exact pending cash. The known value remains visible while an affected stock mark is unavailable.**

## Task commits

| Scope | Commit |
| --- | --- |
| Successor decoder witnesses | `dbdbe0a3` |
| Shared detail and comparison decoder | `a7da8cc1` |
| Stock-only redaction and target-switch witnesses | `1d3d5376` |
| Exact known amount after stock reduction | `c6dbde9a` |

## Wire and presentation handoff

- The presence of `pending_bond_cash` identifies the 0031 statement.
  The two class maps include `bonds` on that statement. An empty array is
  valid and the optional bond count defaults to zero. Retained statements
  use the existing class maps and excluded bond count.
- A bond holding has `asset_class: "bond"`, its stable `issue_key` and
  `bond_mark`. The client exports `PortfolioBondMark` and `PendingBondCash`.
  The mark states are `modeled`, `principal_due` and `unavailable`. Price and
  accrued interest are decimal strings per $100 face when modeled. The
  holder's `quantity` is USD face and `current_value` is the full USD
  position value.
- A pending coupon joins the known amount as soon as the server admits it,
  even for a sold-out issue. An included principal must match a corresponding
  holding valued at par. The holding already represents that cash.
- When a stock mark is withdrawn, the client projects the remaining
  values using the same fixed-point arithmetic and half-even rounding
  used to reconcile the wire response. It retains the remaining mark times,
  pending rows and known asset amounts. Complete totals, returns and
  allocation percentages become unavailable. Target and session guards
  keep cash scoped to its original book.

## Verification

- Task 1 passed 63 tests across the exact detail, overview and daily value
  decoders. Cases include high-precision modeled prices, a missing bond
  mark, retained 0030 responses and a sold-out seller's coupon.
- The combined run passed 146 tests across eight frontend files, including
  the independently unchanged daily value history hook. Stock redaction
  reduces the mixed fixture from $10,066.49 total to $9,864.49 known value.
  The $2,000 principal appears once, both coupons remain pending, and two
  half-cent crypto values contribute one cent at the response boundary.
- Frontend typecheck, lint, scoped Prettier and Git whitespace checks passed.

Plan 08 can render the decoded fields in the existing Portfolio workspace.
The daily capture and historical series keep their Plan 05 wire format.

## Self-Check: PASSED

Both task implementations and their expected-failure commits exist. The
scoped changes contain no tracked deletions. The phase orchestrator owns the
shared roadmap and state updates.
