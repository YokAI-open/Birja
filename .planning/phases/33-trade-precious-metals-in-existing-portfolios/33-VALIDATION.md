---
phase: 33
slug: trade-precious-metals-in-existing-portfolios
status: complete
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-10
---

# Phase 33 — Validation Strategy

The tests exercise the production entry points with an isolated PostgreSQL and Redis stack, restricted database roles and synthetic portfolios. Only the outside HTTP response and the clock are controlled for the daily-price scenarios.

## Test Infrastructure

| Property | Value |
|----------|-------|
| Framework | Existing pytest, pytest-asyncio, Vitest and Playwright |
| Configuration | `backend/pyproject.toml`, `frontend/package.json`, `.github/workflows/ci.yml`, `deploy/tests/run-stock-browser.py` |
| Backend focused run | From `backend`, `uv run --offline --locked --no-sync pytest -q` with the files named in each plan, using the existing isolated PostgreSQL and Redis fixture |
| Frontend focused run | From `frontend`, `npm run test --` with the files named in the plan |
| Full phase gate | Existing lint, type, backend, frontend and coverage commands, real populated and fresh migration and role checks, compiled Chromium and PostgreSQL trade acceptance, and the affected bond and stock browser lanes |
| Runtime estimate | Focused checks target 120 seconds. Image builds and integrated runs use separate bounds and recorded durations. |

## Sampling Rate

- Run the plan task's focused command after each task. Use the affected regression suites at the end of each wave.
- Before `$gsd-verify-work`, run the full phase gate against the exact integrated source. Preserve existing critical and overall backend coverage thresholds and include new critical trade and authority code.
- Record source and image identities, UTC fixture time and sanitized results with the evidence. Never reuse live identities for validation.

## Per-Task Verification Map

All 17 tasks have executed verification. Each row points to the command under `<verify>` in its plan. The summaries and candidate receipt report the measured results and targeted reruns.

| Task | Wave | Requirements | Threat refs | Behavior and focused proof |
|------|------|--------------|-------------|---------------------------|
| [33-01-01](33-01-PLAN.md) | 1 | METAL-04, METAL-08, METAL-09, METAL-10 | T-33-01, T-33-02 | PostgreSQL ledger, money invariants, immutable facts and downgrade refusal in `test_metal_schema.py`. |
| [33-01-02](33-01-PLAN.md) | 1 | METAL-04, METAL-08 | T-33-01, T-33-02 | Fresh and populated `0031 → 0032` migrations, fixed enrollment and restricted startup in `test_metal_schema.py` and `test_dev_bootstrap.py`. |
| [33-02-01](33-02-PLAN.md) | 2 | METAL-04 | T-33-03 | Fixed raw and elapsed transport bounds, growing CSV and exact shape in `test_metal_daily.py` and `test_metal_qualification.py`. |
| [33-02-02](33-02-PLAN.md) | 2 | METAL-04, METAL-07 | T-33-03, T-33-04 | Durable UTC slots, restart and independently advancing marks in `test_metal_scheduler.py` and `test_metal_daily.py`. |
| [33-02-03](33-02-PLAN.md) | 2 | METAL-03, METAL-04 | T-33-04 | Private roster, view permission, date and order availability in `test_metal_markets_api.py` and `test_metal_scheduler.py`. |
| [33-03-01](33-03-PLAN.md) | 3 | METAL-05, METAL-06, METAL-08 | T-33-05 | Exact quantities, prices, half-even cent amounts and zero-cent refusal in `test_metal_trade_math.py`. |
| [33-03-02](33-03-PLAN.md) | 3 | METAL-06–METAL-10 | T-33-05, T-33-06 | Repricing after the cash and observation locks, shared balance contention and atomic replay in `test_metal_trading.py`. |
| [33-03-03](33-03-PLAN.md) | 3 | METAL-05–METAL-10 | T-33-05, T-33-06 | Scoped API context, owner/portfolio binding, structured refusal and original receipt recovery in `test_metal_trade_api.py`. |
| [33-04-01](33-04-PLAN.md) | 2 | METAL-03, METAL-04, METAL-08 | T-33-07 | Restricted `0032` admission preserves stock, dividend, bond and History behavior in `test_metal_successor.py` and predecessor suites. |
| [33-04-02](33-04-PLAN.md) | 2 | METAL-08 | T-33-08 | Incomplete valuation and legitimate cash/portfolio/History behavior in `test_metal_portfolio_compatibility.py` and existing backend and frontend suites. |
| [33-07-01](33-07-PLAN.md) | 3 | METAL-04, METAL-08 | T-33-14 | Run exact current-head finance fixtures on `0032`, retain deliberate predecessor coverage and refuse the separate unknown revision. |
| [33-07-02](33-07-PLAN.md) | 3 | METAL-04, METAL-08 | T-33-13, T-33-14 | Real retained `0029` and `0031` replay from authenticated historical producer/verifier modules and exact dev diagnostics for both the current and retained lanes. |
| [33-05-01](33-05-PLAN.md) | 4 | METAL-03 | T-33-09 | Three metals, UTC-authored date, source credit and stale/blocked difference in `metals.test.ts` and `MarketsPage.test.tsx`. |
| [33-05-02](33-05-PLAN.md) | 4 | METAL-05, METAL-07, METAL-09, METAL-10 | T-33-10 | Explicit re-confirmation and target-bound recovery in `useMetalTrade.test.tsx`. |
| [33-05-03](33-05-PLAN.md) | 4 | METAL-03, METAL-05–METAL-07, METAL-09, METAL-10 | T-33-09, T-33-10 | Routed ticket, shared cash and immutable receipt in `MetalTradePage.test.tsx`, plus lint and type checking. |
| [33-06-01](33-06-PLAN.md) | 5 | METAL-03–METAL-10 | T-33-11, T-33-12 | Compiled browser and exact SQL reconciliation, six fills and replay after response loss. Run the runner's `--suite metals` and assert the default CI command selects it. |
| [33-06-02](33-06-PLAN.md) | 5 | METAL-03–METAL-10 | T-33-12 | Combined compiled candidate, full existing gates and default browser runner. Verify startup for the tested `0032` image and preserve stock and bond cases. Phase 35 owns the release-blocking current-source recovery campaign. |

Use the Phase 32 captured prices and the fixed eligible clock for an independent cash oracle. XAU at 3832.465, XAG at 46.9825 and XPT at 1390.015 each trade in `0.001` troy ounces. The three virtual buys cost $3.83, $0.05 and $1.39. From $10,000.00 they leave $9,994.73 and one `0.001` holding each. Matched sells return cash to $10,000.00 with zero holdings. A separate exact tie checks half-even rounding. Inspect original scoped requests, fills, cash and basis through an independent query.

## Wave 0 Requirements

- [x] Real PostgreSQL migration, integrity, exact ACL and predecessor fixtures.
- [x] Bounded provider and scheduler reservation fixtures, including restart and UTC boundary cases.
- [x] Exact math, mutable-state recheck, API/replay ownership and shared cash contention fixtures.
- [x] Successor compatibility and honest incomplete valuation tests.
- [x] Metals Markets/ticket component tests and integrated browser suite.

## Manual-Only Verifications

| Behavior | Requirement | Why manual | Test instructions |
|----------|-------------|------------|-------------------|
| Native desktop browser zoom at 200% | METAL-03, METAL-05, METAL-10 | Viewport simulation alone cannot verify native zoom | Chromium applied its native tab zoom at factor 2. At 1280 physical pixels the layout viewport and content width were both 640px. Keyboard interaction and control bounds passed. The verifier inspected the retained screenshot. |

## Validation Sign-Off

- [x] All 17 tasks have automated verification and applicable regressions.
- [x] Executed sample checks cover task boundaries, waves and the integrated candidate.
- [x] Migration, scheduler, exact order, accounting and browser tests were added and measured.
- [x] Six real local fills reconciled with PostgreSQL, including response-loss recovery.
- [x] Scoped backend replays resolved the original suite failures and combined coverage passed.
- [x] Native Chromium zoom and narrow-screen keyboard controls were checked.

The 4,800 backend inventory cases were measured in six isolated groups with a
34-case targeted replay. Combined coverage reached 92.76% overall and 100% on
the entire critical allowlist. The frontend passed 1,524 tests. The required
browser selector exercises metal trading on the compiled candidate. The
current-source recovery and rollout checks remain Phase 35 deliverables.

[Candidate evidence](33-CANDIDATE.md) · [Independent verification](33-VERIFICATION.md)
