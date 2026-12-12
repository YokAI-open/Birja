---
phase: 34
slug: reconcile-metal-holdings-and-history
status: ready_for_planning
created: 2026-12-10
---

# Phase 34 — Portfolio and History UI contract

The owner follows a metal from the current holding to the cash movement in
History. Use the existing holdings cards, allocation bars, daily portfolio
chart and History rows. Keep Inter and the Birja token palette. The value
and metal name lead the eye. Use muted text for unit, date and cost, and the
existing fox-red ring for focus. [Birja design system](../../../design-system/birja/MASTER.md)

## Portfolio

```text
[My portfolio ▾] [Edit] [Update · 8s ago] [Remove]

$10,000.17                  Cash                  $9,619.92
+$0.17 all time             Metals                    3.80%

Holdings                    [Metals ▾] [Sort ▾]
Gold                                              $380.25
XAU · 0.100 oz t                       Cost $380.08 · +$0.17
Daily reference · Dec 9, 2026 (UTC)
WorldSpotRate · CC BY 4.0
```

- Keep the one portfolio selector and current Edit, Update and Remove
  row. Use the existing holdings filter, allocation bar and card layout.
  Give Metals an allocation when it applies and keep the other asset groups
  recognizable. The compact holding shows exact troy ounces, basis, current
  value and gain/loss, with allocation and return in the existing holding
  figures. Accessible quantity names say **troy ounces**. Read monetary and
  percentage strings from the private API. Use exact retained values for
  sorting and calculations.
- When the valuation can use a qualified mark, show its authored UTC date
  and basis. Give the relevant displayed price or derivation compact
  WorldSpotRate and CC BY 4.0 credit. Reuse an existing compact credit when
  it clearly covers several rows. Keep the UTC date identical when the local
  time zone changes. Use the existing owned metal trade destination for the
  card action, respecting the existing ownership and availability semantics.
- When a positive holding lacks an eligible mark, keep its name, quantity,
  cost and the other known values. Use the existing **Known value** and
  incomplete treatment, with one concrete reason such as **Waiting for a
  new daily price**. Leave unavailable return, overall gain/loss and
  allocation blank or use the existing unavailable placeholder. Do not show
  a held or expired mark as the current value or substitute a zero.
- Keep the existing portfolio chart and chart gaps. Qualified metal values
  contribute to newly captured totals. Incomplete points remain gaps under
  existing rules. Earlier totals stay readable. No separate metal chart or
  historical details panel is needed.

## History

```text
[My portfolio ▾] [Metals ▾] [All activity ▾]

Bought Gold                                      −$3.83
0.001 oz t                               Dec 10, 12:16 AM
```

- Add **Metals** to the existing asset filter and use existing All activity,
  Buy and Sell options. Put signed USD and Buy/Sell in the established row.
  Show exact troy ounces and the actual execution time in the user's local
  display format. Preserve the underlying recorded UTC timestamp. Use
  retained evidence for any price/date shown within expanded fill details,
  with compact attribution where a reference price is displayed.
- Keep the existing row expansion, navigation, empty, retry and Load more
  states. A portfolio or filter change switches to a separate private
  query. Never render old scoped rows under the new selection. Loading
  more preserves visible rows and the selected filters.
- Reuse the existing removal flow. After closure use the existing selector
  fallback or empty state. A previously open Portfolio or History route
  uses the usual private portfolio-unavailable state. Keep cash and activity
  in the surviving strategy visible.

## Acceptance

Verify a mixed-metal, stock, crypto and bond book, one incomplete mark, all
three metal fill names and buy/sell paths, a dated daily point and a closed
book with an unchanged sibling. Exercise keyboard filter and row disclosure,
mobile at 375px, desktop and actual browser tab zoom at 200%. Confirm visible
focus, readable units and signed cash, and no obscured or offscreen controls.
