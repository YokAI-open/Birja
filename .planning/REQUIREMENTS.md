# Requirements — v1.7 U.S. Bond Trading

Birja supports simulated trading and scheduled cash payments for selected
nominal USD Treasuries and U.S. corporate bonds with fixed coupons and a
single scheduled principal repayment. Each strategy uses its existing
virtual USD balance. [Project](PROJECT.md#current-milestone-v17-us-bond-trading) ·
[Research](research/v1.7/SUMMARY.md)

## Instruments and price evidence

- [x] **BOND-01** — The initial catalog contains at least one supported,
  outstanding Treasury note or bond and one reviewed corporate issue. Each
  has a stable issue identity and verified coupon, denomination, payment
  dates and conventions, maturity and restrictions. Each category has an
  issue affordable in a newly funded portfolio.
- [x] **BOND-02** — The simulator uses free sources with documented scope for
  collection, display, price derivation and retention as applicable. A
  bounded real-data check records accepted source versions, complete issue
  terms, observation dates and reachable inputs for each category.
- [x] **BOND-03** — Each executable price is reproducible from a permitted
  issue quote or from verified dated market yields. Birja distinguishes
  observed and model prices and preserves the exact issue, terms, source,
  observation date and model version used in each execution.
- [x] **BOND-04** — A bond is tradable only within Birja's published bond
  availability rules and while the necessary terms and price inputs are
  current. Source-specific age limits use observation dates, publication
  cadence and a defined grace interval. Missing, stale or contradictory
  inputs disable affected orders with a reason.

## Discovery and shared USD trading

- [x] **BOND-05** — In Markets, users can search supported bonds by issuer or
  issue identifier and distinguish issues by category, coupon and maturity.
  The selected issue shows the verified next coupon date, applicable lot,
  clean price per $100 face and price source and date. A modeled price is
  labelled as such wherever it can authorize a trade.
- [x] **BOND-06** — A buy or sell preview accepts the issue's valid face amounts
  and shows the clean amount, accrued interest, any applicable coupon
  adjustment and the exact virtual USD debit or credit before confirmation.
- [x] **BOND-07** — Users can buy and sell supported bonds in their selected
  owned portfolio. Birja uses immediate virtual settlement and zero bond
  fees or added spread. Proceeds are available in that portfolio immediately.
- [x] **BOND-08** — If the applicable price, terms, portfolio target or order
  eligibility changes before the fill, the order cannot execute from the
  prior preview. The user can review and separately confirm a fresh preview
  once the order is eligible.
- [x] **BOND-09** — Concurrent stock, crypto and bond orders share the same
  cash constraint. A transaction checks owned cash, available face and
  portfolio activity and records one exact cash and position change or
  leaves the portfolio unchanged.
- [x] **BOND-10** — Retrying the same authorized order returns the original
  immutable receipt and price evidence. Reusing the order key with a different
  payload or portfolio is refused. No retry can spend cash or move face twice.
- [x] **BOND-11** — After a fill, the user sees the confirmed bond issue, face
  amount, cash change and resulting cash and bond position in the selected
  portfolio. Receipt data remains available after the source or terms change.

## Coupons, redemption, Portfolio and History

- [x] **BOND-12** — A coupon credits exact virtual USD on or after the verified
  payment date based on settled face at the issue's entitlement cutoff. A
  qualifying seller retains the coupon. Trades between cutoff and payment
  include the verified settlement adjustment or are held for that interval.
- [x] **BOND-13** — At verified maturity, Birja retires the eligible remaining
  face and cost basis and credits principal once. The last coupon and principal
  remain distinct History events even when due together.
- [x] **BOND-14** — The restricted scheduler catches up on unpaid eligible bond
  obligations after interruption. Concurrent workers, attempts after a lost
  response, and reprocessing after restore cannot duplicate a credit or a
  principal retirement.
- [x] **BOND-15** — Deleting a portfolio freezes its retained records and stops
  future bond effects there. Verified coupon obligations can be processed during
  a quote outage. Unresolved contract events hold the affected operations and
  preserve the evidence for review.
- [x] **BOND-16** — Portfolio and new daily observations include bond holdings,
  value, cost and allocation alongside stocks and crypto. Accrued interest,
  earned unpaid coupons and paid amounts are counted once. When a mark is
  missing, known cash and holdings stay visible and the total is incomplete.
- [x] **BOND-17** — Private portfolio History lists and filters bond trades,
  coupon credits and principal repayments alongside existing entries. Each
  entry has the issue, effective date and exact cash amount. Existing entries
  and their pagination remain readable after upgrade.

## Release and production verification

- [ ] **BOND-18** — An isolated upgrade from schema `0029` preserves existing
  portfolios, trades and dividend behavior. Encrypted restore and retry checks
  also preserve bond terms, price evidence, positions, cash, payments and History.
- [ ] **BOND-19** — Required release CI exercises the production-shaped runtime
  and admission configuration. It proves exact previews, both-category fills,
  coupon and maturity cash, refusals and recovery. A preflight before production
  rollout checks the actual configuration, usable source inputs and readiness
  for both categories using the same acceptance rules.
- [ ] **BOND-20** — On the serving production release, one real-source simulated
  buy and sell in each category reconcile with the recorded price basis, owned
  cash, position and History. The scheduler reports ready. Isolated due-date
  tests prove coupon and principal delivery while the first naturally due
  production coupon can be observed separately.

## Approved product decisions

- Begin with reviewed plain fixed-coupon issues and no paid data feed. The
  Treasury daily curve and monthly Treasury HQM curve for suitable high-grade
  corporate issues are starting candidates. Phase 28 establishes actual fit,
  eligible issues, quality and age limits using the published inputs.
- Use existing private USD strategy portfolios, immediate simulated settlement,
  and zero bond fees and added spread. A portfolio can contain all three asset
  classes.
- Keep presentation in the existing Markets, trade, Portfolio and History
  workspaces. Use `frontend-design` for the later UI phase.

## Future scope

Consider broader credit grades and issue coverage, interactive bond analytics,
additional markets, Treasury bills, inflation-linked and floating-rate issues,
and market-data sources with verified issue-level coverage and applicable terms.

## Out of scope for v1.7

Real trading or settlement, brokerage accounts, taxes or reinvestment, shorts,
margin, limit orders, foreign currency, bond funds, municipal debt, convertibles,
structured instruments, and automated call, default or restructuring payouts.

## Traceability

| Requirement | Phase | Status |
|---|---|---|
| BOND-01 | 28 | Complete |
| BOND-02 | 28 | Complete |
| BOND-03 | 29 | Complete |
| BOND-04 | 29 | Complete |
| BOND-05 | 29 | Complete |
| BOND-06 | 29 | Complete |
| BOND-07 | 29 | Complete |
| BOND-08 | 29 | Complete |
| BOND-09 | 29 | Complete |
| BOND-10 | 29 | Complete |
| BOND-11 | 29 | Complete |
| BOND-12 | 30 | Complete |
| BOND-13 | 30 | Complete |
| BOND-14 | 30 | Complete |
| BOND-15 | 30 | Complete |
| BOND-16 | 30 | Complete |
| BOND-17 | 30 | Complete |
| BOND-18 | 31 | Pending |
| BOND-19 | 31 | Pending |
| BOND-20 | 31 | Pending |

[v1.6 dividend handoff](milestones/v1.6-OPEN-HANDOFF.md)
