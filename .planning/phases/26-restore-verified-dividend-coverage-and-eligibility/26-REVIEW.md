---
phase: 26-restore-verified-dividend-coverage-and-eligibility
reviewed: 2026-12-05T10:19:10Z
depth: standard
source_head: 26dcf66349ba656d9b5b8122bbaab12b01f35b2f
source_tree: a1cd5dbe9916913de20a2011739e593c7fa59be8
diff_base: fadd9a3
recheck_base: 37dd021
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

The original review is retained at `37dd021`. The recheck read all fix hunks and their regression tests through `26dcf66`. Qualification now verifies the exact current event and completed scope before issuing or reusing success. A changed featured scope restarts replay at the admitted baseline. One deadline bounds exchange reads and final proof validation. The reserved persistence time addresses the prior loss of an accepted segment when a later REST request times out. Two remaining cases affect bounded qualification and replay below.

Live qualification remains pending. The recorded action and reference grants have expired, and current private provider authority and qualifying measurements remain outstanding. [Live qualification record](26-LIVE-QUALIFICATION.md)

## Narrative Findings (AI reviewer)

### Warnings

#### WR-01 — WARNING — The estimate omits work needed after an older campaign target

**File** `backend/app/tasks/stock_action_qualification.py:453`

**Related** `backend/app/tasks/stock_action_qualification.py:567`, `backend/app/tasks/stock_action_qualification.py:632`, `backend/app/tasks/stock_actions.py:705`, `backend/app/tasks/stock_actions.py:1219`

**Issue** The estimator now validates shared continuation, yet credits a matching pending target from before the current manifest started. The collectors will finish that fixed target, and qualification explicitly requires a completed frontier at or after `started_at`. A replacement campaign following an interrupted or expired campaign can therefore be judged feasible on the old work alone. After finishing it, the command still needs a fresh replay and known-ID sweep, plus any newly opened REST segment or polling wait. The hard caps stop a run that exceeds its allowance, after it has spent requests that the feasibility check omitted.

**Fix** Include the minimum follow-up traversal and cadence when an older target must finish before the qualifying target, or explicitly advance the target through a safe collector transition that both the estimate and execution use. Test a replacement manifest where the existing target predates it and the available quota covers only the old continuation.

#### WR-02 — WARNING — A replay window shrinks when there was no request

**File** `backend/app/tasks/stock_actions.py:580`

**Related** `backend/app/services/alpaca_actions.py:591`, `backend/app/services/alpaca_actions.py:1239`, `backend/app/tasks/stock_actions.py:861`, `backend/app/tasks/stock_actions.py:1586`

**Issue** Discovery can finish with insufficient time for replay cadence or for starting another request. The adapter returns `cycle_budget` before sending an SSE request. `_replay_progress` interprets that as evidence to halve the replay window. The new persistence reserve allows saving the narrower window. The next cycle needs more replay attempts even though the provider never received the expected interval. This can consume a scarce replay allowance during otherwise routine continuation.

**Fix** Preserve the replay interval on pre-request time exhaustion. Reduce it only after an attempted replay reaches a relevant size or processing limit. Test a REST page that consumes the remaining request window and verify that the next cycle requests the original replay interval.
