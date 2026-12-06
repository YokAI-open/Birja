---
phase: 29
status: ready_for_planning
created: 2026-12-06
---

# Phase 29 — Bond discovery and order ticket

This contract adds Bonds to Birja's approved workspace. Use `frontend-design`
with the [Birja design system](../../../design-system/birja/MASTER.md) and
[Markets specification](../../../design-system/birja/pages/markets.md).
The user should be able to compare income terms, understand exactly how
much virtual cash moves, and recover the same receipt after an interruption.

## Visual direction

Use existing tokens for paper `#FAF9F6`, panel `#FDFCF9`, ink `#201F1D`,
secondary text `#625E53`, rules `#DEDAD0` and fox red `#A52317`. Use the
existing Inter and tabular figures. Give issuer, modeled price and confirmed
cash total the strongest hierarchy. Use a single restrained ruled details
block for coupon terms and align values. On desktop keep the existing
Markets split and trade form/preview columns. On phones stack the sections
in reading order, with the related action following the amount. The
characteristic visual element is a clearly aligned clean, accrued and total
cash breakdown using the existing trade surface.

The first pass considered a separate bond workspace. The same familiar
Markets and order layout supports comparison and portfolio selection in fewer
steps. The specification uses the existing components and visual hierarchy,
with the coupon terms and cash breakdown carrying the bond-specific detail.

## Markets (BOND-03, BOND-04, BOND-05)

- Add **Bonds** alongside the existing market controls. Preserve each
  market's list, search and selected issue state. Use the existing search
  component labelled **Search bonds** with placeholder **Issuer or issue ID**.
  Search the small qualified issue list with stable issuer and public issue
  key, and show only external identifiers allowed for display. Closed or
  temporarily held issues stay discoverable. Keep selection stable by issue
  key after data refresh. The issuer is the row's interactive name.
- Rows show issuer, a compact coupon/maturity line, category where needed
  for disambiguation, and a right-aligned available price per $100 face.
  Drop the Day and chart affordances for the bond selection. Fixed-income
  category, coupon, maturity, next coupon and face minimum/increment appear
  in the selected detail. Example copy **Minimum $2,000 face · $1,000 increments**.
  Keep typography, responsive widths and focus behavior from Markets.
- Lead with the clean price and one visible source line, such as **Modeled
  price per $100 face** and **Treasury CMT · Dec 3, 2026** or **Treasury HQM ·
  Nov 2026**. Format the observation as the actual U.S. calendar day or
  month supplied by the backend, without converting date-only values to a
  local instant. Model verification should cover both detail and ticket.
- Use **Trade** when eligible and carry the selected issue and owned
  portfolio into the ticket. For verified closure show **Market closed**
  and **Opens in 2 hr 30 min** when a next instant exists, calculated from
  the server-provided opening instant. Retain the last authorized known
  price while closed. Show only a verified known amount with its date when
  it can still be displayed. For held or expired evidence give the concrete
  reason and suppress the primary trade CTA. No time estimate for missing
  calendar coverage. Use the existing no-match and recoverable error
  treatments, scoped to Bonds.

## Ticket, preview and receipt (BOND-06 through BOND-11)

```text
[Selected portfolio ▾]
Trade Northern Trust 4.150% 2030
$95.70 per $100 face       Modeled price · Treasury HQM · Nov 2026
┌ Order ───────────────────┐   ┌ Trade preview ────────────────┐
  Buy  Sell                      Face value           $2,000
  Cash available $10,000.00      Clean amount      $1,913.94
  Face value [$2,000] USD        Accrued interest      $3.92
  $2,000 min · $1,000 steps      Total cash change −$1,917.86
  [Preview trade]                [Confirm buy]
└───────────────────────────┘   └──────────────────────────────┘
```

- Keep portfolio identity in one dropdown. The title identifies the issue.
  Use the existing neutral Buy/Sell control. Under it show available cash or
  face owned as appropriate. Input unit is USD face, with the actual
  minimum and increment next to the field. Use the server's scoped and
  formatted Decimal results. Report lot errors, insufficient cash/face and
  an invalid remaining lot next to the quantity.
- Show face, clean amount, accrued interest, any nonzero supported coupon
  adjustment, and signed exact total. Show money to cents and reconcile all
  displayed components to the server total. The per-$100 price has its
  source/type/date context on this view. A blocked adjustment window
  explains the hold. Avoid redundant zero fee rows and extra explanation.
- Keep one active primary action. **Preview trade** requests a new quote;
  **Confirm buy** or **Confirm sell** confirms only the shown valid preview.
  Disable confirmation and clear obsolete preview figures on portfolio or
  side change, expiry or eligibility loss. Retain the entered amount when
  re-preview is safe. For a changed executable price show **Price changed.
  Review the new total.**, with prior and replacement totals when both are
  known. Require separate confirmation of the replacement. If the market
  closed or evidence expired, show the matching reason in place of order
  actions and keep the typed amount. Never queue a pending buy or sell.
- On a lost response keep the confirmed attempt immutable and offer
  **Check trade** against its original key in the same portfolio. After
  switching portfolios, late responses cannot overwrite the new view or
  adopt its target. A successful response displays one **Bought** or
  **Sold** receipt with issue, face, signed cash change, cash after and
  face owned after. Link to **Portfolio** and allow **Trade again**.
- Until the next phase supplies bond marks and events, show one notice in
  the affected portfolio summary for bonds excluded from valuation. Preserve
  known cash and other values. Keep all existing History filters and rows
  usable. Bond receipt recovery uses the owned ticket receipt path.

## Acceptance

- Exercise Treasury and corporate discovery, quote source labels, purchase,
  sale and recovered receipt on the isolated candidate through real API and
  database. Use controlled clock and normal admission publication. Assert
  scope to a second selected portfolio and zero stock/crypto regression.
- Verify loading, empty search, expired and closed states, incorrect lot,
  a changed price, confirmation loss, ownership failure and scoped recovery.
  Test 375px and desktop, keyboard focus and one screen-reader state change
  announcement. Check the browser at 200% zoom with readable order facts,
  reachable controls and no horizontal page overflow. Reserve input and
  panel dimensions while loading. Color supports the status text and does
  not carry the state alone. Follow reduced-motion preference.
