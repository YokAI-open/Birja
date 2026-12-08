---
phase: 29-trade-bonds-in-existing-portfolios
verified: 2026-12-07T00:34:06Z
status: passed
score: 5/5 roadmap outcomes verified
overrides_applied: 0
deferred:
  - truth: "Coupons, maturity credits, bond marks and combined History"
    addressed_in: "Phase 30"
    evidence: "BOND-12 through BOND-17 and the Phase 30 roadmap"
  - truth: "Successor encrypted recovery and acceptance on the serving host"
    addressed_in: "Phase 31"
    evidence: "BOND-18 through BOND-20 and the Phase 31 roadmap"
---

# Phase 29 verification

The final isolated candidate at product commit `3a6f35c1382c109ee10d1404dedaa00d14f401b0` supports discovery and simulated trading of the qualified Treasury and corporate issues in the selected owned portfolio.

## Observable outcomes

| Roadmap outcome | Status | Evidence |
|---|---|---|
| Discover both categories with terms, lot and dated modeled price | Verified | The live React Queries in Markets fetch the signed-in v2 search and detail routes. The API reads published issue versions, checks qualification and serializes the coupon schedule, denomination, source, observation date and price type. The browser discovers both issues and opens each ticket with the chosen portfolio. [Markets API tests](../../../backend/tests/test_bond_markets_api.py) · [Browser journey](../../../frontend/e2e/bond-trades.spec.ts) |
| Buy and sell either category with exact preview and immediately available proceeds | Verified | Four HTTP 201 confirmations pair one purchase and one sale per category. Clean amount plus accrued interest equals the confirmed total in each receipt. Both positions finish at zero and the chosen portfolio finishes at its original USD 10,000.00. The settlement inserts zero fee and moves the dirty cash total without added spread. [Settlement](../../../backend/app/services/bond_trading.py) · [Candidate orders](29-CANDIDATE.md#browser-orders-and-refusals) |
| Refuse an ineligible order or obsolete preview | Verified | The preview token binds the owned portfolio, version digest, exact details and deadline. Settlement rechecks under its locks, including a final check before commit. The candidate rejects replaced pricing and closed or expired orders, with a separate confirmation for the replacement preview. Corrected Markets withdraws Trade at the server cutoff. [Review fixes](29-REVIEW-FIX.md) · [Market and expiry checks](../../../backend/tests/test_bond_trading.py) |
| Share cash across instruments and commit exactly one owned position change | Verified | The bond path locks its issue, then the existing account cash row and holding before calculating or booking. It writes the trade and evidence together and rolls back on refusal. Guarded PostgreSQL tests cover crypto, curated and catalog stock contention, a competing bond, portfolio closure, the owner boundary, cash and face rejections and the global order-key race. The browser's sibling portfolio retains its starting cash and face. [Restricted financial tests](../../../backend/tests/test_bond_trading.py) · [Migration evidence](29-01-SUMMARY.md) |
| Show and recover the original receipt and reproduce the exact fill price | Verified | The receipt uses immutable fill facts with a retained price-version foreign key. Owned lookup and exact replay return the original without movement, and changed intent conflicts. The final browser recovered its first receipt after the confirmation response was discarded and sent zero further confirmations. Independently reproduced exact per-100 amounts, dates and model for all four receipts from the candidate's reviewed input lineage. [Receipt tests](../../../backend/tests/test_bond_trade_api.py) · [Final candidate](29-CANDIDATE.md) |

## Requirements coverage

| Requirement | Status | Verified behavior |
|---|---|---|
| BOND-03 | Satisfied | Modeled source, observation and exact version are retained and reproducible after replacement. |
| BOND-04 | Satisfied | Calendar, publication and entitlement boundaries refuse ineligible orders. |
| BOND-05 | Satisfied | Owned discovery and ticket display qualified terms, lot, next coupon and dated modeled prices. |
| BOND-06 | Satisfied | Valid lots show clean cash, accrued interest and exact signed debit or credit. The retained entitlement policy pauses ambiguous settlement windows. |
| BOND-07 | Satisfied | Both issues buy and sell in the existing portfolio at zero additional fees or spread. |
| BOND-08 | Satisfied | The confirmation fails when terms, evidence, position, target or time change and requires renewed confirmation. |
| BOND-09 | Satisfied | Rejections leave existing financial rows unchanged. Competing instruments use the same locked portfolio cash. |
| BOND-10 | Satisfied | Exact replay returns one immutable receipt, and conflicting portfolio or payload cannot book again. |
| BOND-11 | Satisfied | The owned ticket renders the filled issue, face, cash delta and after-state, with original receipt recovery. |

## Supporting evidence

- All 25 declared artifacts and 17 key links passed the GSD checks. Traced the Markets and ticket queries through the private v2 routes, qualification and published rows, then through the settlement transaction and persisted receipt response. Legacy portfolio and History readers preserve their typed behavior when the common ledger holds bonds.
- Independently matched 416 recorded source digests against the final Git tree, seven evidence-file digests and five running image IDs against the candidate record. Checked two original publications and their Treasury replacement. Reconciled all four receipts with exact Decimal multiplication, half-even cent rounding and sequential cash and face balances.
- Independently ran all 13 guarded browser-runner contracts. The final candidate records four real isolated-browser fills on the Vite build and PostgreSQL 0030. Captured role identity distinguishes the browser's disposable DB session from authenticated `birja_migrator` publication and the separate restricted `birja_app` database integration tests. [Candidate record](29-CANDIDATE.md)
- The executed validation records 54 affected locked backend tests with 100% branch coverage on the two critical bond services, and 1,479 frontend tests with TypeScript and ESLint. The earlier 99 bond integration cases and eight stock catalog browser cases retain coverage of unchanged code. Both review findings are resolved. [Validation](29-VALIDATION.md) · [Code review](29-REVIEW.md)
- The final Chromium evidence measures 1280, 640 and 375 CSS pixels with equal viewport and scroll widths, reduced motion and a focusable confirm action. The 1280→640 width checks satisfy the planned reflow fallback. The verification is scoped to measured width, with native 200% zoom unverified.

## Release boundary

These are local, isolated candidate results. Phase 30 retains coupon, maturity, bond-mark and combined History work. The exact retained 0029 recovery source preflight and five retained closure fixture mismatches still affect the aggregate operations gate. Phase 31 owns successor encrypted recovery and acceptance on the serving production host. [Candidate release boundary](29-CANDIDATE.md#release-boundary)
