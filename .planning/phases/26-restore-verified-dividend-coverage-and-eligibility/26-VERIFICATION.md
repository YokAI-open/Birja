---
phase: 26-restore-verified-dividend-coverage-and-eligibility
verified: 2026-12-05T11:05:56Z
status: gaps_found
score: 3/4 roadmap criteria verified on the local candidate
source_commit: 3d7e965a531bae580d4dafeeb0dff4581a4f1865
source_tree: 4646a788304fcbc27b2b9c03f960253297fcc4b7
overrides_applied: 0
re_verification:
  previous_source: b2e4568cf8da86bb93890fc7d757dabf93014b1b
  previous_status: gaps_found
  previous_score: 2/4
  gaps_closed:
    - The source-only readiness check refuses impossible multi-cycle freshness and expiring cached evidence.
    - The launch handoff rejects inconsistent persisted terminal replay ranges.
  gaps_remaining:
    - Current exact two-cohort live evidence and the underlying first-renewal failure detail.
gaps:
  - truth: A featured stock and a supported catalog stock each have a retained verified ordinary USD cash dividend under current private source authority.
    status: failed
    reason: Both cohort scopes expired, the current live campaign made zero provider requests, and the original renewal failure detail is unavailable.
    artifacts:
      - path: .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md
        issue: The live receipt remains pending.
    missing:
      - Current exact private scope, listing mappings, reviewed inputs, and a qualifying catalog journal origin.
      - Separate exhausted discovery, exact-ID and finite replay evidence, both retained event proofs, and an isolated campaign financial comparison.
      - The exact private error or a same-input reproduction for the first failed renewal.
deferred:
  - truth: A fixed production launch date and authoritative exact credit, correction and private History publication are verified on the deployed version.
    addressed_in: Phase 27
    evidence: Phase 27 criteria 1–5 own the cash transaction, History, delivery CI and live credit. Phase 26 owns eligibility and live source evidence.
---

# Phase 26 verification

Birja reconstructs eligible dividend shares from retained holdings and reviewed source evidence in isolated tests. The candidate in the header fixes the two reproduced inconsistencies. All 4,329 current backend cases have passing evidence with 93.018% overall and 100% critical coverage. Five browser journeys passed. All seven recovery stages and the exact receipt authentication passed. Current live qualification remains blocked. [Candidate evidence](26-CANDIDATE.md)

## Roadmap criteria

| Criterion | Result | Evidence |
|---|---|---|
| 1. Retain one live verified ordinary USD dividend for each cohort | **Blocked** | The typed corroboration contract compares exact issue, dates, rate, USD and ordinary terms. The collector persists stable source and event IDs and retains immutable economic revisions on matching renewal. The recorded production observation on December 5 shows expired featured action and reference grants and 9,688 expired catalog action admissions. No current live campaign or complete receipt exists. [Source evidence](../../../backend/app/services/dividend_source_evidence.py) · [Normalization](../../../backend/app/services/alpaca_actions.py#L363) · [Persistence](../../../backend/app/services/corporate_actions.py#L487) · [Live checkpoint](26-LIVE-QUALIFICATION.md) |
| 2. Report source expiry and quiet versus stalled work, and resume bounded refresh | **Verified locally** | The private CLI authenticates the operator connection and uses a read-only transaction. Its health projection distinguishes authority, current coverage, completed quiet work and the last attempt. Both collectors persist target windows, known-ID membership and page tokens and reuse completed replay. The actual one-off renewal failure is known to have reached guarded restore. Its exact failing assertion remains unknown. The documented recurrence is a Phase 27 operational adoption. [Diagnostics](../../../backend/app/tasks/stock_action_status.py#L266) · [Checkpoints](../../../backend/app/tasks/stock_actions.py#L169) · [Renewal](26-RENEWAL-REHEARSAL.md) |
| 3. Withhold eligibility when evidence is stale, incomplete or contradictory | **Verified locally** | Current source and catalog authority, matching generation, validity, cutoff, persistent holds, and exact observation are checked. The launch handoff shares the collector's terminal range checks. The production flag refuses posting and the direct worker checks it before reading candidates. [Observation proof](../../../backend/app/services/corporate_actions.py#L1314) · [Launch projection](../../../backend/app/services/corporate_actions.py#L2048) · [Restricted worker](../../../backend/app/tasks/dividends.py#L92) |
| 4. Use the fixed New York payable-date boundary and reconstruct historical shares | **Verified locally** | The scheduler receives a strict civil date from Compose and reloading settings retains it. The eligibility service compares it inclusively with the payable date, distinguishes a future cutoff, and matches each active root's immutable snapshot to the exclusive ownership journal. The test asserts pre-launch shares and post-cutoff sales, late zero quantity, an inclusive launch boundary and unchanged financial books. Split unit selection uses verified applied events. [Settings](../../../backend/app/core/config.py#L370) · [Ownership](../../../backend/app/services/stock_ownership.py#L893) · [Integrated regression](../../../backend/tests/test_dividend_launch_eligibility.py#L115) |

## Requirements and wiring

| Requirement | Plans | Result |
|---|---|---|
| DIV-06 | 26-02, 26-03, 26-05, 26-06 | Typed source and historical eligibility exist on both call paths. Current real-source qualification remains blocked. |
| DIV-07 | 26-02 through 26-06 | The read-only status, bounded collectors and renewal rehearsal have substantive code and PostgreSQL test coverage. The updated phase candidate closes the freshness and terminal handoff findings. The first renewal's exact failure and a fresh live recovery remain pending. |
| DIV-08 | 26-01, 26-05, 26-06 | Verified locally in both typed eligibility paths. Phase 27 will supply and verify the actual production date. |

The exact source and current test evidence are recorded in [the candidate](26-CANDIDATE.md). Independent inspection confirmed the following connections.

- The scheduler gets both mapped environment settings through `SchedulerSettings`. `amain` dispatches `run_dividend_cycle` only when both switches permit it, and the worker independently exits before candidate reads. [Compose](../../../docker-compose.prod.yml#L219) · [Dispatch](../../../backend/app/tasks/scheduler.py#L466)
- `run_stock_action_cycle` invokes the REST discovery, exact-ID and replay adapters on both cohorts. Accepted batches reach `persist_action_batch`. Each collector writes staged or completed evidence under the matching authority and shares the available account reserve. [Adapter](../../../backend/app/services/alpaca_actions.py#L834) · [Account reserve](../../../backend/app/tasks/stock_scheduler.py#L50) · [Catalog publish](../../../backend/app/tasks/stock_actions.py#L1288)
- The operator command projects the durable state and catalog coverage, while the runbook routes actual writes through separate predecessor-bound calendar and catalog commands. The same-store rehearsal exercises restricted migrator and scheduler roles. [Status](../../../backend/app/tasks/stock_action_status.py#L559) · [Runbook](../../../deploy/STOCK-DATA-ADMISSION.md#recurring-action-source-review) · [Rehearsal test](../../../backend/tests/test_stock_action_renewal.py#L138)
- The handoff locks the instrument and portfolio roots, reconstructs ownership in the verified split units and rechecks the source proof after those reads. The test exercises featured and catalog rollovers, confirms original entitlement IDs remain usable for the retained stock fill, and confirms the existing cash procedure refuses observation-only rollover. [Handoff](../../../backend/app/services/corporate_actions.py#L1994) · [Rollover test](../../../backend/tests/test_dividend_launch_eligibility.py#L465)

## Independent spot checks

These independent spot checks used pure local inputs. The integration evidence separately covers qualification, eligibility, renewal, browser behavior, backend coverage and recovery. [Candidate evidence](26-CANDIDATE.md)

| Behavior | Result |
|---|---|
| `python -B -m app.tasks.stock_action_qualification --help` | Exit 0. Advertises the protected manifest and mutually exclusive `--check-only` and `--run` modes. |
| `python -B -m app.tasks.stock_action_status --help` | Exit 0. Advertises featured and catalog cohorts, bounded page selection and review lead. |
| Readiness with actual validated settings, a 30-second proof lease and a 60-second polling interval | `b2e4568` returned `ready` with 14 minimum attempts and two cycles despite a first target expiring before its final cycle. `3d7e965` returns `coverage_time_headroom` before egress. The 120-second window preserves readiness for the same two cycles. A previously completed cohort that will expire before the unfinished cohort's last cycle also returns `coverage_time_headroom`. [Estimator](../../../backend/app/tasks/stock_action_qualification.py#L645) · [Regression](../../../backend/tests/test_stock_action_qualification.py#L378) |
| Canonical terminal validation and the eligibility projection on the same inconsistent replay range | `b2e4568` accepted a terminal start before the recorded replay start in the eligibility projection. `3d7e965` refuses the same input for single-listing and grouped catalog scopes. Single-listing witnesses must start at or after their coverage origin. A grouped witness may begin at another listing's earlier origin, with its start, terminal start and end correctly ordered. Valid witnesses pass. [Canonical witness](../../../backend/app/tasks/stock_actions.py#L436) · [Completion check](../../../backend/app/services/corporate_actions.py#L1349) · [Regression](../../../backend/tests/test_dividend_launch_eligibility.py#L651) |

The synthetic campaign verifies source-only operation and compares the financial snapshot before and after the collector. History reads the retained trade and corporate-action ledger, including payment and adjustment decisions. The live comparison and production payment remain separate checkpoints. [Source-only regression](../../../backend/tests/test_stock_action_qualification.py#L199) · [History projection](../../../backend/app/services/event_history.py#L233)

The rollover handoff supplies exact source and observation IDs, immutable revision and entitlement identities, the account and listing binding, cutoff terms, monitoring epoch, and effective expiry. The Phase 27 cash-authority successor must bind current evidence and revalidate it alongside ownership and the retained paid lineage inside the protected transaction. Phase 26 remains open for current live-source evidence and the exact cause of the initial renewal failure.
