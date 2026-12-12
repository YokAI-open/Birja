---
phase: 33-trade-precious-metals-in-existing-portfolios
verified: 2026-12-10T19:29:00Z
status: passed
score: 9/9 must-haves verified
overrides_applied: 0
tested_source: 05df1ca318834c0a4b3cb0244eb0cf9c2d48fb94
deferred:
  - truth: Complete metal valuations, allocation, returns and private History
    addressed_in: Phase 34
    evidence: METAL-11 through METAL-13
  - truth: Hosted successor recovery, production source preflight and six serving-release fills
    addressed_in: Phase 35
    evidence: METAL-14 through METAL-17
---

# Phase 33 verification

Users can find gold, silver and platinum and complete fractional purchases
and sales with exact receipts in their selected active USD portfolios. The
checks ran on a compiled application with disposable PostgreSQL and Redis,
restricted roles and controlled price transport. [Roadmap](../../ROADMAP.md#phase-33-trade-precious-metals-in-existing-portfolios)

## Observable truths

| # | Behavior | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Markets shows all three metals and the exact permitted USD-per-troy-ounce close, original UTC date, daily basis, availability and attribution. | Verified | The latest admitted `MetalObservation` and source review determine private roster and detail responses. The Metals view selects the newest permission evidence and links WorldSpotRate and CC BY 4.0. [Market projection](../../../backend/app/services/metal_markets.py) · [Markets view](../../../frontend/src/pages/MarketsPage.tsx) |
| 2 | Shared collection has a bounded, durable UTC request budget and preserves original deadlines across restarts. | Verified | The existing scheduler admits the `0032` consumer and reserves `(utc_day, slot)` in PostgreSQL before a single bounded request. The 00:15 and 03:55 slots share one 2 MiB response limit and five-second outer budget. Publication stores per-symbol advancement or refusal and reports expiry and byte-limit warnings. The ordinary scheduler published three marks after one controlled GET. [Scheduler](../../../backend/app/tasks/metal_scheduler.py) · [Transport](../../../backend/app/services/metal_daily.py) |
| 3 | The chosen portfolio previews and settles exact buys and sells in increments of 0.001 troy ounce with a single approved price, zero fees or spread, and immediate USD proceeds. | Verified | The routed ticket uses private context and preview data for price, basis, amount, balance and signed USD. Exact `Decimal` calculations round at the cents boundary using half-even. Six browser fills at 0.001 ounces reduced $10,000.00 to $9,994.73 and returned it to $10,000.00 after sales. [Trade ticket](../../../frontend/src/pages/MetalTradePage.tsx) · [Trade calculation](../../../backend/app/services/metal_trade_math.py) |
| 4 | Confirmation rechecks current eligible price and immutable scope after the shared ledger lock. Stale, changed, invalid, unaffordable or unauthorized requests leave the ledger unchanged. | Verified | A new order locks the shared active owned account and the selected symbol, rereads the market and holding, verifies the exact signed preview, and checks expiry again before commit. The tests cover shared cash contention across asset classes, exact rounding and owner isolation. A changed price in Chromium required another preview and a separate confirmation. [Settlement](../../../backend/app/services/metal_trading.py) · [Ledger tests](../../../backend/tests/test_metal_trading.py) |
| 5 | Repeating the same authorized order returns the immutable receipt and cannot book a seventh fill. | Verified | The replay checks the original portfolio, metal, side, quantity and confirmation digest. The receipt reads retained trade, facts and admitted observation rows. Chromium recovered a withheld response and replayed the same receipt after price expiry. The independent database receipt shows six distinct fills, zero remaining ounces and basis, and zero writes to the other strategy. [Receipt API](../../../backend/app/api/v2/metal_trades.py) · [Browser journey](../../../frontend/e2e/metal-trades.spec.ts) |
| 6 | Fresh and populated databases accept exact `0032` authority, and supported stock, dividend, crypto and bond behavior survives the upgrade. | Verified | The migration pins its companion SQL. The migrator enrolls the fixed roster in a checked post-DDL transaction. The schema guard checks the finite revision contract and grants. Fresh and populated Docker runs used the checked roles. Prior finance and authority tests ran in the backend inventory. [Migration](../../../backend/alembic/versions/0032_metal_trading.py) · [Schema guard](../../../backend/app/db/schema_contract.py) · [Successor tests](../../../backend/tests/test_metal_successor.py) |
| 7 | A positive metal holding keeps its portfolio reachable with known cash and an incomplete total pending priced valuation. | Verified | Portfolio projection marks the metal as unpriced and retains exact quantity and basis, and the existing completeness calculation handles the missing mark. Portfolio and daily capture tests exercise the owning scope. [Portfolio service](../../../backend/app/services/portfolio.py) · [Compatibility tests](../../../backend/tests/test_metal_portfolio_compatibility.py) |
| 8 | Historical `0029` and `0031` recovery lanes remain authenticated and separate from current `0032` diagnostics. | Verified | Bond recovery imports the checked retained source fixture from dividend recovery. The contract test exercises both explicit predecessor and current dev diagnostics. [Retained source](../../../backend/tests/test_dividend_launch_recovery.py) · [Bond recovery](../../../backend/tests/test_bond_payment_schema.py) · [Diagnostic contract](../../../deploy/tests/test-portfolio-validation-contracts.py) |
| 9 | The normal browser CI invocation includes the Metals journeys in the prior asset suite and retains the coverage gates. | Verified | The CI step calls the default runner, whose `all` selector includes the metal spec on its compiled stack. An independent browser-runner contract rerun passed all 15 cases. The full backend coverage data reports 92.76% overall and 100% across the 73-entry critical allowlist. [CI workflow](../../../.github/workflows/ci.yml) · [Runner](../../../deploy/tests/run-stock-browser.py) |

## Artifacts, wiring and data flow

The SDK found all 23 declared artifacts. I checked the 14 declared links
against their imports, shared symbols, route paths and PostgreSQL foreign
keys. The SDK's literal-path matching recognized two links. The other links
use imported modules, schema names or the router path.

| Flow | Evidence |
| --- | --- |
| Migration to roster and constraints | `portfolio_migrate` invokes `enroll_metal_roster`. The SQL constraints reference the shared trade identity and exact observation. Deferred checks enforce signed cents, amount, fee and scope. [Migrator](../../../backend/app/db/portfolio_migrate.py) · [Migration SQL](../../../backend/alembic/sql/0032_metal_trading.sql) |
| Collector to market result | The dedicated scheduler calls the daily client and writes admitted rows with unchanged authored dates. The private market route selects those rows with current and original review authority. The fixture invokes the normal scheduler entry point with controlled transport. [Startup](../../../backend/app/tasks/scheduler.py) · [Market API](../../../backend/app/api/v2/metals.py) · [Price fixture](../../../frontend/e2e/metal-price-fixture.py) |
| Markets to private ticket, execution and receipt | The selected instrument and portfolio form the registered route. The hook passes owned context, preview, confirm and receipt requests to the typed client. The private backend consumes the same market state and shared idempotency service. The view renders that data and retains the original portfolio on recovery. [Routes](../../../frontend/src/App.tsx) · [Client](../../../frontend/src/api/metals.ts) · [Trade hook](../../../frontend/src/hooks/useMetalTrade.ts) |
| Existing portfolio and History support | Current-head capability checks feed portfolio valuation completeness and the earlier History pagination ranks. The retained recovery helper verifies historical tooling separately. [Portfolio math](../../../backend/app/services/portfolio_math.py) · [Event History](../../../backend/app/services/event_history.py) |

## Requirements and decision coverage

| Requirement | Plans | Verified behavior |
| --- | --- | --- |
| METAL-03 | 02, 04, 05, 06 | Three permitted daily market prices, exact UTC author date and attribution, visible availability and blocked order reasons. D-01, D-02, D-07. |
| METAL-04 | 01, 02, 04, 06, 07 | One bounded transport, durable UTC reservations and exact source review and deadlines. D-03. |
| METAL-05 | 03, 05, 06 | Owned active-portfolio ticket previews an exact fractional buy and sell, unit price, pricing mode, available balance and signed cash. D-04, D-07. |
| METAL-06 | 03, 05, 06 | Both sides use the same qualified daily reference. The settled fee and added spread are zero, with immediate USD credit on sale. D-02, D-04. |
| METAL-07 | 02, 03, 05, 06 | Post-lock identity and eligibility check, expiry refusal and fresh explicit confirmation after change. D-05. |
| METAL-08 | 01, 03, 04, 06, 07 | Shared USD funds, atomic scoped holdings and cash, rejection without writes and honest interim completeness. D-04, D-08. |
| METAL-09 | 01, 03, 05, 06, 07 | Same authorized intent replays the original fill. Changed intent and portfolio cannot reuse its key. D-05, D-06. |
| METAL-10 | 01, 03, 05, 06 | Exact original receipt survives source replacement and expiry. D-06. |

## Independent checks

| Check | Result |
| --- | --- |
| `vitest run src/api/metals.test.ts src/hooks/useMetalTrade.test.tsx` | 15 passed in 2.82 seconds. |
| `python3 deploy/tests/test-portfolio-browser-contracts.py` | 15 passed in 1.54 seconds. |
| Phase 32 offline qualified replay at its recorded UTC clock | Output SHA-256 `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869` matches the qualification receipt. |
| Re-read the combined `coverage` dataset using the exact CI allowlist | 92.76% aggregate and 100.00% across 73 critical entries. The retained execution receipt accounts for all 4,800 backend cases and 34 targeted reruns of affected cases. |
| Reconcile the built PostgreSQL artifact | Final receipt SHA-256 `956fdbe5432b7ae98f387b94f6bc480ad7b2b9dbb38ccd2dfddea9232d1c1d03`. Independently computed each half-even cent movement from `Decimal` price and quantity and verified the cash chain and six distinct fills. Cash returned to $10,000.00 with zero holdings, and the second strategy stayed untouched. |
| Inspect the actual Chromium native 200% preview | At browser zoom factor 2, the 1280px desktop layout had a 640px viewport and 640px content width. The screenshot showed readable quantities and cash, a visible focus outline and a fully rendered Confirm buy button. The browser test also checked the 375px layout and keyboard access. |

The final unfiltered default browser command exited successfully on the exact
code revision. It ran all 119 cases across 17 specs, with 118 passes and one
expected skip for production-only CSP. All 450 recorded source SHA-256 values
matched the candidate. Settlement and native zoom evidence came from this run.
[Candidate receipts](33-CANDIDATE.md) · [Code review](33-REVIEW.md)

## Findings and follow-through

No goal blockers or unresolved review findings. The phase evidence includes
visual inspection of native zoom and an automated keyboard and geometry
check. Phase 34 handles priced holdings and History. Phase 35 handles the
current-source hosted ops job, production transport, recovery and release
verification.
