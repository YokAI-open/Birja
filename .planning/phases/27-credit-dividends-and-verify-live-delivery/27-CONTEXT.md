---
phase: 27-credit-dividends-and-verify-live-delivery
source: approved-v1.6-requirements-and-roadmap
---

# Phase 27 — Credit dividends and verify live delivery

<domain>

Deliver DIV-09 through DIV-13 through the existing private simulator, virtual
USD ledger and selected-portfolio History. Start from the locally verified
Phase 26 candidate and its eligibility handoff. Current live qualification
for both stock cohorts remains an activation prerequisite.

</domain>

<decisions>

- **D-01:** Use the fixed production activation day in America/New_York as the
  inclusive earliest payable date. Use verified ownership and processed splits
  at the cutoff, including qualifying pre-launch purchases and sales after
  cutoff. Purchases at or after cutoff contribute zero shares.
- **D-02:** Credit exact rounded gross USD and record immutable History in one
  transaction. Resume eligible overdue work after a temporary interruption.
  Duplicates, concurrent scheduling, retry and restore preserve one credit.
- **D-03:** In the existing portfolio's private History, show the stock,
  cutoff, payable date, eligible shares, rate and credit. The selected
  portfolio's cash, total value and return reflect the amount once.
- **D-04:** Append verified corrections linked to the original. Hold uncertain
  corrections and unaffordable debits for reconciliation. Freeze closed
  portfolios and preserve each portfolio's independent ledger and History.
- **D-05:** Verify with isolated PostgreSQL, browser and restore checks and
  required release CI. Confirm current coverage and real event ingestion on
  the deployed version. Verify the first eligible due real credit when it
  occurs. Record it as pending if launch has no eligible due position.

</decisions>

## Canonical references

- [Requirements](../../REQUIREMENTS.md) and [roadmap](../../ROADMAP.md#phase-27-credit-dividends-and-verify-live-delivery)
- [Phase 26 decisions](../26-restore-verified-dividend-coverage-and-eligibility/26-CONTEXT.md)
- [Eligibility handoff](../26-restore-verified-dividend-coverage-and-eligibility/26-05-SUMMARY.md)
- [Local candidate](../26-restore-verified-dividend-coverage-and-eligibility/26-CANDIDATE.md) and [live qualification](../26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)
- [Existing cash and History verification](../10-dividend-cash-and-event-history/10-VERIFICATION.md)
- [Production runbook](../../../deploy/RUNBOOK.md)

## Deferred scope

Taxes, automatic reinvestment, payouts payable before launch, special or
noncash distributions, paid subscriptions and unrelated stock features.
