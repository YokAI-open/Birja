---
phase: 29-trade-bonds-in-existing-portfolios
plan: "04"
subsystem: portfolio-history
tags: [postgresql, valuation, pagination, bonds]
requires:
  - phase: 29-trade-bonds-in-existing-portfolios/29-01
    provides: Guarded 0030 shared ledger with paired bond fill evidence
provides:
  - Owned portfolio detail and overview keep known balances and disclose unvalued bond face
  - Existing private History pages preserve legacy trade results and continuation tokens
affects: [29-05, 29-06, 29-08, 30]
tech-stack:
  added: []
  patterns: [same-snapshot unvalued count, pre-seek asset filter]
key-files:
  created:
    - backend/tests/test_bond_portfolio_compatibility.py
    - backend/tests/test_bond_history_compatibility.py
  modified:
    - backend/app/services/portfolio.py
    - backend/app/services/portfolio_math.py
    - backend/app/schemas/portfolio.py
    - backend/app/schemas/portfolios.py
    - backend/app/services/history.py
    - backend/app/services/event_history.py
    - backend/tests/test_dividend_authority.py
key-decisions:
  - Keep bond face in the same owned financial snapshot and serialize its positive count separately from visible legacy rows.
  - Seek and page over stock and crypto trades in the existing History contracts. Plan 06 retains the independent owned bond receipt path.
requirements-completed: [BOND-07, BOND-09, BOND-11]
duration: 15min
completed: 2026-12-06
---

# Phase 29 Plan 04 — Portfolio and History compatibility

**A paired bond fill now preserves signed-in Portfolio and History reads. Portfolio discloses missing bond value while retaining separately known cash, crypto and stock values.**

## Task commits

| Task | Local commits | Result |
|---|---|---|
| 29-04-01 | `4e67725b`, `030fcf4d` | Same-snapshot valuation and compatible statement response |
| 29-04-02 | `61e1aa64`, `b30c0d08`, `6098af1c` | Stable History pages and 0030 authority fixture admission |

## Wire and ledger behavior

- Detail and overview include `unvalued_bond_count` when positive and omit it at zero. `unvalued_holding_count` includes the count of unpriced visible rows and the unvalued bond count. With positive bond face, total value, overall returns and allocation fields are null. Known cash and marked stock/crypto totals remain exact.
- The PostgreSQL snapshot already selects positive quantities for the verified owner. The service counts bond rows from that result and leaves them out of the stock/crypto holding DTOs. Daily capture uses the same service and appends an incomplete observation with a null total.
- Both History selectors constrain trades to the supported legacy asset classes before cursor seek and page lookahead. Under the signed-in test, paired bond buy/sell fills tied the timestamps of two real crypto trades and the old page content and cursor still returned the expected crypto and stock fills. The asset and activity filters retain their established behavior.
- Plan 05 can parse the same optional positive count on both statement DTOs. Plan 06 supplies the owned bond ticket receipt. Phase 30 adds bond marks and fills to the expanded read contracts.

## Verification

- The two RED runs proved the prior Portfolio validation failure and History page/cursor drift using legitimate paired fills on the isolated 0030 schema.
- Portfolio valuation, overview and daily capture command ran 59 cases. It passed 58 and reported one early incorrect expected stock/cash split in the new test. The corrected expectation matched the exact $695.34 cash and $202.00 stock mark. The final targeted command passed all three new cases, including detail, overview, sold-out restore, daily capture and History, on the original owned pair at `6098af1c`.
- The first planned History command passed 122 cases, with 13 0030 fixture setup errors. After correcting that fixture, all 31 targeted Event History and dividend authority cases passed, covering those errors. The earlier unchanged passing coverage remains applicable.
- All 17 existing exact Portfolio arithmetic tests passed. Scoped Ruff, formatting, mypy and Git whitespace checks passed.
- Tests used two separately owned pinned loopback pairs. The secondary test project was removed after testing and the original phase pair remains available.

## Deviations

The 0030 head exposed an adjacent fixture assumption in `test_dividend_authority.py`. The fixture now binds the same synthetic launch and completion evidence on 0030 and 0029, while its retained 0025 and unknown-revision behavior stays covered by the existing contract. This test-only correction is separate from application changes.

## Self-Check: PASSED
