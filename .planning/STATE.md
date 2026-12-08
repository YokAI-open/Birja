---
gsd_state_version: 1.0
milestone: v1.7
milestone_name: U.S. Bond Trading
status: executing
stopped_at: Phase 31 plans 01–06 passed locally. Birja 0.12.0 is published and the exact main recovery artifact is verified. Plan 07 is preparing the release back-merge.
last_updated: "2026-12-08T11:36:51Z"
last_activity: 2026-12-08 -- Published Birja 0.12.0 after six main checks and independent archive verification
progress:
  total_phases: 4
  completed_phases: 3
  total_plans: 29
  completed_plans: 26
  percent: 90
---

# Project State

## Project Reference

Core value: Make a trade at a real, recent price and see its value and
return to the cent. [Project](PROJECT.md)

Current focus: Execute Phase 31 encrypted recovery through schema 0031,
validate the exact release and confirm both bond categories on the serving site.
[Project](PROJECT.md#current-milestone-v17-us-bond-trading)

## Current Position

Phase: 31 (Verify recovery and production trading) — EXECUTING
Plan: 7 of 9 (6 plans verified locally)
Status: Preparing Birja 0.12.0 back-merge
Last activity: 2026-12-08 -- Published Birja 0.12.0 after six main checks and independent archive verification

Progress: 3 of 4 phases complete.

## Bond source qualification

Phase 28 verified BOND-01 and BOND-02. At the recorded source clock, the
minimum simulated buy cost $100.66 for Treasury `91282CRQ6` and $1,917.86
for Northern Trust `US665859AY02`. Both prices reproduced in independent
offline runs. Phase 29 must use current inputs and requalify each valuation,
preview and fill under the applicable calendar and entitlement rules.
[Qualification](phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md) ·
[Verification](phases/28-qualify-bond-sources-and-prices/28-VERIFICATION.md)

## Bond trading candidate

Phase 29 verified BOND-03 through BOND-11. The compiled Chromium candidate
at `3a6f35c1` made four simulated fills on schema `0030`, recovered an
original receipt after response loss, and preserved shared cash and existing
screens. Phase 30 uses retained post-lock fill timestamps and exact face, basis
and price facts to calculate ownership and show exact History.
[Candidate](phases/29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md) ·
[Verification](phases/29-trade-bonds-in-existing-portfolios/29-VERIFICATION.md)

## Bond settlement candidate

Phase 30 verified BOND-12 through BOND-17 at `6a4e0836` on schema `0031`.
The ordinary scheduler posted coupons and principal once, and the compiled
Portfolio, daily value and History reconciled the results. A logical restore
preserved the receipts, and replay did not add cash. Phase 31 must verify the
successor encrypted recovery from retained `0029` through `0031`, required
hosted CI and readiness with real inputs on the serving host.
[Candidate](phases/30-settle-coupons-and-redemption/30-CANDIDATE.md#final-source-after-code-review) ·
[Verification](phases/30-settle-coupons-and-redemption/30-VERIFICATION.md)

## Previous dividend milestone

v0.11.0 is live at `c558d7d`. The dividend scheduler reported `ready` on
schema `0029`, with its launch date bound to December 6, 2026 in New York.
The deployed source review and first actual credit remain open under
Phases 26 and 27. [Handoff](milestones/v1.6-OPEN-HANDOFF.md)

## Accumulated Context

### Decisions

- The owner approved BOND-01 through BOND-20 for nominal USD Treasuries
  and reviewed U.S. corporate bonds. The simulator may use explicitly
  labelled model prices from verified market yields. Bond trades use
  the selected private portfolio, immediate virtual settlement and zero
  fees or added spread. [Requirements](REQUIREMENTS.md)

- The owner approved DIV-06 through DIV-13 and the two-phase roadmap.
- The configured production launch date uses `America/New_York`. A verified
  payable date on or after launch qualifies for processing. Historical
  ownership and processed splits determine eligibility at the event cutoff,
  including qualifying pre-launch holdings.

- Production read-only verification records source coverage and actual event
  ingestion. The first live cash credit and History entry require an eligible
  due position. If launch has none, that verification stays pending.

### Blockers and Concerns

The 2026-12-04 read-only check on production v0.10.0 (`ad67c34`) found
expired corporate-action and reference admissions for featured and catalog
stocks, a failed first scheduled renewal, and zero entitlements or payments.
The 2026-12-05 read-only check confirmed expired corporate-action and
reference grants and a guarded restore failure in the first renewal
attempt. A later restore succeeded. Current attribution of the underlying
failure and a live source run remain pending. Phase 27 subsequently bound
the launch date on production v0.11.0. [Handoff](milestones/v1.6-OPEN-HANDOFF.md)

The renewal recheck verified the existing paper account and sole-owner
scope. The matching NYSE December 4 file returned HTTP 404. Nasdaq and
CAT validated for December 4 while the published NYSE file validated for
December 5. That test used the previous release. [Renewal recheck](phases/26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md#renewal-recheck-on-december-5)

## Carried Context

- The existing ownership and dividend accounting paths have isolated proof.
  [Phase 8 verification](phases/08-corporate-action-safe-ownership/08-VERIFICATION.md) ·
  [Phase 10 verification](phases/10-dividend-cash-and-event-history/10-VERIFICATION.md)

- v1.5 Phases 22–25 are preserved with their release and verification
  evidence. [Archived roadmap](milestones/v1.5-ROADMAP.md) ·
  [Archived state](milestones/v1.5-STATE.md)

- v1.4 acceptance and closeout are still open. Phase 7 owner acceptance is
  closed. [Phase 21 handoff](milestones/v1.4-OPEN-HANDOFF.md) ·
  [Deferred work](DEFERRED.md)

- v1.3 Phases 16 and 17 are verified. [v1.3 audit](v1.3-MILESTONE-AUDIT.md)

## Quick Tasks Completed

| ID | Task | Date | Status | Details |
| --- | --- | --- | --- | --- |
| 261127-pvp | Private sign-in and personal stock data | 2026-11-27 | Local tests passed. Production pending. | [Quick task](quick/261127-pvp-restrict-birja-access-with-an-editable-e/261127-pvp-SUMMARY.md) |

## Session

Last Date: 2026-12-08
Stopped at: Phase 31 plans 01–06 passed locally. Birja 0.12.0 is published and the exact main recovery artifact is verified. Plan 07 is preparing the release back-merge.
Resume file: phases/31-verify-recovery-and-production-trading/31-07-PLAN.md
