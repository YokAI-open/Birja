---
phase: 30-settle-coupons-and-redemption
plan: "01"
subsystem: database
tags: [postgresql, alembic, bonds, coupons, redemption]
requires:
  - phase: 29-trade-bonds-in-existing-portfolios
    provides: Shared portfolio ledger and immutable bond fill facts
provides:
  - Reviewed contract evidence, stable obligations and payment receipts
  - Shared eligibility projection and restricted settlement authority
  - Exact 0031 runtime and bootstrap grants
affects: [bond-publish, bond-payments, portfolio-valuation, event-history, recovery]
tech-stack:
  added: []
  patterns: [stable obligation keys, shared issue lock, wallet-locked cash settlement]
key-files:
  created:
    - backend/alembic/versions/0031_bond_payments.py
    - backend/alembic/sql/0031_bond_payments.sql
    - backend/app/models/bond_payment.py
    - backend/tests/test_bond_payment_schema.py
  modified:
    - backend/app/models/__init__.py
    - backend/app/db/dev_bootstrap.py
    - backend/app/db/portfolio_bootstrap.py
    - backend/app/db/portfolio_migrate.py
    - backend/app/db/schema_contract.py
    - backend/tests/test_migrations.py
    - deploy/db/bootstrap-roles.sql
key-decisions:
  - Keep the current admitted review and a separate retained hold review on the contract head.
  - Use the shared issue lock before the account and holding locks, then take one database wall-clock reading.
  - Preserve the scheduler's predecessor stock authority and fence direct scheduler quantity updates to bonds.
requirements-completed: [BOND-12, BOND-13, BOND-14, BOND-15]
duration: 20min
completed: 2026-12-07
---

# Phase 30 Plan 01 — Bond settlement authority

**PostgreSQL now derives exact coupon and par entitlements from reviewed obligations, pays them under the shared ledger locks, and retains immutable receipts for replay.**

## Task commits

| Task | Tests | Implementation |
| --- | --- | --- |
| Retain contractual and financial facts | `7b2b19ae` | `a9d46b2d` |
| Derive and settle coupon and principal effects | `bf75b3d7` | `b842f933` |
| Bind and exercise exact 0031 authority | | `4b0f7465` |

## Contracts

- `bond_contract_reviews` retains issue, terms revision, canonical `schedule_fingerprint`, source ID/version/digest, review scope, verification validity, normalized payload and evidence. `bond_contract_heads` stores the admitted `review_id`, optional `hold_review_id` and `hold_reason`, and `changed_at`. An initial hold can precede admission. `bond_obligations` stores `review_id`, `kind`, `nominal_on`, `due_on`, `cutoff_at`, `payable_at` and `coupon_percent`. Reviews and obligations are immutable. The coupon key is issue × kind × nominal date. Principal has one slot per issue. `payable_at` falls on `due_on` in America/New_York.
- `bond_payment_candidates(date,bigint,bigint,integer)` returns `due_on`, `issue_id` and `portfolio_id`, ordered by those three columns. Start with three null cursor values, then carry all three values from the last group. The maximum page size is 100. Groups without an eligible unpaid positive effect are skipped.
- `bond_payment_entitlements(bigint[],timestamptz)` accepts up to 100 portfolio IDs from the existing owned-active query. It returns portfolio and issue IDs, obligation ID, kind, nominal and due dates, cutoff and payable instants, status, amount, credited face, cutoff fill ID, receipt ID and review ID. Interpret `pending` as earned unpaid and use `payable_at` to distinguish whether it is due. Other row statuses are `posted`, `held`, `unavailable`, `inconsistent` and `ineligible`. A `posted` amount is the historical receipt and should not be added as unpaid value. A positive face missing a valid contract still needs the ordinary portfolio completeness check.
- `apply_bond_payments(bigint,bigint)` accepts issue and portfolio in that order. It returns `disposition`, receipt and obligation IDs, issue and portfolio IDs, kind, effective date, recorded instant and exact amount. It emits `posted` for newly written effects and `replayed` for immutable prior receipts. `no_effect` or `refused` has null receipt fields. Run one group per read-committed transaction. An eligible seller retains a detached coupon. When due together, coupon precedes principal and both commit in the same transaction. Principal must match the positive face and basis anchored by the latest retained fill before retirement.
- `bond_payment` admits exact 0031. Application and scheduler roles read payment facts and use projection. Only the scheduler gets candidate selection and settlement calls. The scheduler uses read-only bond issues and inputs for daily marks. Publication continues through the authenticated migrator operator path. No new scheduler balance or holding grants are needed.
- Fixture handoff. Bind the synthetic reviewed contract and due/cutoff dates to the guarded PostgreSQL instance's real `clock_timestamp()`. Use separate ordinary quote and order-time fixtures. The 0031 routine has no clock parameter or test branch. Keep the approved real-date holiday and maturity examples in pure schedule tests.

## Fingerprints measured at Plan 01 completion

| Evidence | SHA-256 |
| --- | --- |
| Revision source | `a2907e4ef0aa82dc65cae9f4891c9213cc9f3767b1fa044f4bba86d239374a18` |
| Migration SQL | `db52899bd0db5e5ac04b4e9a652e5c76059582c8fdd46696e568aec658ef21ce` |
| 0031 catalogue | `f1a9af2b96bdecc2b541320b6341a068dbacc360f7c015bf48a6df8447a58874` |
| 0031 normal ACL | `780155d8a526785da4d9280f2fd6f0dd33ae1c2288c4a5f29d350c7d15ee5fb7` |
| Bootstrap ACL after fresh migration | `6dfc328bda8577360c8a2994cd5c1c00bd1cae1cbd542be6c1b3a0f3c4f71d76` |
| Bootstrap ACL after populated 0030 runtime | `1a1591710a01b629e4e7fdba674bc57e53589b9d2c8046849a4e326d0082298f` |
| Effective default ACL | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |

### Current 0031 fingerprints after the logical restore check

Plan 30-04 showed that PostgreSQL rewrote the nested `BETWEEN` expressions
in `ck_bond_contract_reviews_source` during logical restore. The same six
bounds now use explicit comparisons in one conjunction. The current schema
has the same catalogue fingerprint when migrated from scratch, upgraded
from populated 0030, or restored into a separate test database. Field
bounds, routine bodies, predecessor fingerprints and ACL values are
preserved. See [Plan 30-04](30-04-SUMMARY.md).

| Evidence | Current SHA-256 |
| --- | --- |
| Revision source | `e990ff6d8b022af693e984aa1a0596bee4ffcde350f71316c11e5899990321cb` |
| Migration SQL | `bb751b4c516aac23683ed9cecefe9953470ab75c5c914527d9f772262ea8fc9d` |
| 0031 catalogue | `fa810f30547da86f6c1aea81f058644cb47cd7c7310411cc5191b3bff9849b5c` |

## Verification

- Guarded structural tests passed twice, with 2 tests passing in the final Task 1 run. The two eligibility/application cases passed in Task 2. The complete Plan 01 suite passed all 5 tests at the final code, including exact 0029→0030→0031 role checks and refusal for missing routine, wrong owner, altered execute grant and changed defaults.
- All six retained 0030 bond tests and the Alembic/ORM schema comparison passed in the integration run. That run detected the disposable schema-owner mismatch in the 0031 role fixture. The corrected fixture then passed on its own and in the full Plan 01 suite.
- The deployed role installer applied successfully on the pinned disposable PostgreSQL image. The test app and scheduler authenticated separately and each verified the exact 0031 contract.
- Ruff and formatting checks passed for the edited Python files. Mypy passed on all five changed application modules.

## Deviations

- The retained migration fixture now restores its declared baseline. The table inventory landed before the final runtime binding so the structural tests could exercise the additive revision in isolation.
- The predecessor stock role already has a quantity-only grant for its split workflow. The new bond-only trigger keeps this grant compatible and restricts direct scheduler quantity changes on bond holdings. The actual scheduler principal call proved the permitted settlement route.
- The guarded role fixture uses `pg_database_owner` to match the production ownership profile applied by admission checks.

## Reusable owned test pair

The temporary manifest is `/tmp/birja-backup-test-phase30-Ywqopi7m/dividend-replay-compose.json` and the Compose project is `birja-dividend-recovery-phase30-ywqopi7m`. Its dynamic loopback ports are PostgreSQL 32790 and Redis 32791. Run migration suites serially on this pair because the retained helper resets its disposable schema. Use the independent guarded helpers for parallel datastore campaigns.

## Self-Check: PASSED
