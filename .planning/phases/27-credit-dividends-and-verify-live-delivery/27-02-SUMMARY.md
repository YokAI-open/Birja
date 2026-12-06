---
phase: 27-credit-dividends-and-verify-live-delivery
plan: "02"
subsystem: dividend-scheduler-activation
tags: [postgresql, dividends, scheduler, corporate-actions]
requires:
  - phase: 27-01
    provides: Protected 0029 launch date and restricted current-source cash effects
provides:
  - Read-only activation check and authenticated migrator binding command
  - Bounded, launch-aware dividend discovery and durable catch-up for both cohorts
  - Admitted current 0029 and retained 0028 catalog operator paths
affects: [27-03, 27-04, 27-05, 27-06]
tech-stack:
  added: []
  patterns: [verified startup settings, bounded keyset discovery, restricted financial dispatch]
key-files:
  created:
    - backend/app/tasks/stock_dividend_activation.py
    - backend/tests/test_stock_dividend_activation.py
  modified:
    - backend/app/core/config.py
    - backend/app/tasks/dividends.py
    - backend/app/tasks/stock_catalog_import.py
    - backend/tests/test_dividend_scheduler.py
    - backend/tests/test_dividend_launch_authority.py
key-decisions:
  - "Check the protected launch day inside the normal worker before every bounded discovery pass, including calls from controlled fixtures."
  - "Keep paid anchors in a separate queue for holds and exact adjustments when a replacement entitlement is unavailable."
  - "Scope discovery to the configured owner when the private feed is personal, and preserve the existing collection and portfolio daily-value lanes."
requirements-completed: [DIV-09, DIV-11]
duration: approximately 18 min
completed: 2026-12-05
---

# Phase 27 Plan 02 — Dividend activation and bounded posting

The normal scheduler verifies its restricted database connection, configured
date and protected New York launch record before it discovers eligible cash
work. The worker keeps collection independent and revisits overdue verified
events and paid-anchor adjustments within the existing cycle limits.

## Execution

| Task | Result | Commits |
|---|---|---|
| 27-02-01 | Admit a posting request with action collection and a strict date. Check actual schema, scheduler role and launch policy, and bind through the authenticated TLS migrator. | `b7ee112`, `4b56c2e` |
| 27-02-02 | Recheck readiness per cycle, discover due active portfolios or paid anchors within the launch window, and resume after renewed source evidence. Preserve retained catalog compatibility. | `31c1eb7`, `d9af0f9` |

## Verification

- 115 isolated configuration, activation and scheduler cases passed,
  including the 0027 daily-capture predecessor and the admitted 0028 and
  0029 daily consumers. Config RED confirmed production was previously
  closed and missing activation inputs were accepted in isolated settings.
- The 71-case isolated financial run initially passed 70 cases. The other
  case used a reserved `.test` mailbox with the real allowlist parser.
  A valid synthetic mailbox passed in a 15-case focused rerun with
  the final activation readback and mismatch regression. Combined evidence
  covers every case from the financial run, including retained 0028 and
  current 0029 catalog operator admission.
- Both cohorts refused stale work after admission renewal, then the normal
  worker selected and paid the same eligible work after the completed
  refresh. Restart replay retained both original payment IDs and cash.
  Pre-launch and future terms caused no dispatch. Real account contention,
  paid-anchor holds, funded retry, closed roots and owner-specific discovery
  also passed.
- Branch coverage was 100% in `backend/app/tasks/dividends.py` in the financial
  run. The final targeted run measured 100% statement and branch coverage
  in `backend/app/tasks/stock_dividend_activation.py`.
- Ruff lint and format across `app` and `tests`, mypy for all 154 application
  source files, and `git diff --check` passed.

The PostgreSQL and Redis tests ran on disposable Docker instances in owned
mount and network namespaces. The full exact release and deployed TLS
rehearsal remain part of the successor qualification plans.

## Deviations from plan

- **[Rule 2] Apply readiness inside the worker.** The existing scheduler
  dispatch already separates collection from posting. The same guard now
  protects normal loops and direct controlled callers without a redundant
  startup-only policy check.
- **[Rule 3] Update direct backend test callers.** Synthetic financial tests
  now pass the fixture's persisted date instead of a settings stub with two
  flags. The invalid mailbox case now uses an owned fixture email that the
  production validator accepts.

## Handoff

`python -m app.tasks.stock_dividend_activation --check` uses the selected
scheduler environment and reports `status`, `revision`, `configured_date`,
`bound_date` and `posting_enabled`. `disabled` is successful on admitted
0029 and permits staged collection. `ready` means the configured date
matches the protected binding and the personal collection rule passes.
Unexpected states return nonzero.

`python -m app.tasks.stock_dividend_activation --bind --launch-date YYYY-MM-DD`
uses the restricted migrator connection with the existing verified production
CA and the database's fixed-date checks. The command returns `bound` after
commit. Controlled successor fixtures should supply their seeded date to
`SchedulerSettings` and use the restricted scheduler connection. Phase 26
live qualification still precedes production posting.

## Self-Check: PASSED

All named task commits and primary activation, worker and verification files
exist in the local feature branch.
