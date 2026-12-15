---
status: in-progress
---

# Stock cash-dividend review

The production read-back found 17 cash-dividend records behind suspensions on 15 featured stocks. Stock execution separates disputes over cash terms from changes to the shares. Disputed cash payments stay in dividend review. The existing per-portfolio check still requires an entitlement to be established when an applicable dividend has verified terms. Catalog replay can use one more bounded slice when history advances and the known-ID check and featured refresh have capacity.

Isolated PostgreSQL tests exercised featured and catalog buys and sells with a pending cash review, intact split and identity refusals, and valuations during a cash hold. The development bootstrap passed on a new database and through the retained 0033 upgrade. Recovery contracts preserve the existing financial data projections and qualify schema 0034 without a time-of-day wait.

Production moved to `70b5a1d3` and schema `0034`. Public smoke, all three metals, and an isolated restore of the post-deploy encrypted backup passed. Production confirmed zero share-unit holds among the 20 featured stocks, while the 15 cash reviews remained in the ledger. Oracle, Ford, Uber, ANT and AVRX reported a closed session with the next opening at 14:30 UTC on December 15.

A dense Alpaca replay batch stalled the monitor after the deployment. An authenticated read from the saved cursor found a later terminal event within the existing request limit. The durable repair starts the first terminal search at the accepted cursor and still requires the inclusive ID replay and final timestamp proof. The protected stock rollout also accepts an authenticated schema `0034` predecessor and its verified recovery archive, so this repair can ship without a new schema revision.

For new catalog stocks, the journal initially covered the time since listing promotion even when Birja had never owned the stock. A read-only probe confirmed current snapshots and a recent replay for Oracle, Ford, and Uber. The scheduler now establishes a recent window under the existing stock lock only when no covered window, unit adjustment, trade, ownership movement, position or dividend entitlement exists. It retains corporate-action records and requires the same source proof before issuing an execution lease. A production sample of Oracle, Ford and Uber obtained current action coverage in two refresh cycles. One additional listing passed exact enrollment checks, bringing verified mappings to 4,799 of 4,883 active listings, including the 20 featured stocks. Of the 84 unresolved listings, 57 have binding conflicts, 25 were marked nontradable by the provider and two had no exact active match.

Birja uses live IEX quotes, so an eligible catalog listing needs a usable quote and current corporate-action coverage. A private read-only comparison on December 14 found that the existing Alpaca account returned delayed consolidated bid and ask data for AAPL, MSFT, ORCL, AVRX, and F. A delayed quote path would need its own publication and freshness rules. [Alpaca latest quote feed options](https://docs.alpaca.markets/us/reference/stocklatestquotes-1)

The hosted test run at `55e8c57d` passed 4,926 backend tests and the real PostgreSQL recovery job. The critical coverage gate identified six uncovered replay branches. Eleven isolated tests now exercise those branches, including rollback on stock authority or lease changes. CI retains the 100% threshold.
