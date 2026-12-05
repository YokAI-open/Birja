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
- Recovery preflight passed 172 cases on this candidate. The restricted
  dividend SQL test passed real PostgreSQL ledger checks and quarantine
  restore on the candidate build. The complete recovery suite and the
  separate receipt authentication passed on the exact candidate.
- Ruff lint, Ruff formatting for 355 files and mypy for 153 source files
  passed. The browser and recovery contract checks passed 12 and 40 cases.

## Backend tests and branch coverage

The complete isolated run at `3d7e965` passed 4,298 of 4,299 selected cases.
The remaining replay fixture reproduced an odd interval whose midpoint
leaves one microsecond at the end. Commit `5839b630e8dc634182465559e501eee272a5bc33`
adds deterministic checks for both interval lengths and expands the refusal
regressions. Both revisions have the exact same application tree.

Together the passing isolated runs cover all 4,329 cases collected from the
updated test checkout. The additional runs validated the replay fixture and
the new authority, source, continuity and eligibility cases. Combined branch
coverage met the repository's configured gates of 80% overall and 100% on
the critical paths. The measured values were 93.018% overall and 100.000%
critical. The critical report includes 7,119 statements and 2,378 branches.
GSD's schema drift check passed.

## Authenticated recovery receipt

The seven local stages used one `deploy-recovery-v9` archive and the exact
tested source `3d7e965a531bae580d4dafeeb0dff4581a4f1865`.
The archive SHA-256 is
`005b0db88ebcbcf8bbffbc2007b6acf2934849ddab0758a1ca3373ef881f5f87`.
The `status.json` SHA-256 is
`7059df9eac58f8cdd8d54a7c09ac7345a548e9575005a74675d2188cac2dbb1f`.
The backend build-context SHA-256 is
`b0e7c4dc27653de9f961352fedcfe3139e3752bc5971c076b5a52d66c470cae0`.

| Stage in execution order | Result |
| --- | --- |
| Image transition | Passed and authenticated |
| Retained archive round trip | Passed and authenticated |
| Encrypted cold restore on revision 0028 | Passed and authenticated |
| Restricted PostgreSQL roles | Passed and authenticated |
| Upgraded TLS deployment | Passed and authenticated |
| Fresh TLS deployment | Passed and authenticated |
| Selected rollback and same-archive recovery | Passed and authenticated |

`--verify-successor-receipt` returned both digests on the clean tested
checkout. The test-only commit `5839b63` was qualified separately against
the same application tree. The candidate receipt is scoped to its exact
checkout and build context. Hosted CI remains a release checkpoint.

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
