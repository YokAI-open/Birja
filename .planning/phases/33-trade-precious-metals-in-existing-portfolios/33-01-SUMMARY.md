---
phase: 33-trade-precious-metals-in-existing-portfolios
plan: "01"
subsystem: database
tags: [postgresql, alembic, metals, daily-prices, trade-ledger]
requires:
  - phase: 32-qualify-precious-metal-sources-and-prices
    provides: Qualified WorldSpotRate daily product and exact USD per troy ounce policy
provides:
  - Checked 0032 schema and restricted app, scheduler and migrator authority
  - Fixed roster, versioned source approval, durable UTC slots and immutable fill facts
  - Shared symbol transaction fence and exact predecessor upgrade evidence
affects: [metal-collection, metal-markets, metal-ordering, portfolio-recovery]
tech-stack:
  added: []
  patterns: [ordered symbol advisory locks, append-only daily observations, compound portfolio-ledger references]
key-files:
  created:
    - backend/alembic/versions/0032_metal_trading.py
    - backend/alembic/sql/0032_metal_trading.sql
    - backend/app/models/metal.py
    - backend/app/db/metal_bootstrap.py
    - backend/tests/test_metal_schema.py
  modified:
    - backend/app/db/dev_bootstrap.py
    - backend/app/db/portfolio_bootstrap.py
    - backend/app/db/portfolio_migrate.py
    - backend/app/db/schema_contract.py
    - deploy/db/bootstrap-roles.sql
key-decisions:
  - The greatest immutable review revision controls the daily product. A withdrawal is a new revision.
  - Enroll the fixed symbol identities in a checked post-DDL migrator transaction.
  - Match the scoped shared trade, exact original observation and signed half-even settlement in PostgreSQL.
requirements-completed: [METAL-04, METAL-08, METAL-09, METAL-10]
duration: 19min
completed: 2026-12-10
---

# Phase 33 Plan 01 — Metal ledger and startup authority

**Schema `0032` retains daily source approvals, admitted observations, UTC collection slots and exact metal fill evidence alongside the shared portfolio ledger.**

## Task commits

| Task | Commit |
|---|---|
| Durable metal observations and scoped ledger facts | `4814cd73` |
| Restricted enrollment, role grants and upgrade verification | `f756751a` |

## Runtime contracts

- `app.db.metal_bootstrap.METAL_ROSTER` maps XAU, XAG and XPT to Gold, Silver and Platinum in that order. `lock_metal_symbol(db, symbol)` takes a namespaced PostgreSQL transaction advisory lock. Review changes and market publication take symbols in roster order. Confirmation takes its owned cash row before the selected symbol lock.
- `MetalSourceReview` stores a monotonic bigint revision, stable digest, exact source, endpoint, basis, terms and licence URLs, attribution, review interval, withdrawal flag and per-symbol usage scope. An equivalent current revision is safe to replay. New reviews require an authenticated Compose migrator and an explicit bounded JSON file. `python -m app.db.metal_bootstrap REVIEW_FILE` applies that packet separately from roster enrollment. Its `scopes` contains XAU, XAG and XPT, each with `terms_revision`, `purposes`, `receipt_fields`, `retention_conditions` and `retirement_terms`.
- `MetalObservation` stores one immutable close per coin and authored date, price, conservative UTC midnight, verified publication bound, next expected UTC midnight, original exclusive 52-hour deadline, review revision and source credit. The retained price keeps the exact value that fits the shared trade price scale.
- `MetalCollectionSlot` takes `utc_day`, `slot`, review revision, reservation time, exclusive request deadline and terminal status. The allowed states are `reserved`, `complete` and `failed`. Only the final status, finish time, byte count and bounded JSON results can change after reservation. The scheduler has narrow grants for collection and the app can read admissions and write fill facts.
- `MetalFillFacts` binds a shared trade to its exact same-instrument observation, owner, portfolio, confirmation digest, execution time, and before and after cash, ounces and cost basis. Deferred integrity checks require matching facts and verify shared ledger settlement. The migration is explicitly irreversible through Alembic. Verified predecessor restoration is the release recovery route.

## PostgreSQL fingerprints

| Evidence | SHA-256 |
|---|---|
| Checked `0032` revision source | `883c4e9a372a17b3dfa54478c9bfd98e0e20a2a44fe28072fcccc449f83af7fd` |
| Checked `0032` companion SQL | `b6264ff733214f6f9f7d3a8e1ebfb7d45ebe1bff4d7560ec78fd15be1bed24b8` |
| Fresh and upgraded `0032` catalogue | `de5d2a1e73578c26c8121dc3c210838c85c6d3cf2414ca428b7ba88258b28185` |
| Fresh pre-grant ACL | `6dfc328bda8577360c8a2994cd5c1c00bd1cae1cbd542be6c1b3a0f3c4f71d76` |
| Upgraded pre-grant ACL from retained `0031` | `780155d8a526785da4d9280f2fd6f0dd33ae1c2288c4a5f29d350c7d15ee5fb7` |
| Exact final `0032` ACL | `3d6dda59ab89188de416d95b06176c78b5673c650e622029d9d61354fe41235b` |
| Effective default ACL | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |

## Verification

- The locked, offline targeted pytest run passed 71 cases across the ledger, source enrollment, role bootstrap, final migration dispatch and Alembic/ORM schema comparison. A fixture rejected the synthetic prior daily capture before its 22:00 UTC boundary. The corrected populated-upgrade case passed independently against the same disposable stack.
- The populated predecessor test retained existing account and economic records, an ordinary crypto trade, a bound stock dividend launch date, exact $2.12 coupon and $100.00 redemption receipts, and a valid daily valuation capture. It compared retained rows before and after the checked upgrade. The restricted scheduler verified both the bond-payment and daily-value schema capabilities on `0032`.
- The role proof ran the canonical closure grant block from `deploy/db/bootstrap-roles.sql` on PostgreSQL. It checked the measured catalogue and ACL results, the authorized app and scheduler operations, and refusal of wrong-scope grants or authority.
- Ruff lint and format passed for all 13 edited Python files. Mypy passed for all seven affected application modules. A broader regression produced 131 passing cases before it was interrupted to release the isolated database to the final focused suite. This is partial regression evidence.

## Execution notes

The test fixtures now recognize the explicit successor inventory, use the proved date and symbol constraints, and keep historical migration checks on their own revision. Runtime validation used the guarded disposable PostgreSQL and Redis on their declared loopback ports. Collection, UI and released successor recovery are scheduled in their respective later plans.

## Self-Check: PASSED

Both task commits, every declared deliverable, the targeted verification records and the exact fingerprints are present in the isolated feature branch.
