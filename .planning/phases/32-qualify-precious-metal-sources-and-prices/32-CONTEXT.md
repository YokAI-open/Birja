# Phase 32 — Qualify precious-metal sources and prices

**Captured** — 2026-12-10 from the approved milestone discussion and requirements.

<domain>
## Phase boundary

Qualify free data and define which price observations can support simulated
orders for gold, silver and platinum. METAL-01 and METAL-02 cover measurement,
usage scope and a reproducible pricing policy. Markets UI, portfolio orders,
production collection and release acceptance belong to Phases 33–35.

</domain>

<decisions>
## Implementation decisions

- **D-01:** Qualify USD per troy ounce for gold (XAU), silver (XAG) and
  platinum (XPT) and prefer intraday prices with delay up to 15 minutes.
- **D-02:** A clearly identified daily reference is acceptable when suitable
  free intraday coverage is unavailable. Establish its own observation clock,
  publication schedule and age limit. An expired intraday price cannot satisfy
  the daily policy.
- **D-03:** Qualify free display, simulated execution, valuation and minimum
  durable receipt and encrypted-backup use for the exact feed and price basis.
  Preserve any attribution the chosen source requires.
- **D-04:** Use exact decimal price and cash arithmetic. Check the proposed
  `0.001` troy-ounce increment and affordability for all three metals before
  the trading phase. Added fees and spread are zero.
- **D-05:** The broader milestone trades in existing private portfolios and
  requires actual production readiness and trading verification for every metal.
  Phase 32 records evidence and eligibility rules for those later checks.

### Delegated decisions

- Select the strongest qualifying free source and documented price basis for
  each metal. Use a single batched feed where it meets the requirements.
- Specify the sampling cadence, request budget, permissible staleness and
  rejection cases that the evidence supports for the selected mode.

</decisions>

<canonical_refs>
## Canonical references

- [Phase 32 roadmap](../../ROADMAP.md#phase-32-qualify-precious-metal-sources-and-prices)
- [Requirements](../../REQUIREMENTS.md#prices-and-trading-availability)
- [Milestone research](../../research/v1.8/SUMMARY.md)
- [Source matrix and observations](../../research/v1.8/STACK.md)
- [Phase 28 qualification precedent](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)

</canonical_refs>

<deferred>
## Deferred ideas

Historical metal charts need separate qualification of data and retention.
Additional metals, other currencies, physical custody and leverage remain
outside v1.8.

</deferred>
