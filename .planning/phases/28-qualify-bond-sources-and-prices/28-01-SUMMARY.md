---
phase: 28-qualify-bond-sources-and-prices
plan: "01"
subsystem: bond qualification
tags: [bonds, treasury, hqm, decimal, pricing, evidence]
requires:
  - phase: v0.11.0 portfolio baseline
    provides: Existing $10,000 virtual starting balance and cent rounding convention
provides:
  - Reviewed issue terms and source evidence contracts
  - Deterministic Treasury and corporate modeled prices
  - Separate publication clocks and a minimum purchase cash check
affects: [28-02, 29-trade-bonds-in-existing-portfolios, 31-verify-recovery-and-production-trading]
tech-stack:
  added: []
  patterns: [frozen data classes, bounded dated evidence, Decimal cash flows]
key-files:
  created:
    - backend/app/services/bond_qualification.py
    - backend/tests/test_bond_qualification.py
  modified: []
key-decisions:
  - "Treasury uses the XRM 4.8 nominal-period YTM convention with a CMT proxy."
  - "Corporate HQM uses ACT/365 fixed through adjusted payment dates and U.S. 30/360 accrual."
  - "Date-only valuation conservatively holds the complete cutoff day before cash payment."
patterns-established:
  - "Specify the as-of instant, policy version, business dates and source use scope in replay evidence."
requirements-completed: [BOND-01, BOND-02]
duration: 12min
completed: 2026-12-06
---

# Phase 28 Plan 01 — Bond terms, pricing and expiry

**An immutable, deterministic qualification rule validates fixed-coupon issues and prices a minimum lot using dated Treasury CMT or HQM observations.**

## Performance

- Started 2026-12-06T19:21:43Z
- Completed implementation 2026-12-06T19:33:47Z
- Tasks complete 3/3
- Source and test files created 2

## Interface for 28-02

`app.services.bond_qualification` provides `IssueTerms`, `CurveObservation`,
`FreshnessPolicy`, `price_bond(terms, observation, valuation_date)` and
`qualify_issue(terms, observation, policy, *, as_of, starting_cash)`.

- `IssueTerms` includes `CouponPayment` rows with nominal date, adjusted cash date and UTC
  entitlement cutoff. `entitlement_basis` records the authority. `settlement_policy` is
  `hold_from_cutoff_to_payment` and `restriction` is `plain_fixed_coupon`. Issue reviews bind
  internal and external identities to the exact terms revision SHA-256. Reviews and normalized
  Treasury auction rows remain attached to the issue. Original Treasury terms must match a
  complete issued row. A valid reopening preserves the original issue and accrual dates.
- `CurveObservation` includes `CurvePoint` values in percent, `observed_on` as a New York date
  or month end, UTC `acquired_at`, SHA-256 `digest`, and `SourceUseReview`. Price sources are
  `treasury_cmt` and `treasury_hqm_eom`. Their review permits `collection`, `display`,
  `derivation` and `retention` for the same source ID and version.
- `FreshnessPolicy` carries the source ID and version, policy and calendar versions, explicit
  coverage start and end, sorted publication business days, New York publication time, grace
  business days and an age cap in local calendar days. HQM also supplies its release business-day
  index in the following month. The earlier of the publication deadline plus grace or local
  midnight at the age cap is the exclusive observation expiry. `Qualification.evidence` also
  bounds `expires_at` by the issue and source-use review expirations.
- `Qualification` contains the admitted `BondPrice` and `QualificationEvidence` on success.
  Refusals contain a stable reason and omit the price and evidence. Prices expose `price_kind`,
  `model_version`, `valuation_date`, `clean_per_100`, `dirty_per_100`, `accrued_per_100` and
  `minimum_cash_usd`. Intermediate results retain the model's 64-place decimal context. Round
  `minimum_cash_usd` once to cents with half-even rounding from the unrounded dirty price.

## Model conventions

- `treasury_cmt_ytm_v1` interpolates CMT par yields at the remaining nominal semiannual term
  for use as one yield-to-maturity proxy. It uses simple interest for the first fractional
  semiannual period and then compounds once per remaining full period. Accrual uses actual days
  divided by the actual nominal coupon period. The adjusted cash dates govern the entitlement
  hold. [Treasury XRM §4 Eq. 4.8](https://home.treasury.gov/system/files/226/The-XRM-Yield-Curve-Methodology.pdf#page=24)
- `corporate_hqm_spot_v1` interpolates spot rates by ACT/365 fixed horizon to the adjusted
  payment date. Use the published half-year point with simple interest below a half-year and
  semiannual compounding at and above a half-year. Accrual uses U.S. 30/360 over nominal coupon dates.
  [Treasury HQM discount conventions](https://home.treasury.gov/system/files/226/hqm_pres.pdf#page=13) ·
  [FINRA 11620(b) 30/360 examples](https://www.finra.org/rules-guidance/rulebooks/finra-rules/11620)

## Verification

| Check | Result |
|---|---|
| Terms RED and GREEN | Expected missing implementation on RED. Five tests passed after implementation. |
| Price RED and GREEN | Expected missing price entry points on RED. Five tests passed after implementation. |
| Freshness RED and GREEN | Expected missing freshness types on RED. All 15 focused tests passed after implementation. |
| Focused Ruff lint and format | Passed for both changed files. |
| Focused mypy | Passed for `app/services/bond_qualification.py`. |

The focused tests used the existing test guard's owned Compose path with the pinned
Postgres and Redis images and dynamically allocated loopback ports. The standard test
ports were already occupied by an earlier shared test stack. The isolated backend was
synced from the pinned runtime and dev dependencies using the local cache. The unused
audit group was excluded from this focused run because its `filelock` wheel was uncached.

## Task commits

| Task | RED | GREEN |
|---|---|---|
| 28-01-01 Terms | `9b1f9709` | `b2979310` |
| 28-01-02 Models | `c35c2b17` | `3d261aa1` |
| 28-01-03 Freshness | `ba874c63` | `2c399b07` |

## Next plan

28-02 can call the same pure rule for the bounded source qualification and offline replay.
This plan's tests use synthetic observations. Qualification of both current public issues
and closure of BOND-01 and BOND-02 depend on the 28-02 evidence.

## Self-Check: PASSED

Both created files exist, all six task commits are present, and no tracked files were deleted.
