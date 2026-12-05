---
phase: 26
status: candidate
recorded: 2026-12-05
---

# Phase 26 candidate and Phase 27 handoff

## Evidence binding

The Phase 26 application tree is `20a442760e5b3130d13debcbe58b7fec408448e8`.
The recovery candidate is `3d7e965a531bae580d4dafeeb0dff4581a4f1865`,
repository tree `4646a788304fcbc27b2b9c03f960253297fcc4b7`. It adds an exact
0028 source profile for the reviewed dividend evidence module alongside the
original profile. The 0028 schema, SQL and roles are identical in both
profiles. Independent review and 40 recovery contract cases passed. The candidate
rejects expired campaign targets and contradictory replay intervals. The
eligibility check accepts shared catalog intervals from an earlier listing
origin when the current per-listing policy still matches. The
first candidate failed before archive creation because only the original
module digest was recognized.

## Isolated verification

- The Phase 26 scope, economics and ownership tests cover both the featured
  and catalog stock paths, including share cutoffs, reviewed splits,
  pre-launch positions, and correction or conflict holds. The scheduled
  dispatch and direct task both enforce the posting switch. See the
  [task-level validation record](26-VALIDATION.md).
- The synthetic two-cohort qualification traversed guarded REST and replay
  work with a saved attempt ledger. It checked the exact event evidence and
  compared cash, payment, adjustment and History state before and after the
  run. See the [qualification contract](26-03-SUMMARY.md).
- Six integrated qualification, eligibility and renewal cases passed on
  the candidate. The regression initially failed for short proof lifetime
  and contradictory replay evidence. It now covers staged targets, cached
  proof expiry and the featured and catalog ownership paths.
- Five Playwright dividend History journeys passed in an owned synthetic
  Compose project. They include a real restricted test credit, History and
  replay safety, portfolio switching and no-credit uncertainty.
- Recovery preflight passed 172 cases on this candidate. The prior candidate
  passed its restricted dividend SQL and quarantine restore. Current backend
  coverage and the exact recovery receipt are in progress.
- Hosted CI remains pending for the feature checkout.

The first broad backend run used isolated database ports with a shared
Docker socket. Two old migration test cases applied synthetic role setup on
an existing local test database, `birja-test-postgres-1`. That test database
is separate from production. The broad retry used owned Docker and
containerd sockets inside independent mount and network namespaces and new
datastore instances.

## Launch handoff

`dividend_launch_eligibility(db, event_id, *, launch_date, account, server,
catalog)` returns held, forecast, launch-excluded, verified-empty and verified
outcomes. The verified result binds source and event identity, immutable
revision and entitlement IDs, current observation and coverage, verified
amount and cutoff, and the active portfolio and ownership evidence. The
holding quantity includes eligible pre-launch purchases and excludes purchases
at or after the cutoff.

`stock_dividend_launch_date` is a fixed New York civil date with an inclusive
payable-date condition. Phase 27 selects the production date and rechecks
terms, current observation and scope, coverage, ownership, paid lineage and
historical cutoff when the locked cash transaction executes. Observation-only
rollover requires an immutable SQL successor with featured and catalog
parity, restricted grants and exact recovery evidence. The current cash
procedure refuses rollover observations from a different source generation.

Phase 26 keeps posting disabled. Deployment and the first real matching cash
and History credit belong to Phase 27. The current provider-grant expiry and
real-event qualification status are tracked in the
[live qualification record](26-LIVE-QUALIFICATION.md).
