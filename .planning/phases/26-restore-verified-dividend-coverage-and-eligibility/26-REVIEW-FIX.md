---
phase: 26-restore-verified-dividend-coverage-and-eligibility
fixed_at: 2026-12-05T10:36:01Z
review_path: .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-REVIEW.md
iteration: 3
findings_in_scope: 2
fixed: 2
skipped: 0
status: all_fixed
---

# Phase 26 review fixes

Both warnings from the second independent recheck have local fixes. The earlier records remain in Git history at `827bf5e` and `d69dba9`. The qualification regression used HTTP mocks and disposable PostgreSQL and Redis. Python parsing, Ruff checking and formatting, mypy on both changed application files, and `git diff --check` passed.

## WR-01 Paired cadence across distinct targets

`1730e00` updates `stock_action_qualification.py` and `test_stock_action_qualification.py`. Feasibility estimates one target per cohort per cycle using the catalog share and the attempts then available to featured. In the regression, 12 attempts fit the campaign but required three cycles. A deadline allowing one polling interval returned `time_headroom`. The longer window reported the three required cycles, and the original two-cohort qualification still completed within its caps.

## WR-02 Qualified replay dispatch

`b770f3c` updates `alpaca_actions.py`, `stock_action_qualification.py`, and `test_stock_action_qualification.py`. The qualification transport signals dispatch immediately before calling its upstream after admission, deadline, and durable attempt recording. The timed-out authority check left the exact replay interval in PostgreSQL, with zero upstream replay calls and zero replay attempt receipts. The final qualification regression and five focused direct adapter cases passed.

## Final recheck on a depleted attempt ledger

Commit cc29c18 resolves the last warning from the independent recheck.
The estimator now deducts accepted requests and applies the same remaining
campaign allowance that limits each collector cycle. The exact four-request
case first reproduced the missed refusal, then returned time_headroom after
the change. The full qualification regression, Ruff and mypy passed.
