# Roadmap — Birja

## Milestones

- [x] **v1.0 Birja MVP** · [Roadmap](milestones/v1.0-ROADMAP.md)
- [x] **v1.1 US Stock Trading** · Closed with accepted live gaps. [Roadmap](milestones/v1.1-ROADMAP.md)
- [x] **v1.2 Multiple Strategy Portfolios** · [Roadmap](milestones/v1.2-ROADMAP.md)
- [x] **v1.3 Birja Interface Redesign** · [Roadmap](milestones/v1.3-ROADMAP.md) · [Audit](v1.3-MILESTONE-AUDIT.md)
- [ ] **v1.4 Searchable Stock Trading** · Closeout pending. [Closeout handoff](milestones/v1.4-OPEN-HANDOFF.md)
- [ ] **v1.5 Market Charts and Workspace Redesign** · Phases 22–25 verified. [Roadmap](milestones/v1.5-ROADMAP.md) · [State](milestones/v1.5-STATE.md) · [Approved prototype](ui-reviews/v1.5/README.md)
- [ ] **v1.6 Live Stock Dividends** · Current milestone.

## Overview

Eligible portfolios receive ordinary gross USD stock dividends payable from
the configured New York launch date and can trace each credit in private
History. The milestone uses the existing corporate-action, ownership and
cash ledger paths. The read-only v0.10.0 baseline found expired admissions,
a failed renewal and zero dividend payments. [Project baseline](PROJECT.md#current-milestone-v16-live-stock-dividends)

## Phases

- [ ] **Phase 26: Restore verified dividend coverage and eligibility** - Recover source coverage and reconstruct eligible shares at each event cutoff.
- [ ] **Phase 27: Credit dividends and verify live delivery** - Post exact cash and History once, and verify recovery and the deployed data path.

## Phase Details

### Phase 26: Restore verified dividend coverage and eligibility

**Goal**: Birja can determine dividend eligibility from verified announcements and historical ownership for featured stocks and supported US catalog listings.

**Depends on**: Existing stock and dividend paths from Phases 8–10

**Requirements**: DIV-06, DIV-07, DIV-08

**Success Criteria** (what must be TRUE):

1. Live source qualification shows a verified ordinary USD cash dividend for a featured stock and a supported catalog stock. Each retained event has stable instrument and event identities, the rate, dates, source and latest revision.
2. Operators can identify impending source expiry and distinguish a successful refresh with no new events from stalled updates. Refreshes stay within authorized scope and quota and resume from saved progress after interruption.
3. Stale, incomplete or contradictory evidence keeps affected events from authorizing new credits.
4. The configured production launch date in `America/New_York` survives restart. Verified payable dates on that date or later qualify for processing, while earlier payable dates are excluded. Verified ownership and processed splits yield the quantity at the event cutoff, including qualifying pre-launch purchases and shares sold after cutoff. Purchases at or after cutoff contribute zero shares.

**Plans**: 6 plans across 4 waves

**Wave 1**

- [x] 26-01 — [Separate source ingestion and posting, and add the fixed launch date](phases/26-restore-verified-dividend-coverage-and-eligibility/26-01-PLAN.md).
- [x] 26-02 — [Verify dividend terms and retain immutable evidence on both stock paths](phases/26-restore-verified-dividend-coverage-and-eligibility/26-02-PLAN.md).

**Wave 2** · Depends on 26-01 and 26-02

- [x] 26-03 — [Resume bounded coverage and provide the guarded qualification command](phases/26-restore-verified-dividend-coverage-and-eligibility/26-03-PLAN.md).

**Wave 3** · Depends on 26-03

- [x] 26-04 — [Report source health and rehearse reviewed renewal](phases/26-restore-verified-dividend-coverage-and-eligibility/26-04-PLAN.md).
- [x] 26-05 — [Verify historical ownership and launch-date eligibility](phases/26-restore-verified-dividend-coverage-and-eligibility/26-05-PLAN.md).

**Wave 4** · Depends on 26-04 and 26-05

- [ ] 26-06 — [Qualify both live sources in isolation and record the Phase 27 handoff](phases/26-restore-verified-dividend-coverage-and-eligibility/26-06-PLAN.md).

Qualification uses a disposable state store and reviewed, bounded source
scope. Local candidate verification passed. Live qualification requires
current scope and exact event evidence for both stock cohorts.
Posting remains reserved for Phase 27. [Live receipt](phases/26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)

[Context](phases/26-restore-verified-dividend-coverage-and-eligibility/26-CONTEXT.md) ·
[Research](phases/26-restore-verified-dividend-coverage-and-eligibility/26-RESEARCH.md) ·
[Validation](phases/26-restore-verified-dividend-coverage-and-eligibility/26-VALIDATION.md) ·
[Candidate](phases/26-restore-verified-dividend-coverage-and-eligibility/26-CANDIDATE.md) ·
[Verification](phases/26-restore-verified-dividend-coverage-and-eligibility/26-VERIFICATION.md)

### Phase 27: Credit dividends and verify live delivery

**Goal**: Eligible active portfolios receive exact virtual USD dividend cash and can reconcile it against private History, including later corrections.

**Depends on**: Phase 26. The verified local handoff supports Waves 1–4.
Current live qualification in 26-06 is required before production posting.

**Requirements**: DIV-09, DIV-10, DIV-11, DIV-12, DIV-13

**Success Criteria** (what must be TRUE):

1. On or after the payable date, the eligible active portfolio receives the exact gross USD cash using existing cent rounding. The cash and immutable History entry appear together in one transaction. Duplicate records, concurrent workers, retries and restored state leave a single credit. Overdue eligible payments recover after temporary source or scheduler interruptions.
2. The owner can see the stock, eligibility cutoff, payable date, eligible share count, per-share rate and actual USD credit on the existing private History page for that portfolio. Cash, total value and return reflect the credit once.
3. A verified update posts a separate adjustment linked to the original. Uncertain changes and unaffordable debits remain held. Closed portfolios stay frozen, and other portfolios retain independent balances and History.
4. Isolated full-stack verification covers a due payout and matching History, a late purchase and a post-cutoff sale, the launch-date boundary, duplicate processing and closed or unrelated portfolios. PostgreSQL and restore checks preserve the original credit, corrections and deduplication state. Required release CI passes.
5. Read-only evidence from the deployed production version confirms current source coverage and actual event ingestion. A real eligible due position yields one matching cash credit and History entry. If launch has no eligible due position, the first live credit stays pending until observed and verified. Fixture payouts run in isolation.

**Plans**: 6 plans across 5 waves

**Wave 1** · Protected dividend authority

- [x] 27-01 — [Bind the launch policy and verify restricted PostgreSQL credits and corrections](phases/27-credit-dividends-and-verify-live-delivery/27-01-PLAN.md).

**Wave 2** · Depends on 27-01

- [x] 27-02 — [Wire activation and bounded catch-up into the existing scheduler](phases/27-credit-dividends-and-verify-live-delivery/27-02-PLAN.md).

**Wave 3** · Depends on 27-01 and 27-02

- [x] 27-03 — [Verify selected-portfolio History, cash, value and return](phases/27-credit-dividends-and-verify-live-delivery/27-03-PLAN.md).
- [x] 27-04 — [Preserve exact predecessor recovery and qualify the 0029 ledger restore](phases/27-credit-dividends-and-verify-live-delivery/27-04-PLAN.md).

**Wave 4** · Depends on 27-03 and 27-04

- [x] 27-05 — [Rehearse staged deployment and require the exact successor proof in CI](phases/27-credit-dividends-and-verify-live-delivery/27-05-PLAN.md).

**Wave 5** · Depends on 27-05 and current live evidence before activation

- [ ] 27-06 — [Release, stage posting off, activate and reconcile the first real credit](phases/27-credit-dividends-and-verify-live-delivery/27-06-PLAN.md).

[Context](phases/27-credit-dividends-and-verify-live-delivery/27-CONTEXT.md) ·
[Research](phases/27-credit-dividends-and-verify-live-delivery/27-RESEARCH.md) ·
[History contract](phases/27-credit-dividends-and-verify-live-delivery/27-UI-SPEC.md) ·
[Validation](phases/27-credit-dividends-and-verify-live-delivery/27-VALIDATION.md) ·
[Candidate](phases/27-credit-dividends-and-verify-live-delivery/27-CANDIDATE.md) ·
[Live delivery](phases/27-credit-dividends-and-verify-live-delivery/27-LIVE-DELIVERY.md)

**UI hint**: yes

## Progress

| Phase | Plans Complete | Status | Completed |
|---|---|---|---|
| 26. Restore verified dividend coverage and eligibility | 5/6 | In Progress|  |
| 27. Credit dividends and verify live delivery | 5/6 | PR #64 open. Hosted browser and recovery passed. Image remediation, CI rerun and live delivery pending. | — |

All eight requirements map once in [REQUIREMENTS.md](REQUIREMENTS.md).
