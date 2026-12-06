---
phase: 29-trade-bonds-in-existing-portfolios
plan: "03"
subsystem: bonds
tags: [postgresql, fastapi, bond-pricing, publication]
requires:
  - phase: 28-qualify-bond-sources-and-prices
    provides: Reviewed terms, source evidence and historic modeled-price replay
  - phase: 29-trade-bonds-in-existing-portfolios/29-01
    provides: Restricted schema 0030 and immutable input versions
provides:
  - Restricted per-issue publication and active version selection
  - Signed-in discovery and shared current-order authority
  - Input renewal and controlled candidate instructions
affects: [29-06, 29-07, 29-08, 31]
tech-stack:
  added: []
  patterns: [transaction advisory lock, retained provenance, exact version requalification]
key-files:
  created:
    - backend/app/services/bond_authority.py
    - backend/app/services/bond_markets.py
    - backend/app/tasks/bond_publish.py
    - backend/app/schemas/bonds.py
    - backend/app/api/v2/bonds.py
    - backend/tests/test_bond_publish.py
    - backend/tests/test_bond_markets_api.py
    - deploy/BOND-INPUTS.md
  modified:
    - backend/app/services/bond_qualification.py
    - backend/app/tasks/bond_qualification.py
    - backend/app/api/v2/router.py
key-decisions:
  - Keep the two Phase 28 public issue aliases and keep reviewed provider identifiers inside retained evidence.
  - Reuse the same advisory lock between the migrator publisher and app confirmations.
  - Keep trading hours, observation deadlines and contractual entitlement boundaries separate.
requirements-implemented: [BOND-03, BOND-04, BOND-05, BOND-08]
duration: 14min
completed: 2026-12-06
---

# Phase 29 Plan 03 Summary

**Authorized current bond inputs publish independently into immutable database
versions. Signed-in search and order services use the active version and the
same current qualification without provider calls.**

## Task commits

| Task | Commits | Result |
|---|---|---|
| 29-03-01 | `7d898d01`, `d75df77c` | Restricted publisher, replay reuse and real version/role tests |
| 29-03-02 | `9b87d159`, `819b2e19` | Signed-in discovery, exact date evidence and order-session boundaries |
| 29-03-03 | `fa3acdd8` | Operator renewal steps and offline review command proof |

## Runtime and candidate handoff

- `app.services.bond_authority.BondInputPacket.model_validate_json` accepts
  `{schema_version: 1, issue: ReplayIssue, order_calendar: BondOrderCalendar}`.
  The order calendar requires `version`, the reviewed SIFMA calendar URL, UTC
  `reviewed_at` and `valid_until`, date `coverage_start` and `coverage_end`,
  `closed_dates` and `early_closes` entries with `day` and local `at`.
  The two public issue keys are `us-treasury-note-2029-10-15-4875` and
  `northern-trust-note-2030-11-19-4150`.
- `app.tasks.bond_publish.publish_bond_input(db, packet, clock=...)` uses the
  caller's transaction and returns `BondPublication(issue_key, version_id,
  digest, changed)`. It requires a truly authenticated `birja_migrator`
  connection and the exact 0030 role and schema contract. In the guarded
  stack `tests.test_migrations.test_migration_url()` builds the fixture DSN.
  Use `tests.test_bond_publish.bond_packet(issue_key)` and its `BOND_TEST_NOW`
  to reproduce the isolated fixtures. A built candidate can pass a reviewed
  fixture packet and controlled clock through its existing test-only runner.
- Confirm and publication share `app.services.bond_authority.lock_bond_issue(
  db, issue_key)`. This is a PostgreSQL transaction advisory lock and can be
  acquired under `birja_app` with SELECT-only issue and price-version grants.
  Take the lock before the shared account and holding locks, then sample the
  clock and call `app.services.bond_markets.load_bond_market_state(db,
  issue_key, as_of=...)` to reload the current pointer.
- `BondMarketState.issue` contains `id`, `coin_id`, `issue_key` and `issuer`.
  `.version` contains `id`, canonical `digest` and `payload`. `.packet.issue`
  contains `.terms`, `.observation` and `.policy`. Use `.decision == "open"`
  together with `.qualification.price` and `.qualification.evidence` for
  orders. `.valid_until` is the minimum order, clock and eligibility deadline.
  `.session` exposes `closes_at` and verified `next_open_at`. `.display_price`
  may carry a dated prior mark during a verified closure.
- `GET /api/v2/bonds?q=...` returns `{items: [...]}`. `GET
  /api/v2/bonds/{issue_key}` returns one item. Fields are `issue_key`, `issuer`,
  `category`, `coupon_percent`, `maturity_date`, `next_coupon_date`,
  `minimum_face`, `face_increment`, `state`, `market_session`, `next_open_at`,
  `as_of`, and optional `price`. The latter contains `price_kind`,
  `model_version`, `clean_per_100`, `source_id`, `observed_on` and
  `valuation_date`. Share amounts as decimal strings and dates as ISO dates.
  See [renewal workflow](../../../deploy/BOND-INPUTS.md).

## Verification

- RED checks reported missing new modules. The publication and binding tests
  then passed under the actual isolated migrator and application roles.
- Final focused suite passed 48 tests. The guarded pinned temporary PostgreSQL
  and Redis pair was reused. Tests covered independent version replacement,
  duplicate concurrent publication, invalid identity, stale refusal, retained
  replay, closed and shortened sessions, and authenticated search.
- Ruff passed for 10 files and mypy passed for eight source modules. The CLI
  help and a current-clock fixture review returned the documented packet
  result.
- Phase 28 replay was repeated in a loopback-only namespace and yielded
  exactly `2edcd05ba6aa266ebf446569ca159879636f4c91ad6b41cddf914c156b59bba6`.
- The U.S. closure schedule was checked against the publisher's documented
  recommendations. [SIFMA U.S. holiday schedule](https://www.sifma.org/resources/guidelines/holiday-schedule)

## Deviations

- The guarded test database's default public schema owner is the disposable
  administrator. The publisher fixture temporarily uses the same
  `pg_database_owner` ownership as the restricted migration proof and
  restores the test owner after each case. The real role check is unchanged.
- The model and terms locator checks moved to the shared qualification
  service. The historical two-issue replay shape and output remain identical.

## Self-Check: PASSED

All required files and scoped task commits were verified in the worktree.
