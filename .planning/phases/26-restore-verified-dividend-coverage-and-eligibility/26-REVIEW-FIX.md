---
phase: 26-restore-verified-dividend-coverage-and-eligibility
fixed_at: 2026-12-05T10:26:33Z
review_path: .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-REVIEW.md
iteration: 2
findings_in_scope: 2
fixed: 2
skipped: 0
status: all_fixed
---

# Phase 26 review fixes

Both warnings from the independent recheck have local fixes. Iteration 1 remains in Git history at `827bf5e`. The regression checks used HTTP mocks and disposable PostgreSQL and Redis. Python parsing, Ruff checking and formatting, mypy on the three changed application files, and `git diff --check` passed.

## WR-01 Qualification after an older staged target

`b864e18` updates `stock_action_qualification.py` and `test_stock_action_qualification.py`. The feasibility estimate counts the additional REST segments, known-ID sweep, replay, and polling cadence required after publishing an older target. It checks catalog bounds through the qualifying horizon. The qualification regression passed. With a request cap that covered only the old traversal, the replacement manifest returned `attempt_headroom` before any mock request. With more headroom it included the follow-up work. The original two-cohort run still completed within the campaign caps.

## WR-02 Replay interval on request-window exhaustion

`4e61fb5` updates `alpaca_actions.py`, `stock_actions.py`, `test_alpaca_actions.py`, and `test_stock_action_monitoring.py`. Replay distinguishes a request that reaches dispatch from time spent in the caller's pre-request checks. Exhausting the request window before dispatch preserves the staged interval. An in-flight timeout still qualifies for interval reduction. Ten focused adapter and collector cases passed. Both collectors resumed the original interval after an accepted REST segment used the remaining request window. A separate adapter case exercised timeout inside a pre-request guard, with zero traffic reaching the mock transport.
