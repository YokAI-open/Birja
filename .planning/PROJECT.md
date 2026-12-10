# Birja

## What This Is

Birja is a virtual-money investing simulator for private strategy portfolios.
Users can manage independent virtual portfolios and trade crypto. The
integration baseline also includes simulated US stock trading and searchable
NYSE and Nasdaq listings. The v1.4 closeout tracks stock acceptance.

## Core Value

Making a trade at a real, recent market price and then seeing what it's worth now. If everything else fails, "buy at today's price, check back later, see real P/L" must work and must be correct to the cent.

## Requirements

### Validated

- [x] Sign in with email + one-time code (no passwords); codes emailed via Resend — Phase 2, live delivery verified in Phase 2.1
- [x] New account starts with $10,000 virtual cash, once, with no reset — Phase 2
- [x] Curated list of 15 major cryptocurrencies with prices refreshed about every minute and visible age — Phase 3
- [x] Market buy/sell orders by dollar amount or fractional quantity up to eight decimals — validated in Phase 4: Trading
- [x] Configured simulated spread and fee shown in a server-computed preview, followed by the actual fill — validated in Phase 4: Trading
- [x] Refuse prices aged 120 seconds or more, including time spent waiting for database locks — validated in Phase 4: Trading

- [x] Portfolio cash, holdings at mid, total value and dollar/percent return against stored starting cash — Phase 5

- [x] Fee-inclusive per-holding average cost, unrealized P/L and cash-inclusive allocation with used-price times — Phase 5

- [x] Stored newest-first trade history with exact signed totals and keyset pagination — Phase 5

- [x] Public HTTPS deployment with Gmail/Outlook signup and live trade acceptance — Phase 6
- [x] Nightly encrypted off-server backups and successful exact restores — Phase 6

- [x] Retained structured dividend revisions and historical eligibility snapshots
  without cash publication (DIV-01/02) — locally verified in Phase8
- [x] Exact once-only forward splits, basis preservation and auditable uncertainty
  holds with safe UI (ACT-01–03) — locally verified in Phase8; live activation deferred

- [x] Whole-share regular-session stock execution, eligible IEX ask/bid with zero
  commission/added spread, exact previews/repricing and immutable retry receipts
  — locally validated in Phase9; live activation deferred.
- [x] Shared original USD cash, immediately reusable proceeds, cross-asset
  concurrency safety and combined midpoint/dated/incomplete portfolio valuation
  — locally validated in Phase9; dividend cash publication validated in Phase10.

- [x] Verified ordinary gross USD dividends credit shared cash once, with
  immutable corrections, affordability/uncertainty holds and recovery-safe
  duplicate protection (DIV-03–05) — validated in Phase10.
- [x] Private paginated mixed stock/crypto/Dividend/split/correction History,
  original-reference details and owner/session isolation (HIST-03) — validated
  in Phase10; owner accepted the new UI and genuine native200% on2026-11-13.

- [x] Exact mixed-asset encrypted recovery, current0014 cutover/replay/refusal/
  tested-source rollback and complete protected local journeys (SAFE-02/03) —
  verified in Phase11 with four independent reviews; live activation deferred.

- [x] Existing investing preserved under explicit private portfolio ownership:
  original finances/no regrant, target-bound execution/retries, named financial
  surfaces/private History, zero/one/many identity and restricted verified-TLS
  recovery — Phase12, seven assigned requirements verified locally. Creation,
  descriptions/comparison are now validated in Phase13; public deletion remains Phase14.

- [x] Up to ten private named strategy portfolios, editable/clearable optional
  descriptions, one independent$10,000grant/baseline per genuinely new portfolio,
  My portfolio onboarding and permanent original creation replay — Phase13.
- [x] Independent active-book trading, same-asset positions/basis, historical
  dividends/corrections and active splits, explicit switching with isolated
  browser authority, receipts and cursors — Phase13.
- [x] Stable strategy overview with cash/value/return against original baselines,
  shared exact detail valuation and per-book incomplete semantics; bounded
  polling/capacity and exact current0020/retained0017cold recovery — Phase13,
  independently verified11/11requirements and both owner acceptance outcomes.

- [x] Delete any owned portfolio after named confirmation, including holdings or the last portfolio; keep retained financial records private — Phase14, owner UI/native200 accepted and independently verified.
- [x] Freeze deleted strategies at the committed closure boundary; prevent later financial effects while active siblings remain independent, with exact cold recovery/TLS/rollback evidence — Phase14.

- [x] Exact active/frozen multi-portfolio recovery, original-request replay, operator support/refusal contract and full lifecycle acceptance — Phase15, independently verified4/4outcomes and3/3requirements.

- [x] Regular-session simulated buys and sells with on-demand IEX quotes,
  reported-halt checks, and exact receipt replay. Phase 18 verified the
  isolated live AAPL round trip, crypto control, and affected recovery.
  [Phase 18 verification](phases/18-make-simulated-stock-trades-work/18-VERIFICATION.md)

- [x] Approved Markets workspace with stock-first discovery, selected-asset
  details, owned portfolio routing, and server-provided reopening countdowns
  (WS-01–WS-04). [Phase 22 verification](phases/22-adopt-the-market-workspace/22-VERIFICATION.md)

- [x] Approved trade, History and sign-in workspaces, filtered private
  ledger and exact hosted candidate verification (FLOW-01–FLOW-04).
  [Phase 25 verification](phases/25-finish-the-trading-flows-and-verify-the-integrated-app/25-VERIFICATION.md)

- [x] Qualify an affordable real U.S. Treasury and corporate bond using reviewed
  public sources and independently reproducible modeled prices (BOND-01 and
  BOND-02). [Phase 28 verification](phases/28-qualify-bond-sources-and-prices/28-VERIFICATION.md)

- [x] Discover qualified Treasury and corporate bonds, preview and settle
  simulated trades against the existing portfolio USD, and recover the same
  recorded receipt. Verified on the isolated 0030 candidate (BOND-03–11).
  [Phase 29 verification](phases/29-trade-bonds-in-existing-portfolios/29-VERIFICATION.md)

- [x] Qualify WorldSpotRate's free dated USD close for gold, silver and
  platinum, with exact troy-ounce pricing and independent replay (METAL-01/02).
  [Phase 32 verification](phases/32-qualify-precious-metal-sources-and-prices/32-VERIFICATION.md)

### Active

- [ ] Find gold, silver and platinum in Markets with verified USD prices and their timestamps.
- [ ] Buy and sell fractional troy ounces in an existing private USD portfolio.
- [ ] Reconcile metal holdings, valuation and trade receipts in Portfolio and History.
- [ ] Verify quotes, trading, renewal and recovery on the serving production release.

### Carried Work Across Milestones

Phase7's six owner acceptance items are closed as of2026-11-22: explicit owner
confirmation of prior manual checks and applicable product rights/access/retention/
limits supplements the preserved measurements and implementation proof. See
[DEFERRED.md](DEFERRED.md) for provenance. Historical archives remain unchanged.
The [live verification](quick/20261124-stock-activation/SUMMARY.md) isolated the
remaining production blocker. v1.4 owns the stock activation outcome under
the approved simulator rules. Preserve its [open closeout handoff](milestones/v1.4-OPEN-HANDOFF.md).

v1.6 deployed stock dividend posting in software v0.11.0. The live source
qualification and first actual credit remain open in Phases 26 and 27.
[Dividend handoff](milestones/v1.6-OPEN-HANDOFF.md)

v1.7 shipped as v0.12.0. Phase 31 Plan 09 still tracks the serving bond
round trips, reconciliation and renewal evidence. [Bond handoff](milestones/v1.7-OPEN-HANDOFF.md)

### Out of Scope

- Other metals and FX remain deferred. v1.8 covers gold, silver and platinum.
- Limit/stop orders: v2+. They need a background matcher. Market orders cover the core loop.
- Short selling, leverage, margin: not planned. Too complex for a learning tool aimed at beginners.
- Leaderboard and social features: deferred. Portfolios remain private to their owner.
- Resetting an existing portfolio or transferring cash between portfolios: outside v1.2. The owner approved independently funded new portfolios and deletion/recreation for strategy experiments; each portfolio still receives its own starting grant only once.
- Streaming tick-by-tick prices (websockets): not planned for v1. Prices about 1 minute old are enough and work on free data tiers.
- Real money, deposits, brokerage integration: never. This is a simulator.
- Full order-book execution and real order routing: excluded. Stock fills use eligible IEX bid/ask quotes; crypto retains its configured simulated spread.

## Context

- Motivation: most people learn investing by losing real money. This removes that risk. No hindsight or time travel: you decide today and find out over weeks and months.
- Users: the author plus friends. Small scale (tens of users), but it is public on the internet, so security still matters (see CLAUDE.md Security).
- Market data: free tiers only. The curated coin list keeps API calls within free rate limits. Prices are fetched by a single scheduled job and cached in Redis, with the latest price also persisted in Postgres, which is the source of truth.
- Crypto pricing: buy = mid × (1 + spread), sell = mid × (1 − spread), plus configured fee. Approved stock policy: simulated buy at eligible IEX ask, sell at bid; zero commission, zero added spread and no regulatory fees, with clear disclosure. Executed price and source timestamp remain recorded.
- The repo started with only `main`. Git-flow is mapped as `main` = production (the "master" role in CLAUDE.md) and `develop` = integration.
- The design system lives in `design-system/birja/MASTER.md`; existing Tailwind/shadcn components and Node 24 were established in Phase 1. Codex discovers maintained skills through `.agents/skills/`; shared project rules remain in CLAUDE.md.

## Current State

Phase 32 verified daily metal prices and Phase 33 verified fractional metal
trades in existing USD portfolios. Phase 34 verified valuations, daily
observations, private History and portfolio closure in the built `0033`
candidate. Phase 35 now owns the current-source recovery and production
verification. [Qualification](phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md) ·
[Phase 34 verification](phases/34-reconcile-metal-holdings-and-history/34-VERIFICATION.md)

Phases 22, 24 and 25 shipped in v0.9.0. PR #55
passed all six required jobs and the authenticated seven-stage recovery
on its exact GitHub checkout. Phase 23 qualified Coin Metrics Community
crypto price history and TradingView stock charts for the v0.9.1 hotfix.
[Phase 25 verification](phases/25-finish-the-trading-flows-and-verify-the-integrated-app/25-VERIFICATION.md) ·
[Phase 24 verification](phases/24-compare-portfolio-performance/24-VERIFICATION.md)

Production is verified online at main7d236e4/schema0023 (v0.6.2), with exact
post-rollout encrypted recovery, original-data preservation and refreshed
private custody export. All six release checks passed. Final develop back-merge
is pending. v1.2 audit/archive remains separate; live stock activation staysfalse.
The detailed phase/release paragraphs below retain historical checkpoints.


Local v1.2 implementation is complete:Phases12–15,72plans and28requirements. Phase15 independently passes4/4outcomes,12/12supporting truths and3/3requirements. Milestone audit is next; current progress is tracked in STATE.md.
Phase13delivers18plans/11requirements with owner UI/native200acceptance, full
security/critical coverage and uninterrupted7stage recovery at9527e35. The
feature branch remains local; this completion does not change production.

The v1.0 MVP milestone is shipped and archived (2026-11-10): all 7 phases,
69 plans and 31 requirements validated. Software release v0.4.0 is live at
https://birja.nist.one from main 46d24c8, schema 0008. This archive does not
publish or deploy a new software version.

The app delivers email OTP, $10,000 once, fifteen crypto prices, exact atomic
market buys/sells, mid-valued portfolio performance/allocation and stored seek
history. Required CI and independent milestone integration review pass; owner
confirmed both Gmail and Outlook full live flows.

Production uses distinct restricted verified-TLS DB roles, immutable recovery
and retained deployment tooling. Actual rollout passed 41 origin / 9 public
smoke checks and three exact encrypted B2 restores; originals were preserved.
One genuine nightly upload was observed and later rotated under the approved
one-copy policy; the retained post-rollout point was separately fully restored.
Daily backup freshness and certificate-expiry checking remain owner operations.

The owner explicitly accepted W01–W08 and four incomplete historical validation
records as follow-up debt, without claiming fixes. See
[milestone audit](milestones/v1.0-MILESTONE-AUDIT.md),
[integration audit](milestones/v1.0-INTEGRATION-AUDIT.md) and
[retrospective](RETROSPECTIVE.md). Historical accepted logout/protection caveats
remain recorded there. All v1 phase execution history is preserved in `milestones/v1.0-phases/`.

Phases8 and9 are locally complete. Phase9 delivers whole-share IEX ask/bid
simulated execution with zero stock fee, shared original USD cash, idempotent
original receipts and truthful mixed crypto/stock valuations. All15plans/30tasks
and nine assigned requirements pass local verification; owner accepted the ticket,
receipt and combined portfolio and confirmed actual native200%browser zoom on
2026-11-12. Full financial/browser/security/image/recovery/TLS/rollback proof is
recorded in09-LOCAL-PROOF. Distinct inline late reviews do not claim agent independence.

Phase7 live evidence and Phase8/live status/data activation remain deferred;
rights/access/quotas/latency are not established by synthetic tests. Production
remains v0.4.0/schema0008. Phase10 is locally complete:18plans/36tasks/13waves,
all4assigned requirements verified, all four independent review roles complete,
and both current UI/native200%owner outcomes passed. Final backend2557tests,
47critical modules100%statements/branches, frontend697 and browser49plus one
expected deployed-CSPskip pass, with five strict image scans0HIGH/CRITICAL.
Current0014 retained/current-service recovery and legacy0008 selected cutover/
old-app rollback remain distinct. Exact authority/CORE bytes were preserved;
actual review findings were fixed and affected gates independently rechecked.
See10-VERIFICATION/18-SUMMARY/VALIDATION. No software publication or deployment
occurred. Phase11 mixed-asset recovery/acceptance is locally complete:4plans/8tasks,
SAFE-02/03 verified3/3, independentcode0/0,security14/14,UI24/24. Exact samearchive
proof is qualified acrossfb926d8/22c44d6/a7f965f with unchanged retained/runtime
bytes; no fresh completeCIblock or hostedCIpass atfinalsource is claimed.
The approved OpenTelemetry1.45.2 patch passes all affected gates; finalbackend
2557/47critical100%,frontend697,browser49+existingCSPskip,PG24 andfive strict
scans0HIGH/CRITICAL pass. See11-VERIFICATION and11-03/04SUMMARY. Phase7live
acceptance remains unverified. The owner2026-11-14 accepted closure/archive of
v1.1 with those six requirement gaps. Software v0.5.0 was published after all six
PR #32 checks passed; main c2c7af1 has the exact tested candidate tree. The
approved develop back-merge and test-only main CI correction are merged after
six green jobs each; final main/develop trees match. No live activation or production change
has occurred. See the v1.1 release receipt and archived
v1.1ROADMAP/REQUIREMENTS/MILESTONE-AUDIT and integration audit.

<details>
<summary>Original v1.1 planning decisions, closed with accepted live gaps</summary>

## Closed Milestone: v1.1 US Stock Trading — accepted live gaps

**Goal:** Let users practise trading 20 curated US stocks alongside crypto,
using the same virtual USD balance and combined portfolio.

**Confirmed target features:**
- NYSE/Nasdaq common stocks; curated list of 20 for the first stock version.
- Whole-share market buy/sell orders; fractional stock orders are excluded.
- One shared USD cash balance, holdings valuation and stored history across assets.
- Regular US trading sessions only; refuse stock orders while closed, including
  holidays and early closes, while preserving crypto's independent availability.
- Stock prices target crypto-like recency (about one-minute refresh rather than
  fifteen-minute-delayed data). Actual source timestamps, permitted feed coverage,
  free-tier quota and user display rights must be researched before committing
  to an implementation/provider. User approved research first.

**Approved follow-up decisions (2026-11-10):**
- Alpaca IEX feed is selected conditionally on access/display permission. User
  accepts single-venue coverage and explicitly requires an IEX prices label.
  Show it on stock listings, previews and valuations; explain simulated execution.
- No stock commission, added percentage spread or regulatory fees. Buys use
  eligible ask, sells use bid; crypto fees/spread stay unchanged.
- Include cash dividends as shared-USD credits and separate History events.
  Regularly refresh structured announcements and known events for corrections;
  preserve revisions, calculate historical eligibility and pay each event once.
  Record post-payment corrections separately; hold uncertain/conflicting cases
  for review rather than guess. Owner accepted this monitoring approach.

**Additional confirmed choices:** automatically process ordinary cash dividends
and straightforward forward splits; suspend the affected stock and mark its
valuation unavailable for uncertain/unsupported events requiring reconciliation.
Virtual sale proceeds are immediately reusable, with real settlement restrictions
outside this milestone and the simplification disclosed.

**Requirements approved (2026-11-10):** all 26 requirements, including gross
ordinary USD dividends without tax/reinvestment, source quote age below 120
seconds, midpoint valuation and holding uncertain or unaffordable negative
corrections for review. Proposed roadmap creation is authorized; approval of
its phase structure remains the next checkpoint. Proposed freshness matches crypto's source
age <120 seconds with about 60-second collection; quotes carry source-event
rather than fetch time. Provider rights, quote/status and dividend-event access
remain activation gates, not assumed satisfied by selecting IEX. No paid plan,
provider contact, signup or deployment is authorized.

**Scope confirmation:** Owner approved the above feature summary, whole-share
approach and milestone v1.1 name on 2026-11-10. Start roadmap numbering at Phase 7.
Research then requirements and roadmap approval precede implementation. Existing
v1 advisory debt remains separately recorded, not added to this scope by default.

</details>

## Closed Milestone: v1.2 Multiple Strategy Portfolios

The milestone audit passed all 28 requirements on 2026-11-23. Software
v0.6.2 is deployed at main `7d236e4` and the back-merge is complete.
See the [audit](milestones/v1.2-MILESTONE-AUDIT.md) and
[production receipt](releases/0.6.2/PRODUCTION.md). The work below records
the original approved scope and its implementation evidence.

**Goal:** Let users try independent investing strategies with separately funded,
private portfolios while preserving existing accounts and financial records.

**Confirmed target features (2026-11-14):**
- Up to ten active named portfolios per user, each granted $10,000 virtual cash once; users can add, view, edit or clear an optional plain-text description, including leaving it empty.
- Crypto and stock capabilities within each portfolio, retaining all existing stock activation prerequisites.
- Independent cash, holdings, trading, History and performance; an overview shows cash, total value and return.
- Open a chosen portfolio to trade; delete any owned portfolio after confirmation, including holdings or the last portfolio.
- Deletion ends the experiment: freeze its cash, holdings and financial history at the committed closure boundary; stop future dividends/splits/corrections, without fabricated liquidation or cash transfers. Retained records remain outside normal screens; zero active portfolios has a create action.
- Existing cash/holdings/history migrate into the user's first portfolio without another grant or reset.

**Research:** Completed in [research/v1.2/SUMMARY.md](research/v1.2/SUMMARY.md); no new dependencies recommended. The owner explicitly confirmed freeze at deletion after research surfaced its accounting consequences.

**Requirements:** 28 requirements approved on 2026-11-14, including the owner's
optional-description amendment (PMGT-06, Phase 13), rename,
unique case-insensitive active names, initial “My portfolio” onboarding, and
freeze-at-deletion treatment of unpaid/future effects.

**Progress:** Phases12–15 are verified complete locally (31+18+19+4plans,
28of28requirements). Phase13 independent verification passes all5roadmap criteria,
45plan truths and11assigned requirements with no blocker or pending human item.
Final9527e35 qualification passes3343backend tests,61critical modules100%,
1194frontend tests,79browser passes/one retained skip, five image policies and
uninterrupted7stage source-bound recovery. Security58/58closed and owner UI/native200
outcomes pass. Phase14 completes19/19plans,5/5outcomes and7/7requirements;
both actual owner UI/native200 results passed2026-11-22. Under the recorded
proportionate-verification amendments, unchanged-input results,28security
components and6actual recovery components pass; failed whole commands remain
failed and full CI before merge remains required. Phase15 passes all four
outcomes and three requirements:actual new encrypted restore/original retries
with unchanged financial state, five strict image scans and source-bound
inherited migration/concurrency/browser/TLS/owner evidence. All implementation
requirements are complete. The audit and archive are linked above.
Phase 7 owner acceptance is closed and live stock activation remains gated.
Issue35 remains the unchanged owner-accepted risk through2026-12-17UTC; final
zero accepted scanner findings are not a dependency remediation claim. The later deployment is recorded above.
No historical performance chart is included.

**Funding policy change:** The owner explicitly replaces the single-portfolio
funding limit with independent per-portfolio starting grants. Creating a new
strategy after deletion is allowed. No existing portfolio is reset, and virtual
funds are isolated rather than transferable across portfolios.

## Previous Milestone: v1.3 Birja Interface Redesign

**Goal:** Deliver the approved low-clutter design over the existing trading simulator and qualify the result with the real app stack.

- Keep the approved Birja branding, Inter and warm light theme. Place Markets, Portfolios, History and the door control on one row.
- Use a focused Markets view, clickable portfolio cards, a compact portfolio workspace, expandable History cards and restrained trade and sign-in layouts.
- Reuse the current authenticated APIs and financial rules. Fix any frontend or backend integration defects found in the approved flows.
- Verify with code review, automated unit and integration suites, real-browser tests on an isolated stack, and owner review of the integrated interface.

The owner approved the scope, requirements and two-phase roadmap on 2026-11-23.
Phases 16 and 17 are verified, and the interface is deployed in the `07d3aa5`
production baseline. See the [verified requirements snapshot](milestones/v1.3-REQUIREMENTS.md),
[roadmap snapshot](milestones/v1.3-ROADMAP.md) and [audit](v1.3-MILESTONE-AUDIT.md).

## Previous Milestone: v1.4 Searchable Stock Trading

**Goal:** A user can find any supported NYSE or Nasdaq common stock and
complete a simulated buy and sell using current market data.

On 2026-11-24 the owner approved active common-stock discovery by company name
or ticker and a simulator rule based on on-demand IEX prices and recent exchange
halt reports. Regular market hours, eligible quotes under 120 seconds old,
whole shares, zero stock commission and the independent portfolio ledger still
apply. Newly announced halts can take a minute or more to appear. Keep the
last permitted, timestamped price visible while closed and show the user's
local opening countdown.

Phase 18 verified live Alpaca IEX pricing and exchange-reported halts for the
original 20-stock scope. Coverage, quotas, permitted use and retention for
the broader universe are part of the remaining stock discovery and activation
work. [Research](research/v1.4/SUMMARY.md)

## Previous Milestone: v1.5 Market Charts and Workspace Redesign

**Goal:** Bring the approved prototype into Birja and let users see actual
market price history and how each strategy changes in value over time.

- Keep the existing Birja branding, typography, and compact navigation.
  Use the approved split Markets layout with search, selected quote and chart.
- Show real stock and crypto history in 1D, 1W and 1M ranges. Capture daily
  portfolio values from rollout for each strategy's sparkline.
- Bring the portfolio cards, selected portfolio, trade, History and sign-in
  flows into the approved layout using the authenticated application.
- Preserve current money, portfolio, calendar and order behavior. Verify the
  integrated experience and the new snapshot data with existing release checks.

The owner approved the design and requested this milestone on 2026-11-26.
[Design reference](ui-reviews/v1.5/README.md) · [Research](research/v1.5/SUMMARY.md) ·
[Requirements](milestones/v1.5-REQUIREMENTS.md) · [Roadmap](milestones/v1.5-ROADMAP.md) ·
[Final planning state](milestones/v1.5-STATE.md)

## Previous Milestone: v1.6 Live Stock Dividends — live acceptance open

**Goal** — Receive ordinary gross USD stock dividends in eligible virtual
portfolios and see the matching entries in History on the deployed simulator.

- Use the Phase 8–10 event, entitlement, accounting and History paths for
  featured stocks and supported US catalog listings. Verify the source
  against the current private-production scope and measure its coverage.
- Credit payments whose verified payable dates fall on or after the
  confirmed New York launch date. Reconstruct entitlement from recorded
  ownership at the verified cutoff, including purchases before launch.
- Preserve the original payment and append linked verified adjustments.
  Keep ambiguous events and unaffordable debits pending reconciliation.
- Verify the real data path in production and exact cash and History on an
  isolated PostgreSQL stack. Observe the first real eligible production
  credit separately if no qualifying position has a due payment at launch.

The owner selected the forward-only payable-date policy on 2026-12-04.
Production v0.10.0 (`ad67c34`) had the action scheduler enabled in the
read-only check that day. Its corporate-action and reference admissions
expired on 2026-12-01 at 22:30 CET. Both featured and catalog action
coverage were stale, and payment and entitlement counts were zero.
The first scheduled renewal had exited with an error. Requalification and
ongoing renewal are therefore part of this milestone.

## Previous Milestone: v1.7 U.S. Bond Trading

**Goal** — Buy and sell selected U.S. Treasury and corporate bonds in
Birja, then see their value, coupons and redemption in the same private
USD strategy portfolio.

- Start with nominal USD instruments that have a fixed coupon and verified
  issue terms. Establish a supported catalog of Treasury issues and reviewed
  corporate issues from usable free sources.
- Execute simulated purchases and sales using the selected portfolio's
  existing cash. Disclose the source and date of an issue-level price or
  label a price calculated from market yields. Make the total including
  accrued interest visible in the order preview.
- Track bond holdings and value in the existing Portfolio and record fills,
  coupon credits and principal repayment in private History.
- Verify pricing feasibility on public source samples first. Verify both
  categories end to end using release CI, recovery rehearsal and the
  actual production configuration.

The owner confirmed both bond categories and accepted calculated prices
with clear source and date labels on 2026-12-06. Numbering starts at Phase
28. [Dividend handoff](milestones/v1.6-OPEN-HANDOFF.md)

Phase 28 completed the source and pricing checks for Treasury `91282CRQ6`
and Northern Trust `US665859AY02`. Phase 29 verified simulated buy and sell
orders in existing portfolios on an isolated candidate. Phase 30 verified
coupon and maturity credits, bond portfolio and daily values, and private
History on the isolated 0031 candidate. Phase 31 owns encrypted recovery,
release CI and production acceptance.
[Phase 28 qualification](phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md) ·
[Phase 30 verification](phases/30-settle-coupons-and-redemption/30-VERIFICATION.md)

## Current Milestone: v1.8 Precious Metals Trading

**Goal** — Buy and sell virtual gold, silver and platinum in an existing
USD strategy portfolio and reconcile holdings and fills after a release.

- List gold (XAU), silver (XAG) and platinum (XPT) in Markets and quote
  them in USD per troy ounce.
- Use a free source with verified usage terms. Prefer intraday prices with
  delay around 15 minutes or less. The owner accepts explicitly identified
  daily prices for simulated orders if suitable intraday coverage is unavailable.
- Allow fractional troy-ounce buy and sell orders from the currently selected
  portfolio. Show positions and trades in the existing Portfolio and History.
- Verify collection, deployment configuration and a simulated buy and sell
  for each metal on the serving release. Begin at Phase 32.

## Constraints

- **Tech stack**: FastAPI/Python 3.14, async SQLAlchemy 2.0 + asyncpg, Alembic, Postgres, Redis, React + Vite + TS, Tailwind + shadcn/ui, TanStack Query, Docker Compose. Defined in CLAUDE.md. Components are added when a step first needs them.
- **Budget**: free market-data tiers only. Resend free tier for email. A small VPS for hosting.
- **Money correctness**: `Decimal` / `NUMERIC(20,8)`, explicit `ROUND_HALF_EVEN` at trade execution, money sent as JSON strings, trades in one DB transaction with row locks.
- **Security**: email OTP stored as an HMAC in Redis, JWT access + rotating refresh token in HttpOnly cookies, CSRF double-submit, rate limits. Per CLAUDE.md.
- **Process**: MVP-first. Each phase leaves the app runnable. Tests ship with features; 80% coverage, and 100% on money, trade execution, login and authorization.
- **Verification effort**: Owner requested a better balance of delivery speed and security on 2026-11-21, applying now and to future milestones. Use targeted checks after small fixes, reuse valid unchanged-component evidence, and defer nonblocking hardening. Reserve broad reruns for affected integration or release checkpoints; retain financial/authentication/data safeguards and required CI. Shared details live in CLAUDE.md, Test culture.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Independently funded, deletable strategy portfolios | Owner wants users to try separate strategies; up to ten active, $10,000 each, zero active allowed | Approved v1.2 scope, 2026-11-14 |
| Carry Phase 7 live requirements separately | Preserve unmet outcomes without blocking unrelated local work or enabling stocks | Deferred/unverified, see DEFERRED.md |
| Close v1.1 with six accepted live gaps | Owner requested release/finish anyway; keep truthful history and gated admissions | Accepted deferred, 2026-11-14 |
| Crypto only in v1 | 24/7 market, free near-real-time APIs, fractional quantities; proves the core loop with one data source | ✓ Good — prices and trading shipped in Phases 3/4 |
| Prices refreshed about every 1 min by one scheduled job, not streamed | Fits free tiers; much less infra; "as of" time shown | ✓ Good — Phase 3 live scheduler verified |
| Market orders only | Delivers the core value without a background order matcher | ✓ Good — Phase 4 buy/sell flow verified |
| Fixed % simulated spread + fixed % fee | Free APIs give no bid/ask; still teaches that trading costs money | ✓ Good — Phase 4: 0.25% each, $0.01 minimum fee, sell fee capped at notional |
| $10k start, no reset | Mistakes stay, like real investing | ✓ Good — Phase 2 account invariants verified |
| Curated ~10–20 coins | Keeps API calls within free rate limits | ✓ Good — 15 coins live in Phase 3 |
| Resend for one-time-code email | Free tier, simple API | ✓ Good — real delivery approved in Phases 2.1/4 |
| v1 done = deployed for friends | Real use by real people is the validation | ✓ Verified in Phase 6: Gmail/Outlook flows and backup recovery |
| `main` acts as master; `develop` created from it | Repo started with `main`; avoids renaming the default branch | ✓ Good — release/hotfix PR and back-merge flow verified |
| Kraken public Ticker as the price source | No key, one batched call, real bid/ask; CoinGecko's free 10k calls/month can't sustain a 60s poll | ✓ Good — Phase 3 live data verified |
| Holdings valued at mid price | Simple; a fresh buy shows the cost of spread + fee, which teaches that trading costs money | ✓ Good — Phase 5 valuation, exact performance and browser flow verified |
| One simple scheduler-loop container for prices; OTP email via FastAPI BackgroundTasks | Fewest dependencies; Celery has no declared Python 3.14 support; a lost email just means re-requesting | ✓ Good — Phases 2/3 verified |
| "$ amount" on buys = total cash spent including fee | Cash drops by exactly what the user typed | ✓ Good — Phase 4 exact-cent API, math and e2e assertions |
| Trade only at price age <120 seconds; compare preview/current mid | Reuses the Live threshold and requires renewed confirmation if price moves | ✓ Good — Phase 4; v0.3.1 checks freshness after DB waits |
| Account row lock before holding lock; user-scoped idempotency key | One transaction prevents overspend and duplicate fills | ✓ Good — Phase 4 real-Postgres concurrency verified |
| Maintain holding cost basis during trade execution | Phase 5 can compute average cost including fees without reconstructing history | ✓ Good — Phase 4 updates basis atomically; valuation UI remains Phase 5 |
| Repo made public so branch protection can require `ci-pass` on `develop` and `main` (D-01) | Free real merge blocking. The private plan returned 403 for protection. A git-history secret scan came back clean before the switch | ✓ Good (2026-10-26: protection verified, strict, enforce_admins off) |
| No `ORJSONResponse`/`orjson` (D-02) | Deprecated in FastAPI. Pydantic already serializes `response_model` output | ✓ Good |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd:complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-12-10 after Phase 32 verification.*
