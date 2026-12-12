---
phase: 32-qualify-precious-metal-sources-and-prices
verified: 2026-12-10T14:00:03Z
status: passed
score: 4/4 must-haves verified
overrides_applied: 0
source_commit: 82f0693f2a4e99957936c3c154b4969463c3dfd3
---

# Phase 32 verification

**Phase goal** — Birja can determine whether a measured free observation for each of XAU, XAG and XPT is permitted and current enough for simulated execution.

**Result** — All four roadmap criteria passed. The measured WorldSpotRate dated daily composite is eligible for all three metals. The free intraday observations remain ineligible.

## Observable truths

| # | Roadmap criterion | Status | Evidence |
| --- | --- | --- | --- |
| 1 | A bounded, real-source campaign establishes coverage, basis, per-metal clock, quota headroom and the precise permitted uses. | VERIFIED | Independently matched the URI, collection timestamp and payload digest for all 16 exact packet receipts to successful collection receipts. Four intraday rounds covered the three metals twice in each of two windows. The campaign recorded 21 reads including preliminary reads versus its 24-attempt ceiling. The daily receipt matches the exact documented keyless CSV and scopes collection, attributed display, valuation, simulated execution, minimum receipt fields and restricted encrypted recovery to that dataset. [Collection and rights](32-QUALIFICATION.md#candidates-measured) · [Publisher daily dataset](https://worldspotrate.com/data/) |
| 2 | Normalize exact USD per troy ounce and prefer eligible intraday observations up to 15 minutes old, using the original source clock. | VERIFIED | `normalize_quote` uses Decimal with explicit unit and quote direction. The code checks original observation time and does not advance it on reread. The phase test suite proves age zero, 900 seconds inclusive, fractional overrun, replay preference and typed refusal. Actual StoneX-marked Standard Bullion rows lacked verified original upstream clocks and receipt rights, and the bundle could not prove each row's clock. Goldprice.dev's oldest constituent ages were 988.491–1012.080 seconds. [Normalization and policy](../../../backend/app/services/metal_qualification.py#L160) · [Clock checks](../../../backend/tests/test_metal_qualification.py#L193) |
| 3 | Use an independent dated daily observation only within its own publication and age bounds. Refuse carried or relabelled values. | VERIFIED | The CSV collector requires consecutive UTC dates, differing closes and valid ranges, then retains only the previous completed UTC day's close. Both independent replays selected 2026-12-09. The replay at the 52-hour cutoff returned `daily_expired` for all three. The pytest suite proves incomplete date refusal, publication grace, weekend handling and expired intraday reclassification refusal. The exact dataset applies one conservative calendar-day rule across weekends and holidays. If a distinct close cannot be established, the prior close keeps its original deadline. [Daily evaluation](../../../backend/app/services/metal_qualification.py#L300) · [Daily tests](../../../backend/tests/test_metal_qualification.py#L381) |
| 4 | Prove affordability and cent rounding for a 0.001-troy-ounce buy and sell of each metal. | VERIFIED | Separately multiplied each retained exact source close by `Decimal("0.001")` and rounded once with `ROUND_HALF_EVEN`. The results below match both replay sides. Each is affordable from the existing $10,000 cash baseline. Independent unit cases cover the cent-exact available cash boundary and rejection below it. [Cash calculation](../../../backend/app/services/metal_qualification.py#L198) · [Cash checks](../../../backend/tests/test_metal_qualification.py#L145) |

The seven plan truths fit these four criteria. The collector and quotation policy return specific refusal codes. An all-metals replay fails whenever any metal lacks an admissible observation at the explicit clock.

| Metal | Exact USD/toz | Original UTC price date | 0.001 toz buy | 0.001 toz sell |
| --- | ---: | --- | ---: | ---: |
| XAU | 3832.465 | 2026-12-09 | $3.83 | $3.83 |
| XAG | 46.9825 | 2026-12-09 | $0.05 | $0.05 |
| XPT | 1390.015 | 2026-12-09 | $1.39 | $1.39 |

## Artifacts, wiring and data flow

| Artifact | Status | Verified behavior |
| --- | --- | --- |
| `backend/app/services/metal_qualification.py` | VERIFIED | All seven plan-listed exports imported from the locked interpreter. Applies reviewed usage and mode-specific clocks, normalizes exact prices and calls the existing `trade_math.q2` only at the cash boundary. |
| `backend/app/tasks/metal_qualification.py` | VERIFIED | `collect` binds fixed public routes to reviewed grants and reserved campaign slots. `replay` reads the exact packet, validates its receipt links, calls `qualify_observation` for each candidate and consumes the evaluated results. Same-clock output is deterministic. |
| `backend/tests/test_metal_qualification.py` | VERIFIED | Exercises the real pure policy and CLI with synthetic sources and mocked transports. All 98 phase-specific tests passed in the verifier's independent run. |
| `32-QUALIFICATION-INPUTS.json` | VERIFIED | Actual measured, exact provider receipt bindings and explicitly retained dated closes for XAU, XAG and XPT, alongside intraday refusal facts. The three stored daily observations equal those in the collected CSV receipt. |
| `32-QUALIFICATION.md` | VERIFIED | Ties the selected basis, source clock, bounded use scope and schedule to a reproducible command and exact packet. The recorded digests match the verifier's independent runs. |

All four planned links passed the GSD check and manual review. The SDK artifact check treated `32-01-PLAN.md`'s inline YAML `exports` list as one literal export. The independent Python import check verified each one. The dynamic data path runs from the measured public receipts to the authored dated observations to computed, per-metal CLI output. Phase 32 adds no UI.

## Independent checks

| Check | Result |
| --- | --- |
| Locked `pytest -q -p no:cacheprovider --noconftest tests/test_metal_qualification.py` from `backend/` | Exit 0, 98 passed. The phase-specific tests use pure functions and mocked transports. The verifier used this invocation to avoid starting the shared database fixture. |
| Exact packet replay twice with `python -B -m app.tasks.metal_qualification replay --input … --as-of 2026-12-10T13:42:32.670756+00:00` from `backend/` | Exit 0 twice under a separately verified loopback-only network namespace. The exact input SHA-256 was `e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70`. Identical output SHA-256 was `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869`. |
| Cutoff replay with only a temporary copy's `as_of` changed to `2026-12-11T04:00:00+00:00` | Exit 2 and `daily_expired` for each metal. Output SHA-256 `b8bfccf0c5f3a7f7d2b6be22874847f717c33be85b938a05f4a5412f0433a8a5`. |
| Source receipt and Decimal cross-check without the application service | All 16 receipt identities matched. The chosen WorldSpotRate CSV receipt reports 3,820 bytes and SHA-256 `c4b0ddd4e623e8cca6ab8fa7beef73dc7f0cf94da9644104e40f4653f69216c4`. All three exact closes, cash amounts and original dates matched. |

The phase execution record reports 219 locked tests against the isolated PostgreSQL and Redis stack. The verifier independently reran the 98 qualification cases and the probes above. A broader fixture-free test attempt hit the spot-check time limit. No additional provider requests were needed to verify the dated sample. [Execution test record](32-02-SUMMARY.md#code-review-follow-up)

## Review follow-up and requirements

The verifier inspected `984833f9` and ran its regressions. The dispatcher rechecks each grant immediately before an HTTP request, counts reservations separately from dispatches, skips remaining requests to a rate-limiting host while preserving the cap, and accepts all seven fixed routes under one reservation store. WorldSpotRate replay enforces UTC date precision and the following midnight. The code search found no unresolved debt markers or stub implementations in the three changed Python files.

| Requirement | Plans | Status | Evidence |
| --- | --- | --- | --- |
| METAL-01 | 32-01, 32-02 | SATISFIED | Criterion 1 and the exact per-metal collection receipt and scoped usage records. |
| METAL-02 | 32-01, 32-02 | SATISFIED | Criteria 2–4 and the independent prices, preference, expiry and cash proofs. |

Both roadmap-mapped requirements are claimed by the plans. There are no orphaned requirements, blocking gaps or outstanding human checks for this phase.

Phase 33 owns production ingestion and the known CSV growth issue from review WR-04. The measured CSV had 24 rows and adds one per day. That phase must verify a documented same-dataset date-range route or size a separate streaming response limit for at least three years of verified growth and alert before the limit. The bounded Phase 32 collector remains suitable for its measured cohort. Phase 35 owns production access, simulated buy and sell of each metal, History and encrypted recovery on the serving release. [Transport handoff](32-QUALIFICATION.md#phase-33-production-download-bound)
