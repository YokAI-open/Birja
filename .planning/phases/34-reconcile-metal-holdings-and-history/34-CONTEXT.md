# Phase 34 — Reconcile metal holdings and History

**Captured** — 2026-12-10 from the approved v1.8 requirements, the verified
Phase 33 daily-price and settlement decisions, and Birja's approved interface.

<domain>
## Phase boundary

Deliver METAL-11 through METAL-13 for XAU, XAG and XPT. Reconcile held quantities,
cost, current values, returns and allocations, include exact metal facts in new
forward-only daily observations, expose actual fills in existing private History,
and prove deletion freezes retained metal records under the existing strategy
rules. Phase 35 verifies successor recovery and the serving release.

</domain>

<decisions>
## Implementation decisions

- **D-01:** Use the Phase 33 qualified WorldSpotRate daily close as the single reference for Portfolio. Bind the latest permitted value to the original UTC date and credit. Require valuation scope, a current review and the original exclusive deadline. The grandfathered display of a dated reference alone does not make it an eligible valuation. A future admitted two-sided product would use its midpoint.
- **D-02:** Compute value and gain/loss from the selected book's exact ounces and retained basis through the existing Decimal portfolio math. Keep cash and known holding values visible when a mark is missing. Incomplete totals withhold dependent gain/loss and allocations. Price absence never clears a holding, creates a zero value or includes a fabricated chart point.
- **D-03:** Capture exact metal quantity, basis, eligible value, allocation and return in the owning strategy's next forward-only daily observation. Keep the existing UTC window and first-capture semantics. Preserve existing points and chart behavior without reconstructing earlier metal detail from later holdings or prices.
- **D-04:** Add Metals to the existing Holdings and History filters and allocation where relevant. Show fill identity, buy or sell, exact troy ounces, execution time and signed USD using the original receipt facts. Retain all existing event kinds, rank ordering, filter scope and cursor compatibility for earlier assets.
- **D-05:** Use the existing owner and active-portfolio authority for reads and deletion. Closure freezes the metal holding, observed values and fill evidence alongside the original cash ledger. Closed books cannot trade, capture or expose their former activity through ordinary user routes. A sibling strategy's holdings, cash and History remain independent.
- **D-06:** Preserve Birja's single portfolio selector, compact holdings, semantic History filters and existing daily chart. Give known values priority, show one concise missing-value reason, and use compact date, basis and source credit wherever the licensed price is rendered.

### Delegated decisions

- Choose the smallest additive storage contract that preserves typed exact daily
  metal points, old aggregate rows and checked operational roles.
- Extend the existing single-statement portfolio snapshot and mixed event seek
  as appropriate. Decide the precise appended cursor rank and version through
  research of the existing compatibility checks.
- Use proportional local verification. Reuse unchanged evidence and exercise
  affected edge cases on restricted PostgreSQL and the compiled browser suite.

</decisions>

<canonical_refs>
## Canonical references

- [v1.8 requirements](../../REQUIREMENTS.md) and [Phase 34 roadmap](../../ROADMAP.md#phase-34-reconcile-metal-holdings-and-history)
- [Qualified price scope](../32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md)
- [Verified Phase 33 source and candidate](../33-trade-precious-metals-in-existing-portfolios/33-VERIFICATION.md) and [Phase 33 decisions](../33-trade-precious-metals-in-existing-portfolios/33-CONTEXT.md)
- [Birja design system](../../../design-system/birja/MASTER.md), [approved native asset style](../33-trade-precious-metals-in-existing-portfolios/33-UI-SPEC.md) and [Portfolio and History precedent](../30-settle-coupons-and-redemption/30-UI-SPEC.md)

</canonical_refs>

<deferred>
## Deferred ideas

Dedicated metal charts, new price products, historical metal backfill, hosted
successor recovery and production enablement remain outside Phase 34. Preserve
the Phase 35 release checkpoint and its exact serving-data verification.

</deferred>
