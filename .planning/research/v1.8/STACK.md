# Stack research for Birja v1.8

**Researched 2026-12-10.** Confidence is high for the checked documentation and
the point-in-time response shapes. Feed continuity, permitted use for Birja's
complete receipt lifecycle, and access from the deployment target remain
qualification work.

## Recommended approach

Qualify Standard Bullion's bundled dealer quote feed first. It returned live
bid and ask quotes for gold, silver and platinum without a key. Each price can
support a simulated fill on the corresponding side if the source passes the
freshness and usage checks. Its daily close is a candidate for the approved
fallback with its own observation date and price basis. This is indicative
dealer pricing, distinct from the ICE-administered LBMA benchmark and from a
futures settlement. [Standard Bullion market data](https://standardbullion.com/market-data) ·
[ICE precious metals benchmarks](https://www.ice.com/iba/lbma-precious-metals)

Qualify goldprice.dev as the delayed spot alternative. Its current Free tier
includes **XPT** alongside XAU and XAG. The official changelog supersedes
earlier documentation that omitted platinum. The feed supplies a single
spot reference per metal. Model the buy and sell rule explicitly for any
single-price source and retain the price basis in the receipt. A change
between dealer quote, delayed spot and daily reference changes that basis and
requires a new preview. [November 26 coverage update](https://goldprice.dev/changelog/2026-11-26-live-futures-platinum-palladium-and-shanghai-gold-on-every-p) ·
[Latest prices API](https://goldprice.dev/docs/endpoints/prices)

## Free source comparison

| Source | Coverage and capacity | Qualification questions |
| --- | --- | --- |
| Standard Bullion | One unauthenticated JSON call for all three required USD/troy-ounce metals and their bid and ask. The docs publish 120 requests/min per IP on the anonymous lane. The latest response is cached for 15 seconds. The 15-minute interval refers to historical sampling, not the advertised latest-feed delay. | Confirm what the bundle `updated` timestamp attests, per-metal update behavior, interruptions and session edges. Terms allow attributed use and disallow bulk feed redistribution. The published market-data terms do not explicitly address durable receipt and offsite backup retention. [API guide](https://standardbullion.com/gold-price-api) · [Market-data terms](https://standardbullion.com/market-data) |
| goldprice.dev | One `/v1/prices` response can include every required metal. Keyless limits are 10/min and 100/hr per IP. The free key is 10/min and 5,000/month. Prices carry a documented 15-minute delay and daily bars are available for the latest 30 days. | Free permits product display with visible credit near prices and storage for the app or own records. The terms disclaim upstream licensing and restrict passing through raw/derived feeds. Check upstream restrictions and whether a private executed-price receipt with encrypted offsite copies can be retained after account termination. Check source timestamps and the `is_stale` flag. [Free limits](https://goldprice.dev/free-plan-limits) · [Bars reference](https://goldprice.dev/docs/historical) · [Terms v0.8.1](https://goldprice.dev/terms) |
| gold-api.com | Separate keyless spot call per metal. The documentation lists all three, USD per troy ounce, and a 30-second update cadence. | This host received HTTP 200 on all three but `updatedAt` was over five hours old. Treat it as unqualified until repeat in-session sampling shows acceptable age. The terms permit applications broadly without explicit durable receipt/backup language. [FAQ](https://gold-api.com/faqs) · [Terms](https://gold-api.com/terms) |
| Metals.Dev | Free plan advertises 100 requests/month at up to 60-second source delay. The latest endpoint supplies bundled single spot prices. Bid/ask requests use one request per metal. | Potential spare or daily source. A 15-minute hosted refresh is incompatible with 100/month. Terms allow website and app publication under an active subscription. Confirm account-plan scope, durable data and term-end treatment. [Pricing](https://metals.dev/pricing) · [API docs](https://metals.dev/docs) · [Terms](https://metals.dev/policy/terms) |
| MetalAPI | One daily snapshot can include all three USD prices. Free offers 30 requests/month and daily updates. | A daily poll on every calendar day can exceed the quota in a 31-day month before retries. Establish the exact qualifying publication schedule and a budget with retry headroom. Terms permit own-app display and derived values, but end the data licence with the account. [Pricing](https://metalapi.com/pricing) · [API docs](https://metalapi.com/docs) · [Terms](https://metalapi.com/terms) |
| MetalCharts | Free offers 200 weight/month, 10 weight/min and 30 days at daily historical resolution. The API docs put streaming on Pro. | Current/reference use under tight cache or daily policy. The Free plan includes attributed display and reasonable caching. Upstream terms flow through and durable recovery should be qualified separately. [API reference](https://metalcharts.org/metals-api/docs) · [API terms](https://metalcharts.org/api-terms) |
| World Bank Pink Sheet | Publishes monthly USD/troy-ounce values for all three. | Useful historical context after checking the series-specific terms. Monthly averages exceed the approved daily fallback interval for simulated orders. [Commodity markets](https://www.worldbank.org/en/research/commodity-markets) · [Current dataset](https://datacatalog.worldbank.org/search/dataset/0038238/commodity-prices-history-and-projections) |

### Bounded public observation

At about 12:39 UTC on December 10, 2026, five credential-free HTTPS GETs
with a five-second timeout and 64 KiB limit returned HTTP 200. Only metadata
was recorded. The [Standard Bullion JSON](https://standardbullion.com/spot-prices.json)
had `source`, `unit`, `updated` and `metals`. It identified USD per troy
ounce. XAU, XAG and XPT each had `bid` and `ask` but no per-metal timestamp or
stale flag. The top-level `updated` was four seconds old.

The [goldprice.dev batch](https://api.goldprice.dev/v1/prices) had USD and
`troy_ounce` for each required spot row, with `computed_at`, `is_stale` and a
response-level `delayed_minutes: 15`. All three rows were 909 seconds old at
read time and carried `is_stale: false`. Its 15-minute figure is nominal
source delay. Provider refresh and Birja cache age can add to the observed
age. A rigid 900-second receipt-age ceiling would already refuse that
healthy sample. Keep the approved freshness tolerance explicit and test both
sides of its admission boundary.

The gold-api.com [spot endpoint](https://gold-api.com/docs) returned symbol,
currency, price and `updatedAt` in each of the three calls. Reported ages
were 20,518–20,523 seconds. A successful response proves reachability and
shape; repeated source-observation checks across open, closed and reopening
windows establish eligibility. These are research-host observations and do
not establish access from the release target.

## Existing technology

| Technology | Locked version | Use |
| --- | --- | --- |
| Python and HTTPX | 3.14 and 0.28.1 | One bounded async REST collector in the existing scheduler. Centralize fetching and use the cache across Markets, Portfolio, quote previews and orders. |
| Python Decimal and Pydantic | Standard library and 2.14.1 | Decode decimals without an intermediate binary float. Validate exactly the supported symbols, USD/troy ounce, observation time, quote type and values, including `0 < bid <= ask` when provided. |
| SQLAlchemy, asyncpg and Alembic | 2.0.55, 0.32.0 and 1.20.1 | Reuse the owned-portfolio transaction and PostgreSQL exact-decimal storage. Keep the provenance needed to reproduce an executed fill. |
| Redis and RESpx | 8.1.0 and 0.23.1 | Coordinate bounded refresh and cache behavior. Keep the repeatable CI suite on mocked transport and exercise real-source qualifications as explicit preflight and acceptance checks. |

The current Python stack is sufficient. Keep collection in the scheduler
and let API workers consume persisted checked data. Use one bundled call
every 15 minutes as a quota example, not an execution freshness policy.
That schedule costs 2,976 calls in 31 days; a 10-minute schedule costs
4,464 calls, leaving 536 of a 5,000-call plan for retries and diagnostics.
Measure the effective age of the received quote before choosing collection
cadence and reserve shared quota for controlled rereads. Project requirements
already prescribe exact-decimal accounting and a single periodic runner.
[Backend lockfile](../../../backend/uv.lock) · [Project rules](../../../CLAUDE.md)

## Phase 32 source qualification

1. Record the exact endpoint, free tier, terms version, upstream basis, attribution and private audience scope. Qualify collecting and displaying prices, calculating virtual executions, retaining the minimum fill facts and restores of encrypted backups. Treat access, display, transient caching and durable use as separate permissions. Archive terms evidence without provider payloads or credentials.
2. Test XAU, XAG and XPT together from the deployment environment. Verify cadence, timestamp meaning, timezone, stale flags, source interruptions, weekend/reopen behavior and available quota. An HTTP timestamp or poll time has a different meaning from the actual observation time. For a shared timestamp, establish that it covers each metal.
3. Give any qualified intraday and daily lanes independent freshness rules. Select only finalized, appropriately dated daily values when a daily source is active. Define publication grace and reject gaps beyond the next expected publication plus that grace. Expose price type, observation time and required credit wherever the affected price appears.
4. Persist the smallest permitted source facts needed for an immutable receipt, such as provenance, observation time, exact used price, side, quantity and calculated USD total. Normalize responses behind Birja's owned portfolio features. A raw feed archive, download or passthrough API falls outside this scope.
5. In CI prove behavior for accepted quotes, stale or incomplete responses, provider refusal, source change between preview and confirmation, exact settlement and restore. Before rollout and on the deployed target, separately measure actual reachability, configuration and source age. Track expiring terms reviews and renewal failure before they can interrupt a qualified feed.
