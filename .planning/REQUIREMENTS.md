# Requirements — Birja v1.6 Live Stock Dividends

**Defined** 2026-12-04

## Data and eligibility

- [ ] **DIV-06** — Eligible portfolios can receive ordinary USD cash dividends
  from verified corporate-action announcements for featured stocks and
  supported US catalog listings. Processing retains the stable instrument
  and event identity, rate, dates, source and latest revision, with live
  qualification for a featured stock and a catalog stock.
- [ ] **DIV-07** — The service detects impending source expiry and stalled
  corporate-action updates. It refreshes coverage within current authorized
  scope and quota, resumes from saved progress after interruptions, and
  withholds new credits when evidence is stale, incomplete or contradictory.
  Operators can distinguish a quiet period from a stalled source.
- [ ] **DIV-08** — Dividends are eligible for launch if their verified
  payable date is on or after the configured production launch date in
  America/New_York. The date survives restart. Verified historical ownership
  and processed splits determine quantity at the event cutoff, even for
  pre-launch purchases and positions sold after the cutoff. Purchases on
  or after the cutoff earn no shares for that payment.

## Cash and History

- [ ] **DIV-09** — On or after the payable date, Birja credits the eligible
  active portfolio with its exact gross USD cash amount. It uses existing
  cent rounding and publishes the cash credit and immutable History entry
  in one transaction. Duplicate source records, concurrent workers, retries
  and restored state do not duplicate cash. An overdue eligible payment
  recovers after temporary source or scheduler interruptions.
- [ ] **DIV-10** — The existing private History shows the credited dividend
  under the correct portfolio, including stock, eligibility cutoff, payable
  date, eligible quantity, rate per share and actual USD credit. The
  portfolio's cash, total value and return reflect that credit once.
- [ ] **DIV-11** — Verified updates to a posted dividend produce a separate
  adjustment linked to the original. Uncertain changes and unaffordable
  debits stay held. Closed portfolios stay frozen, and other portfolios
  retain independent balances and History.

## Release and live verification

- [ ] **DIV-12** — A full-stack regression proves a due eligible payout
  and History, a late purchase and a sale after cutoff, the launch-date
  boundary, duplicate processing and a closed or unrelated portfolio.
  PostgreSQL and restore checks prove the original cash, correction and
  deduplication state. Required release CI passes.
- [ ] **DIV-13** — Production verification on the deployed version
  confirms current source coverage and actual event ingestion. An eligible
  due position produces the matching cash and History once. If launch has
  no due eligible position, record the first live credit as pending and
  verify it once one occurs. Fixture payouts are tested in isolation.

## Scope

The milestone covers ordinary USD cash dividends using the existing virtual
cash ledger and private access. Taxes, automatic reinvestment, payouts with
a payable date before launch, special or noncash distributions, paid
subscriptions and unrelated stock features are outside this milestone.

## Traceability

| Requirement | Phase | Status |
|---|---|---|
| DIV-06 | Phase 26 | Pending |
| DIV-07 | Phase 26 | Pending |
| DIV-08 | Phase 26 | Pending |
| DIV-09 | Phase 27 | Pending |
| DIV-10 | Phase 27 | Pending |
| DIV-11 | Phase 27 | Pending |
| DIV-12 | Phase 27 | Pending |
| DIV-13 | Phase 27 | Pending |
