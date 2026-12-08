---
phase: 28
slug: qualify-bond-sources-and-prices
status: complete
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-06
---

# Phase 28 — Validation strategy

| Property | Value |
|---|---|
| Framework | Existing locked backend pytest |
| Config | `backend/pyproject.toml` |
| Focused suite | `cd backend && uv run --locked pytest -q tests/test_bond_qualification.py` |
| Runtime | Use `docker compose -f docker-compose.test.yml up -d --wait` from the repository root with the documented test-only settings. Autouse fixtures in `backend/tests/conftest.py` use its Postgres and Redis. Offline here means no external source calls. |

## Sampling rate

- Run the relevant cases after each task that adds qualification code.
- Run the full focused suite after each implementation wave and before phase acceptance.
- Run the bounded live source check separately. Use the reviewed standalone
  xlrd wheel to validate the fresh HQM workbook's source cells under
  `unshare --net`. Run both local replays under `unshare --net`, verify the
  loopback-only namespace and compare the results byte for byte. The standalone
  replay requires neither Postgres nor Redis.

## Verification map

| Task | Wave | Requirement | Check | Status |
|---|---|---|---|---|
| 28-01-01 | 1 | BOND-01 | Focused suite with `-k terms` covers exact and conflicting terms, both eligibility cases and valid face lots. | Passed |
| 28-01-02 | 1 | BOND-01, BOND-02 | Focused suite with `-k price` covers both independent clean and dirty reference results and the cash cap. | Passed |
| 28-01-03 | 1 | BOND-01, BOND-02 | Full focused suite checks separate calendar deadlines, grace, holidays, stale repeated retrieval, missing and future observations, wrong versions and the affordability rule. | Passed |
| 28-02-01 | 2 | BOND-01, BOND-02 | Focused suite with `-k runner` verifies bounded mocked collection, nonzero refusal and network-free standalone replay. | Passed |
| 28-02-02 | 2 | BOND-01, BOND-02 | Live source and scope review, SHA-256-verified HQM cell extraction, focused suite, then two network-isolated replay runs with byte comparison and recorded SHA-256 digests as specified in 28-02-PLAN.md. | Passed |

## Wave 0

The synthetic offline fixtures and focused tests ran on the existing locked
backend toolchain and a disposable pinned Postgres/Redis pair. The workbook
reader was used directly from a verified wheel outside the project environment.

## Source evidence review

| Behavior | Requirement | Check |
|---|---|---|
| Source use scope and issue eligibility | BOND-01, BOND-02 | Review publisher terms and authoritative issue documents. Record the allowed use of each needed input and current issue status. Refuse an issue when necessary evidence is unresolved. |
| Actual publication cadence and accepted prices | BOND-02 | Compare dated observations and documented schedules. Match the retained HQM inputs to exact workbook cells and the replay to independent cash-flow calculations for both categories. |

## Execution evidence

- 32 bond tests and 202 adjacent stock-admission, quote-rule and trade-math
  tests passed after review fixes. Ruff and mypy passed on the changed code.
- Four anonymous source responses yielded the two qualifying issues.
  The independent prices, affordability and expiry boundaries are recorded
  in [28-QUALIFICATION.md](28-QUALIFICATION.md).
- After review fixes, two loopback-only replays reproduced the receipt
  SHA-256 `2edcd05ba6aa266ebf446569ca159879636f4c91ad6b41cddf914c156b59bba6`.
- Schema drift check reported no schema changes. The first wave of v1.7 has
  no earlier same-milestone suite. The adjacent backend suite above covers
  reuse of the existing numerical and admission patterns.

## Validation sign-off

- [x] Every task has a verifiable command and dependencies for any newly created checks.
- [x] Focused offline suite passes with no network calls.
- [x] Recorded inputs independently reproduce both qualified prices and minimum virtual cash.
- [x] Observed evidence supports separate calendar-aware freshness limits and expiry examples.
- [x] Passing execution evidence recorded before Nyquist sign-off.
