---
phase: 26-restore-verified-dividend-coverage-and-eligibility
reviewed: 2026-12-05T09:56:57Z
depth: standard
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
  critical: 3
  warning: 2
  info: 0
  total: 5
status: issues_found
---

# Phase 26 Code Review

## Summary

Static review of `fadd9a3..0b685ba` found gaps in the qualification receipt, featured proof renewal, and campaign time limit. The inspected qualification call paths skip split application and entitlement dispatch, and the posting switch defaults to off. Live provider rights and measurements require separate evidence.

## Narrative Findings (AI reviewer)

### Critical issues

#### CR-01 — BLOCKER — Qualification can complete with a stale coverage witness

**File** `backend/app/tasks/stock_action_qualification.py:426`  
**Related** `backend/app/tasks/stock_action_qualification.py:855`, `backend/app/tasks/stock_action_qualification.py:974`, `backend/app/services/corporate_actions.py:1314`

**Issue** `_progress` credits a cohort based on a current lease, a replay-shaped dictionary, and a retained supported revision whose cutoff follows the journal origin. It leaves out the current coverage fingerprint, calendar generation, replay terminal and interval, and exact current event review. A reference, calendar or binding update can leave the action generation unchanged while invalidating the completed marker. The direct probes can pass under the current review while the collector skips that cohort using the older marker. A repeat `--run` also returns its saved complete result before checking whether the required proof is still current.

**Fix** Validate completion against the current cohort fingerprint and the exact selected event and observation, reusing the completed-scope and current-revision checks from the eligibility path. Require the collector witness to bind to the campaign and return a pending result when required coverage or review is stale. Keep the durable attempt ledger for idempotent restart and revalidate coverage before issuing a fresh complete result from a saved receipt. Add a mock case where a calendar or reference review changes while the actions grant generation stays fixed.

#### CR-02 — BLOCKER — Featured renewal inherits replay coverage from an invalidated scope

**File** `backend/app/tasks/stock_actions.py:642`  
**Related** `backend/app/tasks/stock_actions.py:682`, `backend/app/tasks/stock_actions.py:967`, `backend/app/tasks/stock_actions.py:1109`

**Issue** A change to the featured mapping, admission or policy discards the staged continuation, while the checkpoint carries the old `covered_until` into the new replay range. A successful discovery and known-ID sweep can then publish a fresh completion from the baseline even though replay before the old frontier was never checked under the replacement scope. A mutation relevant to newly admitted coverage can be missed if its event is absent from both current discovery and the retained-ID set. The catalog collector already checks the old completion policy before reusing a frontier.

**Fix** Carry a separate reusable replay frontier for featured instruments only when the retained completion proves the exact current scope and interval. For an incompatible scope replay from the admitted baseline and preserve the old marker for diagnostics. Keep the actual stored frontier available for the optimistic publication check. Extend renewal tests to assert the replay bounds on a reference or calendar update.

#### CR-03 — BLOCKER — A live campaign can finish outside its declared deadline

**File** `backend/app/tasks/stock_action_qualification.py:704`  
**Related** `backend/app/tasks/stock_action_qualification.py:732`, `backend/app/tasks/stock_action_qualification.py:1002`, `backend/app/services/alpaca_actions.py:1231`

**Issue** The transport tests the campaign deadline before accounting for the attempt and starting the upstream request. Header and body reads then use the adapter’s cycle and attempt timeouts, which extend past the manifest deadline if a request starts near the boundary. The final collector verification and receipt can still set `status: complete` after that deadline. The finite provider approval needs to bound the exchange for its full duration.

**Fix** Apply the remaining campaign time as an outer deadline covering both headers and stream consumption. Keep the pre-send durable attempt record and require completion before the same deadline. For a timeout return a bounded pending receipt with the consumed attempts. Test a delayed mocked response ending after the deadline.

### Warnings

#### WR-01 — WARNING — The feasibility check credits progress the collector may discard

**File** `backend/app/tasks/stock_action_qualification.py:494`  
**Related** `backend/app/tasks/stock_action_qualification.py:515`, `backend/app/tasks/stock_actions.py:420`, `backend/app/tasks/stock_actions.py:491`

**Issue** The estimator uses the selected instrument’s stored target, `next_date`, and known-ID offset without verifying the current policy and shared cohort progress. It also subtracts a replay attempt when a saved dictionary merely has the expected `end`. The real collectors require the current policy, agreement across all instruments, and exact terminal validation. A normal restart after partial per-instrument commits can therefore receive `ready` while the real remaining minimum exceeds the campaign cap. The hard transport cap still stops the run, after spending requests that should have been ruled out in preflight.

**Fix** Derive estimates from the same validated continuation and replay witnesses as the collector. Calculate from the safe boundary when per-instrument markers disagree or the policy has changed. Check a benign interrupted staging case with a low request cap and verify that it returns `attempt_headroom` before provider I/O.

#### WR-02 — WARNING — Network timeouts can repeatedly discard accepted traversal progress

**File** `backend/app/tasks/stock_actions.py:722`  
**Related** `backend/app/tasks/stock_actions.py:833`, `backend/app/tasks/stock_actions.py:1395`, `backend/app/tasks/stock_actions.py:1598`, `backend/app/tasks/stock_actions.py:1736`

**Issue** Both collectors accumulate accepted pages and replay work in memory before saving. Their save guards use the same time budget as provider I/O and operate inside the cycle-wide timeout. When a later request consumes the remaining time, the command can lose all earlier accepted progress for that cycle. Repeating the same slow segment keeps consuming attempts from the same saved boundary even when earlier responses are consistently valid.

**Fix** Checkpoint accepted observations and their markers before further network work, or reserve a bounded portion of the cycle for persistence. Retain the current authority and lease checks during checkpointing. Use a mocked cycle where a later request exhausts its time and confirm the next cycle resumes after the last committed page or segment.
