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
| 28-01-01 | 1 | BOND-01 | Focused suite with `-k terms` covers exact and conflicting terms, both eligibility cases and valid face lots. | Pending |
| 28-01-02 | 1 | BOND-01, BOND-02 | Focused suite with `-k price` covers both independent clean and dirty reference results and the cash cap. | Pending |
| 28-01-03 | 1 | BOND-01, BOND-02 | Full focused suite checks separate calendar deadlines, grace, holidays, stale repeated retrieval, missing and future observations, wrong versions and the affordability rule. | Pending |
| 28-02-01 | 2 | BOND-01, BOND-02 | Focused suite with `-k runner` verifies bounded mocked collection, nonzero refusal and network-free standalone replay. | Pending |
| 28-02-02 | 2 | BOND-01, BOND-02 | Live source and scope review, SHA-256-verified HQM cell extraction, focused suite, then two network-isolated replay runs with byte comparison and recorded SHA-256 digests as specified in 28-02-PLAN.md. | Pending |

## Wave 0

The existing locked toolchain covers this phase. Create synthetic, offline fixtures and
focused tests with the first implementation tasks. Add no new framework or package.

## Source evidence review

| Behavior | Requirement | Check |
|---|---|---|
| Source use scope and issue eligibility | BOND-01, BOND-02 | Review publisher terms and authoritative issue documents. Record the allowed use of each needed input and current issue status. Refuse an issue when necessary evidence is unresolved. |
| Actual publication cadence and accepted prices | BOND-02 | Compare dated observations and documented schedules. Match the retained HQM inputs to exact workbook cells and the replay to independent cash-flow calculations for both categories. |

## Validation sign-off

- [x] Every task has a verifiable command and dependencies for any newly created checks.
- [ ] Focused offline suite passes with no network calls.
- [ ] Recorded inputs independently reproduce both qualified prices and minimum virtual cash.
- [ ] Observed evidence supports separate calendar-aware freshness limits and expiry examples.
- [ ] Record passing execution evidence before changing Nyquist status.
