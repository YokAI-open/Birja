---
phase: 34-reconcile-metal-holdings-and-history
plan: "04"
subsystem: portfolio-history
tags: [postgresql, fastapi, money, metals, cursors]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Immutable metal fills and the retained daily reference mark
  - phase: 34-reconcile-metal-holdings-and-history
    provides: Plan 07's verified revision 0033 runtime admission
provides:
  - Portfolio-scoped metal fills in private mixed History
  - Exact retained event shape and rank-8 cursor continuation
affects: [34-05, 34-06]
tech-stack:
  added: []
  patterns: [bounded tuple seek, immutable receipt projection, active portfolio response fence]
key-files:
  created: [backend/tests/test_metal_event_history.py]
  modified:
    - backend/app/api/v2/history.py
    - backend/app/schemas/event_history.py
    - backend/app/services/event_history.py
    - backend/tests/test_event_history_api.py
    - backend/tests/test_event_history_cursor.py
key-decisions:
  - Admit metal fills only for the finite 0033 capability and the all/metal buy/sell filter family.
  - Keep the existing cursor formats and use rank 8 and version 6 for metal boundaries.
requirements-completed: [METAL-12, METAL-13]
duration: 15min
completed: 2026-12-10
---

# Phase 34 Plan 04 · Private metal History

**The selected portfolio’s mixed History now lists actual metal buys and sells using each fill’s original price, execution time, quantity and settled cash.**

## Contract

`GET /api/v2/portfolios/{portfolio_id}/event-history` exposes `metal_trade` with `asset_type` set to `metal` and ID `metal_trade:<trade_id>`. The fixed roster supplies the symbol and name. The event carries the side, quantity at three decimal places, signed cash delta at two decimal places, and the original execution time in both `recorded_at` and `filled_at` as UTC strings with six decimal places for seconds. `mark` uses the Phase 33 fields `quote_id`, exact decimal `price`, UTC `price_date`, `observed_at`, `published_at`, `source=worldspotrate`, `mode=daily_reference`, and `basis=utc_daily_composite_close`.

The ordered key is `recorded_at DESC, kind_rank DESC, source_id DESC`. Versions 3 and 4 retain ranks 1–4, version 5 retains ranks 5–7, and version 6 identifies rank 8. A metal event can enter the seek for `asset=all|metal` and `activity=all|buy|sell` only after revision 0033 admission. Metal and nontrade activity combinations yield an empty first page. The separate `/history` route continues to serve stock and crypto fills.

The same scoped join selects and hydrates metal candidates using exact portfolio, owner, coin, execution and observation identity. Asset and side predicates precede seek and lookahead. The existing final active-portfolio check governs the response, and the private route sends `Cache-Control: no-store`.

## Verification

- 226 cursor and projection cases passed. Fixed fixtures assert the exact retained v3, v4 and v5 bytes and the new bounded filter and scope behavior.
- 258 directly affected tests passed on disposable PostgreSQL and Redis. The new authenticated integration case uses genuine 0032 fills, upgrades the still-populated database to 0033, and executes a new fill on 0033. It traverses old cursors through tied metal and crypto fills alongside a genuine bond trade and checks both trade sides, sibling and foreign scopes, and closure immediately before the final fence.
- New daily quotes changed the available market price while the original History response and physical trade/fact rows were identical. The closed strategy retained those same physical records.
- Every changed executable line and branch in the three application modules was exercised. The isolated test subset covered 93% across the complete three files, including inherited code. Integrated testing owns the project-wide coverage gate and reruns the inherited shared fixtures with the Plan 08 revision-pin updates.
- Ruff lint and format, targeted mypy and Git whitespace checks passed.

## Task commits

1. Strict wire and cursor contract (`ea91b5d0` RED, `f2a90c2e` GREEN).
2. Owned retained fills in the mixed seek (`7432ba9a` RED, `df4f10af` GREEN).

## Deviations and integration notes

- [Rule 3] Updated the existing API test’s exhaustive OpenAPI discriminator expectation to include `metal_trade`. This assertion is in `backend/tests/test_event_history_api.py`, outside the original file list.
- The pre-integration compatibility run encountered the inherited `dividend_books` fixture’s hardcoded head 0032 assumption. Plan 08 owns the corresponding shared fixture update and the integrated replay.

## Self-Check: PASSED

The plan files and four task commits are present. The wire is ready for the Phase 34 frontend parser.
