# Roadmap — Birja

## Milestones

- [x] **v1.0 Birja MVP** · [Roadmap](milestones/v1.0-ROADMAP.md)
- [x] **v1.1 US Stock Trading** · Closed with accepted live gaps. [Roadmap](milestones/v1.1-ROADMAP.md)
- [x] **v1.2 Multiple Strategy Portfolios** · [Roadmap](milestones/v1.2-ROADMAP.md)
- [x] **v1.3 Birja Interface Redesign** · [Roadmap](milestones/v1.3-ROADMAP.md) · [Audit](v1.3-MILESTONE-AUDIT.md)
- [ ] **v1.4 Searchable Stock Trading** · Closeout pending. [Closeout handoff](milestones/v1.4-OPEN-HANDOFF.md)
- [ ] **v1.5 Market Charts and Workspace Redesign** · Phases 22–25 verified. [Roadmap](milestones/v1.5-ROADMAP.md) · [State](milestones/v1.5-STATE.md) · [Approved prototype](ui-reviews/v1.5/README.md)
- [ ] **v1.6 Live Stock Dividends** · v0.11.0 deployed. Phases 26 and 27 live acceptance stays open. [Open handoff](milestones/v1.6-OPEN-HANDOFF.md)
- [ ] **v1.7 U.S. Bond Trading** · v0.12.0 deployed. Phase 31 Plan 09 stays open. [Open handoff](milestones/v1.7-OPEN-HANDOFF.md)
- [ ] **v1.8 Precious Metals Trading** · Active. [Requirements](REQUIREMENTS.md)

## Overview

Birja users will buy and sell fractional troy ounces of gold, silver and
platinum using their existing private USD portfolios. The milestone starts by
qualifying free price data and defining which observations are eligible for
orders. The serving release must reconcile a real-source simulated buy and sell
for each metal and pass independent recovery. [Requirements](REQUIREMENTS.md) ·
[Research](research/v1.8/SUMMARY.md)

## Phases

- [x] **Phase 32: Qualify precious-metal sources and prices** - Verify affordable, permitted price inputs and define executable price rules for XAU, XAG and XPT. (completed 2026-12-10)
- [x] **Phase 33: Trade precious metals in existing portfolios** - Find all three metals and complete fractional buys and sells against shared USD cash. (completed 2026-12-10)
- [x] **Phase 34: Reconcile metal holdings and History** - Reconcile positions, valuation, returns and trades in the owning portfolio. (completed 2026-12-10)
- [ ] **Phase 35: Verify recovery and production metal trading** - Prove exact upgrade and recovery in release CI and reconcile each metal on the serving release.

## Phase Details

### Phase 32: Qualify precious-metal sources and prices

**Goal**: Birja can determine whether a measured free observation for each of XAU, XAG and XPT is permitted and current enough for simulated execution.

**Depends on**: The shared USD portfolio baseline. The open Phase 31 acceptance is tracked in the [bond handoff](milestones/v1.7-OPEN-HANDOFF.md).

**Requirements**: METAL-01, METAL-02

**Success Criteria** (what must be TRUE):

1. A bounded real-source qualification provides samples for all three metals with observed coverage, quota headroom, price basis and each metal's source observation time. It records the permitted scope for display, valuation, simulated execution and retention of the minimum receipt evidence in encrypted backups.
2. The price policy reproduces exact USD per troy ounce from eligible observations and prefers qualified intraday prices with delay up to 15 minutes. Examples distinguish acceptable from expired observations using source time.
3. If suitable free intraday coverage is unavailable, an independent dated daily observation qualifies only under its own verified publication schedule and age limit. Examples cover weekend or holiday gaps when applicable and show that an expired intraday quote cannot serve as a daily observation.
4. Sample prices for all three metals show how the proposed `0.001` troy-ounce increment interacts with affordability and cent rounding.

**Plans**: 2 of 2 complete

**Wave 1**

- [x] [32-01-PLAN.md](phases/32-qualify-precious-metal-sources-and-prices/32-01-PLAN.md) — Define exact price normalization, minimum cash and source eligibility.

**Wave 2** *(after Wave 1)*

- [x] [32-02-PLAN.md](phases/32-qualify-precious-metal-sources-and-prices/32-02-PLAN.md) — Qualify all three metals with bounded public sampling and independently reproducible results.

[Phase 32 research](phases/32-qualify-precious-metal-sources-and-prices/32-RESEARCH.md) ·
[Qualification](phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md) ·
[Verification](phases/32-qualify-precious-metal-sources-and-prices/32-VERIFICATION.md)

### Phase 33: Trade precious metals in existing portfolios

**Goal**: Users can find the three qualified metals and complete fractional purchases and sales in their selected active USD portfolios with exact receipts.

**Depends on**: Phase 32

Use the qualified WorldSpotRate dated USD close for all three metals. Choose a
bounded production transport and test oversized responses before enabling the
scheduler because the source's full-history CSV grows daily.
[Collection handoff](phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md)

**Requirements**: METAL-03, METAL-04, METAL-05, METAL-06, METAL-07, METAL-08, METAL-09, METAL-10

**Success Criteria** (what must be TRUE):

1. Users can select gold, silver and platinum in Markets. Each shows its latest permitted USD price per troy ounce, basis, observation time and availability. Required attribution and delay or daily pricing appear in context. Affected metals explain unavailable trading.
2. The collector refreshes all three metals within one bounded request and retry budget and reports whether observations are advancing and when source eligibility or review is nearing expiry. A compatible release or restart preserves eligible collection configuration and state.
3. The selected portfolio can preview and confirm a fractional buy and sell for each metal. The preview shows exact quantity, unit price, pricing mode, signed USD amount and available cash or position. Execution uses the qualified ask or bid, or the approved single reference for either side. Added commission and spread are zero, and proceeds are immediately available in the same portfolio.
4. Confirmation rechecks the quote identity, age, eligibility, side, quantity and portfolio after acquiring the ledger lock. Material changes require a fresh preview and separate confirmation. Valid fills update shared cash, quantity and basis once. Invalid, zero-cent, unaffordable, oversized or unauthorized orders leave the ledger unchanged.
5. Repeating an authorized order returns the original receipt. Changing the payload or portfolio invalidates its key. The receipt gives exact ounces, USD per ounce, source and basis, observation time, settled USD, resulting cash and ounces. Retained fill facts reproduce it after the price source changes.

**Plans**: 7 of 7 complete

**Wave 1**

- [x] [33-01-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-01-PLAN.md) — Add schema `0032`, restricted roles and idempotent enrollment.

**Wave 2** *(after Wave 1)*

- [x] [33-02-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-02-PLAN.md) — Collect, admit and serve qualified daily prices.
- [x] [33-04-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-04-PLAN.md) — Preserve earlier asset behavior and keep unpriced metal holdings visible in portfolio completeness.

**Wave 3** *(after Wave 2)*

- [x] [33-03-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-03-PLAN.md) — Preview, settle and recover exact trades in one owned USD portfolio.
- [x] [33-07-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-07-PLAN.md) — Verify current-schema finance fixtures and authenticated predecessor recovery fixtures.

**Wave 4** *(after Plan 33-03)*

- [x] [33-05-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-05-PLAN.md) — Add Metals to Markets and integrate the trade ticket and receipt.

**Wave 5** *(after Waves 3 and 4)*

- [x] [33-06-PLAN.md](phases/33-trade-precious-metals-in-existing-portfolios/33-06-PLAN.md) — Run all six trade cases in the compiled application and wire the scenarios into existing browser CI.

**Cross-cutting constraints**

- Price collection and execution share the qualified daily WorldSpotRate observation rules and preserve the original order deadline after restart.
- Metal orders share the existing USD cash lock with other assets. Retained receipts reproduce the original fill after the market state changes.
- Phase 33 targets an isolated candidate. Merging and releasing the successor require Phase 35's current-source recovery profile and required hosted ops proof.

[Research](phases/33-trade-precious-metals-in-existing-portfolios/33-RESEARCH.md) ·
[UI contract](phases/33-trade-precious-metals-in-existing-portfolios/33-UI-SPEC.md) ·
[Validation](phases/33-trade-precious-metals-in-existing-portfolios/33-VALIDATION.md) ·
[Verification](phases/33-trade-precious-metals-in-existing-portfolios/33-VERIFICATION.md)

**UI hint**: yes

### Phase 34: Reconcile metal holdings and History

**Goal**: Users can reconcile metal holdings, returns and fills in the existing Portfolio and private History of the owning strategy.

**Depends on**: Phase 33

**Requirements**: METAL-11, METAL-12, METAL-13

**Success Criteria** (what must be TRUE):

1. Portfolio and its new daily observations include metal quantity, basis, value, allocation and return. A qualified two-sided valuation uses the midpoint. When eligible marks are missing, known values remain visible and the total is marked incomplete.
2. The owner can filter metal fills in private History and see metal, side, quantity, execution time and settled USD. Existing asset history remains readable and retains its pagination after upgrade.
3. Metal positions, cash and History remain scoped to the owning strategy. A portfolio with metal holdings can be deleted under the existing closure rules and its retained records remain frozen.

**Plans**: 9 of 9 complete

**Wave 1**

- [x] [34-01-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-01-PLAN.md) — Add typed daily metal records and an atomic first-capture append.

**Wave 2** *(after Wave 1)*

- [x] [34-07-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-07-PLAN.md) — Verify exact `0033` catalogue, restricted roles, startup and predecessor compatibility.

**Wave 3** *(after Wave 2)*

- [x] [34-02-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-02-PLAN.md) — Reconcile current holdings and totals from permitted metal prices in owned portfolios.
- [x] [34-04-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-04-PLAN.md) — Add original metal fills to mixed private History with compatible pagination.
- [x] [34-08-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-08-PLAN.md) — Carry the exact successor through existing financial fixtures and startup diagnostics.

**Wave 4** *(after the valuation and History plans in Wave 3)*

- [x] [34-03-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-03-PLAN.md) — Capture and read exact daily holdings and prove that closure freezes retained records.
- [x] [34-09-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-09-PLAN.md) — Add Metals to the existing History filters and disclosure.

**Wave 5** *(after Plan 34-03)*

- [x] [34-05-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-05-PLAN.md) — Show exact metal value and allocation in Portfolio and expire cached marks on time.

**Wave 6** *(after Plans 34-05, 34-08 and 34-09)*

- [x] [34-06-PLAN.md](phases/34-reconcile-metal-holdings-and-history/34-06-PLAN.md) — Reconcile the compiled successor in one affected browser and PostgreSQL campaign.

**Cross-cutting constraints**

- Use licensed daily prices before the effective exclusive deadline. Missing marks preserve exact known values and make dependent totals unavailable.
- Keep owning portfolio scope across valuation, capture, pagination and closure. Preserve earlier aggregate points and cursor formats.
- Phase 35 qualifies the exact serving successor, current-source hosted recovery and production operation.

[Research](phases/34-reconcile-metal-holdings-and-history/34-RESEARCH.md) ·
[UI contract](phases/34-reconcile-metal-holdings-and-history/34-UI-SPEC.md) ·
[Validation](phases/34-reconcile-metal-holdings-and-history/34-VALIDATION.md) ·
[Verification](phases/34-reconcile-metal-holdings-and-history/34-VERIFICATION.md)

**UI hint**: yes

### Phase 35: Verify recovery and production metal trading

**Goal**: The serving release completes and reconciles buys and sells for all three metals using real qualified observations, with exact upgrade and recovery verified.

**Depends on**: Phase 34

**Requirements**: METAL-14, METAL-15, METAL-16, METAL-17

**Success Criteria** (what must be TRUE):

1. Required release CI proves all six buy and sell cases against the built application, including exact cash, stale and repriced refusal, cross-asset contention, original receipt replay and a compatible collector restart.
2. The release proves both the populated `0031 → 0032 → 0033` path and the direct populated `0032 → 0033` path. The required hosted ops job qualifies exact current `0033` source with its own recovery profile. The same verified encrypted archive reproduces metal holdings, balances, daily records, receipts and History. Retrying an original order makes no second ledger change. The historical `0031` profile remains bound to its retained source.
3. An automated preflight on the actual production target applies the same acceptance rules as release CI. It verifies effective release configuration, admitted source, a usable quote for each metal, the collector's ability to advance and the applicable trading window. A failed preflight prevents rollout.
4. After deployment, a real-source simulated buy and sell for each metal reconcile to the serving receipt, cash, holdings and private History. A subsequent collection cycle and an independent restore pass before milestone completion.

**Plans**: 2 of 9 complete

**Wave 1**

- [x] [35-01-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-01-PLAN.md) — Define exact schema `0033` recovery and preserve retained `0031`.
- [x] [35-03-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-03-PLAN.md) — Share eligibility and slot checks across CI and production.

**Wave 2** *(after Wave 1)*

- [ ] [35-04-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-04-PLAN.md) — Prove six built orders, exact money, refusals, contention and scheduler restart.
- [ ] [35-05-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-05-PLAN.md) — Complete the retained package and rehearse protected cutover and recovery.

**Wave 3** *(after Wave 2)*

- [ ] [35-02-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-02-PLAN.md) — Prove both populated upgrades, encrypted restore and original receipt replay.

**Wave 4** *(after Wave 3)*

- [ ] [35-06-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-06-PLAN.md) — Require built trading and exact current recovery in hosted CI.

**Wave 5** *(after Wave 4)*

- [ ] [35-07-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-07-PLAN.md) — Verify GitHub release checks and publish the qualified artifacts.

**Wave 6** *(after Wave 5)*

- [ ] [35-08-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-08-PLAN.md) — Check the actual host, complete real candidate preflight and verify cutover.

**Wave 7** *(after Wave 6)*

- [ ] [35-09-PLAN.md](phases/35-verify-recovery-and-production-metal-trading/35-09-PLAN.md) — Reconcile six serving fills, a later collection cycle and an independent restore.

**Cross-cutting constraints**

- Separate the exact retained tooling archive from the encrypted data snapshot. Preserve the historical `0031` source and qualify the complete `0033` profile before restore.
- Keep one durable collector attempt history across staging, failure and retry. Require three usable real marks on the actual candidate before switching serving routes.
- Close the phase after all four requirements have measured evidence, including the serving round trips, later collection and independent restore.

[Research](phases/35-verify-recovery-and-production-metal-trading/35-RESEARCH.md) ·
[UI contract](phases/35-verify-recovery-and-production-metal-trading/35-UI-SPEC.md) ·
[Validation](phases/35-verify-recovery-and-production-metal-trading/35-VALIDATION.md)

## Progress

| Phase | Plans Complete | Status | Completed |
| --- | --- | --- | --- |
| 32. Qualify precious-metal sources and prices | 2/2 | Complete    | 2026-12-10 |
| 33. Trade precious metals in existing portfolios | 7/7 | Complete    | 2026-12-10 |
| 34. Reconcile metal holdings and History | 9/9 | Complete    | 2026-12-10 |
| 35. Verify recovery and production metal trading | 2/9 | In Progress | — |

All 17 v1.8 requirements map once. Phases 33 and 34 use `frontend-design` for
interface work. [Traceability](REQUIREMENTS.md#traceability)
