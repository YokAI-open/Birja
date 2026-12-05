---
phase: 26-restore-verified-dividend-coverage-and-eligibility
reviewed: 2026-12-05T10:37:35Z
depth: standard
source_head: 381ce1db04236f18a0113ed2b40943a387ed7b53
source_tree: 32a692ba0fbee964df407e14ea081320c5074f1f
diff_base: fadd9a3
recheck_base: d69dba9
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
  warning: 1
  info: 0
  total: 1
status: issues_found
---

# Phase 26 Code Review

## Summary

The original review is retained at `37dd021`, with earlier rechecks at `827bf5e` and `d69dba9`. Review of the final fix hunks and regressions at `381ce1d` confirmed that the paired one-plus-five request case requires three cycles. A timeout inside qualification admission now preserves the replay interval, with dispatch recorded immediately before the upstream call. The remaining estimate edge below concerns the last few attempts in a campaign.

Live qualification remains pending. The recorded action and reference grants have expired, and current private provider authority and qualifying measurements remain outstanding. [Live qualification record](26-LIVE-QUALIFICATION.md)

## Narrative Findings (AI reviewer)

### Warnings

#### WR-01 — WARNING — The estimate can miss a poll near the campaign attempt cap

**File** `backend/app/tasks/stock_action_qualification.py:728`

**Related** `backend/app/tasks/stock_action_qualification.py:609`, `backend/app/tasks/stock_action_qualification.py:1076`, `backend/app/tasks/stock_action_qualification.py:1087`, `backend/app/tasks/stock_actions.py:1840`

**Issue** The cadence simulator uses the configured cycle cap throughout. The actual command reduces the cycle cap to the campaign’s remaining attempts before the scheduler divides those attempts between cohorts. For a resumed campaign with completed probes, four attempts left, and three catalog requests plus one featured request left, the configured eight-attempt simulation fits the work in one cycle. The actual four-attempt cycle allows catalog two requests while both cohorts are pending. It takes one more poll to finish the third catalog request. Preflight can return `ready` on a deadline shorter than that interval. The execution cap still bounds provider attempts.

**Fix** Simulate the remaining campaign allowance after the outstanding probes and decrement it as each estimated cycle spends attempts. Derive the paired allocation from the resulting per-cycle cap. Add a resumed low-headroom case where requests fit but the extra poll does not.
