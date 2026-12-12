---
phase: 33
status: ready_for_planning
created: 2026-12-10
---

# Phase 33 — Metals in Markets and the trade workspace

This specification uses `frontend-design` and Birja's existing design
system. The interaction starts with three recognizable metal names and ends
with one clearly priced virtual trade in the selected strategy.
[Design system](../../../design-system/birja/MASTER.md) ·
[Markets specification](../../../design-system/birja/pages/markets.md)

## Visual hierarchy

Use the existing paper `#FAF9F6`, panel `#FDFCF9`, dark ink `#201F1D`,
secondary text `#625E53`, rules `#DEDAD0` and fox red `#A52317` tokens.
Keep Inter, tabular figures and the existing workspace widths and gutters.
The selected metal's exact price and the signed cash total carry the view.
Names and captions align left and amounts align right. Reuse plain ticker
tiles and existing row and action states. A separate commodity dashboard
would repeat the selector and make three choices harder to scan.

## Markets discovery — METAL-03

```text
[Portfolio ▾]   US stocks  Crypto  Bonds  Metals

Gold      XAU       $3,832.465      Gold
Silver    XAG          $46.9825     $3,832.465 per troy ounce
Platinum  XPT       $1,390.015      Daily reference · Dec 9, 2026 (UTC)
                                    WorldSpotRate · CC BY 4.0
                                                          [Trade]
```

- Append **Metals** to the existing market controls. Show Gold, Silver and
  Platinum in that order. The name opens the detail. Keep selection stable
  by symbol on refresh and preserve the selected portfolio for **Trade**.
  The three choices are visible at once, so this market needs no search field.
- Use the existing Markets split on wide screens and stack below its current
  breakpoint. Carry its mobile focus-to-detail and return-to-results behavior.
  The header already identifies Markets and the existing hidden heading
  remains. Use one compact provider attribution shared by the visible list
  and detail. Near the selected price show the authored date and pricing mode.
  Dates are explicitly UTC date labels and stay the same across user zones.
- Render the significant decimals of a valid source price directly from the
  server string. End display with **per troy ounce** in the detail. Leave
  unsupported Day changes, chart controls and history content out of the
  Metals view.
- While today's publication is pending, show the prior permitted dated mark.
  If it still qualifies, keep **Trade** active through its original expiry.
  When orders are blocked, replace the action with one concrete reason,
  such as **Waiting for a new daily price** or **Daily price expired**. A
  first load keeps a stable skeleton. A genuine request failure may use the
  shared list retry treatment. Neither case creates a chart or a second call
  to action. Display expiry and provider failure independently of other markets.

## Ticket and receipt — METAL-05 through METAL-10

```text
[Portfolio ▾]
Trade Gold
$3,832.465 per troy ounce · Daily reference · Dec 9, 2026 (UTC)
WorldSpotRate · CC BY 4.0

Buy  Sell                          Trade preview
Cash available $10,000.00          Quantity           0.001 oz t
Quantity [0.001] oz t              Cash change           −$3.83
[Preview trade]                    [Confirm buy]
```

- Keep portfolio identity in its selector. In the ticket show metal, price,
  daily date and attribution once across adjacent form and preview panels.
  Use the neutral Buy/Sell control and the appropriate **Cash available** or
  **Quantity owned** figure. Give **Quantity** a decimal input and visible
  `oz t` suffix with accessible label **troy ounces**. Show the `0.001` step
  as field guidance when needed. Use server-provided exact price, quantity
  and signed USD. Show currency totals at two decimals and omit zero fee rows.
- A server preview binds the displayed portfolio, symbol, side, quantity and
  price evidence. The preview identifies the actual unit price and daily
  basis even when the quote above it has since refreshed. Keep one active
  primary action, **Preview trade** followed by **Confirm buy** or
  **Confirm sell**. An edit, expiry or portfolio switch invalidates old
  preview figures. A replacement shows **Price changed. Review the new total.**
  with old and new totals when known. A stale or changed quote needs separate
  confirmation. A blocked ticket can keep the typed amount and gives one
  reason. No return link to Markets is needed in the ticket.
- After a lost response offer **Check trade** for the original request in
  its original portfolio. A late response from a previous portfolio must not
  change the selected view. The successful **Bought** or **Sold** receipt
  shows metal, exact ounces, filled price per troy ounce, original date,
  source and basis, signed USD, cash after and ounces after. Use the
  receipt's retained values if a current quote differs or is missing. Include
  **Portfolio** and **Trade again** as the next available actions.
- If a metal creates a position pending Phase 34 valuation, the owning
  portfolio stays reachable and shows known cash with the existing incomplete
  total treatment. Its prior History remains readable.

## Acceptance

- Run a real API-backed preview and fill for a buy and sell of each metal on
  the isolated application. Check the market list, exact source, date and
  unit, signed cents, selected portfolio and original receipt recovery.
- Exercise pending and expired publication, insufficient balance, invalid
  step, stale preview and a switch during an interrupted confirmation. Ensure
  price expiry, errors and loading never enable an invalid order.
- Verify 375px and desktop layouts plus native browser 200% zoom. Tab and
  select all market controls, open detail, preview and confirm by keyboard.
  Preserve visible focus, 44px targets, text contrast and clear state copy.
  Announce changes to eligibility or quote status politely once and link
  quantity errors to the field with `aria-describedby`. Respect reduced
  motion and keep page width stable while states change.
