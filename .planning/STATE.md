---
gsd_state_version: 1.0
milestone: v1.6
milestone_name: Live Stock Dividends
current_phase: 27
current_phase_name: Credit dividends and verify live delivery
status: release_preparation
stopped_at: PR #64 merged into develop at 6425e4e. Release 0.11.0 and live delivery pending.
last_updated: "2026-12-06T11:12:03Z"
last_activity: 2026-12-06 -- Merged the verified dividend implementation
progress:
  total_phases: 2
  completed_phases: 0
  total_plans: 12
  completed_plans: 10
  percent: 83
---

# Project State

## Project Reference

Core value: Make a trade at a real, recent price and see its value and
return to the cent. [Project](PROJECT.md)

Current focus: Release the verified dividend candidate, activate the
private deployment and check live corporate-action evidence after release. [Roadmap](ROADMAP.md) ·
[Requirements](REQUIREMENTS.md)

## Current Position

Current Phase: 27
Current Phase Name: Credit dividends and verify live delivery
Total Phases: 2
Plan: 27-06 release and live delivery, 5 of 6 plans verified
Status: PR #64 passed all six CI checks and merged into develop at `6425e4e`. Release and live qualification are pending.
Last activity: 2026-12-06 -- Merged the verified dividend implementation

Progress: 83% [████████░░] across 12 plans. Phase 26 is 5/6 verified.

## Phase 27 execution

Six plans across five waves passed independent plan review. Waves 1–4
can use the locally verified Phase 26 handoff. Production will stage the
new scheduler with posting off during migration. The owner selected
activation after the protected readiness check and independent live source
qualification after release. Payments still require current proof per
event. The first live credit will be recorded when a real eligible position
becomes due.
[Plans](ROADMAP.md#phase-27-credit-dividends-and-verify-live-delivery) ·
[Validation](phases/27-credit-dividends-and-verify-live-delivery/27-VALIDATION.md)

Plan 27-01 passed isolated PostgreSQL verification of the fixed New York
launch date, retained schema compatibility, current-proof cash effects,
corrections and same-payment replay.
[Plan 27-01 evidence](phases/27-credit-dividends-and-verify-live-delivery/27-01-SUMMARY.md)

Plan 27-02 passed isolated configured-date, role, restart and
renewal/catch-up checks for both stock cohorts. Activation and the dividend
worker reached 100% statement and branch coverage in the targeted run.
[Plan 27-02 evidence](phases/27-credit-dividends-and-verify-live-delivery/27-02-SUMMARY.md)

Plans 27-03 and 27-04 verified all six dividend browser journeys, exact
selected-portfolio cash/value/return, fixed a zero-share original History
row, and proved safe exact-v10 restore and replay. The retained v9
0028 archive authenticated independently.
[Plan 27-03 evidence](phases/27-credit-dividends-and-verify-live-delivery/27-03-SUMMARY.md) ·
[Plan 27-04 evidence](phases/27-credit-dividends-and-verify-live-delivery/27-04-SUMMARY.md)

Plan 27-05 passed independent code review, the stock catalog browser suite,
exact preflight and all seven recovery stages on `12ad69c`. The detached
checkout reauthenticated the same archive and receipt. The verified GitHub
`develop` base is `a183d9b`.
[Candidate](phases/27-credit-dividends-and-verify-live-delivery/27-CANDIDATE.md) ·
[Plan 27-05 evidence](phases/27-credit-dividends-and-verify-live-delivery/27-05-SUMMARY.md) ·
[Live delivery](phases/27-credit-dividends-and-verify-live-delivery/27-LIVE-DELIVERY.md)

## Performance Metrics

Zero of two phases complete. The two first-wave plans passed their
targeted checks. The integrated runtime build and 107 PostgreSQL-backed
tests passed on `8a5ea7e`. Wave 2 added bounded recovery of source work. Its
runtime build and 31 integrated tests passed on `23fb2a7`. Wave 3 added
source health and the historical launch handoff. Its runtime build and
nine integration cases passed on `1325061`. Candidate `3d7e965` and its
test-only follow-up `5839b63` verified all 4,329 current backend cases with
93.018% overall and 100% critical coverage. Five browser journeys passed.
The exact `3d7e965` archive passed all seven recovery stages and receipt
authentication. Both live stock cohorts still need qualification.
[Plans](ROADMAP.md#phase-26-restore-verified-dividend-coverage-and-eligibility) ·
[Validation](phases/26-restore-verified-dividend-coverage-and-eligibility/26-VALIDATION.md) ·
[Candidate](phases/26-restore-verified-dividend-coverage-and-eligibility/26-CANDIDATE.md)

## Accumulated Context

### Decisions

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
failure and a live source run remain pending. The launch date awaits
Phase 27 production configuration. [Project baseline](PROJECT.md#current-milestone-v16-live-stock-dividends)

The renewal recheck verified the existing paper account and sole-owner
scope. The matching NYSE December 4 file returned HTTP 404. Nasdaq and
CAT validated for December 4 while the published NYSE file validated for
December 5. The deployed scheduler combines collection and posting under
one enable flag. [Renewal recheck](phases/26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md#renewal-recheck-on-december-5)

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

Last Date: 2026-12-06
Stopped at: PR #64 passed all six required checks and merged at `6425e4e`. Release 0.11.0 and live delivery remain pending.
Resume file: None
