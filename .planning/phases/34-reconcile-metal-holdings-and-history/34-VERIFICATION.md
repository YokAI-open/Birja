---
phase: 34-reconcile-metal-holdings-and-history
verified: 2026-12-10T22:51:12Z
status: passed
score: 13/13 must-haves verified
overrides_applied: 0
verified_source: 90c2b7dcef964138064b23e145ae0108c041d5ba
deferred:
  - truth: "The exact current 0033 release passes hosted integration and restores reconciled metal records from the same verified encrypted archive."
    addressed_in: "Phase 35"
    evidence: "Roadmap Phase 35 success criteria 1–2 and METAL-14–15 require the current-source hosted recovery profile and complete release verification."
  - truth: "All three metals pass the production target preflight, serving buy and sell, subsequent collection and independent restore."
    addressed_in: "Phase 35"
    evidence: "Roadmap Phase 35 success criteria 3–4 and METAL-16–17 require measurement on the serving release."
---

# Phase 34 — Reconcile metal holdings and History

**Phase goal** — Users can reconcile metal holdings, returns and fills in the existing Portfolio and private History of the owning strategy.

**Result** — Passed, 13 of 13 must-haves verified. Initial verification. Built source `90c2b7dcef964138064b23e145ae0108c041d5ba`.

## Observable truths

| # | Truth | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Portfolio and its new daily observations include metal quantity, basis, value, allocation and return. A qualified two-sided valuation uses the midpoint. When eligible marks are missing, known values remain visible and the total is marked incomplete. | VERIFIED | Current and daily paths share the owned position snapshot and Decimal calculation. Audited API and PostgreSQL evidence agree on both daily points and all six metal rows. The admitted WorldSpotRate product supplies a single reference. Existing qualification tests verify the exact midpoint for normalized two-sided inputs. [Snapshot](../../../backend/app/services/portfolio.py#L619) · [Calculation](../../../backend/app/services/portfolio_math.py#L96) · [Qualification](../../../backend/app/services/metal_qualification.py#L160) |
| 2 | The owner can filter metal fills in private History and see metal, side, quantity, execution time and settled USD. Existing asset history remains readable and retains its pagination after upgrade. | VERIFIED | All five private metal events matched their original SQL settlements. The built UI paginated the mixed sibling's four asset classes at one item per page and filtered down to its single Gold fill. Tests exercise predecessor cursor bytes and mixed seek. [Private route](../../../backend/app/api/v2/history.py#L53) · [Mixed query](../../../backend/app/services/event_history.py#L403) · [Compiled journey](../../../frontend/e2e/metal-portfolio.spec.ts#L350) |
| 3 | Metal positions, cash and History remain scoped to the owning strategy. A portfolio with metal holdings can be deleted under the existing closure rules and its retained records remain frozen. | VERIFIED | Closure changed only the target's `closed_at` in the before/after record. Cash, three positions, five fills, two daily parents, six daily children and sibling financial evidence stayed identical. The compiled test exercised closed-route `404` and unchanged sibling pagination. [Closure service](../../../backend/app/services/portfolio_closure.py) · [Compiled closure](../../../frontend/e2e/metal-portfolio.spec.ts#L376) |
| 4 | D-01 — Use the owned, originally licensed daily reference, date and attribution with current review and the earliest exclusive deadline. | VERIFIED | The latest published mark and original review are read with the financial snapshot and the latest review is read before projection. Both reviews must admit display and valuation at their respective checks. The frontend displays the original UTC date, daily basis and source credit. [Authority](../../../backend/app/services/metal_valuation.py#L53) · [Snapshot queries](../../../backend/app/services/portfolio.py#L354) · [Holding card](../../../frontend/src/components/PortfolioHoldings.tsx) |
| 5 | D-02 — Use exact Decimal math and keep known values when one mark is missing. | VERIFIED | Independently calculated `9994.73 + 3.900005 + 0.05125 + 1.450005`, which rounds half-even to `10000.13` with `0.13` gain. Removing the Silver mark gives `10000.08` known, one unpriced holding and null dependent totals and allocations. The receipt and PostgreSQL rows preserve original basis and units. [Calculation](../../../backend/app/services/portfolio_math.py#L96) |
| 6 | D-03 — The first UTC capture appends the daily aggregate and typed details atomically, preserves existing points and refuses to enrich a captured day. | VERIFIED | The ordinary scheduler invokes the checked append. It locks the active root, admits the existing 22:00 UTC window and uses the unique portfolio/day parent. The transaction writes all typed children or rolls back. The two measured scheduler passes each report two accepted and zero rejected. The retained 0032 aggregate survived without added metal details. [Append](../../../backend/alembic/sql/0033_portfolio_daily_metal_values.sql#L54) · [Scheduler service](../../../backend/app/services/portfolio_daily_values.py#L54) |
| 7 | D-04 — Original frozen fills, prior ranks and existing cursor bytes carry through the mixed owned History. | VERIFIED | Metal rank 8 binds its own cursor version and filter/portfolio scope. The scoped join matches original fill, trade, coin, owner, portfolio and execution clock. Older ranks continue using their existing versions. Independent pure cursor tests and retained real PostgreSQL History tests passed. [Cursor](../../../backend/app/services/event_history.py#L54) · [Projection](../../../backend/app/services/event_history.py#L756) |
| 8 | D-05 — Ownership holds across final valuation, History and daily reads, repair-free closure and finite review-publisher authority. | VERIFIED | The same active roots are fenced after valuation and before private data is returned. Daily capture uses the retained account lock, sharing closure's lock order. Supported migrator revisions are finite. The focused PostgreSQL suite exercises both commit orders of capture/trade and closure. [Valuation fence](../../../backend/app/services/portfolio.py#L305) · [Daily fence](../../../backend/app/services/portfolio_daily_values.py#L218) · [History fence](../../../backend/app/services/event_history.py#L783) · [Race tests](../../../backend/tests/test_metal_portfolio_closure.py#L99) |
| 9 | D-06 — Existing Portfolio, holdings filters, allocation and daily chart plus private History carry the metal data. | VERIFIED | The API clients parse owned server responses. The chart keeps incomplete aggregates as gaps. History uses existing selector, filters, disclosure and Load more. Inspected both Chromium captures. The active filter and open row were visible at 375px and native 200%, with readable signed USD, exact units, local execution time, UTC price date and a visible focus ring. [Portfolio](../../../frontend/src/pages/PortfolioPage.tsx) · [History](../../../frontend/src/pages/HistoryPage.tsx) · [Native zoom harness](../../../frontend/e2e/native-zoom.ts#L63) |
| 10 | Detail and overview withhold a superseded or expired mark before fetching again, preserving the remaining valid financial facts. | VERIFIED | The shared query guard is scoped to account, session and portfolio. It tracks monotonic metal-review evidence and schedules a projection at the effective deadline. The compiled case sees Silver disappear from current valuation before another request. Known cash and the Gold and Platinum values remain. [Guard](../../../frontend/src/hooks/usePortfolio.ts#L134) · [Overview](../../../frontend/src/hooks/usePortfolioOverview.ts#L165) · [Expiry case](../../../frontend/e2e/metal-portfolio.spec.ts#L304) |
| 11 | Ordinary checked bootstrap admits exact 0033 for fresh and populated databases while preserving genuine predecessor lanes. | VERIFIED | The measured backend image passed fresh 0033 and populated 0032→0033, preserving `0.001` BTC, `$9,949.75` cash and `$9,999.75` existing daily aggregate. The compiled composition used normal boot from populated 0014. Measured retained 0025 consumer admits its own profile, while current startup refuses it. Finitely measured ACL pins also cover currently supported 0032 and authorized empty downgrade. [Migration](../../../backend/alembic/versions/0033_portfolio_daily_metal_values.py) · [Boot diagnostics](../../../deploy/tests/test-dev-bootstrap.py#L274) |
| 12 | Current roles use the checked read/append boundaries and fixtures retain predecessor and refusal coverage. | VERIFIED | Runtime grants allow app read and the scheduler's one guarded append, with direct aggregate insert and sequence use removed for the scheduler on 0033. Exact current and predecessor startup, repeat, membership and unexpected-object checks ran. Source review publication uses the existing checked migrator. [Runtime grants](../../../backend/app/db/portfolio_bootstrap.py#L926) · [Role SQL](../../../deploy/db/bootstrap-roles.sql#L1273) · [Schema consumers](../../../backend/app/db/schema_contract.py#L53) |
| 13 | The required CI browser entry point includes the compiled metal Portfolio, History and closure proof under its default composition. | VERIFIED | CI runs the existing default browser runner. The same `all` composition executed 34 passing Chromium tests over the targeted six files. The runner's actual log shows ordinary app and scheduler startup, bootstrap and publication and final cleanup. All 455 recorded active input hashes match the candidate. [Required browser job](../../../.github/workflows/ci.yml#L235) · [Runner](../../../deploy/tests/run-stock-browser.py) · [Candidate](34-CANDIDATE.md) |

## Required artifacts and key links

`gsd-sdk query verify.artifacts` passed all 24 declared artifacts. I checked substantive implementation, entry-point wiring and real inputs for each plan. The SDK's generic key-link matcher found one literal path. The other 18 links were located by tracing imported symbols, named SQL functions, matching wire fields and runner invocations. Each of the 19 declared links is accounted for below.

| Plan | Artifacts | Key links verified |
| --- | --- | --- |
| 34-01 | Typed SQL daily children and ORM daily models | The Alembic revision loads and hashes its SQL. The SQL calls the retained root-lock function and appends against the existing daily parent's unique UTC key. |
| 34-02 | `metal_valuation.py`, `portfolio.py`, `schemas/portfolio.py` | The owned snapshot calls `value_metal_holding` and passes exact metal `PositionInput` to `calculate_portfolio`. |
| 34-03 | `services/portfolio_daily_values.py`, `schemas/portfolio_daily_values.py` | The existing scheduler calls `capture_portfolio_daily_value`, which calls the SQL append. Private reads join the typed children back to the scoped parents. |
| 34-04 | Event-history schema and service | The private v2 route validates `MetalEventHistoryFilters` and calls the service. The service joins `MetalFillFacts` and `MetalObservation` to the exact original trade. |
| 34-05 | Portfolio and daily API clients, shared guard and holdings cards | Portfolio renders `PortfolioAllocation`. The daily parser and Pydantic response match the additive typed fields. The overview imports the shared guard, projection and deadline functions. |
| 34-06 | Compiled Portfolio spec, existing runner and source-bound candidate record | CI invokes the runner directly. The compiled journey invokes the ordinary scheduler on the disposable stack, reads the exact private API and compares it against PostgreSQL. |
| 34-07 | `portfolio_bootstrap.py`, `bootstrap-roles.sql`, `schema_contract.py` | `portfolio_migrate.py` checks the migration and SQL hashes. `metal_bootstrap.py` uses its checked migrator and admits only the measured metal revisions. |
| 34-08 | Developer bootstrap diagnostic and validation contracts | The diagnostic exercises checked `app.db.dev_bootstrap`. `test_portfolio_schema_admission.py` invokes the real finite `require_schema` contract. |
| 34-09 | History cursor parser, API client and event details | History calls the existing target-bound `useEventHistory` infinite query. TypeScript's parser enforces the same predecessor bytes and new finite rank/version pairs as the Python encoder. |

## Data flow

| Surface | Data traced | Live path in the disposable candidate | Status |
| --- | --- | --- | --- |
| Portfolio detail and overview | Holdings, exact basis, eligible mark, known and total value | Private portfolio queries read `Account`, `Holding`, admitted observations and source reviews, then project typed decimal strings through TanStack Query. The guard redacts expired marks on its own deadline. | FLOWING |
| Daily chart | Aggregate and optional typed details | Scheduler reads the owned snapshot and commits the SQL append. The private daily endpoint reads true parent/child rows. The chart consumes the complete aggregate and leaves a gap for the incomplete point. | FLOWING |
| History row and disclosure | Exact side, quantity, executed time, signed USD and price attribution | The private event query seeks real immutable fills and joins licensed observation evidence, then the existing cursor client renders the typed event. Each of the five captured rows matches its immutable SQL fill. | FLOWING |

## Behavioral checks and probes

| Independent check | Result |
| --- | --- |
| Replayed pure retained/new cursor, price precision, valuation authority and deadline cases with project service fixtures disabled | 16 passed |
| Replayed exact reference and two-sided normalization cases | 4 passed |
| Ran `python3 deploy/tests/test-portfolio-browser-contracts.py` with its mocked command executor | 15 passed |
| Checked `SHA256SUMS`, validated both candidate records and recomputed every input hash | 18 retained files and 455 inputs agree. Both candidate records name the same built source and backend image. |
| Independently reconciled the retained settlement JSON with Python Decimal | Complete and known values, two captures, six immutable children and five fills agreed. Only `closed_at` changed in the measured target/sibling SQL snapshot. |
| Inspected the actual native zoom and mobile captures and checked the zoom geometry | Native `chrome.tabs.setZoom` recorded factor `2`, CSS width `1280→640`, pixel ratio `1→2`, and content width `640`. Mobile width `375` kept controls reachable and the active row legible. |

The first attempt at the pure Python checks loaded the project's database-dependent autouse fixtures and timed out. The same selected tests completed in under two seconds with `--noconftest`, which exercises their pure contracts without a service. The integrated isolated PostgreSQL evidence separately covers the live DB paths.

The phase declares no shell probes. I reviewed the actual output of its existing runner checks. The exact-source compiled run reports 34 Chromium passes across six files with cleanup. The focused PostgreSQL receipt reports 267 passing tests and 100% branch coverage on `app/services/metal_valuation.py`. The validation-runner receipt reports 51 passing tests. The parent reran 44 predecessor History cases at the integrated base. The code review and candidate record identify the unchanged frontend inputs for the earlier 1,538-test receipt.

The sanitized receipts are in `/tmp/birja-phase34-final-evidence.xlx_a7ov`. Together `metal-candidate.json`, `bond-dev-bootstrap.log`, `metal-portfolio-settlement.json`, `browser-all.log` and the native-zoom receipts bind the source, role lanes, database values and Chromium results. Their digests are recorded in [the candidate](34-CANDIDATE.md).

## Requirements coverage

| Requirement | Plans | Status | Evidence |
| --- | --- | --- | --- |
| METAL-11 | 34-01, 34-02, 34-03, 34-05, 34-06, 34-07, 34-08 | SATISFIED | Exact current and typed daily financial evidence with honest incomplete value and expiry. |
| METAL-12 | 34-04, 34-06, 34-08, 34-09 | SATISFIED | Original metal events, owned filter, cursor compatibility and mixed compiled History. |
| METAL-13 | 34-01, 34-02, 34-03, 34-04, 34-05, 34-06, 34-07, 34-08, 34-09 | SATISFIED | Restricted ownership and scheduler scope, terminal retention and unchanged sibling. |

Every roadmap requirement for Phase 34 appears in a plan.

## Review findings and outstanding checks

The changed source had no unreferenced completion markers or empty paths in the requested flows. Independent review recorded one open defense-in-depth warning. The guarded database append checks allocation shape and range and relies on the scheduler to derive percentages from the exact unrounded portfolio denominator. The ordinary scheduler path uses the shared calculation and produced matching values in the source-bound verification. See [WR-01 in the review](34-REVIEW.md#wr-01--warning--the-append-boundary-trusts-the-supplied-metal-allocation).

The only plan-deferred manual inspection was the native zoom and small-screen check. I completed it against the retained Chromium results. There are no outstanding Phase 34 human checks or implementation gaps.

Phase 35 owns full hosted release and current-source encrypted recovery, production preflight, live buy and sell across all three metals, subsequent collection, and the independent post-rollout restore. [Phase 35 roadmap](../../ROADMAP.md#phase-35-verify-recovery-and-production-metal-trading)
