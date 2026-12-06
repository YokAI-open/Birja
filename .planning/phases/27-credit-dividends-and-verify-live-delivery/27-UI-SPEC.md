---
phase: 27
status: ready-for-planning
source: existing-birja-history-and-portfolio
---

# Phase 27 — History and portfolio display contract

## User journey

Select a portfolio in the existing History switcher. A credited dividend
appears in recorded order alongside its other events. The collapsed card
shows the stock, `Dividend`, and the signed USD amount. Expand the card
for the cutoff, payable date, eligible shares, gross rate per share and
credited amount. Use the existing stock metadata and event timestamp.

A correction uses the existing `Dividend correction` card and `View
original dividend` control. Preserve the original amount and terms. A
held correction displays `Dividend correction held` and `No cash changed`.
The detail uses the existing verified reason and keeps the original
reference scoped to the current portfolio. Use existing loading, empty,
refresh and append states.

## Data and dates

- Use the selected portfolio's v2 History and portfolio responses. Scope
  cached details and original references to the owner, active portfolio
  and session. Switching and signing out clear the old context.
- Format the already recorded signed cash amount to cents. Preserve the
  exact eligible quantity and per-share precision from the server. Keep
  the New York payable calendar date as a date and display the cutoff
  instant in the browser's timezone with its UTC value available.
- Refresh the existing portfolio overview to see the server's new cash,
  total and return when all marks are available. Preserve existing
  incomplete-valuation behavior. Cash changes come from the ledger.

## Visual and interaction rules

Keep the current expandable History cards, one portfolio switcher, Inter,
existing tokens and tabular figures. Reuse the current definition-list
layout with details wrapping in one column on narrow viewports. Maintain
readable labels, signed amounts with text as well as color, visible focus
and the existing keyboard expand and original-reference controls.

Use the established page and component as the reference. Add a visible
field or copy change only for a demonstrated gap in the required facts.

## Acceptance

- A full-stack isolated journey matches the persisted credit, visible
  dividend facts and the portfolio cash, total and return. Cover both
  stock cohorts across the verified browser and API cases.
- Expanding a linked correction shows the correct original. A held
  correction has no cash change. A late purchase and a closed or unrelated
  portfolio show no affected cash or History. Switching portfolio retains
  the correct ownership context.
- Verify keyboard access, mobile and desktop wrapping and 200% reflow of any
  changed surface. Preserve existing pagination and refresh interactions.

[Design system](../../../design-system/birja/MASTER.md) ·
[History page](../../../frontend/src/pages/HistoryPage.tsx) ·
[Event details](../../../frontend/src/components/HistoryEventDetails.tsx) ·
[Existing dividend UI contract](../10-dividend-cash-and-event-history/10-UI-SPEC.md)
