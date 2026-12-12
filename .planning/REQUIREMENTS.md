# Requirements — v1.8 Precious Metals Trading

Buy and sell virtual gold, silver and platinum in Birja's existing private
USD portfolios. [Project](PROJECT.md#current-milestone-v18-precious-metals-trading) ·
[Research](research/v1.8/SUMMARY.md)

## Prices and trading availability

- [x] **METAL-01** — A bounded real-source qualification verifies free data
  for XAU, XAG and XPT. It records price basis, per-metal observation clock,
  sustained coverage, quota headroom and the terms for display, simulated
  execution, valuation and minimum receipt retention in encrypted backups.
- [x] **METAL-02** — The same executable price policy uses exact USD per troy
  ounce and prefers qualified intraday prices with delay up to 15 minutes.
  If a suitable free source is unavailable, an independent dated daily
  observation may qualify against its own publication schedule and age limit.
  An expired intraday price cannot qualify as a daily observation.
- [x] **METAL-03** — Users can select all three metals in Markets and see the
  latest permitted price, price basis, observation time and availability.
  A delayed or daily price is identified in context, with attribution where
  required. An affected metal explains why an order cannot be placed.
- [x] **METAL-04** — The existing scheduler refreshes all three metals under
  one bounded budget with retry limits. It reports whether source observations
  are advancing and whether a source or review is nearing expiry. A compatible
  release or restart preserves eligible collection configuration and state.

## Trades and receipts

- [x] **METAL-05** — The selected active portfolio can preview a buy or sell
  of a valid fractional troy-ounce amount. The preview shows exact quantity,
  unit price, price mode, signed USD amount and available cash or position.
- [x] **METAL-06** — A confirmed buy uses the eligible ask and a sell the bid
  for a qualified two-sided quote. An approved single-price mode uses the
  same reference for either side. Added commission and spread are zero, and
  virtual sale proceeds are available immediately in the same portfolio.
- [x] **METAL-07** — Confirmation checks quote identity, age, eligibility,
  side, quantity and portfolio after acquiring the necessary ledger lock.
  Changes require a fresh preview and a separate confirmation.
- [x] **METAL-08** — Metal orders share the existing USD cash limit with
  other assets. A valid fill updates cash, position and basis once in one
  transaction. Invalid quantity, a zero-cent result, insufficient cash or
  ounces, and inactive or wrong-owner portfolios leave the ledger unchanged.
- [x] **METAL-09** — Repeating the same authorized order returns the original
  immutable receipt. A changed order or portfolio cannot reuse its key.
- [x] **METAL-10** — The receipt gives the metal, exact ounces, USD per ounce,
  source and basis, observation time, settled USD, resulting cash and ounces.
  It can be reproduced from the retained fill facts after the source changes.

## Portfolio and History

- [x] **METAL-11** — Portfolio and its new daily observations include metal
  holdings, exact quantity and basis, value, allocation and return. A qualified
  two-sided valuation uses its midpoint. Missing eligible marks keep known
  values visible and mark the total incomplete.
- [x] **METAL-12** — The owner can review and filter metal fills in private
  History. Each shows metal, side, quantity, execution time and settled USD.
  Existing asset history and its pagination remain readable after upgrade.
- [x] **METAL-13** — A metal position and its cash and History stay scoped to
  the owning strategy. A portfolio with metals can be deleted under the
  existing closure rules and its retained records remain frozen.

## Recovery and serving release

- [ ] **METAL-14** — Required release CI proves all six buy and sell cases
  against the built application, including exact cash, stale and repriced
  refusal, cross-asset contention, original receipt replay and a compatible
  collector restart.
- [ ] **METAL-15** — A populated `0031` predecessor upgrades and restores
  exactly under the existing encrypted recovery process. The successor restore
  reproduces metal holdings, balances, receipts and History, and retrying an
  original order makes no second ledger change.
- [ ] **METAL-16** — Before rollout an automated check runs on the actual
  production target using the same acceptance rules as release CI. It verifies
  the effective release configuration, admitted source and three usable quotes,
  the collector's ability to advance and the applicable trading window.
  A failed preflight prevents rollout.
- [ ] **METAL-17** — After deployment a real-source simulated buy and sell of
  each of XAU, XAG and XPT reconcile to the serving receipt, cash, holdings and
  private History. A subsequent collection cycle and an independent restore
  are verified before calling the milestone complete.

## Proposed accounting and interface defaults

- Start with a `0.001` troy-ounce increment, subject to checking affordability
  and cent rounding for all three metals in Phase 32. Keep the existing UI and
  use `frontend-design` for the interface phases.
- Derive the trading window from the qualified metal source. The policy records
  any daily publication, weekend and holiday rules before trading is enabled.

## Future scope

Historical metal charts can follow once suitable history and retention are
qualified. Additional metals, other currencies and advanced orders are deferred.

## Out of scope

Physical delivery and custody, real orders, futures and ETFs as tradable
instruments, leverage, short sales, taxes and paid data subscriptions.

## Traceability

| Requirement | Phase | Status |
| --- | --- | --- |
| METAL-01 | Phase 32 | Complete |
| METAL-02 | Phase 32 | Complete |
| METAL-03 | Phase 33 | Complete |
| METAL-04 | Phase 33 | Complete |
| METAL-05 | Phase 33 | Complete |
| METAL-06 | Phase 33 | Complete |
| METAL-07 | Phase 33 | Complete |
| METAL-08 | Phase 33 | Complete |
| METAL-09 | Phase 33 | Complete |
| METAL-10 | Phase 33 | Complete |
| METAL-11 | Phase 34 | Complete |
| METAL-12 | Phase 34 | Complete |
| METAL-13 | Phase 34 | Complete |
| METAL-14 | Phase 35 | Pending |
| METAL-15 | Phase 35 | Pending |
| METAL-16 | Phase 35 | Pending |
| METAL-17 | Phase 35 | Pending |

All 17 requirements map to one phase in the [v1.8 roadmap](ROADMAP.md).

*Defined 2026-12-10.*
