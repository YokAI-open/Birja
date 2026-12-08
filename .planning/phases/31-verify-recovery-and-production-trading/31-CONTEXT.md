# Phase 31 — Verify recovery and production trading

This context carries forward the approved v1.7 scope and the Phase 30
handoff. It records no new owner decisions or authorization.

<domain>

Close BOND-18 through BOND-20 by restoring the exact upgraded ledger, testing
the release and actual host configuration, and proving both simulated
round trips on the serving site. Use the existing private simulator and
approved interfaces. Phase 31 adds release verification and operations
around the existing bond runtime.

</domain>

<decisions>

### Recovery and release scope

- **D-01:** Preserve the populated 0029 ledger through 0030 and 0031. Verify
  encrypted restore of retained data and new bond facts, and replay both
  a fill and a payment without a second financial effect.
- **D-02:** Keep release CI required. Exercise the exact candidate with
  production-shaped roles and admission, both simulated round trips,
  refusals and controlled coupon and principal posting. Apply the same
  admission rules to the actual rollout configuration and verified
  source inputs before financial writers start.
- **D-03:** Verify a real-source simulated buy and sell in each category
  against the serving release, existing owned portfolio, exact price
  evidence, cash, face and History. Verify the running scheduler.
  Record a naturally due production coupon when eligible and use the
  isolated due-date proof for coupon and principal acceptance.
- **D-04:** Keep free, reviewed Treasury and high-grade corporate price
  inputs, the existing virtual USD portfolios and labelled model prices.
  Keep actual input readiness distinct from synthetic proof. Expired
  or unresolved terms and prices keep the affected orders disabled.
- **D-05:** Reuse the project's retained source, selected datastores, private
  operation lock and exact recovery practices. Preserve current stock,
  crypto and dividend behavior. Follow the existing authorization
  rules for publishing, merging and production changes.

### Agent discretion

- Choose an explicit successor package number and fixture layout that fit
  the existing finite compatibility and receipt contracts.
- Use the existing approved screens for acceptance and select the smallest
  operational renewal workflow that keeps source status observable.
- Measure the actual serving identity, backup capacity and qualified source
  dates at execution. The retained release record is the planning baseline.

</decisions>

<canonical_refs>

- [Approved requirements](../../REQUIREMENTS.md#release-and-production-verification)
- [Phase 31 roadmap](../../ROADMAP.md#phase-31-verify-recovery-and-production-trading)
- [Final Phase 30 verification](../30-settle-coupons-and-redemption/30-VERIFICATION.md)
- [Phase 30 candidate and review fixes](../30-settle-coupons-and-redemption/30-CANDIDATE.md#final-source-after-code-review)
- [Approved source qualification](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)
- [v1.6 production and dividend handoff](../../milestones/v1.6-OPEN-HANDOFF.md)
- [Production runbook](../../../deploy/RUNBOOK.md)

</canonical_refs>

<deferred>

- Broader instrument coverage, provider substitutions and changes to
  existing interface designs are outside this phase.
- The first naturally due production bond coupon may be tracked separately
  if no position qualifies during acceptance. v1.6 live dividend follow-up
  retains its existing handoff and criteria.

</deferred>
