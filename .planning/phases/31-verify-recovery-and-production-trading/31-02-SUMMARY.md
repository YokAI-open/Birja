---
phase: 31-verify-recovery-and-production-trading
plan: "02"
subsystem: bond-release-readiness
tags: [bonds, scheduler, postgresql, tls, recovery]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Reviewed bond market state, qualification, and restricted settlement functions
provides:
  - One packet and admitted-state check for both reviewed bond categories
  - Verified-TLS scheduler prestart and current settlement-cycle evidence
affects: [31-03, 31-04, 31-05]
tech-stack:
  added: []
  patterns: [Read-only PostgreSQL checks, atomic container-local cycle evidence]
key-files:
  created: [backend/app/tasks/bond_release_status.py, backend/tests/test_bond_release_status.py]
  modified: [backend/app/services/bond_markets.py, backend/app/tasks/scheduler.py, backend/tests/test_scheduler_loop.py, deploy/backup-snapshot.py]
key-decisions:
  - Reuse order qualification for both readiness modes and require coverage at the next actual open when a market is closed.
  - Use the actual bounded payment cycle outcome and bind it to the process start of the active scheduler container.
requirements-completed: [BOND-19, BOND-20]
duration: 15min
completed: 2026-12-07
---

# Phase 31 Plan 02 — Bond Admission and Scheduler Readiness

**One read-only CLI verifies the two reviewed bond inputs and confirms whether the restricted scheduler completed a current settlement scan.**

## Task commits

1. Admission tests and shared checks landed in `450363d2` and `3dd3b4be`.
2. Scheduler evidence tests and implementation landed in `7eec5368` and `8127a23a`.

## Release interfaces

- `python -m app.tasks.bond_release_status check-packets --treasury-quote PATH --treasury-contract PATH --corporate-quote PATH --corporate-contract PATH` checks both normalized packet pairs using current UTC. It validates the reviewed grade, compatible terms and source evidence, observed date, calendar coverage and applicable execution cutoff. A closed market qualifies only while its current inputs and next admissible open both qualify.
- `python -m app.tasks.bond_release_status check-admitted` uses `birja_app` with verified TLS, a bounded read-only transaction, exact schema `0031` and database time. The JSON reports `status`, `checked_at`, `revision` and two `issues`. Each issue reports `issue_key`, `category`, `status`, `reason`, `version_id`, `input_digest`, `contract_review_id`, `contract_digest`, `observed_on`, `valuation_date`, `model_version`, `clean_per_100`, `next_open_at` and `expires_at`. Packet mode leaves installed IDs and revision null. The digests describe the canonical input and normalized contract.
- `python -m app.tasks.bond_release_status check-scheduler --prestart` uses `birja_scheduler` with verified TLS, exact schema `0031` and a read-only candidate query with limit `1`. It reports effective daily capture configuration and whether the queue is empty or due.
- `python -m app.tasks.bond_release_status check-scheduler` also verifies the current settlement marker. Run it as the scheduler service user in the running scheduler container. Its JSON adds `mode`, `cycle_completed_at` and `cycle`, including attempted, posted, replayed, refused, unchanged and retried counts. The process writes the owner-only marker atomically at `/tmp/birja-bond-settlement-cycle.json` after the bounded bond payment scan. Readiness requires the active PID 1 namespace and start tick, the same capture configuration and a marker less than 150 seconds old. A completed empty queue is `cycle_completed`. Unavailable, failed, refused and stale scans have separate results.
- All three commands exit `0` only for `status: ready`. Refusals report finite reasons and omit provider payloads, database connection details and credentials. Host release, artifact and routing verification belongs to Plans 31-04 and 31-05.

## Verification

- The guarded Phase 31 PostgreSQL and Redis pair passed 96 readiness, market API, settlement scheduler and scheduler-loop tests. `app/tasks/scheduler.py` retained 100% branch coverage across 286 statements and 72 branches.
- A separate disposable PostgreSQL fixture with a synthetic CA passed verified-TLS prestart at schema `0031`. It then ran the real bound payment scan as `birja_scheduler` inside the runtime image. A command in the same container reported `ready`, `cycle_completed`, an empty queue, daily capture enabled and zero payment attempts. The scratch stack was removed after the witness. The original guarded pair remains available for the next plans.
- Ruff and format checks passed for all five planned Python files. Mypy passed for all 170 application source files. Four snapshot contracts passed, and the affected current recovery pins match the exact runtime file bytes.

## Deviations and remaining verification

- The current `0031` recovery source map includes the new readiness module and the revised market and scheduler bytes. Historical source pins were preserved so older recovery evidence remains independently checkable.
- The disposable TLS launcher needed to run from the runtime image's `/app` module path and use the standard synthetic migration settings. These adjustments were confined to the scratch fixture.
- The plan verifies the local components for BOND-19 and BOND-20. Production-shaped acceptance and live host readiness still depend on Plans 31-04 and 31-05.

## Self-Check: PASSED

Both task commit pairs are in the phase branch. The five planned files and matching recovery pins are present, Git diff validation passed, and the changes contain no tracked deletions.
