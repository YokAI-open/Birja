# Phase 30 — Settle coupons and redemption

**Basis** — Approved v1.7 scope and the Phase 28 terms and Phase 29 ledger.

<domain>
Post contractual coupon and principal cash to eligible private portfolios.
Show bond holdings, valuations and the three bond activity types through the
existing Portfolio and History workspaces. Validate on a guarded candidate
with controlled due dates and the ordinary scheduler and accounting paths.
</domain>

<decisions>
- **D-01:** Use retained settled face at the reviewed issue cutoff to compute an exact USD coupon. An eligible seller keeps the coupon. Reuse Phase 29's hold across the cutoff-to-payment interval for uncertain adjustments.
- **D-02:** Credit principal and retire qualifying face and cost basis once. A final coupon and principal each have an independent event even when payable together.
- **D-03:** Run through the restricted scheduler with durable duplicate prevention and catch-up. Verified cash events can proceed during a price outage. Closure freezes portfolio effects, and unresolved terms hold affected operations with evidence preserved.
- **D-04:** Include bond positions and new daily marks alongside cash, crypto and stocks. Count current mark, accrued interest, earned unpaid cash and posted cash once each. Keep known values and show incomplete valuation when marks or contract evidence are absent.
- **D-05:** Use the current private Portfolio and History workspaces and Birja design system, with one portfolio selector. Bond trades, coupons and principal remain distinguishable and filterable. Show issue, effective date and exact cash and preserve existing entries and paging.
</decisions>

<canonical_refs>
- [Requirements](../../REQUIREMENTS.md) — BOND-12 through BOND-17
- [Roadmap](../../ROADMAP.md#phase-30-settle-coupons-and-redemption) — five outcomes
- [Phase 28 verified terms](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#issue-terms-and-outstanding-status) — coupon dates, entitlement, adjustment calendar and source scope
- [Phase 29 schema](../29-trade-bonds-in-existing-portfolios/29-01-SUMMARY.md) and [trade facts](../29-trade-bonds-in-existing-portfolios/29-06-SUMMARY.md) — retained post-lock face, basis and execution evidence
- [Phase 29 verification](../29-trade-bonds-in-existing-portfolios/29-VERIFICATION.md) — candidate and scope of release work
- [Birja design system](../../../design-system/birja/MASTER.md)
</canonical_refs>

<deferred>
Phase 31 owns the successor encrypted restore, required release CI and the
actual production rollout and acceptance. Keep the existing 0029 pinned
proofs and provide a complete schema and ledger handoff for that work.
</deferred>
