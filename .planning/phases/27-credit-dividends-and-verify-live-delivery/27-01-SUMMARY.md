---
phase: 27-credit-dividends-and-verify-live-delivery
plan: "01"
subsystem: dividend-cash-authority
tags: [postgresql, dividends, migrations, portfolio-ownership]
requires:
  - phase: 26-05
    provides: Verified historical entitlement and completed source coverage for both stock cohorts
provides:
  - Protected immutable New York dividend launch day at revision 0029
  - Restricted once-only dividend effects under current verified review and observation
  - Exact retained schema, launch-state and role compatibility evidence
affects: [27-02, 27-03, 27-04, 27-05, 27-06]
tech-stack:
  added: []
  patterns: [immutable accounting, locked authority recheck, exact schema fingerprints]
key-files:
  created:
    - backend/alembic/versions/0029_stock_dividend_launch.py
    - backend/alembic/sql/0029_stock_dividend_launch.sql
    - backend/tests/test_dividend_launch_policy.py
    - backend/tests/test_dividend_launch_authority.py
  modified:
    - backend/app/db/dev_bootstrap.py
    - backend/app/db/portfolio_bootstrap.py
    - backend/app/db/portfolio_migrate.py
    - backend/app/db/schema_contract.py
    - backend/app/models/dividend.py
    - deploy/db/bootstrap-roles.sql
key-decisions:
  - "Establish the launch date through an authenticated migrator binding. Allow only scheduler readback and the existing narrow cash effect functions."
  - "Keep the economic revision and the current source observation distinct. Recheck both under the financial locks and before commit."
  - "Keep the predecessor's exact 0028 schema and role profiles. Allow empty-policy rollback, and preserve a bound date with its financial history."
requirements-completed: [DIV-09, DIV-11]
duration: approximately 37 min
completed: 2026-12-05
---

# Phase 27 Plan 01 — Fixed launch and locked cash authority

PostgreSQL publishes exact gross dividend cash and the original History
source row together for verified eligible holdings. The protected launch
date and current source proof survive scheduler restarts and are checked
inside each new effect transaction.

## Execution

| Task | Result | Commits |
|---|---|---|
| 27-01-01 | Protected one New York activation day, refused unbound writes on both entry points and added the 0029 schema profile | `54223a6`, `544463b` |
| 27-01-02 | Updated current test and migration admission to 0029 and kept explicit predecessor lanes | `cf4d520` |
| 27-01-03 | Validated the date, exact review, completed source sweep, observation and reconstructed entitlement under the existing locks. Retained existing payment IDs on repeat and append-only correction or hold behavior. | `a01a9af`, `2a81bd5` |

The recorded session cutoff and historical movements determine shares.
A later exact REST observation of unchanged terms can renew the authority
of the same economic revision and entitlement. The catalog split and
operator callers retain their existing current-revision checks.

## Verification

- 281 isolated migration, schema admission, role, bootstrap, portfolio
  closure and retained daily-schema cases passed for the fixture transition.
- 110 final-source isolated PostgreSQL cases passed, including the launch
  policy, both cohorts through real collection with synthetic HTTP, exact
  replenished source observation, duplicate and concurrent effects,
  post-wait refusals, first buy, scheduler and the exact role bootstrap.
- 95 current and retained dividend authority, payment and correction
  cases passed after the fixture updates. The cases exercised half-even
  rounding, correct historical quantity after a sale, closed or held
  targets, and funded retry without duplicate cash.
- 30 portfolio, split and lifecycle cases passed. A separate 24-case
  strategy History and closure suite passed.
- Ruff lint and format, mypy and exact source checksum validation passed.
  The measured schema fingerprint after empty 0029 rollback matched the
  pinned 0028 catalogue exactly. The scheduler has read-only policy
  access and the existing restricted effect execution rights.

The regression suites ran in owned disposable PostgreSQL and Redis
namespaces with synthetic inputs. They emitted existing upstream Pandas
deprecation warnings. Deployed TLS and exact release recovery evidence
belong to the successor qualification plans.

## Deviations from plan

- **[Rule 2] Register the policy relation in ORM metadata.** Keep the
  existing Alembic-to-model parity test authoritative for 0029.
- **[Rules 1 and 3] Prepare complete source evidence in historical test
  fixtures.** Current-head fixtures establish an explicit synthetic
  launch date and attach a reviewed observation and completed-window
  witness before expecting payment. Retained 0025 and 0028 checks keep
  their own schema. Declared zero rates refuse new posting because an
  approved ordinary cash rate is positive.

## Handoff

Plan 27-02 can use `public.bind_stock_dividend_launch(date)` under the
authenticated migrator and `public.stock_dividend_launch_policy` for
scheduler readback. The existing apply and hold signatures remain stable.
The migration installs an empty binding and the worker activation path is
still a later task. Production posting remains gated on current Phase 26
qualification for both stock cohorts.

## Self-Check: PASSED

All named task commits and primary migration, role and verification files
exist in the local feature branch.
