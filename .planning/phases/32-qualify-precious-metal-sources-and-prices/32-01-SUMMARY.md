---
phase: 32-qualify-precious-metal-sources-and-prices
plan: "01"
subsystem: metal price qualification
tags: [metals, decimal, pricing, evidence]
provides:
  - Exact USD per troy ounce normalization and minimum cash calculation
  - Separate usage evidence and freshness rules for intraday and daily prices
affects: [32-02, 33-trade-precious-metals-in-existing-portfolios]
tech-stack:
  added: []
  patterns: [frozen evidence, explicit UTC evaluation, Decimal cash math]
key-files:
  created:
    - backend/app/services/metal_qualification.py
    - backend/tests/test_metal_qualification.py
  modified: []
key-decisions:
  - Intraday evidence uses the verified original observation with an inclusive 900-second maximum.
  - Daily evidence carries the original price date and an independent publication cutoff.
requirements-completed: []
duration: 11min
completed: 2026-12-10
---

# Phase 32 Plan 01 — Metal price and usage rules

Implemented deterministic qualification for XAU, XAG and XPT. The rules
normalize USD per troy ounce and calculate a `0.001` troy-ounce buy and sell
in exact cents with zero added commission or spread.

## Interface for 32-02

- `QuoteIdentity(symbol, provider, endpoint, tier, basis, mode, price_kind)`
  identifies the source and mode. Allowed price kinds are `spot`,
  `indicative_spot` and `daily_reference`. A raw futures quote is refused.
- `MetalObservation` preserves `identity`, `currency`, `unit`, `direction`,
  `observed_at`, `retrieved_at` and either `bid` and `ask` or `reference`.
  Units are `toz` and `g`. Direction is `currency_per_unit` or
  `unit_per_currency`. Optional `computed_at` is checked for coherence and
  never substitutes for the source observation. The default clock is
  `source`. Eligible documented alternatives are `bundle` and `conservative`
  for intraday and `daily_publication` for daily.
- `UsageReview` binds the identity and quoted unit and direction to an exact
  HTTPS terms reference and revision, review interval, intended-use flags,
  attribution and permitted receipt fields. It records retention and
  post-retirement terms. `REQUIRED_USES` and `REQUIRED_RECEIPT_FIELDS`
  contain the minimum scopes. Daily review additionally permits `price_date`.
- `IntradayPolicy` binds the identity and the admitted clock to an evidence
  reference. The absolute limit is `0 <= age <= 900` seconds and can be
  narrowed by the source or usage review.
- `DailyPolicy` binds the identity and original `price_date` to a documented
  publication zone, next expected UTC publication, nonnegative grace and
  positive absolute age limit. `MetalObservation` preserves `published_at`,
  `observation_precision`, `final` and `carried`. A date-only observation
  uses the earliest UTC instant at local midnight for that date. Both the
  grace deadline and absolute daily age deadline are exclusive.
- `qualify_observation(observation, review, policy, *, as_of, starting_cash)`
  returns a `QualifiedQuote` with original observation, normalized bid and ask,
  optional single reference, usage and clock provenance, `timedelta` age and
  exact positive buy and sell cash. The caller supplies the existing starting
  cash. A refusal raises `MetalRefused` with a stable `.reason` and no admitted
  price. `normalize_quote` and `minimum_cash` are reusable in isolation.

## Verification

| Check | Result |
| --- | --- |
| Price and cash RED | Collection failed on the expected missing pricing module before implementation. |
| Price and cash GREEN | 26 focused cases passed. |
| Eligibility RED | Collection failed on the expected missing usage and policy exports before implementation. |
| Eligibility GREEN | 69 focused cases passed. |
| Adjacent regression | 190 cases passed across metals, bond qualification and stock trade math. |
| Ruff, Ruff format and mypy | Passed for the touched Python files and service. |

Tests ran against one newly created disposable PostgreSQL and Redis pair, on
dynamic loopback ports, with the exact images from `deploy/datastores/build.sh`.
The focused command from `backend/` was
`uv run --offline --locked --no-sync pytest -q tests/test_metal_qualification.py`.

## Deviations from plan

**[Rule 3] Prepare the locked test environment from the local cache.** The
default sandboxed cache cannot be written, and the unused audit-only
`filelock` wheel was absent from the cache. The exact runtime and test groups
were prepared with `uv sync --offline --locked --no-group audit --link-mode hardlink`
and test commands used `--no-sync`. This required no new dependency or lockfile
change. The default disposable test ports were occupied, so the existing
test guard's owned Compose path assigned a separate loopback port per service.

## Task commits

| Task | RED | GREEN |
| --- | --- | --- |
| 32-01-01 exact quote and cash calculation | `9b52c2d1` | `7e43a736` |
| 32-01-02 usage, clock and eligibility | `5ed8fe8f` | `3f3688b0` |

## Next plan

The implemented rules are verified against synthetic observations. Actual
source eligibility and METAL-01/02 completion await the bounded sampling and
documentary evidence in Plan 32-02.

## Self-Check: PASSED
