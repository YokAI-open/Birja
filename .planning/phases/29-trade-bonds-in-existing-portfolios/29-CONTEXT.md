# Phase 29 — Trade bonds in existing portfolios

**Basis** — Approved v1.7 scope and completed Phase 28 evidence.

<domain>
Add discovery and a complete simulated buy/sell flow for the two qualified bond
categories inside Birja's existing Markets and private USD portfolios.
</domain>

<decisions>
- **D-01:** Use qualified nominal fixed-coupon U.S. Treasury and reviewed corporate USD issues. Show source, observation date and modeled price per $100 face where the price informs a trade.
- **D-02:** Preview a valid face lot with clean cash amount, accrued interest, any applicable coupon adjustment and exact virtual USD cash change. Block unresolved entitlement windows. Use zero fees and added spread, with immediate settlement and sale proceeds.
- **D-03:** Requalify from current terms, source evidence, clock and eligibility on preview and fill. Changed terms, price, portfolio or eligibility require a fresh preview and separate confirmation.
- **D-04:** Use the existing selected owned portfolio and its shared stock, crypto and bond cash limit. Commit cash, position and a recoverable receipt atomically. Replay the exact authorized request without duplicate effects and refuse a different payload or portfolio under the same key.
- **D-05:** Use the existing Markets and ticket workspaces with the current Birja design system. Show the portfolio selector once, prioritize bond identity, price and the available action, and preserve the signed-in portfolio target through preview and receipt.
</decisions>

<canonical_refs>
- [Requirements](../../REQUIREMENTS.md) — BOND-03 through BOND-11
- [Roadmap](../../ROADMAP.md#phase-29-trade-bonds-in-existing-portfolios) — five phase outcomes
- [Phase 28 qualification](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#handoff) — terms, source scope, replay and distinct freshness rules
- [Phase 28 verification](../28-qualify-bond-sources-and-prices/28-VERIFICATION.md) — verified offline and real-source results
- [Birja design system](../../../design-system/birja/MASTER.md) and [Markets](../../../design-system/birja/pages/markets.md)
</canonical_refs>

<deferred>
Phase 30 handles coupon and maturity credits, portfolio bond valuation and
History. Phase 31 handles release CI, recovery and acceptance on the serving
production version. Phase 29 already needs a safe migration, retained fill
evidence and a production-shaped candidate test.
</deferred>
