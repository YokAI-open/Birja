---
phase: 30-settle-coupons-and-redemption
fixed_at: 2026-12-07
review_path: 30-REVIEW.md
iteration: 1
findings_in_scope: 4
fixed: 4
skipped: 0
status: all_fixed
---

# Phase 30 review fixes

## CR-01 · Current corporate grade determines price eligibility

`6c53f9f6` checks the current reviewed grade for quote publication, market
readback and Portfolio marks. The guarded tests retained the preceding quote
version, withdrew its price and order eligibility, and posted the reviewed
coupon of $41.50. [Publication](../../../backend/tests/test_bond_publish.py) ·
[Portfolio and payment](../../../backend/tests/test_bond_portfolio_valuation.py)

## CR-02 · A new confirmation uses the active review

`92ad3f01` signs 0031 previews with the active review identity and keeps
0030 token semantics. On PostgreSQL, matching terms resolved a hold but
the previous preview still required fresh confirmation at the same price.
A separate test exercised the 0030 to 0031 transition. A committed receipt
remained replayable in both scenarios. [Trade checks](../../../backend/tests/test_bond_trading.py)

## CR-03 · Early loss of outstanding status is retained as a hold

`0eec911f` validates the review, provenance and calendar before retaining
the new standing. A review of lost outstanding status before the scheduled
final payment holds the issue even when submitted afterward. Ordinary
maturity remains admissible. A guarded test retained the review, refused new
orders and skipped a due Treasury coupon during the hold. The neighboring
issue paid its $41.50 coupon and $2,000.00 principal.
[Schedule rules](../../../backend/tests/test_bond_payment_rules.py) ·
[Restricted settlement](../../../backend/tests/test_bond_payments.py)

## CR-04 · Portfolio values retain exact model precision

`6a4e0836` preserves the full model mark through the quantity product and
the portfolio totals. The half-cent tie rounds to $1,980.00. The same mark
with the smallest tested increment rounds to $1,980.01 and decodes on the
client. [Server valuation](../../../backend/tests/test_portfolio_math.py) ·
[Client validation](../../../frontend/src/api/portfolio.test.ts)

## Verification

The targeted backend run passed 139 tests at `6a4e0836`, including real
0030 and 0031 role checks on the isolated datastore. The four changed
critical modules reached 100% across 554 statements and 144 branches.
The focused client suite passed 79 tests, TypeScript, ESLint and Prettier.
Ruff and mypy passed. The full-suite evidence belongs to the source recorded in
[30-CANDIDATE.md](30-CANDIDATE.md). The compiled post-review candidate check
and Phase 31 release qualification remain separate records.

## Independent re-review

The scoped re-review passed at `6a4e08361261baa67af2105f5e605ef8dc41ac86`.
It checked the source delta after `59d5ee1a`, the affected regression
assertions and the recorded targeted results. Small synthetic checks
independently confirmed the pricing, token, standing and rounding boundaries.

| Finding | Status | Evidence checked |
|---|---|---|
| CR-01 | Resolved | The active review withdraws the retained quote from market readback, publication and Portfolio marks. The cash schedule remains admitted, and the restricted test posts the $41.50 coupon. |
| CR-02 | Resolved | The 0031 token binds the active review and the 0030 token retains its previous signature fields. The guarded tests require new consent after hold resolution and upgrade, and replay the previously committed receipt. |
| CR-03 | Resolved | Structural, provenance and time checks precede recording the confirmed early loss of outstanding status. The persisted hold blocks trading and the due payment while the neighboring issue settles. The reviewed maturity boundary preserves ordinary catch-up. |
| CR-04 | Resolved | The portfolio calculation keeps guard digits through aggregation. An exact tie produces $1,980.00 and the increment produces $1,980.01, matching the client decoder. |

The re-review found no new actionable issues in the four fixes. The compiled
candidate recheck has its own execution record.
