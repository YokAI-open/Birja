---
status: in-progress
---

# Stock cash-dividend review

The production read-back found 17 cash-dividend records behind suspensions on 15 featured stocks. Stock execution separates disputes over cash terms from changes to the shares. Disputed cash payments stay in dividend review. The existing per-portfolio check still requires an entitlement to be established when an applicable dividend has verified terms. Catalog replay can use one more bounded slice when history advances and the known-ID check and featured refresh have capacity.

Isolated PostgreSQL tests exercised featured and catalog buys and sells with a pending cash review, intact split and identity refusals, and valuations during a cash hold. The development bootstrap passed on a new database and through the retained 0033 upgrade. Recovery contracts preserve the existing financial data projections and qualify schema 0034 without a time-of-day wait.

Production serving verification is pending. Birja uses live IEX quotes, so an eligible catalog listing needs a usable quote and current corporate-action coverage. A private read-only comparison on December 14 found that the existing Alpaca account returned delayed consolidated bid and ask data for AAPL, MSFT, ORCL, AVRX, and F. A delayed quote path would need its own publication and freshness rules. [Alpaca latest quote feed options](https://docs.alpaca.markets/us/reference/stocklatestquotes-1)
