---
phase: 32-qualify-precious-metal-sources-and-prices
reviewed: 2026-12-10T13:50:02Z
depth: standard
source_commit: f7d38e04f8ef758cd84bf4bee6ed5fee646f1ebe
files_reviewed: 3
files_reviewed_list:
  - backend/app/services/metal_qualification.py
  - backend/app/tasks/metal_qualification.py
  - backend/tests/test_metal_qualification.py
findings:
  critical: 1
  warning: 4
  info: 0
  total: 5
status: issues_found
resolution_status: resolved
repair_commit: 984833f9
---

# Phase 32 code review

## Summary

Reviewed exact decimal normalization and settlement, fixed-route collection,
usage and timing checks, and offline replay. The recorded daily sample's
prices and timestamps are consistent with the arithmetic and selected source
date. The findings concern replay validation and later collection attempts.

## Resolution

Commit `984833f9` fixed CR-01 and WR-01 through WR-03. WR-04 is recorded in
the Phase 33 handoff with a required transport-size decision for the growing
daily file. The focused metal, bond and stock checks passed after repair.
[Repair evidence](32-02-SUMMARY.md) · [Independent verification](32-VERIFICATION.md)

## Narrative Findings (AI reviewer)

### CR-01 — BLOCKER — A round can dispatch a request after its grant expires

[Round preflight](../../../backend/app/tasks/metal_qualification.py#L283) checks
collection authority once before a round reserves requests. The loop later
awaits each request sequentially. A later grant can expire while an earlier
route is still fetching, and the next request still starts. This breaks the
plan's current-authority condition even when the response is subsequently
refused for retention. [Per-route dispatch](../../../backend/app/tasks/metal_qualification.py#L638)

Recheck the exact grant with the current UTC clock immediately before each
dispatch. Preserve the existing durable reservation and record a stable
skipped result with no HTTP request when the grant has expired. Use a mocked
round where the first route advances the clock past the second grant's expiry.

### WR-01 — WARNING — Replay accepts a WorldSpotRate full-day close before the day ends

The CSV collector uses the previous UTC date. The replay path validates a
packet through generic daily checks that only require `published_at` to follow
`observed_at`. WorldSpotRate stores `observed_at` at the start of the price
date, so replay can accept an inconsistent WorldSpotRate packet whose claimed
publication bound is on that same date. The provider publishes only finished
UTC dates. [Generic daily check](../../../backend/app/services/metal_qualification.py#L317) ·
[Replay evaluation](../../../backend/app/tasks/metal_qualification.py#L211) ·
[WorldSpotRate daily dataset](https://worldspotrate.com/data/)

Bind the exact WorldSpotRate full-day price basis to UTC date precision and
require its `published_at` bound to be at or after the following UTC midnight.
Prove that replay refuses a same-day bound and accepts the boundary midnight
for this source. Other daily fixing policies can have different publication
times.

### WR-02 — WARNING — The campaign schema cannot hold all seven fixed routes

There are seven supported routes. The review schema limits the grant tuple to
six, even if routes are assigned to different rounds. The qualification had
to account for its seventh route in a second reservation store. A campaign
using all seven cannot enforce the combined 24-attempt ceiling mechanically.
[Route registry](../../../backend/app/tasks/metal_qualification.py#L77) ·
[Campaign schema](../../../backend/app/tasks/metal_qualification.py#L109)

Limit the grant tuple to `len(ROUTES)` and retain unique-route checks, round
assignment and the 24-attempt cap. Cover a seven-route review split across
multiple rounds in the same reservation directory.

### WR-03 — WARNING — A rate-limited provider can receive further requests in the round

`_attempt` records HTTP 429 as `provider_rate_limited`, but the dispatch loop
still calls later routes on that host. Standard Bullion shares its anonymous
limit across routes per IP. A configured bundle, raw and history round can
continue placing requests after the provider has reported that shared limit.
[Status handling](../../../backend/app/tasks/metal_qualification.py#L588) ·
[Dispatch loop](../../../backend/app/tasks/metal_qualification.py#L655) ·
[Standard Bullion limits](https://standardbullion.com/market-data#data-api)

Skip later requests for a rate-limiting host for the remainder of the round
and record their stable skipped results. Other providers may continue. Keep
the reservation count conservative and check both paths with mocked responses.

### WR-04 — WARNING — The campaign's CSV limit has a known expiry if reused for production

The selected endpoint publishes the complete daily history and grows by one
row per day. At the observed 3,820 bytes across 24 rows, the shared 64 KiB
limit would be reached after roughly 410 rows at a similar row size. The
campaign accepts this sample, but the limit needs an explicit production
decision before the same collector becomes the only runtime source.
[Response bound](../../../backend/app/tasks/metal_qualification.py#L41) ·
[Measured daily sample](32-QUALIFICATION.md#selected-daily-reference) ·
[WorldSpotRate dataset growth](https://worldspotrate.com/data/)

Retain the campaign's 64 KiB bound. Record a Phase 33 action to verify a
documented date-window endpoint or define a separate bounded production CSV
budget with enough verified history headroom and an oversized-response alert.
