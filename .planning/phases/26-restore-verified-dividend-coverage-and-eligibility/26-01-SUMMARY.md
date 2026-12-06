---
phase: 26-restore-verified-dividend-coverage-and-eligibility
plan: "01"
subsystem: payments
tags: [dividends, scheduler, postgresql, settings]
requires:
  - phase: 10-dividend-cash-and-event-history
    provides: Retained dividend work discovery, restricted cash authority and History
provides:
  - Scheduler-only fixed New York civil launch date
  - Default-off dividend posting at scheduler dispatch and worker entry
  - Explicit isolated payout fixture opt-in
affects: [26-03, 26-05, 26-06, 27]
tech-stack:
  added: []
  patterns: [source-only collection, explicit dividend posting opt-in]
key-files:
  created: []
  modified:
    - .env.example
    - docker-compose.yml
    - docker-compose.prod.yml
    - backend/app/core/config.py
    - backend/app/tasks/scheduler.py
    - backend/app/tasks/dividends.py
    - backend/tests/test_config_scheduler.py
    - backend/tests/test_scheduler.py
    - backend/tests/test_scheduler_loop.py
    - backend/tests/test_dividend_scheduler.py
    - backend/tests/test_portfolio_dividends.py
    - backend/tests/test_portfolio_strategy_events.py
    - deploy/tests/dividend-execution-fixture.py
key-decisions:
  - "The launch setting holds a fixed America/New_York civil date separate from the UTC ownership coverage baseline."
  - "Phase 26 rejects production posting while the cash procedure awaits the authoritative launch boundary."
requirements-completed: [DIV-08]
duration: 14 min
completed: 2026-12-05
---

# Phase 26 Plan 01: Dividend launch configuration and posting controls summary

**Corporate-action collection can run with dividend posting disabled. The
scheduler reads a fixed New York launch date from release configuration.**

## Execution

Three tasks modified 13 files between 2026-12-05T07:31:59Z and 2026-12-05T07:46:30Z.

| Task | Result | Commits |
| --- | --- | --- |
| 26-01-01 | Scheduler settings accept a real, exact `YYYY-MM-DD` date or a typed date. An empty value leaves the launch date unset. Both Compose files pass the settings only to the scheduler. | `f24613a`, `805c8d9` |
| 26-01-02 | Scheduler dispatch requires both action and posting flags for the dividend loop, with the existing personal-collection check. The direct worker requires explicit posting opt-in before opening a database session or discovering work. | `a28c2e3`, `fd65e6f` |
| 26-01-03 | Existing isolated payout, concurrency and correction scenarios opt in at worker entry. | `31023f1` |

## Verification

The locked pytest runs used disposable PostgreSQL and Redis on their guarded
loopback ports in a private Docker network namespace.

- `tests/test_config_scheduler.py` passed 40 tests.
- `tests/test_scheduler.py tests/test_scheduler_loop.py tests/test_dividend_scheduler.py`
  passed 74 tests. A due position retained its entitlement, cash, payment and
  decision rows, and private History with posting disabled. The initial
  regression run caught the unwanted cash credit.
- `tests/test_portfolio_dividends.py tests/test_portfolio_strategy_events.py tests/test_portfolio_dividend_authority.py`
  passed 46 tests.
- Ruff lint and format passed for all nine changed backend Python files.
  Mypy passed for the three changed runtime modules.
- Both Compose documents rendered with scheduler-only dividend settings and
  the checked-in defaults. The direct worker call-site audit located every
  deliberate synthetic opt-in.
- `python3 -B deploy/tests/test-portfolio-browser-contracts.py` passed 12 offline
  contract tests. Two selected CI ops contract tests passed for the retained
  source matrix and the dividend authority requirements.

## Recovery fixture and handoff

The working-tree fixture SHA-256 changed from
`bb79e45058cc6df1b7dd227bc48835230dd06cfabd7b11f12424b6a4f16b2352` to
`152e01ed07f56528985de763397a9965785accdb753f7e94f133ed2bdbf88a68`.
The retained archive still authenticates fixture blob
`74c3fda06e53b141cfcecfa92b082419d208fd95` against archive SHA-256
`1f3a8539a796aa8fdedbc79153e449035f90a06d715c6b2e4c667caed019ae85`.
The current embedded program compiled and its existing isolated guards remain
in place. Plan 26-06 owns actual browser and recovery verification against
the current image and fixture.

Plan 26-05 uses the fixed date to determine eligibility for the handoff.
Phase 27 owns setting the production date and enforcing the payable-date
floor at the cash procedure before enabling posting.

## Execution adjustments

The first disposable runner lacked the OpenSSL command used by the existing
TLS test fixture. The orchestrator supplied it through the locked isolated
runner, and the complete settings suite passed with the repository TLS
fixture intact.

## Self-Check: PASSED
