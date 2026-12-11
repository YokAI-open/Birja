---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "05"
subsystem: ui
tags: [react, tanstack-query, markets, metals, portfolio]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Plans 02, 03 and 04 provide private market prices, exact owned order settlement and the shared portfolio workspace.
provides:
  - Gold, Silver and Platinum in the private Markets split view
  - Routed metal preview, confirmation, immutable receipt and original-attempt recovery
affects: [isolated-browser-acceptance, metal-portfolio-valuation, production-readiness]
tech-stack:
  added: []
  patterns: [portfolio-scoped query keys, monotonic quote deadlines, exact decimal wire parsing]
key-files:
  created: [frontend/src/api/metals.ts, frontend/src/hooks/useMetalTrade.ts, frontend/src/pages/MetalTradePage.tsx]
  modified: [frontend/src/App.tsx, frontend/src/pages/MarketsPage.tsx, frontend/src/pages/markets.css, frontend/src/pages/tradeWorkspace.css]
key-decisions:
  - Keep the existing split Markets pane and owned portfolio selector for metals.
  - Use the server clock and elapsed monotonic time for market and preview cutoffs.
  - Keep confirmation retries and receipt checks bound to the exact original portfolio, metal and idempotency key.
requirements-completed: [METAL-03, METAL-05, METAL-06, METAL-07, METAL-09, METAL-10]
duration: 10min
completed: 2026-12-10
---

# Phase 33 Plan 05 — Metal discovery and trade workspace

The Metals tab shows the qualified daily WorldSpotRate prices and dates in
the existing Markets layout. An owned portfolio can preview and confirm a
virtual order and recover its original receipt after a lost response.

## Task commits

| Task | Verification description | Implementation |
|---|---|---|
| 33-05-01 | `607feb9a` | `8ec55f41` |
| 33-05-02 | `ca7ce81b` | `d3522b56` |
| 33-05-03 | Routed regression cases and implementation | `61a51c48` |

## Implementation

- The existing Markets controls switch to three fixed metal rows in roster
  order. The selected detail shows the exact price per troy ounce, UTC
  authored date and daily basis. One shared credit links to WorldSpotRate
  and CC BY 4.0. A permitted stale mark remains visible after trading is
  blocked. Pending publication permits ordering only through the original
  deadline.
- The private client validates the roster, source identities, time window
  and decimal wire shapes. It preserves significant price digits and checks
  signed cash and quantity conservation using integer arithmetic. Preview
  and receipt parsers verify the original portfolio, symbol, side, quantity
  and the receipt key where applicable.
- `/portfolios/:portfolioId/trade/metals/:metalSymbol` uses the ordinary
  owned route and its single portfolio selector. The ticket follows the
  existing trade workspace. It has a decimal Quantity input with a troy-ounce
  unit, one primary order action per stage and a retained-value receipt
  with cash and quantity after settlement.
- After a structured changed/expired confirmation refusal, the hook can
  refresh and request a replacement preview. Confirmation waits for
  another click. An uncertain attempt offers Check trade using original
  receipt lookup. A same-key retry becomes available after an explicit
  receipt-not-found response and uses the frozen attempt. A previous
  portfolio's late response cannot update the active view.

## Verification

- 127 tests passed across the affected API, Markets, owned metal ticket,
  order hook, bond ticket and portfolio API/UI suites. Tests covered exact
  prices and UTC dates, roster and target binding, unavailable trade actions,
  keyboard preview and confirmation, portfolio switching, signed cents,
  repriced confirmation and interrupted-request recovery.
- Whole-project TypeScript, ESLint and Prettier checks passed.
- The Vite production build succeeded. It reported its size advisory for
  the main JavaScript chunk at 680.18 kB minified. The build remains valid.
- Plan 06 owns the real-server compiled Chromium and native zoom proof.

## Deviations from plan

None. The UI formats insignificant trailing zeros without rounding the
retained price and accepts only positive multiples of 0.001 troy ounce.

## Self-Check: PASSED

The task commits, owned route, source components and focused regression
tests are present on the phase branch.
