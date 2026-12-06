---
phase: 29-trade-bonds-in-existing-portfolios
plan: "07"
subsystem: ui
tags: [bonds, markets, portfolio-routing, trade-preview, receipt-recovery]
requires:
  - phase: 29-05
    provides: Published bond discovery and modeled session state
  - phase: 29-06
    provides: Owned-context order previews, confirmations and receipt lookup
provides:
  - Bond Markets search, issue terms and dated modeled prices
  - Owned buy and sell ticket, exact fill and scoped receipt recovery
affects: [29-08, 30, 31]
tech-stack:
  added: []
  patterns: [guarded JSON client, scoped TanStack Query epochs, existing trade workspace]
key-files:
  created:
    - frontend/src/api/bonds.ts
    - frontend/src/hooks/useBondTrade.ts
    - frontend/src/pages/BondTradePage.tsx
  modified:
    - frontend/src/pages/MarketsPage.tsx
    - frontend/src/pages/markets.css
    - frontend/src/App.tsx
    - frontend/src/pages/tradeWorkspace.css
key-decisions:
  - Use the existing selected-portfolio control when opening or switching an owned bond ticket.
  - Keep the original confirmation attempt in authenticated session memory and look up its receipt before offering an identical retry.
  - Display exact cash components in USD and show one source and date reference near each modeled bond price.
requirements-completed: [BOND-03, BOND-04, BOND-05, BOND-06, BOND-07, BOND-08, BOND-10, BOND-11]
duration: 19 min
completed: 2026-12-07
---

# Phase 29 Plan 07 — Bond Markets and Trade UI

**Treasury and corporate bonds now have searchable issue details and a buy/sell ticket in the selected portfolio. The ticket reviews exact cash amounts before confirmation and recovers the original receipt after a connection loss.**

## Changes

- Added a Bonds tab alongside Crypto and US stocks. Bonds search by issuer or supported issue identifier keeps its own selection and shows coupon, maturity, next coupon and face lots when the API supplies them.
- Displayed the modeled USD price per $100 face with a Treasury CMT observation date or Treasury HQM observation month. A verified closure preserves its authorized price and uses the existing local reopening countdown when the calendar supplies an opening time. Holds and expired inputs explain the reason and suppress new order actions.
- Kept portfolio selection in the existing shell. Switching the portfolio on a bond ticket preserves the issue and scopes cash, face owned, draft and server checks to the new portfolio.
- Rendered the server's exact clean amount, accrued interest and signed cash change. A changed or expired preview requires a fresh explicit review. An invalid lot, insufficient funds or invalid remaining face appears beside the input.
- Bound an ambiguous confirmation to its original owner session, portfolio, issue, key and payload. `Check trade` performs receipt lookup. An unrecorded attempt offers only a deliberate identical retry. Retained attempts can be recovered when returning to the original ticket in that signed-in session. The server persists completed receipts.
- Reused the existing navigation, responsive trade workspace, formatting and financial target behavior.

## Automated verification

- Bond API and trade hook tests passed in isolation and in the combined run.
- Markets passed all 28 tests, including both bond categories, query independence, retained closed prices and adjacent stock/crypto behavior.
- The combined API, hook, Markets, App and trade-page run passed all 165 tests in seven files, including buy and sell, exact cents, equivalent repricing, late responses, invalid remainder, receipt recovery and portfolio switching.
- The final full frontend suite passed all 1,474 tests in 70 files. ESLint, TypeScript, the Vite production build, scoped Prettier and Git diff checks passed.
- Vite reported a nonblocking size warning for the 646 kB bundled JavaScript chunk.

## Isolated browser handoff

| Action | Route or accessible control |
|---|---|
| Open bond Markets | Markets page, `Bonds` button |
| Search and choose an issue | `Search bonds` searchbox, `Bonds` list, issuer row, `Trade <issuer>` link |
| Open owned ticket | `/portfolios/:portfolioId/trade/bonds/:issueId`, heading `Trade <issuer>`, `Trading portfolio` combobox |
| Enter the order | `Buy` or `Sell` radio, `Face value` textbox, `Preview trade` button |
| Confirm the current quote | `Trade preview` region, `Confirm buy` or `Confirm sell` button |
| Recover the original result | `Trade result` region, `Check trade` button, `Retry original trade` after a missing receipt |
| Inspect the fill | `Bought` or `Sold` heading, face, signed cash change, after-cash and after-face entries, `Portfolio` link, `Trade again` button |

The real API and PostgreSQL browser round trip, responsive interaction and built-candidate screenshots are Plan 08 evidence. Bond valuation, coupons, principal events and History integration proceed in Phase 30.

## Task commits

| Task | Red | Green |
|---|---|---|
| Scoped API and order recovery | `c50738d0` | `096d6021` |
| Bonds in Markets | `563618f8` | `621c1293` |
| Owned bond ticket and receipt | `1239c3b5` | `e1686f86` |

## Deviations

- Task 2 also placed the reusable whole-face USD display formatter in the Task 1 bond API module so both bond screens display exact face values consistently.

## Self-Check: PASSED
