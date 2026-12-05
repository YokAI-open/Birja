---
phase: 27
slug: credit-dividends-and-verify-live-delivery
status: reviewed
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-05
---

# Phase 27 — Validation strategy

## Test infrastructure

Use the pinned pytest, Vitest, Playwright and PostgreSQL operations suites.
Use the Phase 26 isolated Docker environment pattern, including independent
socket, stack and port ownership for role and recovery tests. Keep all
fixtures, credentials, archives and databases in the isolated environment.
The CI release gate uses the existing jobs and exact release inputs.

## Verification map

| Requirement | Fast feedback | Integrated evidence |
|---|---|---|
| DIV-09 | `cd backend && uv run --locked pytest -q tests/test_dividend_launch_eligibility.py tests/test_dividend_scheduler.py tests/test_dividend_payments.py tests/test_dividend_launch_authority.py` | Phase 27 successor and restricted PostgreSQL fixtures for both cohorts, exact once, catch-up, New York launch/payable boundaries and renewed proof after waits. Keep `bash deploy/tests/test-db-operations.sh --dividend-sql` for retained 0014 diagnostics. |
| DIV-10 | `cd frontend && npm run test -- src/components/HistoryEventDetails.test.tsx src/pages/HistoryPage.test.tsx` and backend scoped History tests | `python3 deploy/tests/run-stock-browser.py --suite dividends` against actual isolated scheduler, API and portfolio response. Check exact cash, total and return against the rendered event. |
| DIV-11 | `cd backend && uv run --locked pytest -q tests/test_dividend_corrections.py tests/test_dividend_concurrency.py tests/test_dividend_waits.py tests/test_portfolio_dividend_authority.py` | Verify paid lineage, held decisions, funded retry, closed roots, independent portfolios and retained originals with restricted roles. |
| DIV-12 | `python3 deploy/tests/run-portfolio-validation.py --phase 27 --suite recovery-successor --preflight` after successor runner support | Run the exact successor campaign and verify its receipt. Restore original/correction and launch policy with correct ACLs, rerun with zero duplicate cash, and exercise compatible rollback. Require green hosted release CI. |
| DIV-13 | Validate unchanged Phase 26 receipt and require current source evidence. Run production preflight against selected release and actual host configuration at cutover. | Observe deployed bounded ingestion and current featured/catalog coverage. Observe the first real eligible credit in private History and its exact portfolio effect. Record pending where no eligible event is due. |

## Fixture prerequisites

- Extend the existing restricted-role PostgreSQL fixtures with the
  protected launch binding and current admissions, retained observations,
  completed coverage and verified historical snapshots for both cohorts.
  Preserve exact predecessor fixtures for the 0028 compatibility path.
- Extend the dividends browser fixture to drive the normal scheduler
  against isolated retained source rows. Use a due dividend, a late
  purchase, sale after cutoff, a closed root, an unaffected portfolio
  and a complete valuation with deterministic marks.
- Add the exact 0029 profile and runner checks for retained restore,
  launch binding, lineage, replay, grants, roll-forward and rollback.
  Use the checked-in 0028 archive profile for predecessor verification.
- Advance ordinary current-head test fixtures and dev-image authority
  smoke to 0029. Preserve pinned 0028 daily-schema and recovery checks.
- Prepare these fixture changes in the first task that consumes them. No
  new test infrastructure or dependencies are planned.

## Per-task verification

| Task | Wave | Requirement | Threat | Planned check |
|---|---|---|---|---|
| 27-01-01 | 1 | DIV-09 | T-27-01 | `test_dividend_launch_policy.py` on owned PostgreSQL, including both empty-policy refusals. |
| 27-01-02 | 1 | DIV-09, DIV-12 | T-27-01 | Current 0029 migration, fixture and role grants and separate retained 0028 schema assertions before consuming the ledger tests. |
| 27-01-03 | 1 | DIV-09, DIV-11 | T-27-02, T-27-03 | `test_dividend_launch_authority.py` and existing restricted payments, concurrency, corrections and wait suites. |
| 27-02-01 | 2 | DIV-09 | T-27-04 | `test_stock_dividend_activation.py` and configuration/scheduler readiness regression. |
| 27-02-02 | 2 | DIV-09, DIV-11 | T-27-05 | `test_dividend_scheduler.py`, exact successor funds and catalog schema compatibility. |
| 27-03-01 | 3 | DIV-10, DIV-11 | T-27-06 | `test_portfolio_scoped_history.py`, catalog History and event API. |
| 27-03-02 | 3 | DIV-10, DIV-12 | T-27-07 | Dividends browser suite with normal posting and existing History component suites. |
| 27-04-01 | 3 | DIV-12 | T-27-08 | `test-portfolio-recovery-contracts.py` for exact payload profiles and archived predecessor. |
| 27-04-02 | 3 | DIV-09, DIV-11, DIV-12 | T-27-08, T-27-09 | Restore with posting off, then selected fresh-proof work and returned saved IDs with exact zero extra rows and cash. |
| 27-05-01 | 4 | DIV-12, DIV-13 | T-27-10, T-27-11 | Deployment compatibility, selected cutover and retained installer contracts. |
| 27-05-02 | 4 | DIV-12 | T-27-10 | CI and successor runner contracts, exact preflight and CI ordinary dev fresh/upgrade lane on the locked image. |
| 27-05-03 | 4 | DIV-12 | T-27-10, T-27-11 | Exact same-archive isolated recovery and authenticated receipt. |
| 27-06-01 | 5 | DIV-12, DIV-13 | T-27-12 | Exact receipt authentication and existing operational decisions. |
| 27-06-02 | 5 | DIV-12, DIV-13 | T-27-12 | Exact hosted CI and deployed read-only staged status. |
| 27-06-03 | 5 | DIV-13 | T-27-13 | Deployed readiness, real event and scoped cash/History or first-credit pending receipt. |

These are planned checks. Each plan lists the runnable command and
stage-specific prerequisites. Newly introduced checks are prepared by the
owning task before implementation is accepted.

## Sampling

Run the task-specific automated check before recording its result. At
integration, run the focused real-PostgreSQL and full-stack dividends
suites, affected coverage and type checks, and exact archive campaign.
Reuse Phase 26 receipts for matching unchanged inputs. Capture current
commands, observed durations, candidate identity and receipts during
execution. Hosted required CI runs before merge and release.

## Plan review

Independent review confirmed all 15 task checks and five requirement
links on 2026-12-05. Fixtures and execution results remain pending.

## Production observation

Use existing protected access and sanitized read-only evidence. Source
expiry, recent successful sweeps and event ingestion support readiness.
Complete the separate first-credit receipt when a real eligible holding
reaches a verified payable date. Isolated fixture credits establish the
software result before release.

[Research and commands](27-RESEARCH.md#validation-architecture) ·
[Phase 26 live qualification](../26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)
