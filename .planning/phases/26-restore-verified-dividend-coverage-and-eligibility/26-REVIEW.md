---
phase: 26-restore-verified-dividend-coverage-and-eligibility
reviewed: 2026-12-05T10:29:11Z
depth: standard
source_head: f3a7be5cc175b289ecb15f11ba1a613985123bf2
source_tree: 9097225e0243db6a12ac5771a99ece5a6c10e278
diff_base: fadd9a3
recheck_base: 827bf5e
files_reviewed: 35
files_reviewed_list:
  - .env.example
  - backend/app/core/config.py
  - backend/app/services/alpaca_actions.py
  - backend/app/services/corporate_action_rules.py
  - backend/app/services/corporate_actions.py
  - backend/app/services/dividend_source_evidence.py
  - backend/app/services/stock_action_reconciliation.py
  - backend/app/services/stock_catalog_actions.py
  - backend/app/tasks/dividends.py
  - backend/app/tasks/scheduler.py
  - backend/app/tasks/stock_action_qualification.py
  - backend/app/tasks/stock_action_status.py
  - backend/app/tasks/stock_actions.py
  - backend/app/tasks/stock_catalog_import.py
  - backend/tests/test_alpaca_actions.py
  - backend/tests/test_config_scheduler.py
  - backend/tests/test_corporate_actions.py
  - backend/tests/test_dividend_launch_eligibility.py
  - backend/tests/test_dividend_scheduler.py
  - backend/tests/test_dividend_source_evidence.py
  - backend/tests/test_portfolio_closure_stocks.py
  - backend/tests/test_portfolio_dividends.py
  - backend/tests/test_portfolio_strategy_events.py
  - backend/tests/test_scheduler.py
  - backend/tests/test_scheduler_loop.py
  - backend/tests/test_stock_action_monitoring.py
  - backend/tests/test_stock_action_qualification.py
  - backend/tests/test_stock_action_renewal.py
  - backend/tests/test_stock_action_status.py
  - backend/tests/test_stock_catalog_financial_actions.py
  - deploy/STOCK-DATA-ADMISSION.md
  - deploy/tests/dividend-execution-fixture.py
  - deploy/tests/ops-fixtures.py
  - docker-compose.prod.yml
  - docker-compose.yml
findings:
  critical: 0
  warning: 2
  info: 0
  total: 2
status: issues_found
---

# Phase 26 Code Review

## Summary

The original review is retained at `37dd021` and the first recheck at `827bf5e`. The second recheck covered the fix hunks and regression tests through `f3a7be5`. The estimate now counts qualifying requests after an older target. The replay adapter preserves its interval when cadence or an HTTPX request hook exhausts the request window. Two cases remain where the estimate or replay classification diverges from the qualification path.

Live qualification remains pending. The recorded action and reference grants have expired, and current private provider authority and qualifying measurements remain outstanding. [Live qualification record](26-LIVE-QUALIFICATION.md)

## Narrative Findings (AI reviewer)

### Warnings

#### WR-01 — WARNING — The estimate can miss a polling interval when both cohorts have older targets

**File** `backend/app/tasks/stock_action_qualification.py:689`

**Related** `backend/app/tasks/stock_action_qualification.py:695`, `backend/app/tasks/stock_action_qualification.py:706`, `backend/app/tasks/stock_actions.py:1840`

**Issue** The estimate computes separate cycle counts for the old and qualifying targets using the full cycle cap. Its paired-cohort calculation applies the split cap to the sum of both targets. That sum can credit spare capacity from one target to the other even though the collector publishes at most one target per cohort per cycle. For example, each cohort can need one replay to finish its older target and five requests for its qualifying target, consisting of a replay and four known-ID chunks. With an eight-attempt cycle and both cohorts pending, the estimate counts two cycles. The collectors need one cycle for the older targets and at least two more because catalog can spend only four attempts in the first qualifying cycle. A deadline with room for one polling interval can pass preflight even though two are required.

**Fix** Account for separate target boundaries when estimating the minimum cycles under the paired scheduler’s allocation. Include an estimate regression where both cohorts have old targets, the total attempts fit, and the deadline permits only one polling interval.

#### WR-02 — WARNING — Qualification can shrink a replay range during local admission checks

**File** `backend/app/services/alpaca_actions.py:1246`

**Related** `backend/app/services/alpaca_actions.py:1355`, `backend/app/tasks/stock_action_qualification.py:867`, `backend/app/tasks/stock_action_qualification.py:897`, `backend/app/tasks/stock_actions.py:587`

**Issue** The final HTTPX request hook marks dispatch before `_QualifiedTransport` starts its database-backed scope and deadline checks. The upstream request begins only after those checks and the durable attempt record. If the adapter’s attempt timeout expires while the wrapper awaits current authority, the adapter returns `replay_timeout` and the collector halves its interval. The provider has received zero requests for that interval. The new adapter regression covers a slow request hook, which runs earlier than this wrapper.

**Fix** Have the guarded qualification transport mark the request immediately before it calls the upstream transport. Preserve the attempted-transport distinction for clients that send directly. Add a benign mock timeout in the wrapper’s authority check, and verify zero upstream calls and the original saved replay interval.
