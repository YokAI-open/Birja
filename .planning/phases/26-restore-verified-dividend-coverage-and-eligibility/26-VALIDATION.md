---
phase: 26
slug: restore-verified-dividend-coverage-and-eligibility
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-04
---

# Phase 26 — Validation Strategy

## Test infrastructure

| Property | Value |
|---|---|
| Framework | Existing pytest, pytest-asyncio and respx with locked dependencies |
| Configuration | `backend/pyproject.toml`, `backend/tests/{conftest,guard}.py` and `docker-compose.test.yml` |
| Datastores | Owned synthetic PostgreSQL and Redis on their guarded loopback test ports |
| Task checks | Each plan names the affected test files or exact test nodes |
| Integration checks | Replay, restricted PostgreSQL authority and recovery for affected paths |
| Required delivery CI | Existing configured suite and critical coverage gate before merge |

From the repository root, confirm the test project is owned by this
execution and that neither test port is bound to another stack. Start it
with `docker compose -f docker-compose.test.yml up -d --wait`. Run the
selectors below from `backend/` with the locked environment. Stop only the
owned stack after verification. The local guard and HTTP mocks stay enabled.

## Sampling

- After each change, run the plan's targeted selectors and inspect the
  asserted outcome. Run affected cross-path checks after each wave.
- Finish with the phase integration checks and the repository's existing
  lint, format, typing and coverage checks at their applicable checkpoints.
- Reuse recorded evidence for unchanged inputs. A planned test or live
  checkpoint remains pending until its evidence is recorded.

## Requirements and regression coverage

| Requirement | Automated baseline from `backend/` | Required proof |
|---|---|---|
| DIV-06 | `uv run pytest -q tests/test_alpaca_actions.py tests/test_corporate_action_rules.py tests/test_corporate_actions.py tests/test_stock_catalog_financial_actions.py` | Realistic wire format, stable identity, exact terms, revisions and holds on both stock paths |
| DIV-07 | `uv run pytest -q tests/test_stock_action_monitoring.py tests/test_stock_admission.py tests/test_stock_sessions.py` | Verified quiet window versus stall, effective expiry, fresh authority, bounded retries, restart and post-renewal resumption |
| DIV-08 | `uv run pytest -q tests/test_stock_ownership.py tests/test_corporate_actions.py tests/test_stock_catalog_sql_actions.py` | New York launch-date boundary and restart, pre-launch buys, sale after cutoff, late buys, splits and owner isolation |
| D-05 | `uv run pytest -q tests/test_config_scheduler.py tests/test_scheduler.py tests/test_dividend_scheduler.py tests/test_portfolio_dividend_authority.py` | A due position exercises ingestion and verified eligibility with posting disabled. Cash and payment, adjustment and History records stay intact. |

## Wave 0

The existing framework, containers and test fixtures cover the environment
setup. Add the missing regression cases in the owning plan and run each
case against its implementation. Use synthetic input for determinism and
exercise PostgreSQL for durable eligibility and restricted authority.

## Live verification

| Behavior | Requirement | Evidence |
|---|---|---|
| Current provider scope and ordinary USD event for one featured stock and one qualified catalog stock | DIV-06, DIV-07 | Bounded authorized read and ingestion in a disposable store with cash posting disabled. Record sanitized provenance, both paths, effective expiry and completed coverage. |
| Follow-on first actual production credit | Phase 27 | Requires a real qualifying due position. Keep a pending receipt until real cash and History agree. |

If live inputs are unavailable, record the specific blocker and retain the
scope of passing isolated checks. Operational renewal changes use the
existing reviewed release and custody path.

## Validation sign-off

- [ ] Map every executable task to its non-watch check or evidence checkpoint.
- [ ] Verify automated sampling and fixture availability.
- [ ] Pass the independent plan check.
- [ ] Record execution evidence for the applicable phase checks.
