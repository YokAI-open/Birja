---
phase: 26-restore-verified-dividend-coverage-and-eligibility
fixed_at: 2026-12-05T10:16:00Z
review_path: .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-REVIEW.md
iteration: 1
findings_in_scope: 5
fixed: 5
skipped: 0
status: all_fixed
---

# Phase 26 review fixes

The five fixes are ready for independent review on the integrated candidate. The regression checks used HTTP mocks and disposable PostgreSQL and Redis. Python parsing, Ruff checking and formatting, mypy on all three changed application modules, and `git diff --check` passed.

## CR-01 Fresh qualification proof

`6a47523` updates `stock_action_qualification.py`, `stock_actions.py`, and `test_stock_action_qualification.py`. Qualification checks campaign coverage and the exact selected dividend using the existing launch proof reader. It rechecks completion before returning a stored success. The regression rejected a cached receipt with an invalid replay interval and a completion under a changed reference review with the same actions generation. The original attempt count was preserved.

## CR-02 Featured replay origin

`1c7a593` updates `stock_actions.py` and `test_stock_action_monitoring.py`. A featured cycle reuses a stored replay frontier only when its completion matches the current scope and interval. The raw stored frontier still participates in publication checks. Four focused test cases passed, including a reference-only renewal restarting from the baseline and a same-scope renewal continuing from the prior frontier.

## CR-03 Campaign deadline

`8807b31` updates `stock_action_qualification.py` and `test_stock_action_qualification.py`. A single campaign deadline covers the exchange and final proof. Delayed response headers and a delayed response body each returned a pending receipt with one durable attempt and zero completed results.

## WR-01 Resumable work estimate

`47c5114` updates `stock_action_qualification.py` and `test_stock_action_qualification.py`. The estimate uses the agreed cohort marker, validates the known-ID sweep, and counts the remaining replay intervals. The qualification regression rejected an interrupted cohort with insufficient headroom before its first mock request. It also checked the estimate for a partially resized replay and completed a valid two-cohort campaign within the original limits.

## WR-02 Persistence time within the cycle

`3ce6bba` updates `alpaca_actions.py`, `stock_actions.py`, and `test_stock_action_monitoring.py`. The request window ends before the cycle deadline, leaving bounded time to persist accepted results with current authority and lease checks. Ten focused adapter and collector cases passed. The two collector timeout cases resumed at the next segment after a later request timed out.
