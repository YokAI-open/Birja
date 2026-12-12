---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "02"
subsystem: market-data
tags: [metals, postgresql, scheduler, worldspotrate, fastapi]
requires:
  - phase: 33-trade-precious-metals-in-existing-portfolios
    provides: Schema 0032, metal registry, append-only reviewed source authority and symbol locks
provides:
  - Reviewed daily CSV intake for XAU, XAG and XPT with independent admission
  - Durable two-slot collection in the ordinary scheduler
  - Private market reads with authorized display and execution deadline
affects: [metal-trade-confirmation, markets, release-readiness]
tech-stack:
  added: []
  patterns: [bounded identity transport, PostgreSQL transaction locks, single-snapshot read model]
key-files:
  created: [backend/app/services/metal_daily.py, backend/app/tasks/metal_scheduler.py, backend/app/services/metal_markets.py, backend/app/schemas/metals.py, backend/app/api/v2/metals.py]
  modified: [backend/app/tasks/metal_qualification.py, backend/app/tasks/scheduler.py, backend/app/core/config.py, backend/app/api/v2/router.py]
key-decisions:
  - Collect one reviewed UTC daily composite using at most two durable PostgreSQL reservations.
  - Use the immutable admitted close and original publication/expiry clocks in market responses.
  - Retain permitted older marks through collection failure and review expiry, and hide them after explicit display withdrawal.
requirements-completed: [METAL-03, METAL-04, METAL-07]
duration: 15min
completed: 2026-12-10
---

# Phase 33 Plan 02 — Daily price collection and market reads

**The ordinary scheduler admits exact WorldSpotRate daily closes for XAU, XAG and XPT under a durable shared UTC budget. Authenticated Markets reads serve those retained marks and current order availability without a provider request.**

## Task commits

| Task | Verification description | Implementation |
|---|---|---|
| 33-02-01 | `eb2ca63f` | `f0ee0098` |
| 33-02-02 | `0fd50728` | `4ef2d3fa` |
| 33-02-03 | `fa77f1ac` | `472117da` |

## Runtime contracts

- `app.services.metal_daily.new_daily_client()` creates the dedicated keyless client with environment proxy lookup and redirects disabled. The fixed CSV endpoint allows a five-second maximum request, identity transfer, a 2 MiB hard limit, and a warning at 80% of that limit. The bounded CSV reader caps headers at 512 bytes, lines at 1,360 bytes, cells at 64 bytes and the row at 21 columns.
- `METAL_COLLECTION_ENABLED=true` opts the dedicated scheduler into `run_metal_cycle(sessionmaker=..., http=..., clock=...)`. Its ordinary loop checks every 15 seconds. The collector commits the first reservation in `[00:15, 03:55)` or the conditional retry in `[03:55, 04:00)`, UTC. It skips work with an in-flight reservation, keeps abandoned slots spent and rechecks the approved revision before dispatch and under the symbol locks before publication. Publication confirms the exact persisted reservation.
- Independently admitted marks preserve the authored UTC date, original exact USD close per troy ounce, publication upper bound, next expected UTC midnight, exclusive 52-hour deadline and review revision. A stale, unchanged, flat, malformed or unrepresentable price fails that metal's admission. Retry cannot overwrite an accepted sibling's original evidence.
- GET `/api/v2/metals` returns `{items: MetalMarketOut[]}` in XAU, XAG, XPT order at the enrolled schema. GET `/api/v2/metals/{symbol}` returns the same individual representation. Both are authenticated and send `Cache-Control: no-store`. The output contains `symbol`, `name`, `state`, `as_of`, `valid_until` and `mark`. The mark has a string quote ID and exact price, the authored date and observation/publication instants, plus `source=worldspotrate`, `mode=daily_reference` and `basis=utc_daily_composite_close`.
- `load_metal_market(db, symbol, as_of=...)` returns `MetalMarketState` with that decision, the observation ORM object, the enrolled coin ID and active review revision. `MetalMarkOut.from_observation` and `MetalMarketOut.from_state` produce the shared receipt and context formats. `publication_pending` can still carry an executable deadline during the old mark's grace. New execution requires a mark and non-null future `valid_until` under the shared account and symbol locks.

## Verification

- **167 passed** with the locked, offline test environment and isolated localhost PostgreSQL and Redis. The run covered `test_metal_daily.py`, `test_metal_scheduler.py`, `test_metal_markets_api.py`, `test_metal_qualification.py` and existing `test_scheduler.py`. All provider responses came from local HTTP transport fixtures.
- Scheduler tests executed as `birja_scheduler` with the canonical schema grants. At 00:15 UTC one overlapping worker gained the slot and admitted only the two valid sibling marks. After a new client at 03:55 UTC, the retry admitted the missing mark and preserved the two older facts. Exactly two requests were dispatched. A first request still in flight at 03:55 blocked the retry until it finished. Cancellation left the started slot spent and the later slot available. A late response, source review replacement or withdrawal refused publication.
- The signed-in read tests verified independent marks and a known-symbol price with the test database set to `birja_app`. A 2026-12-09 mark stayed executable during grace and stopped at 2026-12-11 04:00:00 UTC. At review expiry, the previously licensed mark remained visible without an order deadline. Explicit withdrawal returned no mark.
- The direct Phase 32 offline replay reproduced SHA-256 `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869`. A separately bounded fixture with 1,121 days fit below the warning threshold, and the transport refused the first byte over 2 MiB with or without a declared length.
- Ruff lint/format passed for all twelve touched Python files. Mypy passed for nine application files.

## Deviations from plan

None. The collection setting defaults to false. Plan 06 exercises the isolated build and Phase 35 owns production opt-in and live provider verification.

## Self-Check: PASSED

The six task commits, twelve declared source and test files, exact replay hash and scoped role evidence are present.
