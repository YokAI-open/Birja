---
phase: 32-qualify-precious-metal-sources-and-prices
plan: "02"
subsystem: metal price qualification
tags: [metals, public-feed, daily-reference, replay, evidence]
requires:
  - phase: 32-01
    provides: Exact USD per troy ounce and cash arithmetic, plus usage and timing admission
provides:
  - Fixed-route collector with private immutable round reservations and a shared 24-attempt ceiling
  - Deterministic three-metal replay at an explicit clock
  - Qualified WorldSpotRate USD daily composite close for XAU, XAG and XPT
affects: [33-trade-precious-metals-in-existing-portfolios, 35-verify-and-release-precious-metals]
tech-stack:
  added: []
  patterns: [bounded HTTPX collection, versioned evidence, fixed-clock replay, independent expiry checks]
key-files:
  created:
    - backend/app/tasks/metal_qualification.py
    - .planning/phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION-INPUTS.json
    - .planning/phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md
  modified:
    - backend/tests/test_metal_qualification.py
key-decisions:
  - Use the CC BY 4.0 WorldSpotRate final UTC daily composite close for all three metals.
  - Keep the source date, midnight observation clock, verified-published-by bound and 52-hour hard limit.
  - Confirm the next close after UTC midnight with a four-hour grace and at most two shared CSV requests per day.
  - Require new clock and use-scope evidence before admitting any intraday candidate.
requirements-completed: [METAL-01, METAL-02]
duration: 20min
completed: 2026-12-10
---

# Phase 32 Plan 02 — Qualify and replay precious-metal source evidence

One free, licensed daily CSV qualified gold, silver and platinum for simulated pricing. Two intraday windows found timely provider-marked rows with unresolved upstream scope and clock semantics, and a separate composite aged beyond 900 seconds. The selected dated USD closes replay without network access and reproduce all minimum buy and sell amounts. See the [qualification report](32-QUALIFICATION.md) and [exact input](32-QUALIFICATION-INPUTS.json).

## Task commits

| Task | Result | Commit |
| --- | --- | --- |
| 32-02-01 | RED for bounded collection and deterministic replay | `40467485` |
| 32-02-01 | RED for the documented independent daily CSV | `e2db7044` |
| 32-02-01 | GREEN for the CLI and the exact fixed routes | `169f2603` |
| 32-02-02 | Review primary terms, measure public routes and archive the qualification and replay | `6fe56137` |

## Verification

| Check | Result |
| --- | --- |
| CLI test RED | Initial import failed before creation of the CLI. Four added CSV cases failed before the route was implemented. |
| Locked metal and bond qualification tests | 123 passed, including 91 metal checks, with disposable PostgreSQL and Redis on dedicated loopback ports. |
| Changed Python files | Ruff lint and format passed. The task passed mypy. |
| Public source campaign | Two in-market windows, 21 total price requests within the 24-attempt ceiling. Exact receipts linked in the frozen input. |
| Verified daily price | XAU, XAG and XPT final December 9 UTC closes qualified under the reviewed dataset licence. Each differs from its December 8 close. |
| Two replay runs | Zero exit both times under the same verified loopback-only namespace and byte-identical SHA-256 `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869`. |
| Daily expiry replay | At 04:00 UTC December 11, exit 2 with `daily_expired` for all three. |
| Independent cash check | $3.83 gold, $0.05 silver and $1.39 platinum for both sides of 0.001 toz, rounded from the exact daily prices. |

## Deviations from plan

- The plan permits new documented routes with focused coverage. Standard Bullion's raw route exposed actual source-row metadata and the upstream identifier. WorldSpotRate’s exact daily CSV supplied the separate fallback after the original daily history lacked a proven publication policy. The CSV addition used its own fixed-route collection review and reservation with both reads counted against the original overall campaign cap.
- **[Rule 3] Prepare the existing locked test environment once.** The same cached runtime and dev environment and isolated dynamic-port services from Plan 32-01 supported both qualification suites. The offline test and analysis commands used `--no-sync` so they reused the exact installed versions without requesting the unrelated audit-only wheel. Lockfiles and dependencies are unchanged.

## Follow-on conditions

Phase 33 can use the qualified daily mode. The report defines the exact endpoint and basis, visible attribution, original price date, expiry and refresh schedule. Phase 35 must confirm the actual deployment works end to end for each of the three metals. Intraday coverage remains unqualified. The new network reads are limited to the public-price boundary already identified in the plan.

## Code review follow-up

Commit `984833f9` rechecks the grant immediately before each dispatch, suppresses further requests to a hostname after its first HTTP 429 within the round, counts real dispatches separately from durable reservations, and accepts all seven known routes in one capped campaign. WorldSpotRate replay requires date precision, the UTC calendar boundary, and evidence of publication at or after the following midnight. Other daily fixing rules are unchanged. The qualification report records the Phase 33 response-size and history-growth decision.

Seven new regression cases covered the corrected behavior. The final locked run passed **219 tests** across metal qualification, bond qualification and stock trade math, including **98 metal tests**. Ruff formatting and lint passed for the three affected Python files, and mypy passed for the two affected modules. The historical collection packet remained byte-identical with SHA-256 `e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70`. Two replays under the same verified loopback-only namespace again exited zero with digest `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869`. The expiry replay again exited 2 with digest `b8bfccf0c5f3a7f7d2b6be22874847f717c33be85b938a05f4a5412f0433a8a5`.

## Self-Check: PASSED
