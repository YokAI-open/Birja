---
phase: 26
slug: restore-verified-dividend-coverage-and-eligibility
status: approved
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-04
---

# Phase 26 — Validation Strategy

## Test infrastructure

| Property | Value |
|---|---|
| Framework | Existing pytest, pytest-asyncio and respx with locked dependencies |
| Configuration | `backend/pyproject.toml`, `backend/tests/{conftest,guard}.py` and `docker-compose.test.yml` |
| Datastores | Owned synthetic PostgreSQL and Redis on their guarded loopback test ports |
| Task checks | Each plan names the affected test files or exact test nodes |
| Integration checks | Replay, restricted PostgreSQL authority and recovery for affected paths |
| Required delivery CI | Existing configured suite and critical coverage gate before merge |

From the repository root, confirm the test project is owned by this
execution and that neither test port is bound to another stack. Start it
with `docker compose -f docker-compose.test.yml up -d --wait`. Run the
selectors below from `backend/` with the locked environment. Stop only the
owned stack after verification. The local guard and HTTP mocks stay enabled.

## Sampling

- After each change, run the plan's targeted selectors and inspect the
  asserted outcome. Run affected cross-path checks after each wave.
- Finish with the phase integration checks and the repository's existing
  lint, format, typing and coverage checks at their applicable checkpoints.
- Reuse recorded evidence for unchanged inputs. A planned test or live
  checkpoint remains pending until its evidence is recorded.

## Requirements and regression coverage

| Requirement | Automated baseline from `backend/` | Required proof |
|---|---|---|
| DIV-06 | `uv run pytest -q tests/test_alpaca_actions.py tests/test_corporate_action_rules.py tests/test_corporate_actions.py tests/test_stock_catalog_financial_actions.py` | Realistic wire format, stable identity, exact terms, revisions and holds on both stock paths |
| DIV-07 | `uv run pytest -q tests/test_stock_action_monitoring.py tests/test_stock_admission.py tests/test_stock_sessions.py` | Verified quiet window versus stall, effective expiry, fresh authority, bounded retries, restart and post-renewal resumption |
| DIV-08 | `uv run pytest -q tests/test_stock_ownership.py tests/test_corporate_actions.py tests/test_stock_catalog_sql_actions.py` | New York launch-date boundary and restart, pre-launch buys, sale after cutoff, late buys, splits and owner isolation |
| D-05 | `uv run pytest -q tests/test_config_scheduler.py tests/test_scheduler.py tests/test_dividend_scheduler.py tests/test_portfolio_dividend_authority.py` | A due position exercises ingestion and verified eligibility with posting disabled. Cash and payment, adjustment and History records stay intact. |

## Per-task verification

| Task | Wave | Outcome | Automated check | Status |
|---|---:|---|---|---|
| [26-01-01](26-01-PLAN.md) | 1 | Configure a fixed launch date and posting control | `cd backend && uv run --locked pytest -q tests/test_config_scheduler.py` | Passed, 40 settings tests |
| [26-01-02](26-01-PLAN.md) | 1 | Guard both scheduled and direct posting paths | `cd backend && uv run --locked pytest -q tests/test_scheduler.py tests/test_scheduler_loop.py tests/test_dividend_scheduler.py` | Passed, 74 scheduler and worker tests |
| [26-01-03](26-01-PLAN.md) | 1 | Preserve deliberate isolated payout and restore scenarios | `cd backend && uv run --locked pytest -q tests/test_portfolio_dividends.py tests/test_portfolio_strategy_events.py tests/test_portfolio_dividend_authority.py` | Passed, 46 authority and portfolio tests |
| [26-02-01](26-02-PLAN.md) | 1 | Define and validate reviewed dividend source evidence | `cd backend && uv run --locked pytest -q tests/test_dividend_source_evidence.py tests/test_stock_admission.py tests/test_stock_catalog_enroll.py` | Passed, 140 admission/enrollment cases and 15 evidence cases |
| [26-02-02](26-02-PLAN.md) | 1 | Normalize both paths with admitted terms and verified sessions | `cd backend && uv run --locked pytest -q tests/test_alpaca_actions.py tests/test_corporate_action_rules.py tests/test_stock_action_monitoring.py` | Passed affected checks after capacity fix. Integrated regression scheduled |
| [26-02-03](26-02-PLAN.md) | 1 | Requalify unchanged dividends without rewriting economic history | `cd backend && uv run --locked pytest -q tests/test_stock_catalog_financial_actions.py::test_reviewed_dividend_resolution_preserves_hold_history tests/test_stock_action_resolutions.py tests/test_corporate_actions.py tests/test_stock_catalog_financial_actions.py::test_action_services_refuse_unbound_scope_and_unverified_split_time tests/test_portfolio_dividend_authority.py` | Passed restricted featured/catalog renewal and ledger checks |
| [26-03-01](26-03-PLAN.md) | 2 | Preserve bounded protocol evidence and safe recovery points | `cd backend && uv run --locked pytest -q tests/test_alpaca_actions.py::test_known_id_recheck_exhaustion_uses_resumed_membership_witnesses tests/test_alpaca_actions.py::test_replay_inclusive_terminal_witness_deduplicates_but_preserves_mutations tests/test_stock_admission.py` | Passed, 249 adapter/admission cases |
| [26-03-02](26-03-PLAN.md) | 2 | Publish and report only completed coverage | `cd backend && uv run --locked pytest -q tests/test_stock_action_monitoring.py::test_known_id_sweep_resumes_frozen_set_after_restart tests/test_stock_action_monitoring.py::test_completed_replay_witness_survives_rest_only_continuation tests/test_stock_action_monitoring.py::test_eight_attempt_rest_bound_resumes_token_after_process_restart tests/test_stock_action_monitoring.py::test_catalog_action_quota_is_bounded_without_starving_legacy_scope tests/test_stock_sessions.py` | Passed, 50 planned cases and affected restart/fairness rechecks |
| [26-03-03](26-03-PLAN.md) | 2 | Provide a guarded action-only qualification entry point | `cd backend && uv run --locked python -m app.tasks.stock_action_qualification --help && uv run --locked pytest -q tests/test_stock_action_qualification.py` | Passed, two-cohort synthetic campaign in 252-test regression. Live input pending |
| [26-04-01](26-04-PLAN.md) | 3 | Inspect action health and early renewal deadlines | `cd backend && uv run --locked pytest -q tests/test_stock_action_status.py` | Passed, four PostgreSQL status cases |
| [26-04-02](26-04-PLAN.md) | 3 | Rehearse recurring reviewed renewal and first-failure diagnosis | `cd backend && uv run --locked python -m app.tasks.stock_action_status --help && uv run --locked pytest -q tests/test_stock_action_renewal.py::test_reviewed_replacement_restores_current_dividend_proofs_in_same_store tests/test_stock_catalog_publish.py::test_operator_admission_requires_exact_apply_and_current_generation tests/test_stock_sessions.py::test_operator_calendar_commits_exact_authority_and_sessions_together tests/test_stock_action_monitoring.py::test_catalog_renewed_review_rechecks_retained_event_id` | Passed, authenticated same-store renewal and all four selectors |
| [26-05-01](26-05-PLAN.md) | 3 | Verify and preserve historical quantity | `cd backend && uv run --locked pytest -q tests/test_corporate_actions.py::test_launch_handoff_requires_reviewed_historical_hold_resolution tests/test_stock_ownership.py tests/test_corporate_actions.py::test_entitlement_verified_split_unit_order tests/test_portfolio_dividend_first_buy.py tests/test_stock_catalog_sql_actions.py` | Passed, 181 ownership/authority cases and 17 targeted rechecks |
| [26-05-02](26-05-PLAN.md) | 3 | Expose current launch candidate eligibility without posting | `cd backend && uv run --locked pytest -q tests/test_dividend_launch_eligibility.py tests/test_dividend_scheduler.py tests/test_portfolio_dividend_authority.py` | Passed, four exact handoff scenarios and 37 posting regressions |
| [26-06-01](26-06-PLAN.md) | 4 | Bind isolated results and prepare the exact live input scope | `git diff --check && git rev-parse --verify HEAD && python3 deploy/tests/test-portfolio-browser-contracts.py && python3 deploy/tests/run-portfolio-validation.py --phase 24 --suite recovery-successor --dry-run && (cd backend && uv run --locked pytest -q tests/test_stock_action_qualification.py tests/test_dividend_launch_eligibility.py)` | Local gates passed. 4,329 backend cases, 93.018% overall and 100% critical coverage, five Playwright cases, 172 recovery preflight cases, restricted dividend SQL and seven authenticated recovery stages. Exact archive and receipt checked. [Candidate](26-CANDIDATE.md) |
| [26-06-02](26-06-PLAN.md) | 4 | Qualify the exact current source inputs with posting disabled | `cd backend && uv run --locked python -m app.tasks.stock_action_qualification --help && uv run --locked pytest -q tests/test_stock_action_qualification.py` | Pending, current action/reference grants expired. Synthetic guard tests pass |
| [26-06-03](26-06-PLAN.md) | 4 | Record qualification and the Phase 27 integration boundary | `git diff --check && rg -n 'stock_dividend_launch_date\|dividend_launch_eligibility\|Phase 27' .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-CANDIDATE.md` | Eligibility contract and restricted cash-authority boundary recorded. Live source receipt pending. |

## Exact candidate and recovery checks

Use the guarded owned test stack and current tested checkout. Record the
source SHA/tree and each exact status. Use the existing fixture clock window
and pinned ops environment for the serial recovery run. The archived lane
validates retained logic and remains independent of current candidate recovery.

- `python3 deploy/tests/run-stock-browser.py --suite dividends`
- `bash deploy/tests/test-db-operations.sh --dividend-sql`
- `python3 deploy/tests/run-portfolio-validation.py --phase 24 --suite recovery-successor --preflight`
- `python3 deploy/tests/run-portfolio-validation.py --phase 24 --suite recovery-successor`
- `python3 deploy/tests/run-portfolio-validation.py --phase 24 --suite recovery-successor --verify-successor-receipt TESTED_SHA`

Use the exact tested checkout SHA as `TESTED_SHA`. Verify and record matching
archive and receipt digests and the ordered seven stages from the existing
CI workflow. Retain the hosted aggregate and required backend coverage
gates. Offline selectors and receipt-content checks supplement the actual
runtime result. Treat unavailable current candidate evidence as pending.

The renewed-event regression verifies unchanged revision, exact matched hold resolution, restricted featured/catalog fill authority and the original entitlement. It also checks refusal by the current restricted cash procedure. Phase 27 needs an immutable cash-authority successor with featured/catalog parity and recovery evidence before observation-only rollover can authorize posting.

## Wave 0

The existing framework, containers and test fixtures cover the environment
setup. Add the missing regression cases in the owning plan and run each
case against its implementation. Use synthetic input for determinism and
exercise PostgreSQL for durable eligibility and restricted authority.

## Live verification

| Behavior | Requirement | Evidence |
|---|---|---|
| Current provider scope and ordinary USD event for one featured stock and one qualified catalog stock | DIV-06, DIV-07 | Run Plan 26-06-02 through the guarded qualification command after its exact manifest preflight. Use the fixed authorized featured cohort and exact catalog selection in disposable state. Record the zero-HTTP feasibility result, separate REST discovery, exact-ID and terminal replay witnesses, matched real events, actual journal origin and effective expiry, completed coverage and unchanged cash/History. A complete collector witness can satisfy the separate replay capability within the combined cap. |
| Follow-on first actual production credit | Phase 27 | Requires a real qualifying due position. Keep a pending receipt until real cash and History agree. |

If live inputs are unavailable, record the specific blocker and retain the
scope of passing isolated checks. Operational renewal changes use the
existing reviewed release and custody path.

## Validation sign-off

- [x] Map every executable task to its non-watch check or evidence checkpoint.
- [x] Verify planned selectors against existing fixtures or owning tasks.
- [x] Pass the independent plan check.
- [x] Record isolated execution and exact recovery evidence.
- [ ] Record current live qualification for both stock paths.

The independent plan review passed all six plans and 16 tasks after two
revisions. Local runtime evidence is recorded above. Current live
qualification remains open in [the separate receipt](26-LIVE-QUALIFICATION.md).
