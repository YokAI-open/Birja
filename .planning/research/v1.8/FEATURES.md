# Feature research — Precious Metals Trading

**Researched** 2026-12-10

**Confidence** High for scope, units and Birja integration. Medium for market
availability and publisher capabilities pending Phase 32 source qualification.

## Features required at launch

| Feature | User outcome | Complexity | Product rule |
| --- | --- | --- | --- |
| Metal discovery | Find Gold (XAU), Silver (XAG) and Platinum (XPT) in Markets and open a trade ticket for each | Low | List all three in the existing Markets layout. Show a USD price per troy ounce, observation time, price mode and attribution where the source requires it. |
| Clear trading availability | Understand whether a trade can be previewed, including after a missed update | Medium | Use each qualified feed’s observation time and publication policy. Keep a last permitted dated price visible when orders pause. Give the relevant reason and show a reopening time only when a verified source schedule provides one. |
| Fractional spot simulation | Buy or sell fractions of a troy ounce using the selected portfolio’s existing virtual USD | Medium | Preview quantity, unit price, any applicable spread and exact USD debit or credit. Make proceeds available immediately. Confirm a fresh preview if the price, price mode, eligibility or portfolio target changes. |
| One immutable receipt | See the confirmed amount, price and resulting portfolio cash and quantity, even after retrying | High | Serialize cash with the other asset classes and record the holding and receipt atomically. Replaying a confirmed order returns the same receipt and does not change cash or ounces again. |
| Holdings and trade history | See metals with quantity, cost, value and return alongside other assets and filter private History | Medium | Use the existing portfolio valuation and ledger. Daily portfolio values include eligible metal marks. When a mark cannot be used, retain known cash and holdings and show an incomplete total. Preserve fill price and quantity in History independently of current quotes. |
| Production acceptance | Complete a real-source simulated buy and sell of each metal on the serving release | High | Release CI tests all six operations and stale-data and concurrency refusals on an isolated production-shaped stack. Target preflight verifies the effective configuration and usable inputs. Serving acceptance reconciles fills, portfolio cash and holdings, and History, with recovery evidence. |

## Price modes and trading windows

The global spot market is bilateral OTC. London is an international centre for
gold, silver and platinum, but a dealer’s indicative quote and any trading
hours it publishes describe that source. NYSE and Nasdaq regular-session gates
do not apply to these instruments. Extend Birja’s existing availability display
using the chosen source’s evidence, including observed weekend or holiday
behaviour. Do not infer a market closure solely from stale quotes, or promise
24/7 execution merely because an endpoint still responds. [LBMA market guide](https://www.lbma.org.uk/publications/the-otc-guide/introduction)

Use the qualified intraday mode when it provides all three metals within the
owner’s approximate 15-minute preference. Daily pricing is an approved fallback
when suitable free intraday coverage is unavailable. Use the latest eligible
dated observation within a defined publication window, grace period and maximum
age. Account for weekends and holidays only when the source supports that rule.
Keep the observation time distinct from retrieval time and identify daily mode
at the trade decision. Qualify daily data as its own input, including rights and
availability. Stale intraday data cannot become a daily quote automatically.
Standard Bullion publishes indicative USD-per-ounce dealer bid and ask, with a
separate historical series. MetalAPI documents a free previous-close product
with one data timestamp and no bid/ask on Free. [Standard Bullion market data](https://standardbullion.com/market-data) ·
[MetalAPI price fields and freshness](https://metalapi.com/docs)

For prices used in orders, show source and observation time with one concise
description of the price mode. Reuse existing buy/sell, preview, confirm,
receipt and portfolio selection patterns. When a feed requires attribution next
to the price, place its credit where it applies. Use `frontend-design` and the
existing Birja design system for interface work.

## Quantity, cash and spread defaults

- Quote and record in USD per troy ounce and decimal troy ounces. One troy ounce
  is exactly 31.1034768 grams. Gram entry or conversion can wait. A proposed
  input step is `0.001` troy ounce, to be checked against the three initial
  prices and the order amount limits in Phase 32. [NIST precious-metals conversion](https://www.nist.gov/pml/owm/metric-si/unit-conversion/precious-metals-conversion-information)
- Use exact decimal price and quantity, then apply Birja’s `ROUND_HALF_EVEN`
  cash rounding at the existing USD boundary. Refuse a zero-cent debit or
  credit, excess scale, insufficiency or oversell. Check full liquidation and
  quantity steps for all three metals. Preserve the existing average-cost and
  basis treatment and compute cash and residual holding together. [Shared money rules](../../../CLAUDE.md) ·
  [Existing stock trade math](../../../backend/app/services/stock_trade_math.py)
- Prefer zero added fees and zero added spread, in line with Birja’s stock and
  bond paths. If the qualified source supplies bid and ask, buy at ask, sell at
  bid and value at the midpoint. If a qualified mode supplies one indicative
  price, use that reference consistently on both sides and identify the basis.
  Keep the existing crypto fee policy scoped to crypto. The fee and spread rule
  is a proposed milestone default. [Birja stock and bond policy](../../PROJECT.md)

## Delivery order

1. Qualify source, instruments, precision, availability and each planned price
   mode. Establish verified usage scope for quotes, displayed attribution and
   the minimum retained price evidence needed in a receipt and backup.
2. Deliver a working round trip for all three in the existing portfolio and
   Markets flow. Cover repricing, stale input, partial provider failure, retries,
   multiple portfolios and cross-asset competition for the same cash.
3. Reconcile Portfolio, daily value and History, then verify upgrade, recovery
   and all three real-source round trips on production. Preserve the original
   trade evidence after subsequent source or price changes.

## Follow-up candidates

Metal charts may reuse the existing Markets chart if permitted history covers
each metal and time range. Start with the price and date. A chart’s display
licence and data grain need qualification of their own. An intraday quote does
not establish usable historical coverage, and a daily series must retain its
actual granularity. [Existing market chart](../../../frontend/src/components/MarketHistoryChart.tsx) ·
[Standard Bullion history endpoint](https://standardbullion.com/market-data)

Keep this milestone to XAU, XAG and XPT. Defer other metals, pricing in other
currencies, metal ETFs and tokens, derivatives, margin, shorting, limit orders,
physical delivery and real order routing. The three virtual spot positions have
no coupon, dividend or maturity cash flow.
