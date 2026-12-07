# Roadmap — Birja

## Milestones

- [x] **v1.0 Birja MVP** · [Roadmap](milestones/v1.0-ROADMAP.md)
- [x] **v1.1 US Stock Trading** · Closed with accepted live gaps. [Roadmap](milestones/v1.1-ROADMAP.md)
- [x] **v1.2 Multiple Strategy Portfolios** · [Roadmap](milestones/v1.2-ROADMAP.md)
- [x] **v1.3 Birja Interface Redesign** · [Roadmap](milestones/v1.3-ROADMAP.md) · [Audit](v1.3-MILESTONE-AUDIT.md)
- [ ] **v1.4 Searchable Stock Trading** · Closeout pending. [Closeout handoff](milestones/v1.4-OPEN-HANDOFF.md)
- [ ] **v1.5 Market Charts and Workspace Redesign** · Phases 22–25 verified. [Roadmap](milestones/v1.5-ROADMAP.md) · [State](milestones/v1.5-STATE.md) · [Approved prototype](ui-reviews/v1.5/README.md)
- [ ] **v1.6 Live Stock Dividends** · v0.11.0 deployed. Phases 26 and 27 live acceptance stays open. [Open handoff](milestones/v1.6-OPEN-HANDOFF.md)
- [ ] **v1.7 U.S. Bond Trading** · Active. [Requirements](REQUIREMENTS.md)

## Overview

Birja users can search selected nominal USD Treasury and U.S. corporate
bonds, buy and sell them in their private USD portfolios, and reconcile
coupons and principal in Portfolio and History. The catalog starts with
one or more qualified issues in each category and admits free price inputs
with verified scope and reproducible prices. Production acceptance requires
a real-source simulated buy and sell in each category after an automated
check of the actual rollout target. [Requirements](REQUIREMENTS.md) ·
[Research](research/v1.7/SUMMARY.md)

## Phases

- [x] **Phase 28: Qualify bond sources and prices** - Qualify real terms, affordable issues and reproducible prices for Treasuries and U.S. corporate bonds. (completed 2026-12-06)
- [x] **Phase 29: Trade bonds in existing portfolios** - Find supported issues and buy or sell with exact virtual USD previews and receipts. (completed 2026-12-07)
- [x] **Phase 30: Settle coupons and redemption** - Credit contractual cash and show bond holdings and payments in Portfolio and History. (completed 2026-12-07)
- [ ] **Phase 31: Verify recovery and production trading** - Prove exact upgrade and recovery in release CI and reconcile both categories on the serving release.

## Phase Details

### Phase 28: Qualify bond sources and prices

**Goal**: Birja can qualify affordable real Treasury and corporate issues using complete terms and independently reproducible prices.

**Depends on**: The v0.11.0 portfolio and schema `0029` baseline. Open v1.6 live dividend acceptance is tracked in its [handoff](milestones/v1.6-OPEN-HANDOFF.md).

**Requirements**: BOND-01, BOND-02

**Success Criteria** (what must be TRUE):

1. A qualification record identifies at least one outstanding nominal USD Treasury note or bond and one reviewed outstanding U.S. corporate bond. It records each stable issue identity, eligibility and restrictions, coupon and entitlement conventions, payment dates, maturity and applicable denomination. Both categories have an issue whose minimum buy fits the cash in a newly funded portfolio.
2. A bounded real-source check obtains complete issue terms and dated price inputs for both categories. The check records accepted source versions, observed publication cadence, and documented scope for free collection, display, price derivation and retention for each input as applicable.
3. A rerun with the accepted observations reproduces each issue's clean price per $100 face. The qualification identifies whether it uses an issue quote or a model and records the model version when applicable. It defines separate age limits and grace intervals from each source's observation dates and publication calendar, with examples of inputs that qualify and inputs that have expired.

**Plans**: 2 of 2 complete

**Wave 1**

- [x] [28-01-PLAN.md](phases/28-qualify-bond-sources-and-prices/28-01-PLAN.md) — Validate issue terms, model prices and apply source-specific freshness rules.

**Wave 2** *(after Wave 1)*

- [x] [28-02-PLAN.md](phases/28-qualify-bond-sources-and-prices/28-02-PLAN.md) — Qualify real public inputs for both issues and reproduce both prices offline.

[Phase 28 verification](phases/28-qualify-bond-sources-and-prices/28-VERIFICATION.md) · [Qualification evidence](phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)

### Phase 29: Trade bonds in existing portfolios

**Goal**: Users can find qualified issues and complete a simulated buy or sell in their selected portfolio with a reproducible price and an exact USD receipt.

**Depends on**: Phase 28

**Requirements**: BOND-03, BOND-04, BOND-05, BOND-06, BOND-07, BOND-08, BOND-09, BOND-10, BOND-11

**Success Criteria** (what must be TRUE):

1. Users can find supported bonds in Markets by issuer or issue identifier and distinguish them by category, coupon and maturity. Each selected issue shows the verified next coupon date, applicable lot, clean price per $100 face, source, observation date and price type. A price calculated from market yields is labelled as modeled wherever it can authorize a trade.
2. Users can preview and complete a buy and a sell in each category in their selected owned portfolio on the candidate runtime. The preview accepts valid face lots and shows the clean amount, accrued interest, any applicable coupon adjustment and exact USD debit or credit. The simulator makes sale proceeds available immediately in that portfolio and applies zero bond commission, other bond fees or added spread.
3. An order outside the published availability rules or with stale, missing or contradictory price or terms evidence is blocked with a reason. Changes to applicable price, terms, target or eligibility invalidate a prior preview. When eligible again, users can review and separately confirm a fresh preview.
4. Concurrent orders across bonds, stock and crypto share the selected portfolio's cash limit. Each authorized fill commits exactly one cash and position change within available cash and face. Invalid lot, insufficient funds or face, closed portfolio or wrong owner leaves those records unchanged.
5. The receipt shows issue, face, cash change and resulting cash and bond position. After later source or terms updates, the retained execution evidence still reproduces the fill price from the exact terms, source observation and applicable model version. Retrying the same authorized payload returns the original receipt without changing cash or face again. Reusing an order key for a different payload or portfolio is refused.

**Plans**: 8 of 8 complete

**Wave 1**

- [x] [29-01-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-01-PLAN.md) — Add the shared ledger schema and restricted migration to 0030.

**Wave 2** *(after Wave 1)*

- [x] [29-02-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-02-PLAN.md) — Preserve stock, dividend and portfolio startup and behavior on 0030.
- [x] [29-03-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-03-PLAN.md) — Publish current pricing inputs and expose search and trading availability.
- [x] [29-04-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-04-PLAN.md) — Protect legacy Portfolio and History reads on the shared ledger.

**Wave 3** *(after the corresponding Wave 2 plans)*

- [x] [29-05-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-05-PLAN.md) — Show accurate incomplete valuation in existing Portfolio views.
- [x] [29-06-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-06-PLAN.md) — Confirm exact trades atomically and recover immutable receipts.

**Wave 4** *(after Wave 3)*

- [x] [29-07-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-07-PLAN.md) — Connect Bonds in Markets to the owned portfolio ticket and receipt.

**Wave 5** *(after Wave 4)*

- [x] [29-08-PLAN.md](phases/29-trade-bonds-in-existing-portfolios/29-08-PLAN.md) — Verify both round trips on the built isolated candidate.

[Phase 29 verification](phases/29-trade-bonds-in-existing-portfolios/29-VERIFICATION.md) · [Candidate evidence](phases/29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md) · [UI specification](phases/29-trade-bonds-in-existing-portfolios/29-UI-SPEC.md)

**UI hint**: yes

### Phase 30: Settle coupons and redemption

**Goal**: Users receive exact contractual bond cash in eligible portfolios and can reconcile it alongside their other assets in Portfolio and History.

**Depends on**: Phase 29

**Requirements**: BOND-12, BOND-13, BOND-14, BOND-15, BOND-16, BOND-17

**Success Criteria** (what must be TRUE):

1. On or after the verified payment date, the coupon credits exact USD for the face settled at the contractual cutoff. A qualifying seller keeps the entitlement. Orders between cutoff and payment include the verified settlement adjustment or are held during that interval.
2. At verified maturity, the remaining eligible face and cost basis retire and principal is credited exactly once. When the final coupon and principal fall due together, both amounts appear as separate History entries.
3. The restricted scheduler catches up after interruption, even during a quote outage for verified coupons. Concurrent processing, retries after a lost response and replay after restore leave one credit or retirement per obligation. Deleted portfolios stay frozen, and unresolved contract events hold affected actions with evidence retained for review.
4. Portfolio and new daily observations include bond holdings, value, cost and allocation alongside stocks and crypto. Accrued interest, earned unpaid coupons and paid cash each count once. Missing price marks leave known cash and holdings visible and the total marked incomplete.
5. In the selected private portfolio, users can filter bond trades, coupons and principal payments alongside existing History entries. Each bond event shows its issue, effective date and exact cash amount. Existing entries and pagination remain readable after upgrade.

**Plans**: 10 plans

**Wave 1**

- [x] [30-01-PLAN.md](phases/30-settle-coupons-and-redemption/30-01-PLAN.md) — Add schema 0031 and restricted coupon and principal posting.

**Wave 2** *(after Wave 1)*

- [x] [30-02-PLAN.md](phases/30-settle-coupons-and-redemption/30-02-PLAN.md) — Keep existing operations and tests working on 0031.
- [x] [30-03-PLAN.md](phases/30-settle-coupons-and-redemption/30-03-PLAN.md) — Publish reviewed contract terms separately from prices and retain unresolved holds.

**Wave 3** *(after the reviewed terms plan)*

- [x] [30-04-PLAN.md](phases/30-settle-coupons-and-redemption/30-04-PLAN.md) — Schedule due payments and prove durable replay.
- [x] [30-05-PLAN.md](phases/30-settle-coupons-and-redemption/30-05-PLAN.md) — Calculate owned bond values, unpaid cash and new daily observations.
- [x] [30-06-PLAN.md](phases/30-settle-coupons-and-redemption/30-06-PLAN.md) — Add scoped bond activity to v2 History and preserve paging.

**Wave 4** *(after the corresponding Wave 3 plans)*

- [x] [30-07-PLAN.md](phases/30-settle-coupons-and-redemption/30-07-PLAN.md) — Decode bond portfolio data and preserve it during refreshes.
- [x] [30-09-PLAN.md](phases/30-settle-coupons-and-redemption/30-09-PLAN.md) — Add bond activity and filters to the existing History interface.

**Wave 5** *(after 30-07)*

- [x] [30-08-PLAN.md](phases/30-settle-coupons-and-redemption/30-08-PLAN.md) — Show bond holdings, pending cash and valuations in Portfolio.

**Wave 6** *(after schema compatibility, scheduler and both UI paths)*

- [x] [30-10-PLAN.md](phases/30-settle-coupons-and-redemption/30-10-PLAN.md) — Verify both categories on the isolated 0031 candidate and record the Phase 31 handoff.

[UI specification](phases/30-settle-coupons-and-redemption/30-UI-SPEC.md) · [Validation strategy](phases/30-settle-coupons-and-redemption/30-VALIDATION.md) · [Verification](phases/30-settle-coupons-and-redemption/30-VERIFICATION.md)

**UI hint**: yes

### Phase 31: Verify recovery and production trading

**Goal**: The serving release supports real-source simulated trades for both bond categories, with exact contractual cash and recovery proven on the release candidate.

**Depends on**: Phase 30

**Requirements**: BOND-18, BOND-19, BOND-20

**Success Criteria** (what must be TRUE):

1. An isolated PostgreSQL upgrade from schema `0029` preserves existing portfolios, trades and stock dividend behavior. Encrypted restore reproduces bond terms, price evidence, positions, balances, payments and History. Replaying a fill or a payment after restore makes no second ledger change.
2. Required release CI runs the production-shaped runtime and admission configuration. It proves exact previews, fills in both categories, order refusals and recovery. With controlled due dates in the isolated stack, it proves coupon and maturity cash, face retirement and distinct History entries, including when coupon and principal fall due together.
3. An automated preflight on the actual production target applies the same acceptance rules as release CI. Before rollout it records the effective admission configuration, usable qualified terms and current price inputs for both categories, and runtime readiness. Failed checks prevent rollout.
4. The serving production release reports scheduler readiness. A real-source simulated buy and sell of a qualified Treasury and a qualified corporate bond each reconcile to the recorded price basis, owned cash, position and History. Any first naturally due production coupon can be recorded when it occurs, alongside the isolated due-date results.

**Plans**: 9 plans

**Wave 1**

- [ ] [31-01-PLAN.md](phases/31-verify-recovery-and-production-trading/31-01-PLAN.md) — Define the exact 0031 snapshot and retained ledger inventory.
- [ ] [31-02-PLAN.md](phases/31-verify-recovery-and-production-trading/31-02-PLAN.md) — Verify shared order admission and the bond scheduler's own readiness.

**Wave 2** *(after the corresponding Wave 1 plans)*

- [ ] [31-03-PLAN.md](phases/31-verify-recovery-and-production-trading/31-03-PLAN.md) — Seal the 0031 recovery package while retaining exact 0029 authority.
- [ ] [31-04-PLAN.md](phases/31-verify-recovery-and-production-trading/31-04-PLAN.md) — Prove both bond categories and due cash with the production-shaped isolated runtime.

**Wave 3** *(after Wave 2)*

- [ ] [31-05-PLAN.md](phases/31-verify-recovery-and-production-trading/31-05-PLAN.md) — Implement and test the locked rollout, candidate copy and recovery activation.

**Wave 4** *(after the protected rollout path)*

- [ ] [31-06-PLAN.md](phases/31-verify-recovery-and-production-trading/31-06-PLAN.md) — Qualify the same recovery archive in the required release workflow.

**Wave 5** *(after the source-bound local campaign)*

- [ ] [31-07-PLAN.md](phases/31-verify-recovery-and-production-trading/31-07-PLAN.md) — Publish through approved GitHub gates and verify the exact main artifact.

**Wave 6** *(after hosted main CI and authorization)*

- [ ] [31-08-PLAN.md](phases/31-verify-recovery-and-production-trading/31-08-PLAN.md) — Qualify real source inputs and execute the protected VDS rollout and restore.

**Wave 7** *(after the verified serving release)*

- [ ] [31-09-PLAN.md](phases/31-verify-recovery-and-production-trading/31-09-PLAN.md) — Reconcile four real-source simulated fills and verify daily readiness and renewal.

[Context](phases/31-verify-recovery-and-production-trading/31-CONTEXT.md) · [Research](phases/31-verify-recovery-and-production-trading/31-RESEARCH.md) · [Validation strategy](phases/31-verify-recovery-and-production-trading/31-VALIDATION.md)

## Progress

| Phase | Plans Complete | Status | Completed |
|---|---|---|---|
| 28. Qualify bond sources and prices | 2/2 | Complete    | 2026-12-06 |
| 29. Trade bonds in existing portfolios | 8/8 | Complete    | 2026-12-07 |
| 30. Settle coupons and redemption | 10/10 | Complete    | 2026-12-07 |
| 31. Verify recovery and production trading | 0/9 | Ready to execute | — |

The roadmap is approved. All 20 v1.7 requirements map once
in [REQUIREMENTS.md](REQUIREMENTS.md). Phases 29 and 30 use
`frontend-design` as the sole frontend and design skill.
