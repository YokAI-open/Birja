---
phase: 30-settle-coupons-and-redemption
plan: "03"
subsystem: payments
tags: [bonds, postgresql, payment-calendar, contract-authority, receipts]
requires:
  - phase: 30-01
    provides: Exact 0031 roles, contract reviews, obligations and payment receipts
  - phase: 30-02
    provides: Existing portfolio and equity compatibility on 0031
provides:
  - Quote-independent reviewed coupon and maturity obligations
  - Issue-scoped conflict evidence, resolution and trading admission
  - Real restricted publisher and trade fixtures with controlled due dates
affects: [30-04, 30-05, 30-10, 31]
tech-stack:
  added: []
  patterns: [canonical schedule comparison, immutable evidence, shared issue transaction lock]
key-files:
  created:
    - backend/app/services/bond_payment_rules.py
    - backend/tests/test_bond_payment_rules.py
    - backend/tests/bond_payment_fixtures.py
  modified:
    - backend/app/services/bond_qualification.py
    - backend/app/services/bond_markets.py
    - backend/app/tasks/bond_publish.py
    - backend/tests/test_bond_publish.py
    - backend/tests/test_bond_markets_api.py
    - backend/tests/test_bond_trading.py
    - backend/tests/test_bond_trade_api.py
    - deploy/BOND-INPUTS.md
key-decisions:
  - Bind the complete cash schedule to reviewed terms and banking-calendar coverage.
  - Keep obligation IDs on equivalent renewal and require a matching new review linked to a hold before clearing it.
  - Publish and report terms independently when the paired price is refused.
requirements-completed: [BOND-12, BOND-13, BOND-15]
duration: 19min
completed: 2026-12-07
---

# Phase 30 Plan 03 — Publish contractual authority

**Reviewed banking dates and cutoffs establish exact coupon and principal obligations through maturity. The restricted publisher preserves the original schedule on renewal and freezes only an issue with conflicting reviewed terms.**

## Task commits

| Task | RED | Verified implementation |
|---|---|---|
| Derive auditable obligations | `f1f768a9` | `bc158888` |
| Publish independent terms and enforce holds | `f1cac3df` | `981f5c2c` |

## Authority and compatibility

- `ContractReviewPacket` binds normalized issue terms, source locations and
  digests, specific review scope, a finite review clock and a covered
  banking calendar. `derive_contract_schedule` verifies exact adjusted cash
  dates and UTC cutoffs. The derived last coupon and principal share a due
  date and have separate stable obligation identities.
- `publish_bond_contract(db, packet, clock=...)` uses the real migrator
  and existing advisory issue lock. Equivalent renewals preserve all
  obligation IDs. A conflicting review commits the quoted proposal and places
  a hold without changing the prior schedule. Release requires more recent
  matching authoritative evidence linked to the current held review ID.
- A quote on 0031 requires current matching contract terms. A combined
  `publish_bond_input(db, packet, contract=..., clock=...)` can retain a
  valid contract or hold when the price is refused. The existing quote
  input format and its retained 0030 provenance digest remain usable.
  The operator CLI returns status 2 for a held review or refused price
  and reports persisted contract evidence in its receipt.
- The signed-in market state combines 0031 contract authority and active
  price evidence in one query after selecting the finite schema path.
  Holds stop new fills and remove the mark. Same-key fill receipts still
  replay. Existing 0030 reads follow their retained branch.

## Verification

| Check | Result |
|---|---|
| All six planned rule, qualification, publisher, market and trade test files | 95 passed in 65.30 s on the guarded pair |
| Affected rule, qualification and publisher tests after the price-grade refinement | 60 passed in 23.50 s |
| `bond_payment_rules.py` and `bond_publish.py` coverage | 100%, 334 statements and 104 branches |
| Ruff format, Ruff checks, mypy on affected runtime modules and `git diff --check` | Passed |

Tests preserve the approved April 2028 Treasury and November 2028
corporate weekend adjustments, UTC offsets and separate maturity cash legs.
The authenticated migrator published retained 0030 input, upgraded the
database to 0031, and admitted the matching contract during a refused
quote. Other checks exercised initial and renewed terms, explicit resolution,
CLI receipts, an exact expiry, neighbor isolation, same-key replay and
regular-session buys of both synthetic due cohorts under the restricted app
role. Plan 10 will exercise its compiled isolated runtime through the
production-shaped TLS path.

## Handoff

- Plans 04 and 05 can call `controlled_bond(cohort, database_now, mature=...)`
  from `tests.bond_payment_fixtures`. Use a timestamp obtained from
  `SELECT clock_timestamp()` on the owned disposable database. Use
  `controlled_quote(entry_contract, buy_at)` and the real migrator to
  admit the entry proof. Use `fill_bond(factory, portfolio, issue_key,
  settings, buy_at, face=...)` for the recorded restricted fill. Renew
  `current_contract` at the captured database time before running the
  scheduler. `mature=True` creates a final coupon and co-due principal.
  Settlement stays on the real database clock.
- Plan 05 can reuse `bond_market_state(issue, version, as_of, (head, review))`
  for the 0031 mark in an already scoped statement snapshot. An absent
  pair must be represented as `(None, None)` on 0031. Omission selects
  the retained 0030 projection.
- Plan 10 can use the same normalized proof on its guarded writer.
  [Operator inputs](../../../deploy/BOND-INPUTS.md) describe the packet
  and both CLI paths. The original loopback pair remains available.
- The 0031 schema and ACL fingerprints remain exactly those from
  [30-01](30-01-SUMMARY.md). The retained 0029 release source preflight
  still requires the Phase 31 successor recovery campaign.

## Deviations

The short synthetic Treasury fixture includes a synthetic one-month
benchmark node because its retained Phase 28 observation starts at two
years. Its controlled trade and exact schedule use existing model rules.
The maturity API replay case renews the proof before testing the ordinary
maturity refusal, separately from the contract expiry test. The final
focused rerun confirms current reviewed corporate cash survives a loss of
price-grade eligibility while the quote remains refused.

## Self-Check: PASSED

Implementation, tests and operator instructions exist. All four task
commits are on the local feature branch. The scoped diff removes no
tracked files.
