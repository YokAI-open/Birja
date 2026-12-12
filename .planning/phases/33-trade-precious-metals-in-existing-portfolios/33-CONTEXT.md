# Phase 33 — Trade precious metals in existing portfolios

**Captured** — 2026-12-10 from the approved v1.8 requirements, Phase 32
qualification and Birja's approved interface decisions.

<domain>
## Phase boundary

Deliver METAL-03 through METAL-10 on the built isolated application. Add a
bounded collector, Markets discovery, and the complete preview, confirmation
and receipt path for all three metals in existing owned USD portfolios.
Phase 34 integrates owned metal values and metal events. Phase 35 qualifies
release recovery and verifies the actual serving application.

</domain>

<decisions>
## Implementation decisions

### Price and availability

- **D-01:** Use the qualified WorldSpotRate completed-day USD close for XAU, XAG and XPT. Preserve the authored UTC date, exact source and price basis, plus a visible WorldSpotRate and CC BY 4.0 link where its values appear.
- **D-02:** Reuse the qualified previous-UTC-day, completed row, non-carry and expiry rules. Use the same price for buy and sell, with zero fees and added spread. Keep an authorized dated price visible when orders are blocked and give the actual reason once.
- **D-03:** Run shared collection in the existing scheduler. Enforce at most two attempts per UTC day across all three metals, including across restart or competing workers. Preserve admitted price and its deadline, report delayed publication and source-review expiry, and bound the growing full-history download.

### Orders and ledger

- **D-04:** Trade positive multiples of 0.001 troy ounce with exact Decimal USD and the existing cash rounding rule. Reject zero-cent orders. Use only the selected owned active portfolio's shared cash and available quantity, with immediate proceeds and exactly one ledger update per fill.
- **D-05:** Scope previews and idempotent confirmation to the original owner, portfolio, metal, side and quantity. Recheck executable price evidence and eligibility after the shared ledger lock. Show a fresh preview and require a new confirmation when evidence changes.
- **D-06:** Recover the immutable original receipt through the same portfolio without booking a second trade. The result keeps quantity, price, price basis, observation date and clock, settled USD, resulting cash and quantity even after market data changes.

### Interface

- **D-07:** Add Metals to the existing Markets split view and reuse Birja's trade workspace. Keep one portfolio selector and one primary action at each stage. Show the unit, actionable availability, source and exact cash without duplicate portfolio labels or speculative chart content.
- **D-08:** Until Phase 34 integrates valuation and History, represent any omitted metal value as incomplete and preserve all existing portfolio routes, cash and asset behavior. Phase 33 acceptance verifies all six buy and sell cases in an isolated candidate.

### Delegated decisions

- Select the narrowest durable scheduler state and PostgreSQL representation
  compatible with cross-asset locking, restart and later exact recovery.
- Choose the transport bound from the documented file format and measured row
  width. Prefer a documented scoped download if one exists for the same data.
- Extend existing UI components where semantics match and keep asset-specific
  price explanations and order behavior separate.

</decisions>

<canonical_refs>
## Canonical references

- [Phase 33 roadmap](../../ROADMAP.md#phase-33-trade-precious-metals-in-existing-portfolios)
- [v1.8 requirements](../../REQUIREMENTS.md)
- [Phase 32 qualification and download handoff](../32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md)
- [Phase 32 verification](../32-qualify-precious-metal-sources-and-prices/32-VERIFICATION.md)
- [Birja design system](../../../design-system/birja/MASTER.md) and [Markets](../../../design-system/birja/pages/markets.md)
- [Bond market and trade precedent](../29-trade-bonds-in-existing-portfolios/29-UI-SPEC.md)

</canonical_refs>

<deferred>
## Deferred ideas

Enriched Portfolio and History views belong to Phase 34. Production
activation and recovery belong to Phase 35. Charts and additional price
sources remain deferred. Confirmed fills in the Phase 33 candidate use
the versioned daily pricing contract.

</deferred>
