---
phase: 30-settle-coupons-and-redemption
plan: "09"
subsystem: ui
tags: [react, typescript, history, bonds, keyset-pagination]
requires:
  - phase: 30-06
    provides: Exact private v2 bond History events and versioned cursors
provides:
  - Exact bond History response decoding with legacy cursor compatibility
  - Bond trades, coupon and principal filters and cards in the owned History route
affects: [30-10, 31]
tech-stack:
  added: []
  patterns: [discriminated exact event decoding, portfolio-keyed opaque pagination]
key-files:
  created: []
  modified:
    - frontend/src/api/history.ts
    - frontend/src/api/eventHistory.ts
    - frontend/src/api/history.test.ts
    - frontend/src/api/eventHistory.test.ts
    - frontend/src/hooks/useEventHistory.test.tsx
    - frontend/src/pages/HistoryPage.tsx
    - frontend/src/components/HistoryEventDetails.tsx
    - frontend/src/pages/historyWorkspace.css
    - frontend/src/pages/HistoryPage.test.tsx
    - frontend/src/components/HistoryEventDetails.test.tsx
key-decisions:
  - A filter whose activity no longer applies resets to All activity when the owner selects a different asset.
  - History shows the issue name and recorded activity time with an effective date on rows where it differs.
  - History keeps exact wire prices for validation and rounds only the displayed USD amount.
requirements-completed: [BOND-17]
completed: 2026-12-07
---

# Phase 30 Plan 09 — Bond activity in History

**Private History shows bond buys, sells, coupons and principal as individually reconcilable events with signed USD cash.**

## Task commits

| Task | RED | GREEN |
|---|---|---|
| Decode the exact v2 contract and scoped filters | `67918a3d` | `0042bf8e` |
| Render compact scoped filters and bond cards | `2798c51d` | `2931331a` |

## Behavior

- The decoder mirrors the server's whole face, signed cents, calendar
  date, New York fill date and locked price constraints. Bounded integer
  arithmetic checks half-even rounding at the model's full wire precision
  without altering the returned decimal strings. Coupon and principal cash
  reconcile to the retained receipt facts.
- The v2 request accepts Bonds, Coupon and Principal repayment. A version
  5 cursor remains opaque and binds the exact asset, activity and portfolio.
  Valid v3 and v4 boundaries continue across mixed pages. The trade-only
  cursor format remains distinct. Switching filters clears earlier pages
  without changing the existing owner, portfolio and abort guards.
- The existing History cards make the final coupon and principal separate
  rows, even at the same recorded time. The issue name, identifier, time,
  effective date when distinct, and signed cash appear in the collapsed
  row. Face, annual coupon rate, retired cost basis or the modeled fill
  price appear in the expanded facts where applicable.

## Verification

| Check | Result |
|---|---|
| History request, response and portfolio hook suites | 123 passed |
| History page and event detail suites | 43 passed |
| Final combined replay | 166 passed |
| TypeScript, ESLint, scoped Prettier, `git diff --check` | Passed |

The local tests covered the $41.50 coupon and $2,000.00 principal as
separate equal-time rows, the stored locked price at a 100-character
fractional precision boundary, valid predecessor cursors, refusal of
cross-portfolio or incompatible boundaries, focus through filter changes,
and the existing load, retry and append paths.

## Candidate handoff

Plan 30-10 can use the existing History route for its selected portfolio.
The controls retain the names **Filter assets** and **Filter activity**.
Choose **Bonds** with **Coupon** or **Principal repayment**. The unchanged
**Load more** control continues the current scoped cursor. **Bought**,
**Sold**, **Coupon** and **Principal repayment** lead the corresponding
summary rows. The effective date element carries its original ISO calendar
date. Compiled browser and measured responsive checks are in Plan 30-10.

## Deviations

The plan used the existing formatter and layout tokens with a wider
activity select so the longer new label stays readable. No adjacent files,
packages or dependencies were changed.

## Self-Check: PASSED

All ten planned files and four task commits are present. No tracked files
were deleted. The phase orchestrator owns the shared tracking files and
requirement closeout.
