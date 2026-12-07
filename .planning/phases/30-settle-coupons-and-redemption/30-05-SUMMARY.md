---
phase: 30-settle-coupons-and-redemption
plan: "05"
subsystem: portfolio-valuation
tags: [bonds, portfolio, daily-values, postgresql, decimal]
requires:
  - phase: 30-settle-coupons-and-redemption
    provides: Exact 0031 eligibility, approved bond inputs and restricted settlement
provides:
  - A reconciled financial snapshot for private Portfolio, comparison and daily capture
  - Standalone coupon cash and held par valuation from the same entitlement facts
affects: [portfolio-decoders, portfolio-ui, captured-value, candidate-verification]
tech-stack:
  added: []
  patterns: [owned MVCC snapshot, finite revision selection, exact Decimal valuation]
key-files:
  created:
    - backend/tests/test_bond_portfolio_valuation.py
  modified:
    - backend/app/services/portfolio.py
    - backend/app/services/portfolio_math.py
    - backend/app/schemas/portfolio.py
    - backend/app/schemas/portfolios.py
    - backend/app/api/v2/portfolios.py
key-decisions:
  - Read bond prices and payment facts with the cash and holdings snapshot, then recheck the owned active books and current market authority.
  - Include pending principal inside the holding value and eligible coupons separately. Suppress both pending entries once the matching receipts are visible.
  - Preserve the predecessor wire shape and append new daily values through the existing first-capture policy.
requirements-completed: [BOND-12, BOND-15, BOND-16]
duration: 29min
completed: 2026-12-07
---

# Phase 30 Plan 05 — Reconcile bond holdings and payments in Portfolio

**Owned portfolio details, comparison and daily values use the same face, cost, valid dirty mark and contractual cash.**

## Task commits

| Scope | Commit |
| --- | --- |
| Exact par and coupon calculator RED | `02dbd606` |
| Private canonical valuation and phase-aware SQL | `128c4063` |
| Signed-in successor and retained projection regressions | `e3b931e2` |
| Shared private holding and cash wire fields | `2b55e4a7` |
| Existing sibling proof query diagnostics | `fbc109db` |

## Snapshot and accounting

- The revision-only query binds the projection to a supported schema. The
  financial statement reads the owned roots, cash, positions, entitlement
  state and source evidence together. Its bond clock is captured once inside
  the SQL statement. The final statement checks only ownership, lifecycle
  and market authority. The enrolled scheduler uses the same projection when
  appending a daily observation.
- Bond face values at the current qualified dirty price per $100. A mark that
  still includes a detached coupon is excluded. On or after its verified
  payment date the model can exclude the earlier cash leg, so an eligible
  unpaid coupon can be shown separately. A sold-out active portfolio may
  still have a coupon. Unresolved payments and stale marks preserve known
  values and leave the affected valuation incomplete.
- For due principal, the verified par amount is the holding value. The final
  coupon is separate. After posting, the cash and retained receipt replace
  the claim and the redeemed holding disappears from the current view.
  The calculator reconciled $8,000 cash, $2,000 face and $41.50 in final
  coupon to $10,041.50 with a 20.33% bond allocation.

## Wire contract for Plans 07 and 08

- Both private statement shapes add `class_values.bonds` and
  `class_allocation_percent.bonds` as exact decimal strings or `null`, and
  `pending_bond_cash` as an array, even when empty. An older supported schema
  omits those keys and keeps the existing excluded bond count behavior.
- A bond holding extends the ordinary fields with `asset_class: "bond"`, its
  stable `issue_key` and `bond_mark`. `quantity` is USD face. `mid` and
  `average_cost` retain the existing per-unit convention. `stock_mark` and
  `provider_asset_id` are `null` for a bond. An unpriced holding keeps its
  face and cost and has `current_value: null`.
- `bond_mark` contains `state` (`modeled`, `principal_due` or `unavailable`),
  nullable `reason`, `source_id`, `source_version`, `observed_on`,
  `valuation_date`, `clean_per_100`, `accrued_per_100` and `dirty_per_100`.
  Dates are calendar dates. The three amount fields are plain decimal
  strings when available. Model prices and accrual are per $100 face.
- Each pending row has `issue_key`, `name`, `kind` (`coupon` or `principal`),
  `effective_on`, `amount` and `included_in_holding_value`. The last field
  identifies par already represented in a holding. Coupons include detached
  claims for a sold-out book. Pending entries are ordered by effective date,
  issue and kind. Sum detached cash with the known holdings only once.
- An incomplete book still has `known_value`. Bond-specific incompleteness
  contributes to `unvalued_bond_count` and `unvalued_holding_count`. The
  count also covers an unresolved earned amount after selling all of an issue.
  The aggregate total, return and allocations remain unavailable in that case.
  Daily history keeps its prior wire and recorded points.

## Adjacent compatibility edits

The route registers the new shared wire types in its existing explicit
Pydantic rebuild namespace. The constant-query tests account for one
additional metadata-only revision read, while enforcing one cash-bearing
query, the final ownership fence and a constant bound across portfolio counts.

## Verification

- The standalone test campaign passed 30 cases for current and retained
  valuation, exact Decimal math, the two categories, quote expiry, review
  holds and ordinary scheduled cash. The calculator reached 100% branch
  coverage in this run. A subsequent retained `0030` check passed with a
  positive bond holding and unchanged predecessor response fields.
- The guarded regression campaign passed 102 cases covering the planned
  owned API, daily capture, comparison and valuation paths together with
  the concurrent snapshot and existing stock valuation checks. Two existing
  query-count assertions in the stock tail expected the predecessor statement
  total. Both passed in the focused replay after accounting for the new
  metadata read. Their assertions retain one financial read and one fence.
  Combined component evidence shows 99% for `portfolio.py`, with two
  unchanged restricted-stock rendering lines outside these groups. The
  full critical-coverage gate remains part of Plan 10.
- The authenticated scheduler recorded daily points and posted once-off
  coupon and principal amounts. One test committed the three payments
  between the owned financial read and its final authority check. The
  in-flight result kept the previously consistent snapshot. The next
  result replaced pending cash with the corresponding cash balance and
  preserved the valuation and earlier daily rows. Closed and foreign
  portfolios received no private pending values or capture writes.
- Ruff, format, mypy over 169 app source files and Git whitespace checks
  passed. The second pinned disposable pair was removed with its exact
  project identity. The original pair is reserved for subsequent plans.

Phase 31 retains ownership of encrypted release recovery and hosted CI.

## Self-Check: PASSED

Both tasks and all scoped commit hashes are present. The diff preserves
tracked files. The phase orchestrator owns the shared phase status and roadmap.
