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

**Plans**: TBD

### Phase 27: Credit dividends and verify live delivery

**Goal**: Eligible active portfolios receive exact virtual USD dividend cash and can reconcile it against private History, including later corrections.

**Depends on**: Phase 26

**Requirements**: DIV-09, DIV-10, DIV-11, DIV-12, DIV-13

**Success Criteria** (what must be TRUE):

1. On or after the payable date, the eligible active portfolio receives the exact gross USD cash using existing cent rounding. The cash and immutable History entry appear together in one transaction. Duplicate records, concurrent workers, retries and restored state leave a single credit. Overdue eligible payments recover after temporary source or scheduler interruptions.
2. The owner can see the stock, eligibility cutoff, payable date, eligible share count, per-share rate and actual USD credit on the existing private History page for that portfolio. Cash, total value and return reflect the credit once.
3. A verified update posts a separate adjustment linked to the original. Uncertain changes and unaffordable debits remain held. Closed portfolios stay frozen, and other portfolios retain independent balances and History.
4. Isolated full-stack verification covers a due payout and matching History, a late purchase and a post-cutoff sale, the launch-date boundary, duplicate processing and closed or unrelated portfolios. PostgreSQL and restore checks preserve the original credit, corrections and deduplication state. Required release CI passes.
5. Read-only evidence from the deployed production version confirms current source coverage and actual event ingestion. A real eligible due position yields one matching cash credit and History entry. If launch has no eligible due position, the first live credit stays pending until observed and verified. Fixture payouts run in isolation.

**Plans**: TBD

**UI hint**: yes

## Progress

| Phase | Plans Complete | Status | Completed |
|---|---|---|---|
| 26. Restore verified dividend coverage and eligibility | TBD | Not started | — |
| 27. Credit dividends and verify live delivery | TBD | Not started | — |

All eight requirements map once in [REQUIREMENTS.md](REQUIREMENTS.md).
