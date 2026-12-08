---
phase: 28-qualify-bond-sources-and-prices
verified: 2026-12-06T19:59:50Z
status: passed
score: 3/3 must-haves verified
overrides_applied: 0
---

# Phase 28 verification

Birja can qualify affordable real Treasury and corporate bond issues using
complete reviewed terms and independently reproducible modeled prices.
Verification used source commit `5d55d469` and the evidence clock
`2026-12-06T19:46:18Z`.

## Observable truths

| Roadmap criterion | Status | Evidence |
|---|---|---|
| An outstanding nominal USD Treasury and an outstanding reviewed U.S. corporate issue have complete terms and affordable minimum buys. | VERIFIED | Treasury `91282CRQ6` and Northern Trust `US665859AY02` have versioned fixed-coupon schedules, entitlement and payment conventions, restrictions, denomination, maturity and outstanding-status references. The accepted minimum dirty cash amounts are $100.66 and $1,917.86 against $10,000. [Issue terms](28-QUALIFICATION.md#issue-terms-and-outstanding-status) |
| A bounded source check records usable terms, dated inputs, source versions, cadence and applicable free-use scope. | VERIFIED | Verified the acquired byte hashes and byte counts in the campaign receipt from four successful fixed-endpoint GETs. The retained normalized inputs bind both issue contracts and dated benchmarks to reviewed source references. [Campaign and scope](28-QUALIFICATION.md#bounded-public-campaign-and-permitted-inputs) |
| The exact observations reproduce both modeled prices and each category has an independent freshness boundary. | VERIFIED | Two independent verifier replays produced identical bytes. Separate 80-digit Decimal cash-flow arithmetic matched clean, accrued and dirty prices to eight places and minimum cash to cents. Exact expiry spot-checks refused Treasury at Dec 7 23:00 UTC and corporate HQM at Dec 16 23:00 UTC, with both qualified just before their own boundaries. [Price reconstruction](28-QUALIFICATION.md#independent-price-reconstruction) · [Cadence](28-QUALIFICATION.md#cadence-and-expiration) |

| Issue | Model | Clean per $100 | Dirty per $100 | Minimum dirty cash |
|---|---|---:|---:|---:|
| Treasury `91282CRQ6` | `treasury_cmt_ytm_v1` | $99.95979370 | $100.65622227 | $100.66 |
| Northern Trust `US665859AY02` | `corporate_hqm_spot_v1` | $95.69712148 | $95.89309370 | $1,917.86 |

## Artifacts and wiring

- The [qualification service](../../../backend/app/services/bond_qualification.py)
  validates terms, uses the shared cent quantum, applies the source calendar
  and computes modeled prices with Decimal arithmetic. All five planned
  service exports imported successfully in Python. The SDK artifact scanner
  treated their flow-style list as a single export token.
- The [CLI](../../../backend/app/tasks/bond_qualification.py) separates
  bounded collection from replay. Replay checks the normalized terms and
  source versions and feeds both cohorts to the same qualification service.
  The [input bundle](28-QUALIFICATION-INPUTS.json) comes from the documented
  public source check and is used by the recorded replay command.
- The [bond tests](../../../backend/tests/test_bond_qualification.py) exercise
  the pure rule and the CLI, including the month rollover and a cutoff that
  can occur before input expiry. All four GSD key-link checks passed.

## Behavioral checks

- Replayed the stored bundle twice under `unshare --net` with a loopback-only
  assertion and compared complete output byte for byte. Input SHA-256
  `a963fe962657af567cb3ba437876dc2ed651989c0efc162ee3d547a2297bd4ff`.
  Output SHA-256
  `2edcd05ba6aa266ebf446569ca159879636f4c91ad6b41cddf914c156b59bba6`.
- Ran the separate cash-flow calculation and verified the expected six
  Treasury and eight corporate cash flows, prices and accrued amounts.
  Evaluated the stored observations one second before and exactly at each
  respective expiry.
- Ran `pytest -q tests/test_bond_qualification.py` against the existing
  disposable test services. All 32 cases passed. Focused Ruff lint,
  Ruff format checks and mypy passed. [Execution validation](28-VALIDATION.md)

## Requirements coverage

| Requirement | Plans | Status |
|---|---|---|
| BOND-01 | 28-01 and 28-02 | SATISFIED by the qualified terms and affordable minimum lots in both cohorts. |
| BOND-02 | 28-01 and 28-02 | SATISFIED by the bounded source record, documented scope and reproducible versioned observations. |

The [review](28-REVIEW.md) records zero open findings. The phase evidence is
for source and pricing qualification at the recorded clock. Phase 29 owns
trading integration and Phase 31 owns production trading verification.
