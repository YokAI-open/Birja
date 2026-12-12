# Project Research Summary — Precious Metals Trading

- **Project** — Birja v1.8
- **Domain** — Virtual fractional gold, silver and platinum trading
- **Researched** — 2026-12-10
- **Overall confidence** — Medium pending sustained source and retention qualification

## Executive Summary

Birja can add XAU, XAG and XPT to its existing USD portfolios with one bounded
quote collector and the shared cash and holdings ledger. Customers can trade
fractional troy ounces and see exact cash, quantity and unit price in their
receipts. Prefer a qualified intraday observation near the owner's 15-minute
target. The owner accepts a clearly labelled daily reference when suitable
free intraday data is unavailable. [Approved scope](../../PROJECT.md#current-milestone-v18-precious-metals-trading) ·
[Feature research](FEATURES.md)

A public sample confirmed two viable candidates for further qualification.
Standard Bullion returned one bundle with indicative bid and ask values for all
three metals and a four-second-old response timestamp. Phase 32 must establish
whether that timestamp attests to each metal's observation. Goldprice.dev
returned all three on its delayed feed at about 15 minutes and 9 seconds old.
Its platinum reference is futures-derived. A separate spot candidate,
gold-api.com, returned HTTP 200 with observations more than five hours old.
The samples demonstrate data shape and reachability from the research host.
Sustained availability and permitted fill receipt retention, including encrypted
backups, still need qualification. [Source matrix and sample](STACK.md#bounded-public-observation) ·
[Standard Bullion market data](https://standardbullion.com/market-data) ·
[goldprice.dev pricing methodology](https://goldprice.dev/methodology)

## Key Findings

### Recommended Stack

Use the existing HTTPX, Decimal, Pydantic, PostgreSQL, Alembic and Redis stack.
Collect centrally within the dedicated scheduler and batch all three symbols
where the feed supports it. Budget the actual request cadence, retries and
diagnostics by the selected free tier. Choose a rate with room for provider
delay and cache age. [Existing dependencies and quota examples](STACK.md#existing-technology)

### Expected Features

- List all three metals in Markets in USD per troy ounce with source, basis,
  observation time and availability. Keep a last permitted dated mark visible
  when it remains appropriate for display. Derive executable windows from the
  qualified price policy and publication schedule. [Feature research](FEATURES.md#features-required-at-launch)
- Preview and confirm a fractional buy or sell in the selected active
  portfolio with exact cents and immediately reusable proceeds. A qualified
  two-sided quote can execute buys at ask and sells at bid. A qualified
  single-price mode can use the same reference on both sides. Use zero added
  fees and spread as the proposed default. Validate the proposed `0.001` troy
  ounce step against cent rounding and affordability for all three metals.
  [Accounting defaults](FEATURES.md#quantity-cash-and-spread-defaults)
- Show metal quantities, basis, value and return alongside other assets and
  add a metal filter to private History. Include permitted marks in daily
  portfolio observations. If a holding cannot be valued, show known cash and
  known values and leave the total marked incomplete. Defer metal price charts
  until usable history and its retention are qualified. [Feature scope](FEATURES.md)

### Architecture Approach

Give metals a distinct instrument class, normalized quote and immutable fill
provenance. Reuse shared account cash, holdings, trade IDs, portfolio ownership
and idempotency. Validate the preview's portfolio, symbol, quantity, side and
quote basis after the cash lock. The deferred trade trigger and existing
schema-specific stock, bond and portfolio checks need explicit successor
compatibility. Verify exact encrypted restore and replay while retaining the
`0031` predecessor lane. [Architecture and migration map](ARCHITECTURE.md)

### Critical Pitfalls

1. Normalize the metal, currency, direction and troy-ounce unit at ingestion.
   A reciprocal two-sided quote reverses bid and ask. Carry exact Decimal
   values to the existing cash boundary and reject zero-cent settlement.
   [Units and arithmetic](PITFALLS.md#quote-units-and-side-semantics-can-silently-corrupt-a-fill)
2. Keep observation, publication and fetch times distinct. An expired
   intraday quote never qualifies as a daily observation. Qualify daily data
   with its own publication schedule, actual date and expiry. A stale or
   invalid observation should block the affected metal's orders.
   [Freshness and daily fallback](PITFALLS.md#a-recent-http-response-can-carry-old-market-data)
3. Qualify display, valuation, simulated execution and minimal durable fill
   evidence through the receipt lifecycle. Retain the required attribution
   and preserve only permitted facts in encrypted backups.
   [Usage and retention](PITFALLS.md#free-display-and-durable-trade-history-need-different-evidence)
4. Require stock-incident regression coverage for collection across a
   compatible rollout. Check advancing source observations and source-review
   expiry on the actual release target. Run hosted CI with fixtures and
   measure actual feed readiness on the target separately.
   [Collector and renewal reliability](PITFALLS.md#a-release-can-be-healthy-while-the-first-renewal-is-already-broken)

## Implications for Roadmap

### Phase 32 — Qualify sources and price collection

Establish an eligible free price policy for each metal and executable mode.
Measure availability, cadence, timestamp meaning, quota headroom and the
allowed receipt fields. Record open, missed and reopening observations where
they affect the policy. Define the bounded collector and its evidence contract
for compatible releases. This phase needs further source research and
qualification because all subsequent fills depend on these decisions.

### Phase 33 — Trade fractions in the shared USD portfolio

Implement the collector and successor schema, add the metals market and order
ticket, then verify all six isolated buy and sell cases. Prove exact cash,
rejection after quote expiry or source change, cross-asset cash contention and
receipt replay. Review the successor migration and asset-class constraints
during phase planning. Follow existing API, ledger and UI patterns.

### Phase 34 — Reconcile Portfolio and History

Integrate metal marks into the shared valuation and eligible daily portfolio
observations. Verify private History, allocation, incomplete-value display
and persistence of the original price basis. Existing Portfolio and History
patterns apply. Check the selected source's retention terms before adding
metal-derived daily marks.

### Phase 35 — Verify recovery and production trading

Upgrade and restore the exact successor runtime under required CI. On the
actual target, verify the release identity, schema, collector's advancing
observations, permissions, effective quote modes and eligibility of all three
metals. After authorized deployment, record a real-source simulated buy and
sell of each metal in the approved test portfolio. Reconcile cash, holdings
and History, then verify recovery and a subsequent collection cycle. Plan
the retained `0031` recovery and rollout rehearsal against the actual host.
The outstanding bond acceptance remains tracked in Phase 31 Plan 09.
[Bond handoff](../../milestones/v1.7-OPEN-HANDOFF.md)

## Confidence Assessment

| Area | Confidence | Evidence and remaining work |
| --- | --- | --- |
| Stack | High | Repository lockfile and shared ledger support the implementation. |
| Features | High | Approved three-metal scope, fractional trades, daily fallback and production acceptance. Quantity step and fee policy are proposed defaults. |
| Architecture | High | Current asset boundaries and protected rollout paths are located. Successor schema and exact archive still need verification. |
| Price qualification | Medium | Public samples and documented tiers establish the shortlist. Production reachability, advancing observations, allowed retention and offsite restore remain open. |
| Pitfalls | High | Unit conversion, clock semantics, shared cash and failure across release changes have concrete checks. |

## Sources

- [Stack and source documentation](STACK.md)
- [Features and pricing defaults](FEATURES.md)
- [Codebase architecture and upgrade boundaries](ARCHITECTURE.md)
- [Risk and verification research](PITFALLS.md)

---

*Research completed 2026-12-10. Ready for requirements and roadmap.*
