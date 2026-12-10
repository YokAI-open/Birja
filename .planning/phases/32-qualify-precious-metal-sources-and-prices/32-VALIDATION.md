---
phase: 32
slug: qualify-precious-metal-sources-and-prices
status: planned
nyquist_compliant: true
wave_0_complete: false
created: 2026-12-10
---

# Phase 32 — Validation strategy

## Test infrastructure

Use the locked backend pytest environment and isolated PostgreSQL and Redis.
Shared pytest fixtures initialize those services even though the qualification
logic is pure. Standalone replay uses the standard backend environment and
never connects to either datastore. [Repository test pattern](32-PATTERNS.md)

| Check | Command or evidence |
| --- | --- |
| Focused suite | `cd backend && uv run --offline --locked pytest tests/test_metal_qualification.py -q` |
| Bounded measurement | Planned read-only CLI with explicit request, duration and response limits |
| Offline replay | Planned CLI replays the saved compact packet twice at one UTC clock, followed by an independent arithmetic check |

## Per-task verification map

| Task | Plan | Wave | Requirements | Threat ref | Secure behavior | Test type | Automated command | File exists | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 32-01-01 | 01 | 1 | METAL-02 | T-32-01 | Exact USD per troy ounce and no invalid, crossed or zero-cent execution | Unit | `uv run --offline --locked pytest tests/test_metal_qualification.py -q` | Wave 1 adds tests | Pending |
| 32-01-02 | 01 | 1 | METAL-01, METAL-02 | T-32-02 | Usage, exact basis and source clocks match, with separate intraday and daily evidence | Unit | `uv run --offline --locked pytest tests/test_metal_qualification.py -q` | Wave 1 adds tests | Pending |
| 32-02-01 | 02 | 2 | METAL-01 | T-32-03 | Configured HTTPS only, bounded transport, no credentials or raw response retention | Isolated integration | `uv run --offline --locked pytest tests/test_metal_qualification.py -q` | Wave 2 adds transport tests | Pending |
| 32-02-02 | 02 | 2 | METAL-01, METAL-02 | T-32-04 | Compact evidence matches the receipt and independently reproduces all qualified observations | Bounded live and offline replay | [Plan 02 verification command](32-02-PLAN.md) compares both fixed-clock replay receipts under egress denial, including valid blocked outcomes | Wave 2 adds CLI | Pending |

## Sampling rate

Run the relevant targeted tests as soon as the task introduces them. Run the
focused suite and `git diff --check` after each plan wave. Before verifying the
phase, replay the compact packet with the planned fixed clock and check the
results against the independent USD calculation. Live sampling follows the
verified source cadence and stays outside deterministic pytest.

## Wave 0 requirements

The existing locked tools and isolated datastores cover the test setup. Wave 1
creates `tests/test_metal_qualification.py` alongside the first routines.

## Documentary verification

The executor compares the official terms, publication rules, timestamp
semantics and the measured per-metal responses. Keep any unsupported claim
pending with a specific reason. This review uses documented public evidence
and requires no separate owner test.

## Validation sign-off

- [x] Each task has an executable check or directly supports the later live evidence check. The independent plan checker passed both plans on 2026-12-10.
- [ ] The focused suite and deterministic replay pass.
- [ ] Source evidence and compact receipt scope cover all qualifying metals.
- [ ] Results preserve unresolved modes without assigning a passing status.
