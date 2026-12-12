---
phase: 34
slug: reconcile-metal-holdings-and-history
status: complete
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-10
---

# Phase 34 — Validation Strategy

The tests exercise the normal private API, daily scheduler, closure and
compiled frontend with disposable PostgreSQL and Redis. Use the same
Phase 33 daily-price qualification, exact role contracts and controlled
source fixture for changed integration paths.

## Test infrastructure and sampling

| Scope | Command and evidence |
| --- | --- |
| Backend task | From `backend`, use `uv run --offline --locked --no-sync pytest -q` with the task's named files and the existing owned isolated stack. Use real PostgreSQL for accounting, authority, immutable snapshots, ordering and concurrency. |
| Frontend task | From `frontend`, use `npm run test --` with the named Vitest files and the locked Node toolchain. Run the existing lint, formatting, types and build on the combined change. |
| Integrated candidate | Reuse a built successor image for exact `0033` role/bootstrap, use `python3 deploy/tests/test-dev-bootstrap.py --revision 0033 --image IMAGE`, run both local browser/validation contract checks and the affected compiled Metals, mixed History and strategy-closure browser cases on the existing runner. |
| Required CI | Preserve the existing default full browser job, 80% overall and 100% critical coverage thresholds, and unchanged hosted recovery job. Phase 35 qualifies the exact serving successor and source-bound recovery. |

Use the smallest affected suite at each task, attributed to exact candidate
bytes. Run changed module regressions after each wave. At the integration
checkpoint verify the compiled candidate, captured money and closure outcomes
end to end. Preserve still-applicable Phase 33 evidence for unchanged source,
configuration and inputs. Rerun cases whose source, fixtures or grants changed.

## Per-task verification map

Each task has a measured verification receipt in its summary. The task
links identify the original `<verify>` commands. The integrated candidate
combines the affected suite with the still-applicable predecessor evidence.

| Task | Wave | Requirements | Threat refs | Focused proof |
| --- | --- | --- | --- | --- |
| [34-01-01](34-01-PLAN.md) | 1 | METAL-11, METAL-13 | T-34-02 | Typed exact daily evidence, same-coin reference and immutable child in `test_metal_daily_schema.py`. |
| [34-01-02](34-01-PLAN.md) | 1 | METAL-11, METAL-13 | T-34-01, T-34-02 | Guarded first parent/child append, collision and rollback via PostgreSQL in `test_metal_daily_schema.py`. |
| [34-07-01](34-07-PLAN.md) | 2 | METAL-11, METAL-13 | T-34-03 | Finite revision support, measured inventory and ACL parity through `test_migrations.py`. |
| [34-07-02](34-07-PLAN.md) | 2 | METAL-11, METAL-13 | T-34-03 | Checked normal and dev startup for fresh and populated `0033` in `test_dev_bootstrap.py` and `test_portfolio_migrate.py`. |
| [34-07-03](34-07-PLAN.md) | 2 | METAL-11, METAL-13 | T-34-03, T-34-04 | Source review registration and earlier financial behavior on finite supported heads through `test_metal_successor.py` and `test_metal_schema.py`. |
| [34-02-01](34-02-PLAN.md) | 3 | METAL-11 | T-34-05, T-34-06 | Licensed Decimal valuation, exact basis, allocation and return through `test_portfolio_math.py` and `test_metal_valuation.py`. |
| [34-02-02](34-02-PLAN.md) | 3 | METAL-11, METAL-13 | T-34-05, T-34-06 | Owned snapshots, final authority and honest incomplete case through metal valuation and existing Portfolio/overview suites. |
| [34-04-01](34-04-PLAN.md) | 3 | METAL-12, METAL-13 | T-34-09 | Old cursor bytes/ranks and appended bounded metal cursor in `test_event_history_cursor.py`. |
| [34-04-02](34-04-PLAN.md) | 3 | METAL-12, METAL-13 | T-34-09, T-34-10 | Exact scoped ledger, mixed seek, filters and earlier History compatibility in the metal and existing event suites. |
| [34-08-01](34-08-PLAN.md) | 3 | METAL-11–METAL-13 | T-34-13 | Exact new head and private closure/ownership behavior in the named Portfolio and authority fixtures. |
| [34-08-02](34-08-PLAN.md) | 3 | METAL-11–METAL-13 | T-34-13, T-34-14 | Finite prior dividend and bond History and valuation paths plus current-head cases in inherited suites. |
| [34-08-03](34-08-PLAN.md) | 3 | METAL-11, METAL-13 | T-34-13, T-34-14 | Current isolated boot diagnostics and preserved historical modes in `test-portfolio-validation-contracts.py`. |
| [34-03-01](34-03-PLAN.md) | 4 | METAL-11, METAL-13 | T-34-07 | One daily scheduler insert, complete or incomplete, with all exact metal rows and UTC admission in daily capture tests. |
| [34-03-02](34-03-PLAN.md) | 4 | METAL-11, METAL-13 | T-34-08 | Owned daily read returns bounded optional current detail, preserves earlier aggregate data and rejects closed access. |
| [34-03-03](34-03-PLAN.md) | 4 | METAL-13 | T-34-07, T-34-08 | Real capture/trade versus closure ordering and frozen records through the metal and existing closure race suites. |
| [34-09-01](34-09-PLAN.md) | 4 | METAL-12, METAL-13 | T-34-15 | Exact fill union and compatible owned cursor/client state in `history.test.ts`, `eventHistory.test.ts` and `useEventHistory.test.tsx`. |
| [34-09-02](34-09-PLAN.md) | 4 | METAL-12, METAL-13 | T-34-15, T-34-16 | Metals filter, signed USD, exact units, local execution time, disclosure and switching in History UI tests. |
| [34-05-01](34-05-PLAN.md) | 5 | METAL-11, METAL-13 | T-34-11 | Strict current and daily Portfolio shape and older point compatibility in both API parser tests. |
| [34-05-02](34-05-PLAN.md) | 5 | METAL-11, METAL-13 | T-34-11, T-34-12 | Detail and overview enforce the effective deadline and newest permission evidence without another poll, preserve captured history, and recompute exact known cents from remaining marks and detached bond cash. |
| [34-05-03](34-05-PLAN.md) | 5 | METAL-11, METAL-13 | T-34-11, T-34-12 | Existing Portfolio cards and allocation with appropriate dated credit and truthful incomplete values. |
| [34-06-01](34-06-PLAN.md) | 6 | METAL-11–METAL-13 | T-34-17, T-34-18 | Explicit successor, owned role and default/targeted selector in browser and validation runner contracts. |
| [34-06-02](34-06-PLAN.md) | 6 | METAL-11–METAL-13 | T-34-17 | Exact PostgreSQL reconciliation and private browser journey included in the default browser contract. |
| [34-06-03](34-06-PLAN.md) | 6 | METAL-11–METAL-13 | T-34-17, T-34-18 | Built `0033` role/bootstrap and all-composition focused Chromium proof, with exact artifacts and affected lint/types/coverage checks. |

Independent Decimal oracle from the Phase 33 captured trade prices. Buying
0.001 ounce of each leaves $9,994.73 and metal bases $3.83, $0.05 and $1.39.
Synthetic later qualified closes 3900.005, 51.25 and 1450.005 yield raw
holding values 3.900005, 0.05125 and 1.450005, a $10,000.13 total and
$0.13 portfolio gain. With silver unpriced, the known amount is $10,000.08 and
overall value, return and allocations are unavailable. Use a separate exact
half-even tie and pin the clock to the existing UTC capture window.

## Wave 0 additions

- [x] Real successor migration, ACL and compatibility fixtures.
- [x] Current valuation, daily append/ownership and closure-race cases.
- [x] Mixed metal History seek, previous cursor and close/refusal cases.
- [x] Portfolio, chart and History client/parser cases and compiled browser journey.

## Manual browser verification

Use the existing built candidate. Inspect mobile width 375px, desktop and
Chromium native tab zoom at 200%, with keyboard focus on the History filter,
row disclosure and reachable portfolio actions. Use the Phase 33 verified
native test harness. Record browser zoom and geometry separately from narrow
viewport reflow.

## Sign-off

- [x] All 23 plan tasks have an executable check or named test dependency.
- [x] Independent planning verification has mapped all 23 tasks.
- [x] Runtime evidence covers all 23 tasks and Phase 34 outcomes.

The exact candidate passed 267 focused PostgreSQL cases with 100% branch
coverage in metal valuation and all 34 selected Chromium cases. The full
1,538-test frontend suite, 375px layout and native 200% zoom passed.
[Candidate proof](34-CANDIDATE.md) · [Independent verification](34-VERIFICATION.md)
