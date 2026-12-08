---
phase: 29-trade-bonds-in-existing-portfolios
plan: "01"
subsystem: database
tags: [postgres, alembic, bonds, portfolio]
requires:
  - phase: 28-qualify-bond-sources-and-prices
    provides: Reviewed issue terms and lossless replay inputs
provides:
  - "0030 additive bond schema and verified restricted authority"
  - Immutable issue input versions and paired trade facts
  - Populated 0029 preservation and empty downgrade proofs
affects: [29-02, 29-03, 29-04, 29-06, 29-08]
tech-stack:
  added: []
  patterns: [same-issue composite foreign keys, deferred fill integrity, exact schema fingerprints]
key-files:
  created:
    - backend/alembic/versions/0030_bond_trading.py
    - backend/alembic/sql/0030_bond_trading.sql
    - backend/app/models/bond.py
    - backend/tests/test_bond_schema.py
  modified:
    - backend/app/models/__init__.py
    - backend/app/models/price.py
    - backend/app/db/dev_bootstrap.py
    - backend/app/db/portfolio_bootstrap.py
    - backend/app/db/portfolio_migrate.py
    - backend/app/db/schema_contract.py
    - backend/tests/test_migrations.py
key-decisions:
  - "Keep the app's bond issue and input permissions SELECT-only, with narrow INSERT on immutable paired fill facts."
  - "Retain the post-lock fill clock in both the shared trade and the bond facts."
  - "Keep the existing portfolio and daily consumers admissible under retained 0029."
patterns-established:
  - "Use the same Coin, Holding and Trade identifiers and global user retry key."
  - "Use unscaled NUMERIC for exact per-$100 economics and existing cents fields for cash and basis."
requirements-completed: [BOND-03, BOND-09, BOND-10]
completed: 2026-12-06
---

# Phase 29 Plan 01 — Shared bond ledger and schema authority

Migration 0030 admits immutable bond input versions and fill facts on the existing owned portfolio ledger. A bond trade and its matching facts commit together under the existing application role.

## Plan commits

| Task | Commit | Result |
|---|---|---|
| 29-01-01 | `dca13296` | Add the bond registry, models, companion SQL and guarded downgrade. |
| 29-01-02 | `0728a202` | Admit the exact schema and grants and verify the real Postgres transitions. |

## Schema and order contracts

- `BondIssue` has `issue_key`, `coin_id`, `category`, `issuer`, `display_identifier` and `active_input_version_id`. The current pointer can refer only to a version of that issue. Publisher owns writes.
- `BondInputVersion` retains `issue_id`, canonical `digest`, `source_digest`, `terms_revision`, `source_id`, `source_version`, `observed_on`, `model_version`, `calendar_version`, `policy_version`, `published_at` and lossless JSONB `payload`. The payload carries the normalized terms, price source scope and policy inputs.
- `BondFillFacts` binds `trade_id`, `portfolio_id`, `coin_id`, `user_id`, `issue_id` and `input_version_id`. It retains `confirmation_digest`, `executed_at`, exact `clean_per_100`, `accrued_per_100`, `dirty_per_100`, and the before/after fields for cash, face and basis. Set `Trade.created_at` to the same post-lock sample as `BondFillFacts.executed_at`. Project dirty cash at sufficient Decimal precision, then round the exact dirty per-$100 price times face times 0.01 to cents, half-even.
- The new consumer uses `require_schema(conn, consumer="bond")`. Portfolio and daily consumers retain their 0029 contracts. The application reads issues and versions and can insert matching fill facts. Scheduler portfolio reads rely on the existing shared Holdings and Coins grants.
- `CATALOGUE_0030_SHA256` is `84f925df948b2e10130ba0c24d44c80bd906eb1df2cad887f13093191f3507ae`. `ACL_0030_SHA256` is `1a1591710a01b629e4e7fdba674bc57e53589b9d2c8046849a4e326d0082298f`. Effective default ACL stays `DEFAULT_ACL_0023_SHA256`. 0030 starts with the existing pre-grant ACL when freshly migrated and retains the 0029 ACL until explicit runtime grants on upgrade.

## Verification

- `alembic heads` returned `0030 (head)`. Scoped Ruff, Ruff format and mypy checks passed.
- All 9 existing migration tests passed, including ORM correspondence and retained roundtrips.
- All 5 bond schema tests passed on the pinned disposable PostgreSQL pair. The populated-upgrade test was rerun successfully after adding the wrong-class registry check. Tests showed retained ledger and launch-date data, exact fresh and upgraded inventory, an actual paired commit under `birja_app`, and transactional refusal of a missing or wrong-issue fact. An empty downgrade restored the 0029 catalogue and ACL. The downgrade with retained bond evidence was refused.

## Reusable owned test pair

The manifest is `/tmp/birja-backup-test-phase29-IpDrMdAy/dividend-replay-compose.json`, with project `birja-dividend-recovery-phase29-ipdrmday`. Use the guarded test settings below from `backend/`.

```bash
export BIRJA_DIVIDEND_TEST_COMPOSE=/tmp/birja-backup-test-phase29-IpDrMdAy/dividend-replay-compose.json
export BIRJA_DIVIDEND_TEST_PROJECT=birja-dividend-recovery-phase29-ipdrmday
export TEST_DATABASE_URL=postgresql+asyncpg://birja_test:test@127.0.0.1:32783/birja_test
export TEST_REDIS_URL=redis://:test@127.0.0.1:32782/0
export UV_CACHE_DIR=/tmp/birja-phase29-uv-cache
uv run --offline --locked --no-sync pytest -q tests/test_bond_schema.py tests/test_migrations.py
```

The orchestrator owns phase state. Plan 29-02 advances the ordinary role-provisioning script and existing current-head regressions.

## Deviations

The guarded test pair used new, dynamically assigned loopback ports because the phase uses an owned disposable stack. The locked toolchain ran offline with a writable temporary uv cache.

## Self-Check: PASSED
