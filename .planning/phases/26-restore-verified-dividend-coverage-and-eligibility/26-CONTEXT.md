---
phase: 26-restore-verified-dividend-coverage-and-eligibility
source: approved-v1.6-requirements-and-roadmap
---

# Phase 26 — Restore verified dividend coverage and eligibility

<domain>

Phase 26 covers DIV-06, DIV-07 and DIV-08. It qualifies the corporate-action
source for a featured stock and a supported US catalog listing, restores
repeatable coverage, and prepares verifiable eligibility from retained
ownership. Phase 27 owns posting cash, History and production rollout.

</domain>

<decisions>

### Source and coverage

- **D-01:** Cover verified ordinary USD cash dividends on featured and supported
  US catalog stocks under Birja's existing private access and provider scope.
  Retain source and stable event and instrument identities with dates, rate
  and revision. Withhold affected candidates when evidence is unavailable,
  stale, incomplete or contradictory.
- **D-02:** Make source and admission expiry and stalled updates observable.
  Keep refresh within authorized scope and quota, distinguish a successful
  check with no events from a failure, and resume bounded work from saved
  progress after interruption.

### Launch and ownership

- **D-03:** Use the configured New York launch date as the inclusive lower
  payable-date bound. Keep it stable across restart. Use a date controlled
  in the release and production configuration so Phase 27 can set the
  actual activation day.
- **D-04:** Determine eligible quantity at the verified cutoff using recorded
  ownership and processed splits. Preserve qualifying pre-launch purchases
  and shares sold after cutoff. Shares bought at or after cutoff contribute
  zero to that payment.

### Phase boundary

- **D-05:** Hand eligibility to Phase 27. Phase 26 qualification and tests
  verify ingestion and eligibility without posting a production credit.

</decisions>

## Canonical references

- [Approved requirements](../../REQUIREMENTS.md)
- [Approved roadmap](../../ROADMAP.md#phase-26-restore-verified-dividend-coverage-and-eligibility)
- [Production observation and baseline](../../PROJECT.md#current-milestone-v16-live-stock-dividends)
- [Stock data admission and expiry](../../../deploy/STOCK-DATA-ADMISSION.md)
- [Previous stock source qualification](../21-verify-release-and-activate-stock-trading/21-LIVE-QUALIFICATION.md)
- [Existing dividend accounting verification](../10-dividend-cash-and-event-history/10-VERIFICATION.md)

## Deferred

Actual credits, History, corrections and first viable production payment
belong to Phase 27. Historical payments payable before launch, special or
noncash distributions, paid subscriptions and unrelated stock features
stay outside this milestone.
