---
phase: 35-verify-recovery-and-production-metal-trading
plan: "03"
subsystem: scheduler
tags: [metals, postgresql, rollout, readiness]
requires:
  - phase: 34
    provides: Exact schema 0033 and retained daily metal observations
provides:
  - One read-only readiness report for the compiled candidate and production host
  - A protected launch collection bound to its exact source, UTC day and slot
  - Default-off effective production scheduler configuration
affects: [35-04, 35-05, 35-08, 35-09]
tech-stack:
  added: []
  patterns: [coherent PostgreSQL read, durable collector claim]
key-files:
  created:
    - backend/app/tasks/metal_readiness.py
    - backend/tests/test_metal_readiness.py
    - deploy/tests/test-metal-compose.py
  modified:
    - backend/app/tasks/metal_scheduler.py
    - backend/app/services/metal_trading.py
    - docker-compose.prod.yml
key-decisions:
  - "Share the executable mark and its exclusive deadline with the existing order path."
  - "Qualify the claim under the durable reservation lock and check it again before dispatch."
requirements-completed: []
requirements-advanced: [METAL-14, METAL-16]
duration: 11min
completed: 2026-12-11
---

# Phase 35 Plan 03 metal readiness summary

The private scheduler CLI reads schema `0033` in a repeatable, read-only
PostgreSQL transaction. It reports reviewed source identity, exact marks,
the earliest executable trade deadline, and persisted collection outcomes
and upcoming slots. Ordinary orders and the report share the same mark
eligibility, including valid publication grace.

## CLI contract

Run `python -m app.tasks.metal_readiness --status` with the scheduler role.
JSON includes `schema_revision`, `checked_at`, `collection_enabled`,
`ready`, `refusals`, `review`, `markets`, `trade_valid_until`, and
`collection`. The latter contains `current_slot`, `can_advance`,
`next_slot_at`, `next_slot`, and the current and previous UTC days' slot
records. A market includes its state, mark, observation review revision and
exclusive deadline. A report that refuses readiness exits with status 1.

The protected host operation supplies a measured claim with
`--collect-once --expected-source worldspotrate --expected-utc-day YYYY-MM-DD --expected-slot {1,2}`.
The command uses the existing bounded collector, scheduler database role and
TLS settings. It validates the claim before opening the HTTP client, before
committing the actual reservation, and before dispatch. Its JSON adds
`claimed_collection_completed`. Exit 0 requires the matching slot to complete
and the full report to pass. Host-side ownership and cutover checks belong
to Plan 35-05. Tests use the module's in-process entry points with a fixed
clock and an HTTP-boundary fixture.

## Task commits

| Task | RED | GREEN |
| --- | --- | --- |
| 35-03-01 Shared readiness and execution window | `1a7c3823` | `de4d7935` |
| 35-03-02 Protected collection and production setting | `81b481c9` | `c6784f77` |

## Verification

- 32 readiness, market API, trade API and scheduler cases passed against
  owned PostgreSQL and Redis. The tests verify partial publication,
  withdrawal, wrong role, disabled collection, the exclusive price
  deadline, an exact successful claim, and zero outbound requests for
  rollover and attempts outside the claimed slot.
- One effective Compose configuration test passed for unset, true and
  false. The flag defaults to false and configures only the scheduler.
- Focused Ruff lint and formatting, mypy for the three affected source
  modules, and Git whitespace checks passed.
- Release CI and actual-host preflight remain required for METAL-14 and
  METAL-16.

## Deviations from Plan

The standard loopback Redis port was occupied. The owned test suite used the
repository's dynamic recovery-stack guard with pinned existing images and
disposable loopback ports. Its temporary network and containers were removed
after verification.

## Self-Check: PASSED

The readiness module, both test files and all four task commits are present.
