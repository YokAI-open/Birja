---
status: in-progress
---

# Stock cash-dividend review

The production read-back found 17 cash-dividend records behind suspensions on 15 featured stocks. Stock execution now uses a share-unit gate, while disputed cash payments stay in the existing dividend review. Catalog replay can use one more bounded slice when history advances and the known-ID check and featured refresh have capacity.

Isolated PostgreSQL tests exercised featured and catalog buys and sells with a pending cash review, intact split and identity refusals, and valuations during a cash hold. The development bootstrap passed on a new database and through the retained 0033 upgrade. Recovery contracts preserve the existing financial data projections and qualify schema 0034 without a time-of-day wait.

Publication and serving verification are pending. Alpaca Basic supplies live IEX quotes, so eligible catalog listings still require a usable quote and current corporate-action coverage. Additional dividend sources can help reconcile cash disputes.
