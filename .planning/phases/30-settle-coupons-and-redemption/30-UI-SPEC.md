---
phase: 30
status: ready_for_planning
created: 2026-12-07
---

# Phase 30 — Bond holdings and payments

Use `frontend-design` and the [Birja design system](../../../design-system/birja/MASTER.md).
The portfolio tells the owner what their investment is worth and when earned
cash is due. History reconciles the actual movement in the same portfolio.

## Visual direction

Reuse paper `#FAF9F6`, panel `#FDFCF9`, ink `#201F1D`, muted ink `#625E53`,
rules `#DEDAD0` and fox red `#A52317` through the existing tokens. Keep Inter,
tabular monetary figures and the existing desktop columns and mobile stacks.
Use each issue name and amount to lead the eye. Bond cash reads as a dated
income or principal line in the existing ruled rhythm.

The first pass considered a separate income dashboard. A portfolio already
shows the balance, allocations and holdings, and History already answers
what moved. Keep bond information in those two places with a conditional
pending-payment line and the existing event cards.

## Portfolio and daily value (BOND-16)

```text
[Income strategy ▾] [Edit] [Remove] [Update]

$10,041.50                         Cash           $8,000.00
+0.42% all time                   Bonds            20.33%

Holdings                            [Bonds ▾] [Sort ▾]
Northern Trust 4.150% 2030                           $2,000.00
$2,000 face · Cost $1,918.15
Coupon due Nov 20                                      $41.50
```

- Use the existing portfolio selector, heading and allocation treatment.
  Add **Bonds** to the allocation and the holdings filter where relevant.
  Keep user-selected filter/sort stable. Add the bond row in the existing
  card with issuer/issue, face in USD, value and cost. Follow the Markets
  convention for a model price's source and observation date in the
  expanded facts or price detail. Use the existing safe trade action and
  owned portfolio target when eligible.
- Use the server's one inclusive value for each holding. **Accrued
  interest** can appear within the existing holding details when available.
  Verified detached coupon cash and due principal appear as dated amounts
  using **Coupon due Nov 20** and **Principal due Nov 20**, with **Pending
  bond cash** as the compact grouping when the issue has no held face.
  Display that cash once even when the owner sold after cutoff. Once posted,
  it is represented in Cash and the matching History card.
- Keep face, cost, cash and other known values visible when the mark or
  contractual event is unresolved. Use the existing incomplete total and
  one actionable reason, such as **Bond price is out of date** or **Bond
  payment under review**. Include verified unpaid amounts in the known
  value. Overall gain/loss and allocations follow the current incomplete
  policy. Remove the Phase 29 placeholder that excluded every bond holding.
- The portfolio comparison cards use the same total, cash and return.
  The existing daily value chart consumes new server observations as-is
  and preserves earlier incomplete gaps and historical points.

## History (BOND-17)

- Add **Bonds** to **Filter assets**. The existing **Filter activity** gains
  **Coupon** and **Principal repayment**, while **Buy** and **Sell** apply
  to bond trades when Bonds is selected. Disable or resolve inapplicable
  asset/activity combinations consistently and preserve the existing empty
  treatment. Apply the filters and pagination to the selected owned
  portfolio through the existing API and query scope.
- Use the existing expandable event card. Header text **Bought**, **Sold**,
  **Coupon** or **Principal repayment** appears next to the issue identity.
  Show observed activity time, the effective payment or execution date
  when distinct, and the exact signed cash amount. Keep face and coupon
  rate in details when they help reconciliation. Retain the established
  display for existing trades, dividends, splits and corrections.
- Show a final coupon **+$41.50** and principal **+$2,000.00** in separate
  rows even when their payment date is the same. Preserve the stable
  server order through refresh, filter changes and pagination.

## Acceptance

- Exercise a positive bond holding, an expired mark with known cash/face,
  a sold-out seller with a verified unpaid coupon, and the settled result.
  Confirm clean/accrued details and pending amounts reconcile to the
  one server total, including when a due principal replaces the face mark.
- Use the usual private portfolio routes and normal scheduler on the
  isolated built candidate. Exercise both categories, separate final rows,
  mixed pagination and filter, exact resulting cash, portfolio switching,
  and read/write refusal after closure. Preserve prior daily points.
- Verify keyboard and focus, 375px mobile and desktop, reduced motion and
  readable balances. Measure browser 200% zoom where available or report
  the equivalent 1280→640px reflow and the browser limitation explicitly.
  The existing load and empty layouts reserve space and preserve actions.
