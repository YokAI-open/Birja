---
phase: 30
slug: settle-coupons-and-redemption
status: complete
nyquist_compliant: true
wave_0_complete: true
created: 2026-12-07
---

# Phase 30 — Validation strategy

| Tool | Scope |
|---|---|
| Locked backend | Run the targeted `uv run --offline --locked --no-sync pytest -q` commands from `backend/` with the disposable pinned PostgreSQL/Redis guard. Use distinct test URLs and project identity when existing default ports are occupied. |
| Browser unit | Use `npm test --` with the affected Portfolio, History, parser and query tests from `frontend/`, then typecheck and lint against the existing lock. |
| Candidate | Extend `python3 deploy/tests/run-stock-browser.py --suite bonds` with the actual scheduler and due-date Portfolio/History journey on 0031. Pair the ordinary compiled browser proof with restricted scheduler/app PostgreSQL evidence. |

## Required evidence

| Behavior | Requirements | First proof |
|---|---|---|
| Contract-only admission and cutoff face | BOND-12, BOND-15 | Reviewed contractual and adjusted dates, UTC/DST and cutoff equality, identical review and conflicting revisions, no positive face now but eligible at cutoff, exact half-even USD. |
| Atomic coupon and par | BOND-12, BOND-13 | Guarded 0031 under actual scheduler privileges, final coupon and principal distinct and co-due, exact cash and retired face/basis, no duplicate compound posting, rollback leaves all facts unchanged. |
| Durable scheduling and closure | BOND-14, BOND-15 | Bounded due catch-up, quote outage, contested publication/close/posting, lost response and replay after reopening; isolated restored data preserves the same one-effect identity. Phase 31 adds the encrypted release proof. |
| Mixed current and daily value | BOND-16 | Same scoped financial snapshot before cutoff, earned/unposted, after payment, matured/unposted and redeemed; sold-out seller, incomplete other asset, no missed or double amounts, unchanged prior snapshots. |
| Compatible private History | BOND-17 | Exact filters, effective dates and signed cash across buy/sell/coupon/principal; prior rows and cursors, same-time pagination, isolated owned target and built browser. |

## Sampling

Run affected files per task and the guarded real database checks after schema,
contract and cash changes. Retained 0029 and 0030 proofs have deliberate
revision-specific inputs. Replay only the scope affected when exact unchanged
evidence is reusable. Record the locked candidate source and build receipts.
Keep the existing aggregate and strict FINANCE coverage thresholds active and
add targeted branch coverage for new critical financial paths.

## Wave 0 and local evidence

The existing locked tools and fixtures suffice. Control the clock through the
existing test-only harness. Use reviewed fixture contract dates for Treasury
and corporate bonds, including moved payment dates and final coupon with
principal. Automated tests use no provider calls and touch only owned test
datastores. Use the real candidate publication and scheduler paths.

## Validation sign-off

- [x] Every task refers to a guarded executable check and its test fixtures.
- [x] Ordinary 0031 startup and populated 0030→0031 preserve existing rows and grants.
- [x] One exact coupon and principal effect survive retry, concurrency and replay.
- [x] Mixed live/daily valuation and old and new History pages reconcile.
- [x] Built candidate passes private desktop/mobile and 200%-width or native zoom proof.

## Task map

Run commands from the repository root unless a command changes directory.
Backend tests use the locked environment and the existing owned test guard.
The candidate runner captures the exact runtime image for the real bootstrap
proof. The ten plan summaries record the observed task checks. The
[candidate record](30-CANDIDATE.md) records the full local corpus and
the exact post-review build. The [review recheck](30-REVIEW-FIX.md)
records the 139 backend and 79 client checks after the four fixes.
The browser evidence uses measured 1280-to-640 CSS pixel reflow.

| Task | Wave | Requirements | Behavior | Automated command | Status |
|---|---:|---|---|---|---|
| 30-01-1 | 1 | BOND-12, BOND-13, BOND-14, BOND-15 | Define retained contractual and financial facts | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py -k 'schema_contract or populated_0030_upgrade'` | ✓ Verified |
| 30-01-2 | 1 | BOND-12, BOND-13, BOND-14, BOND-15 | Settle one portfolio and issue using database authority | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py -k 'eligibility or apply or rounding'` | ✓ Verified |
| 30-01-3 | 1 | BOND-12, BOND-13, BOND-14, BOND-15 | Bind and exercise actual 0031 runtime grants | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py` | ✓ Verified |
| 30-02-1 | 2 | BOND-14, BOND-15 | Align ordinary backend revision checks and bootstrap tests | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_migrations.py tests/test_dev_bootstrap.py tests/test_portfolio_migrate.py tests/test_portfolio_schema_admission.py` | ✓ Verified |
| 30-02-2 | 2 | BOND-14, BOND-15 | Preserve ordinary accounting and deploy contract assertions | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_portfolio_closure_critical.py tests/test_portfolio_strategy_lifecycle.py tests/test_portfolio_dividends.py tests/test_portfolio_dividend_authority.py tests/test_dividend_authority.py tests/test_portfolio_splits.py tests/test_bond_schema.py` | ✓ Verified |
| 30-02-3 | 2 | BOND-14, BOND-15 | Update the ordinary deploy bootstrap and preflight contracts | `python3 -c "import ast, pathlib; ast.parse(pathlib.Path('deploy/tests/test-dev-bootstrap.py').read_text())" && python3 deploy/tests/test-portfolio-validation-contracts.py` | ✓ Verified |
| 30-03-1 | 2 | BOND-12, BOND-13, BOND-15 | Derive auditable obligations from contractual evidence | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_rules.py tests/test_bond_qualification.py` | ✓ Verified |
| 30-03-2 | 2 | BOND-12, BOND-13, BOND-15 | Publish contract-only evidence and apply holds to trading | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_publish.py tests/test_bond_markets_api.py tests/test_bond_trading.py tests/test_bond_trade_api.py` | ✓ Verified |
| 30-04-1 | 3 | BOND-12, BOND-13, BOND-14, BOND-15 | Wire bounded catch-up into the ordinary scheduler loop | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_scheduler.py tests/test_scheduler_loop.py` | ✓ Verified |
| 30-04-2 | 3 | BOND-12, BOND-13, BOND-14, BOND-15 | Prove contractual cash through accounting, races and scratch restore | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payments.py tests/test_bond_payment_scheduler.py tests/test_bond_payment_schema.py` | ✓ Verified |
| 30-05-1 | 3 | BOND-12, BOND-15, BOND-16 | Integrate bond valuation from one private financial snapshot | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_portfolio_valuation.py tests/test_portfolio_math.py tests/test_bond_portfolio_compatibility.py -k 'not test_mixed_held_bond_marks_both_signed_in_views_incomplete'` | ✓ Verified |
| 30-05-2 | 3 | BOND-12, BOND-15, BOND-16 | Wire the same canonical value to owned responses and daily capture | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_portfolio_valuation.py tests/test_portfolio_daily_capture.py tests/test_portfolio_daily_api.py tests/test_portfolio_api.py tests/test_portfolio_overview.py tests/test_bond_portfolio_compatibility.py` | ✓ Verified |
| 30-06-1 | 3 | BOND-17 | Extend private v2 source selection and wire validation | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_event_history.py tests/test_event_history_cursor.py` | ✓ Verified |
| 30-06-2 | 3 | BOND-17 | Lock down predecessor routes, filters and cursors | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_event_history.py tests/test_event_history_api.py tests/test_bond_history_compatibility.py tests/test_event_history_cursor.py tests/test_stock_catalog_event_history.py tests/test_portfolio_scoped_history.py` | ✓ Verified |
| 30-07-1 | 4 | BOND-16 | Update all exact portfolio response decoders | `cd frontend && npm test -- src/api/portfolio.test.ts src/api/portfolioOverview.test.ts src/api/portfolioValueHistory.test.ts` | ✓ Verified |
| 30-07-2 | 4 | BOND-16 | Keep a stock-only update from corrupting bond totals | `cd frontend && npm test -- src/hooks/portfolioValuation.test.tsx src/hooks/portfolioStock.test.tsx src/hooks/usePortfolioOverview.test.tsx src/hooks/usePortfolio.test.tsx && npm run typecheck` | ✓ Verified |
| 30-08-1 | 5 | BOND-16 | Render bond holdings and unsettled contractual cash | `cd frontend && npm test -- src/pages/PortfolioPage.test.tsx && npm run typecheck` | ✓ Verified |
| 30-08-2 | 5 | BOND-16 | Verify comparison and existing daily sparkline | `cd frontend && npm test -- src/pages/PortfoliosPage.test.tsx src/pages/PortfolioPage.test.tsx src/components/PortfolioValueSparkline.test.tsx && npm run lint` | ✓ Verified |
| 30-09-1 | 4 | BOND-17 | Validate the exact bond events and scoped filter keys | `cd frontend && npm test -- src/api/history.test.ts src/api/eventHistory.test.ts src/hooks/useEventHistory.test.tsx` | ✓ Verified |
| 30-09-2 | 4 | BOND-17 | Render approved filters and reconcilable event details | `cd frontend && npm test -- src/pages/HistoryPage.test.tsx src/components/HistoryEventDetails.test.tsx && npm run typecheck && npm run lint` | ✓ Verified |
| 30-10-1 | 6 | BOND-12, BOND-13, BOND-14, BOND-15, BOND-16, BOND-17 | Exercise the built candidate with real payment and private browser paths | `python3 deploy/tests/test-portfolio-browser-contracts.py && python3 deploy/tests/run-stock-browser.py --suite bonds --verify-bond-bootstrap` | ✓ Verified |
| 30-10-2 | 6 | BOND-12, BOND-13, BOND-14, BOND-15, BOND-16, BOND-17 | Wire financial branch checks into the existing gates | `( cd backend && uv run --offline --locked --no-sync pytest -q --cov=app --cov-branch --cov-fail-under=0 tests/test_bond_payment_rules.py tests/test_bond_publish.py tests/test_bond_payments.py tests/test_bond_payment_scheduler.py tests/test_critical_coverage_config.py && uv run --offline --locked --no-sync coverage report --include=app/services/bond_payment_rules.py,app/tasks/bond_publish.py,app/tasks/bond_payments.py --fail-under=100 ) && python3 deploy/tests/test-ci-ops.py CI.test_mandatory_coverage_audits_and_aggregate_reject_omission_mutations CI.test_existing_browser_coverage_audits_are_preserved PortfolioValidation.test_actual_dry_run_binds_exact_ci_coverage_and_commands` | ✓ Verified |
| 30-10-3 | 6 | BOND-12, BOND-13, BOND-14, BOND-15, BOND-16, BOND-17 | Record source-bound candidate evidence and the recovery handoff | `( cd backend && uv run --offline --locked --no-sync pytest -q --cov=app --cov-branch --cov-fail-under=80 && uv run --offline --locked --no-sync python -c "import re, subprocess; from pathlib import Path; inventory=re.search(r'coverage report --include=(\\S+) --fail-under=100', Path('../CLAUDE.md').read_text())[1]; subprocess.run(['coverage', 'report', '--include='+inventory, '--fail-under=100'], check=True)" ) && ( cd frontend && npm test && npm run typecheck && npm run lint ) && git diff --check` | ✓ Verified |

## Dependency graph

| Wave | Plans | Prerequisite results |
|---|---|---|
| 1 | 30-01 | Retained 0030 schema and trade facts |
| 2 | 30-02, 30-03 | Current 0031 schema, roles, procedure and read contract |
| 3 | 30-04, 30-05, 30-06 | Authoritative contract and reusable guarded fixtures |
| 4 | 30-07, 30-09 | Portfolio snapshot wire contract and private History wire contract |
| 5 | 30-08 | Exact Portfolio parsing and target behavior |
| 6 | 30-10 | Ordinary compatibility, payments, Portfolio and History |

## Source coverage audit

| Source | Item | Plans | Status |
|---|---|---|---|
| Goal | Exact contractual cash reconciles against the private mixed portfolio | 30-01–30-10 | Covered |
| Roadmap 1 | Adjusted coupon, exact cutoff face, eligible seller and unsupported-window hold | 30-01, 30-03, 30-04, 30-10 | Covered |
| Roadmap 2 | Par retirement and separate atomic final coupon receipt | 30-01, 30-04, 30-06, 30-10 | Covered |
| Roadmap 3 | Restricted bounded catch-up, quote independence, retry/restore, closure and issue holds | 30-01–30-04, 30-10 | Covered |
| Roadmap 4 | Bond face, value, cost and allocation in current and daily mixed valuations | 30-05, 30-07, 30-08, 30-10 | Covered |
| Roadmap 5 | Exact owned and filtered bond activity and stable legacy history paging | 30-06, 30-09, 30-10 | Covered |
| Requirement and decision | BOND-12, D-01 | 30-01, 30-03, 30-04, 30-05, 30-10 | Covered |
| Requirement and decision | BOND-13, D-02 | 30-01, 30-03, 30-04, 30-10 | Covered |
| Requirement and decision | BOND-14, BOND-15, D-03 | 30-01–30-05, 30-10 | Covered |
| Requirement and decision | BOND-16, D-04 | 30-05, 30-07, 30-08, 30-10 | Covered |
| Requirement and decision | BOND-17, D-05 | 30-06–30-10 | Covered |
| Research | Stable nominal identity, half-even math, latest retained cutoff and transactional race fences | 30-01, 30-03, 30-04 | Covered |
| Research | Independent mature review, monotonic renewal, audited issue hold and exact predecessor profiles | 30-01–30-04 | Covered |
| Research | One owned read projection, detached coupon, pending principal, incomplete and historical observations | 30-01, 30-05, 30-07, 30-08 | Covered |
| Research | Scoped compatible event shapes, mixed tuple ordering, active owner isolation | 30-06, 30-09 | Covered |
| Research | Fixed qualification schedules, locked role and scratch replay, compiled candidate and strict coverage | 30-01–30-04, 30-10 | Covered |
| UI contract | One selector, bond allocation and pending cash, compact exact History, keyboard and responsive reflow | 30-07–30-10 | Covered |

Phase 31 owns encrypted successor recovery, required hosted CI, rollout and
production acceptance. The three named local CI-operation checks in Task
30-10-2 cover the inventory, omission and browser command contracts. The
full gate stays required. Phase 29 recorded [five retained closure fixture
source assertion mismatches](../29-trade-bonds-in-existing-portfolios/29-08-SUMMARY.md#deviations-and-remaining-release-work)
and [eight changed pinned files for the exact 0029 preflight](../29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md#release-boundary).
Phase 31 owns that retained recovery handoff.
