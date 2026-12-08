---
phase: 30-settle-coupons-and-redemption
verified: 2026-12-07T11:12:39Z
status: passed
score: 8/8 must-haves verified
overrides_applied: 0
source: 6a4e08361261baa67af2105f5e605ef8dc41ac86
deferred:
  - truth: Successor encrypted restore, required hosted CI and serving release verification
    addressed_in: Phase 31
    evidence: ROADMAP Phase 31 criteria 1–4 and BOND-18 through BOND-20
---

# Phase 30 verification

The isolated candidate delivers exact contractual bond cash in eligible
portfolios and reconciles it through the existing Portfolio and History.
All five roadmap outcomes and three additional plan checks passed.
[Candidate and release boundary](30-CANDIDATE.md)

## Observable truths

| # | Outcome | Status | Evidence |
|---|---|---|---|
| 1 | Pay the verified coupon for face held at the exclusive cutoff. Preserve a qualifying seller's claim and guard orders during the unsupported cutoff window. | Verified | Contract rules validate adjusted banking dates and UTC cutoffs. The SQL selects the last fill strictly before cutoff and rounds the coupon to cents. Pricing refuses the unsupported coupon window. The final candidate credits the sold-out Treasury seller $2.44, and the schema test covers equal and later fills. [Rules](../../../backend/app/services/bond_payment_rules.py) · [Pricing](../../../backend/app/services/bond_qualification.py) · [Eligibility tests](../../../backend/tests/test_bond_payment_schema.py) |
| 2 | Retire eligible face and cost basis and credit principal once. Keep co-due coupon and principal separate in History. | Verified | Unique obligation and portfolio receipt identity and immutable receipts constrain the locked transaction. The candidate retired $2,000 face and $2,028.65 basis, credited $2,000 principal and $41.50 coupon, and returned distinct IDs with one recording timestamp and effective date across a page boundary. [Settlement SQL](../../../backend/alembic/sql/0031_bond_payments.sql) · [Browser assertions](../../../frontend/e2e/bond-payments.spec.ts) |
| 3 | Catch up during quote outage, tolerate interruption, competing workers, retries and restore, freeze closed portfolios, and hold unresolved contracts. | Verified | The normal scheduler runs bounded keyset groups on exact 0031. SQL locks issue, account and holding before reading the settlement clock and writes one transaction. Tests exercise rollback, concurrent application, prior-receipt replay, logical dump/restore, fairness and closure. An early termination persists review evidence and holds the affected issue while its neighbor settles. The candidate replays after scheduler restart. [Scheduler](../../../backend/app/tasks/scheduler.py) · [Payment tests](../../../backend/tests/test_bond_payments.py) · [Review fixes](30-REVIEW-FIX.md) |
| 4 | Reconcile bond holdings, pending cash and allocations in owned Portfolio, comparison and new daily points. Preserve known cash and face if a mark is missing. | Verified | The owned statement joins current issue facts and scoped entitlements, computes dirty marks, and derives daily observations from the same calculation. Pending par replaces the face mark and a detached coupon contributes once. The candidate moves $2,043.94 to cash without changing $10,013.47 total and retains the preceding $10,000 point. Tests exercise incomplete marks, exact dynamic values across readers, and after-cutoff ownership. [Statement](../../../backend/app/services/portfolio.py) · [Valuation tests](../../../backend/tests/test_bond_portfolio_valuation.py) |
| 5 | Filter identified bond fills, coupon and principal alongside compatible existing private History and preserve pagination. | Verified | The v2 route resolves an owned active portfolio, joins trade facts and immutable payment receipts, and projects signed decimal cash, issue and effective date. It retains existing event ranks and compatible cursors. The client keys requests by owner, selected portfolio and filters. Candidate and compatibility tests exercise same-time pagination, filters, sibling isolation and retained entries. [Route](../../../backend/app/api/v2/history.py) · [Selection and cursors](../../../backend/app/services/event_history.py) · [Compatibility tests](../../../backend/tests/test_bond_history_compatibility.py) |
| 6 | Admit ordinary 0031 operations, bind a fresh preview to current authority and preserve explicit 0030 and prior receipt behavior. | Verified | The final backend image passes fresh and upgraded bootstrap with exact grants. Schema tests reject unsupported revisions. The current review gates price and preview, and verified coupon authority remains separate. Guarded cases require new consent after renewal or upgrade while replaying committed receipts. [Admission](../../../backend/app/db/schema_contract.py) · [Trade tests](../../../backend/tests/test_bond_trading.py) · [Final bootstrap](30-CANDIDATE.md#final-source-after-code-review) |
| 7 | Keep exact bond holdings and pending cash through response validation, stock-only invalidation and portfolio switches. | Verified | Owned detail and comparison share the exact Portfolio decoder. Stock proof renewal projects only stock changes. It recomputes remaining holdings and preserves eligible pending bond cash. Full-precision half-cent boundary tests agree through server and client. [Decoder](../../../frontend/src/api/portfolio.ts) · [Portfolio hook](../../../frontend/src/hooks/usePortfolio.ts) · [Review recheck](30-REVIEW-FIX.md#independent-re-review) |
| 8 | Compile a private desktop and mobile flow that supports keyboard focus and the accepted 200%-width reflow check. | Verified | Both final Chromium journeys passed. Portfolio and History fit at 1280, 640 and 375 CSS pixels with visible focus and reduced motion. I inspected the 375px pending Portfolio and 640px settled History captures. Native browser zoom remains unverified. [UI acceptance](30-UI-SPEC.md#acceptance) · [Final candidate](30-CANDIDATE.md#final-source-after-code-review) |

## Artifacts and data flow

All 21 artifacts declared across the ten plans exist and passed the GSD
artifact check. The literal key-link check misses module aliases, ORM table
references, test-to-code imports and indirect runner wiring. I verified the
18 declared links through these call paths.

| Plan | Verified links and data flow |
|---|---|
| 30-01 | Alembic resolves the 0031 SQL file relative to its revision, checks SHA-256, and executes the reviewed statements. The SQL reads `public.bond_fill_facts` under the issue and ledger locks. |
| 30-02 | The finite schema contract admits 0031 only with verified catalogue and grant fingerprints. The admission tests import the real contract and exercise current and unsupported revisions. |
| 30-03 | The locked publisher writes the immutable review and current head using the bond payment models. The market state uses the same head and price grade for current quote admission and hold status. |
| 30-04 | `settlement_cycle` calls `run_bond_payment_cycle` before daily capture. Each selected group calls `public.apply_bond_payments` in its own transaction under the restricted scheduler identity. |
| 30-05 | The private financial statement reads `public.bond_payment_entitlements` for selected owned IDs. Daily capture uses `load_daily_portfolio_snapshot` and writes the same value and completeness fields. |
| 30-06 | The v2 route invokes `list_event_history` with the owned target and bond option. The service joins the `BondPaymentReceipt` model into the same chronological selection and verifies projections against owned account and issue facts. |
| 30-07 | The overview parser calls the detail parser's `isPortfolio`. The detail hook uses its API fetch and restricts stock-only invalidation to that asset class. |
| 30-08 | `PortfolioPage` passes owned holdings, pending payments and the active target to `PortfolioHoldings`. Allocations and cards render the live API data. |
| 30-09 | `useEventHistory` imports the supported filter types and passes the selected portfolio and cursor to the event API. `HistoryEventDetails` consumes the decoded bond discriminants and displays issue, effective date and monetary facts. |
| 30-10 | The guarded runner includes both bond journeys in the default and dedicated selections. Its fixture enrolls `birja_scheduler` on 0031. The ordinary scheduler container invokes the payment cycle. Exact runtime and attempt results are present in the compiled evidence. |

## Behavioral spot checks

- I invoked seven existing pure assertions directly using the locked Python
  environment. Both calendar adjustments, both mature reviews, the early
  termination hold, the pending principal and detached coupon reconciliation,
  and the full-precision half-cent boundary passed. [Rules assertions](../../../backend/tests/test_bond_payment_rules.py) · [Portfolio assertions](../../../backend/tests/test_portfolio_math.py)
- I independently checked every one of the 425 manifest hashes against the
  tracked candidate and the working tree. The runtime ID, fresh and upgraded
  bootstrap marker, captured proof hashes, and empty owned-resource checks
  agree with the recorded candidate. [Candidate evidence](30-CANDIDATE.md#final-source-after-code-review)
- I independently reconciled the JSON for three receipts, the same-time
  History page boundary, both daily points, the pending-to-posted balance,
  four fills in the two categories and the measured widths. The execution
  log records two Chromium passes in 50.9 seconds. [Financial and browser evidence](30-CANDIDATE.md#final-source-after-code-review)
- There are no separately declared shell probes. The broad results comprise
  the initial guarded runs and scoped replays. They account for 4,567 backend
  cases, 1,499 frontend passes, and 116 browser passes with one optional
  deployed-URL skip. The combined backend report shows 93% aggregate and
  100% across 70 required paths. Post-review checks cover 139 backend and
  79 client cases and 100% branch coverage on the four affected critical
  paths. [Test scope](30-CANDIDATE.md#browser-and-branch-verification) · [Review reruns](30-REVIEW-FIX.md#verification)

## Requirements coverage

| Requirement | Plans | Status | Witness |
|---|---|---|---|
| BOND-12 | 01, 03–05, 10 | Satisfied | Exact adjusted dates, exclusive cutoff and sold-out seller coupon. |
| BOND-13 | 01, 03, 04, 10 | Satisfied | Exact face and basis retirement, independent co-due receipts. |
| BOND-14 | 01, 02, 04, 10 | Satisfied | Authenticated bounded scheduler, competing-worker and restored receipt replay. |
| BOND-15 | 01–05, 10 | Satisfied | Frozen closed accounts, independent dated contract authority and issue-specific reviewed holds. |
| BOND-16 | 05, 07, 08, 10 | Satisfied | Owned marks, accrued and detached cash, incomplete-value policy, comparison and daily snapshots. |
| BOND-17 | 06, 09, 10 | Satisfied | Scoped filters, stable compatible cursor, exact signed dated events and final-payment separation. |

## Completion boundary

No phase requirement is orphaned. The anti-pattern scan and traced data paths
showed no stub or unreferenced blocking marker in the declared artifacts. The
four initial review findings are resolved at the candidate source. No further
human check is required for the phase's documented desktop, mobile and
measured reflow criterion. [Independent re-review](30-REVIEW-FIX.md#independent-re-review)

The isolated logical clone establishes replay for 0031. Phase 31 owns the
successor encrypted restore, successor hosted CI and actual environment
preflight and rollout. The retained exact-source 0029 gates stay enforced.
BOND-18 through BOND-20 remain open. [Phase 31 handoff](30-CANDIDATE.md#phase-31-handoff)
