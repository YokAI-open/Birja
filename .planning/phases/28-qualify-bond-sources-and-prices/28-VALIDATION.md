---
phase: 28
slug: qualify-bond-sources-and-prices
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-06
---

# Phase 28 — Validation strategy

| Property | Value |
|---|---|
| Framework | Existing locked backend pytest |
| Config | `backend/pyproject.toml` |
| Focused suite | `cd backend && uv run --locked pytest -q tests/test_bond_qualification.py` |
| Runtime | Targeted offline checks. Measure at first execution. |

## Sampling rate

- Run the relevant cases after each task that adds qualification code.
- Run the full focused suite after each implementation wave and before phase acceptance.
- Run the bounded live source check separately. Replay its accepted inputs with networking disabled.

## Verification map

| Behavior | Requirement | Evidence |
|---|---|---|
| Exact eligible issue terms and affordable lot for both categories | BOND-01 | Offline normalized terms, admission refusals and dirty cash threshold cases |
| Distinct, reproducible Decimal clean and dirty prices | BOND-01, BOND-02 | Independent cash-flow reference tables and expected outputs for both models |
| Current, entitled and versioned price inputs | BOND-02 | Offline daily and monthly freshness boundaries, weekend and holiday, future and missing inputs, repeated old retrieval, and wrong-version refusal |
| Complete, dated, accessible inputs for both categories | BOND-01, BOND-02 | Bounded public campaign with a documented free-use review, source versions and observation dates, followed by two offline replays |

## Wave 0

The existing locked toolchain covers this phase. Create synthetic, offline fixtures and
focused tests with the first implementation tasks. Add no new framework or package.

## Source evidence review

| Behavior | Requirement | Check |
|---|---|---|
| Source use scope and issue eligibility | BOND-01, BOND-02 | Review publisher terms and authoritative issue documents. Record the allowed use of each needed input and current issue status. Refuse an issue when necessary evidence is unresolved. |
| Actual publication cadence and accepted prices | BOND-02 | Compare dated observations and documented schedules. Match the replay to independent cash-flow calculations for both categories. |

## Validation sign-off

- [ ] Every task has a verifiable command and dependencies for any newly created checks.
- [ ] Focused offline suite passes with no network calls.
- [ ] Recorded inputs independently reproduce both qualified prices and minimum virtual cash.
- [ ] Observed evidence supports separate calendar-aware freshness limits and expiry examples.
- [ ] Record passing execution evidence before changing Nyquist status.
