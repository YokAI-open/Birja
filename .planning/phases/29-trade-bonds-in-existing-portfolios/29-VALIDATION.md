---
phase: 29
slug: trade-bonds-in-existing-portfolios
status: complete
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-06
---

# Phase 29 — Validation strategy

| Tool | Command and scope |
|---|---|
| Guarded backend | From `backend/`, run `uv run --offline --locked --no-sync pytest -q` with the affected bond test file names. Prepare the locked runtime and dev groups and pinned disposable Postgres/Redis first. Use the repo's owned test-stack guard if the shared test ports are busy. |
| Browser unit | From `frontend/`, run `npm test --` with the affected Markets, bond trade and portfolio parser tests after installing from the existing lock. |
| Candidate browser | Run `python3 deploy/tests/run-stock-browser.py --suite bonds` after adding the `bonds` suite to the existing isolated runner. Exercise regular deployment-oriented schema and roles plus normal admission publication. |

## Required evidence

| Behavior | Requirements | Verification |
|---|---|---|
| Current immutable input versions, independent expiries, supported order sessions and reproduced receipts | BOND-03, BOND-04 | Pure fixtures, guarded DB publisher and API tests, post-replacement source evidence replay and controlled clocks at session/expiry/entitlement boundaries |
| Discover, preview and complete by owned portfolio | BOND-05, BOND-06, BOND-07, BOND-11 | Runtime API and full browser rounds in both bond categories, exact projected cents and persisted cash, face and receipt data |
| Changed evidence and single-confirmation semantics | BOND-08, BOND-10 | Revised preview refusal, lost-response receipt recovery, same key / different payload, portfolio or existing trade lane conflict |
| Shared cash, valid lots, rollback and closure | BOND-09 | Populated real Postgres same-root contention tests against crypto and both stock paths, concurrent close, no orphan/mismatch ledger rows, refusal leaves money and position unchanged |
| Read compatibility and migration | BOND-03, BOND-07, BOND-09, BOND-11 | Restricted 0029→0030 migration and candidate boot, preserved prior assets/stock dividend policy, bond-holding portfolio reports incomplete, existing typed History paging remains valid |

## Sampling

Run affected tests after every implementation task, including coverage on
new money and transaction rules. Run the prior Phase 28 math and admission
suite when the reusable boundary changes. Run real migration, transaction
contention and isolated browser candidate checks after integration. The
finished plans must pin each task to a command and its test files.

## Wave 0

Existing test infrastructure is used. New fixtures are created alongside the
first affected tests. Normal automated tests use no provider network and keep
controlled market clocks in fixtures. Phase 28's archived clock is historical
reproduction evidence and the candidate obtains its own admitted inputs.

## Task map

Each plan contains the exact automated command for its tasks. Its matching
summary records task results and any tested fixture corrections.

| Task | Wave | Check |
|---|---:|---|
| 29-01-01 | 1 | Alembic head 0030 |
| 29-01-02 | 1 | Guarded populated upgrade, fresh head and restricted grants |
| 29-02-01 | 2 | Ordinary dev bootstrap, dividend/catalog authority and exact retained revisions |
| 29-02-02 | 2 | 0030 migration, schema admission, closure and old revision checks |
| 29-02-03 | 2 | Current-head strategy, dividend, split and scheduler checks |
| 29-03-01 | 2 | Restricted per-issue publication, advisory lock and Phase 28 replay |
| 29-03-02 | 2 | Signed-in discovery, calendar and source expiration |
| 29-03-03 | 2 | Publisher CLI help and real publisher/readback tests |
| 29-04-01 | 2 | Scoped valuation detail/overview and incomplete daily capture |
| 29-04-02 | 2 | Mixed-ledger cursor and legacy History regression |
| 29-05-01 | 3 | Legacy and optional bond-count Portfolio parser checks |
| 29-05-02 | 3 | Portfolio detail and overview incomplete screens |
| 29-06-01 | 3 | Decimal and lot math with Phase 28 regression |
| 29-06-02 | 3 | App-role confirm, competing publisher, close and global key races |
| 29-06-03 | 3 | Private API round trips, immutable receipt and 100% focused critical coverage |
| 29-07-01 | 4 | Runtime client decoder, target epochs and typed hook |
| 29-07-02 | 4 | Bonds Markets rows, source/availability and route handoff |
| 29-07-03 | 4 | Route, preview/confirm, recovery and adjacent tickets |
| 29-08-01 | 5 | Isolated runner contract and built browser journeys |
| 29-08-02 | 5 | Critical coverage selector, guarded finance and candidate responsive evidence |

## Execution evidence

All eight plan summaries record the results against their scoped files and
locked test settings. The populated and fresh 0030 proofs exercised the
existing restricted roles. The final candidate at `3a6f35c1` repeated both
browser round trips, exact receipt recovery, repayment of simulated sale
proceeds to the portfolio, and current-price refusals. The final focused
backend rerun passed 54 cases and both critical modules reached 100%.
Earlier integration passed 99 bond cases, including the Phase 28 suite.
The final frontend run passed 1,479 tests, TypeScript and ESLint.
[Candidate proof](29-CANDIDATE.md) · [Code review](29-REVIEW.md)

The candidate applied the plan's documented width-equivalent 200% reflow
check at 1280→640px alongside mobile and keyboard checks. Native browser
zoom remains unverified. Qualification running on the serving host and
the successor recovery gate are Phase 31 outcomes.

## Validation sign-off

- [x] Every task has an executable check with its prerequisite fixtures.
- [x] Mixed-asset concurrency and migrations pass on guarded real Postgres.
- [x] Exact preview, immutable receipt and expiry/refusal pass for both categories.
- [x] Candidate browser reaches actual server and confirms both round trips.
- [x] Keyboard, mobile, 200%-width reflow and interruption checks pass on the ticket.
