# Phase 30 — Settle coupons and redemption research

**Researched** — 2026-12-07  
**Domain** — Contractual bond cash, private accounting and valuation  
**Confidence** — HIGH for the retained ledger, allocation and role boundaries. MEDIUM for the new contract review and settlement design until exercised on the pinned database.

<user_constraints>

## User Constraints

### Locked Decisions

- **D-01:** Use retained settled face at the reviewed issue cutoff to compute an exact USD coupon. An eligible seller keeps the coupon. Reuse Phase 29's hold across the cutoff-to-payment interval for uncertain adjustments.
- **D-02:** Credit principal and retire qualifying face and cost basis once. A final coupon and principal each have an independent event even when payable together.
- **D-03:** Run through the restricted scheduler with durable duplicate prevention and catch-up. Verified cash events can proceed during a price outage. Closure freezes portfolio effects, and unresolved terms hold affected operations with evidence preserved.
- **D-04:** Include bond positions and new daily marks alongside cash, crypto and stocks. Count current mark, accrued interest, earned unpaid cash and posted cash once each. Keep known values and show incomplete valuation when marks or contract evidence are absent.
- **D-05:** Use the current private Portfolio and History workspaces and Birja design system, with one portfolio selector. Bond trades, coupons and principal remain distinguishable and filterable. Show issue, effective date and exact cash and preserve existing entries and paging.

### Deferred Ideas

Phase 31 owns the successor encrypted restore, required release CI and the
actual production rollout and acceptance. Keep the existing 0029 pinned
proofs and provide a complete schema and ledger handoff for that work.

</user_constraints>

## Project Constraints (from AGENTS.md)

- Read shared `CLAUDE.md` and canonical `.planning/` inputs, preserve both assistants' shared GSD records, follow the adapter, keep checkpoints and reviews, and publish only within authorization. [VERIFIED: AGENTS.md; .codex/GSD-ADAPTER.md; CLAUDE.md]
- Reuse portfolio ownership, migrations, money Decimals and shared accounting rules. Exercise real isolated PostgreSQL with guarded identities. Maintain the critical coverage inventory and gates, review, and phase verification. [VERIFIED: CLAUDE.md; backend/tests/test_critical_coverage_config.py]
- Use only `frontend-design` for frontend and design, anchored in the Birja master and current Portfolio/History interfaces. Perform focused defensive source and isolated validation. [VERIFIED: current project instructions; design-system/birja/MASTER.md]

## Summary

Phase 29 retained exact bond fills but separated both bond payments and display from the account read model. Build a reviewed, finite contractual schedule with a stable obligation identity and a settlement procedure on the existing restricted scheduler lane. Compute entitlement from settled fill facts under the established issue/account locks. Run the same eligibility projection for payments and portfolio receivables. [VERIFIED: Phase 29 29-01-SUMMARY.md, 29-06-SUMMARY.md, 29-VERIFICATION.md; backend/app/services/bond_trading.py, portfolio.py]

Retain Phase 29's cutoff-to-payment trading hold and pricing behavior. Extend the owned statement snapshot and mixed History with the new bond projection. Use the existing licensed-scope evidence when assessing each approved source or contract input. Live data rights and production behavior remain matters for the Phase 31 handoff. [VERIFIED: 30-CONTEXT.md; 28-QUALIFICATION.md; backend/app/services/bond_qualification.py, event_history.py]

## Architectural Responsibility Map

| Capability | Primary tier | Supporting tier and boundary |
|---|---|---|
| Verify finite contract and adjusted obligation dates | Backend | Persist reviewed immutable terms and audit lineage in PostgreSQL. [VERIFIED: backend/app/services/bond_qualification.py; backend/app/tasks/bond_publish.py] |
| Determine eligibility and move virtual cash | PostgreSQL | Bounded scheduler chooses candidate keys. Narrow SQL authority serializes trades, ownership changes and payment effects. [VERIFIED: backend/alembic/sql/0029_stock_dividend_launch.sql, 0030_bond_trading.sql] |
| Keep private portfolio and daily value coherent | Backend/database | The owned snapshot includes cash, holdings and payment state in one consistent financial read. [VERIFIED: backend/app/services/portfolio.py, portfolio_daily_values.py] |
| Browse portfolio and History | Browser | Backend owns permissions, exact amounts, incomplete value and pagination decisions. [VERIFIED: frontend/src/pages/PortfolioPage.tsx, HistoryPage.tsx; backend/app/services/event_history.py] |

<phase_requirements>

## Phase Requirements

| ID | Description | Research support |
|---|---|---|
| BOND-12 | Exact coupon on or after payment date for face at cutoff, including a qualifying seller | Stable schedule, deterministic cutoff anchor, existing trade hold and exact cents. |
| BOND-13 | Mature once, retire face and basis, show final coupon separately | One principal slot per issue and portfolio, two receipt kinds, atomic account and holding effect. |
| BOND-14 | Catch up and deduplicate concurrency, retries and restored replay | Bounded worklist, durable keys, transaction, persisted receipt and replay proof. |
| BOND-15 | Freeze closed portfolios, pay during quote outage, retain unresolved evidence | Shared locking, current contract authority independent of price, append-only conflict record. |
| BOND-16 | Include bond values in Portfolio and new daily observations without double counting | Shared snapshot, detachable earned cash, maturity substitution, incomplete known values. |
| BOND-17 | Private mixed History with exact bond amounts, dates and compatible paging | Owner-scoped v2 lanes, stable old ranks and selectors, tested old cursors. |

[VERIFIED: .planning/REQUIREMENTS.md and .planning/ROADMAP.md, Phase 30]

</phase_requirements>

## Standard Stack

| Existing dependency | Checked version | Use |
|---|---|---|
| Python, SQLAlchemy async, Alembic, Pydantic | Python 3.14 series, SQLAlchemy 2.0.55, asyncpg 0.32.0, Alembic 1.20.1, Pydantic 2.14.1 | Existing tools for typed review, Read Committed statements, immutable ORM facts and migration. [VERIFIED: backend/pyproject.toml and uv.lock] |
| PostgreSQL and Redis | Pinned local PostgreSQL 18.7 and Redis 8.10.3 | Exact numeric financial writes, constrained SQL authority and existing isolated test runtime. [VERIFIED: docker-compose.yml] |
| React, TanStack Query, Vite, Playwright | 19.3.1, 5.105.0, 8.3.5, 1.64.1 | Existing private routes, query scope, design tokens and built-browser proof. [VERIFIED: frontend/package.json and package-lock.json] |
| pytest | 9.1.1 | Existing backend and integration tests. [VERIFIED: backend/pyproject.toml] |

Keep the existing locked dependencies. Contract dates and day count are implemented already for both supported issues. No new package, provider stack or installation gate is needed for Phase 30. [VERIFIED: backend/app/services/bond_qualification.py; 28-QUALIFICATION.md]

## Architecture Patterns

```mermaid
flowchart LR
    Terms[Reviewed terms and evidence] --> Schedule[Immutable obligation schedule]
    Schedule --> Check{Current matching contract}
    Check -->|conflict| Held[Retained refusal evidence]
    Check -->|valid| Eligibility[Cutoff fill and open portfolio]
    Fills[Settled fill facts] --> Eligibility
    Eligibility --> Due{Due and unposted}
    Due -->|yes| Posting[Restricted apply transaction]
    Posting --> Cash[Account cash and principal retirement]
    Posting --> Facts[Exact immutable payment facts]
    Eligibility --> Snapshot[Private snapshot and daily observation]
    Cash --> Snapshot
    Facts --> History[Private mixed History]
    Facts --> Snapshot
```

### Contract authority and unresolved events

- Use the Phase 28 normalized finite terms for the supported plain USD fixed semiannual Treasury and qualified noncallable corporate note. Bind exact issue identity, rate, dated date, nominal schedule, adjusted dates, UTC cutoffs, maturity, applicable calendar evidence and existing source-use/review scope. Keep a stable reviewed economic fingerprint across curve updates and evidence refreshes. An economic or schedule disagreement holds the affected issue before settlement or trading and preserves the conflicting evidence. [VERIFIED: 28-QUALIFICATION.md; backend/app/services/bond_qualification.py, bond_authority.py]
- Add a restricted terms-only review/publish path under the same issue lock. Bootstrap from a matching retained approved input only with its validated provenance, explicit current terms evidence and exact schedule. Store append-only review versions and review/refusal evidence rather than copying a fresh status from every quote. Recheck authority after acquiring locks. Hold on absent, contradictory, expired, malformed or unsupported contract evidence. A version change that renews equivalent verified terms must resolve to the original schedule/slots. [VERIFIED: 30-CONTEXT.md D-03; backend/app/tasks/bond_publish.py; backend/app/services/bond_authority.py]
- In Phase 29 `validate_terms` reaches a pricing check that refuses a mature instrument, and `review_bond_input` evaluates curve and trading-calendar evidence. Extract and reuse structural/provenance checks with a settlement time path covering due maturity. Preserve ordinary maturity even when no longer tradable. Keep contract evidence validity separate from curve observation age, pricing use expiry and trading-calendar availability. Expired contract evidence may only be renewed through the reviewed terms path. Publish-time observation progression alone does not establish contract equality. [VERIFIED: backend/app/services/bond_qualification.py; backend/app/tasks/bond_publish.py]
- Treasury payment on a closed Fed business day moves to the next Fed business day without incremental interest. Birja's conservative New York cutoff models the TreasuryDirect venue rule from Phase 28. Corporate November/May 4 regular record cutoff is 17:00 New York under the reviewed simulator convention, and the indenture models record dates that need not be business days. Use mandated date adjustments from each exact issue and preserve the nominal date. [VERIFIED: 28-QUALIFICATION.md] [CITED: treasurydirect.gov/indiv/help/treasurydirect-help/user-guide/201-210/] [CITED: treasurydirect.gov/files/laws-and-regulations/auction-regulations-uoc/31-cfr-part-356.pdf] [CITED: sec.gov/Archives/edgar/data/73124/000119312525288182/d830310dex41.htm]

### Cutoff face and atomic posting

- From the complete eligible filled-fact history, select the greatest `(executed_at, trade_id)` with `executed_at < cutoff_utc` scoped to the exact issue, portfolio and owner. Use its after-face. No preceding fact gives zero, and an after-face of zero gives zero. Derive when relevant from trades across input versions with the same canonical schedule. Require retained fill provenance and detect missing or inconsistent facts. Search holdings independently of current positive balances, so a sale after the cutoff cannot remove entitlement. Refuse payments before verified due day and respect the existing hold, including the earlier date-level corporate conservatism in the pricing path. [VERIFIED: backend/app/models/bond.py; backend/app/services/bond_trading.py, bond_qualification.py; 30-CONTEXT.md D-01]
- Use one immutable stable coupon slot per nominal occurrence across review, price and adjusted-date refresh, and one principal slot per issue. Enforce uniqueness per portfolio and issue at the database. Fail closed on conflicting economics for an existing slot. Retain the exact source review/version, cutoff anchor or pre-retirement face/basis, effective date, posted timestamp and exact cash. Query and recheck same-identity receipts after locks so replay can return prior success without mutation. [VERIFIED: 30-CONTEXT.md D-01–03; PostgreSQL unique and FK patterns in backend/alembic/sql/0030_bond_trading.sql]
- Use `issue advisory lock → account row → holding` with the exact existing issue namespace/key. Acquire at most one issue and account per transaction, lock before resolving authoritative time/facts, and recheck scope, current terms and closure. Holdings/cash and appended effect rows commit together. Portfolio closure already locks the account, so settlement sees closure before any later effects there. Candidate discovery can occur outside locks and carries identifiers only. [VERIFIED: backend/app/services/bond_authority.py, bond_trading.py; backend/alembic/sql/0029_stock_dividend_launch.sql; 29-VERIFICATION.md] [CITED: postgresql.org/docs/18/explicit-locking.html]
- Gross coupon is `q2(eligible_face * coupon_percent / 200)` with sufficient precision. At maturity use authoritative positive remaining face and exact basis under lock, pay par, then zero face and basis. If payable together, compute both legs and emit distinct facts in one transaction. A zero-entitlement or completed obligation leaves no new cash entry; bound enumeration so those slots do not starve other work. Derive exact cents in the database with half-even behavior and prove ties. PostgreSQL numeric round uses away-from-zero ties. [VERIFIED: 30-CONTEXT.md D-01–02; backend/alembic/sql/0029_stock_dividend_launch.sql; backend/app/services/bond_trade_math.py] [CITED: postgresql.org/docs/18/datatype-numeric.html]
- Model the role split on `public.apply_stock_dividend` and `public.record_stock_dividend_hold`. Use fixed definer search path, fully qualified relations, revoke default PUBLIC execution and grant scheduler only approved narrow apply/worklist access. The caller supplies obligation/portfolio keys, and PostgreSQL validates current evidence and derives the money. App needs authorized financial reads, migrator can bind reviewed terms, scheduler needs no direct cash or holdings mutation. Run a separate bounded catch-up lane through the ordinary scheduler entry point, outside stock/provider flags. A failed or held item leaves retained evidence or an explicit retry outcome and does not starve unrelated candidates. [VERIFIED: backend/alembic/sql/0029_stock_dividend_launch.sql; deploy/db/bootstrap-roles.sql; backend/app/tasks/dividends.py, scheduler.py]

Match two-key advisory lock namespace `0x424F4E44` with the signed big-endian int32 from the first four SHA-256 bytes of the stable issue key. Test that settlement, trade and publisher contend on the same lock. Reuse the stock dividend half-even expression on exact nonnegative numeric cents. Increment truncated cents when the remainder exceeds half or sits exactly on half and the truncated cents are odd. [VERIFIED: backend/app/services/bond_authority.py; backend/alembic/sql/0029_stock_dividend_launch.sql]

### One valuation contract

Select cash, holdings, payment state, eligibility, current contractual authority and mark evidence in one owned financial statement snapshot of the account. Consume the same eligibility computation as posting, with posted receipt suppression on the exact obligation key. Preserve the final lifecycle/authority fence and make a raced authority loss explicit as unavailable. Both the live API and daily capture use the same amounts, class grouping and incomplete semantics. [VERIFIED: backend/app/services/portfolio.py, portfolio_math.py, portfolio_daily_values.py; 30-CONTEXT.md D-04]

| Financial state about one issue at the snapshot timestamp | Bond contribution |
|---|---|
| Positive face before cutoff, valid model | Face × dirty per $100 / 100. Clean and accrual can be detailed separately and add up to this single position value. The future coupon is inside the model. |
| At/after the cutoff until adjusted payment day | Add the verified earned unpaid coupon separately, including for a sold-out active portfolio. The existing model refuses this date interval and its stale cum-coupon marks remain excluded. Keep the position/basis, known cash and earned receipt visible and make the combined valuation incomplete if positive face lacks a mark. |
| On payment day or later and before posting, still before maturity | Add the same unpaid coupon once. Price only with a valid model as of the payable day or later whose schedule excludes this detached leg. The existing `_cash_schedule` removes rows at `payment_date <= valuation_date`. A pre-payment mark may still embed that coupon, so it remains excluded here. A sold-out active portfolio has zero position mark and can still have this known earned receipt. |
| Verified principal due, eligible positive face, pending | Use the par receivable in place of that issue's face mark. The final coupon can be an additional distinct earned receipt. After atomic posting, cash includes both posted amounts, face/basis retire and the receipts disappear from unpaid value. |
| Missing mark or unresolved/absent contract | Keep owned face/basis, other valid holdings and cash visible and expose incomplete totals. Count only verified earned receivables. An unresolved already-earned obligation can make an otherwise sold-out portfolio incomplete without fabricating a value. |

[VERIFIED: backend/app/services/bond_qualification.py (`_cash_schedule`, `price_bond`); backend/app/services/portfolio.py; 30-CONTEXT.md D-04]

Aggregate bonds separately in value and allocation, maintaining existing crypto/stock behavior and exact cents. Replace the unsupported bond-count placeholder and keep any serializer compatibility needed by an old caller without counting bond rows twice. Record new daily totals from this projection using existing first-capture policy. Leave stored prior points and incomplete gaps intact. Reuse portfolio selector and current holdings cards and ensure frontend stock-redaction recomputation keeps the surviving bond contribution. [VERIFIED: backend/app/services/portfolio_math.py, portfolio_daily_values.py; frontend/src/hooks/usePortfolio.ts, api/portfolio.ts, api/portfolioOverview.ts]

### History compatibility

Extend the private v2 event route to include bond trade facts and separate coupon/principal kinds. Keep `recorded_at` as sorting time and expose the stored effective trade or adjusted due date separately. Add explicit ranks for new lanes, preserve the current ranks and `(recorded_at, kind_rank, source_id)` seek and owner/filter binding. Extend the valid asset/activity combination checks so bond filters only include their applicable activities. Current conditions `asset != "crypto"` would otherwise leak stock actions into a bond lane. Verify cursors emitted before upgrade and equal-time entries across pages. Use issue identity and exact signed cash amounts. Preserve existing legacy response and older History rows. [VERIFIED: backend/app/services/event_history.py, history.py; backend/tests/test_event_history_cursor.py, test_bond_history_compatibility.py; frontend/src/api/eventHistory.ts]

## Don't Hand-Roll

| Need | Reuse |
|---|---|
| Calendars, cutoffs, coupon schedule and price math | Exact Phase 28 qualified issue inputs and validators. Price absence explicitly independent of contract authority. [VERIFIED: 28-QUALIFICATION.md; backend/app/services/bond_qualification.py] |
| Cash/balance/locking and permissions | Existing Account/Holding, advisory locking, PostgreSQL unique keys and definer ACL analog. [VERIFIED: backend/app/services/bond_trading.py, bond_authority.py; deploy/db/bootstrap-roles.sql] |
| Sampling, types, cursors, navigation | Current owned snapshots and daily capture, mixed History keyset, portfolio-scoped React Query and current Birja workspaces. [VERIFIED: backend/app/services/portfolio.py, portfolio_daily_values.py, event_history.py; frontend/src/pages/] |

## Runtime State Inventory

| Category | Action |
|---|---|
| Stored data | Add successor 0031 and append-only contract/payment facts. Preserve 0029 and 0030 fixture semantics, archived input version IDs, trades, existing holdings/cash and daily rows. Preserve IDs and exact constraints for Phase 31 export and restore. |
| Live service configuration | Run the lane in the existing scheduler. Document enabling behavior and terms evidence/bootstrap prerequisite for Phase 31. Operational state was outside this read-only planning scope. |
| OS-registered state | Reuse existing service/scheduler deployment. No new OS registration needed. |
| Secrets and env vars | Reuse current restricted DB identities and isolated fixture secrets. No new provider credential needed. |
| Build artifacts | Refresh the owned 0031 Vite/browser candidate and ordinary test bindings in Phase 30. Versioned release artifacts, encrypted recovery bindings and main CI candidate belong to Phase 31. |

[VERIFIED: 30-CONTEXT.md; 29-VERIFICATION.md; deploy/db/bootstrap-roles.sql; docker-compose.yml]

## Common Pitfalls and Exact-Head Consumers

- Update exact revision paths in `backend/app/db/{schema_contract,portfolio_bootstrap,portfolio_migrate,dev_bootstrap}.py`, bootstrap SQL fingerprint/grant/preflight in `deploy/db/bootstrap-roles.sql`, accepted compatibility in `backend/app/tasks/{stock_catalog_import,stock_dividend_activation,bond_publish}.py`, and normal role and migration tests. Add a dedicated payment authority entry requiring 0031. Measure DDL fingerprints on the actual pinned PostgreSQL. Retain exact 0029/0030 tests as explicit previous-schema proofs, including scheduler/app role checks. [VERIFIED: corresponding paths and backend/tests/test_migrations.py; deploy/tests/test-dev-bootstrap.py]
- Update ordinary-head browser fixture and contract checks in `frontend/e2e/stock-trade-fixture.py` and `deploy/tests/test-portfolio-browser-contracts.py`. Preserve the stock/dividend older pinned resources and Phase 29 reported recovery boundary. Sync any new critical payment targets across `.github/workflows/ci.yml`, `CLAUDE.md`, `backend/tests/test_critical_coverage_config.py` and `deploy/tests/test-ci-ops.py`. [VERIFIED: listed files; 29-VERIFICATION.md]
- A fresh quote can have a prior valuation date. Choose the paid-coupon exclusion by the model's as-of date/schedule, not by freshness alone. A stale price must never authorize the settlement and a quote outage must never veto a valid terms-only obligation. [VERIFIED: backend/app/services/bond_qualification.py, bond_markets.py; 30-CONTEXT.md D-03–04]
- Match UTC instants exactly under the shared lock. Neither a date comparison nor the current holdings filter can recover historical entitlements. Availability of a cash observation or a search result does not establish positive face at cutoff. [VERIFIED: backend/app/models/bond.py; backend/app/services/bond_trading.py]

## Code Examples

This proposed query shape reuses retained fill ordering. Use bound values inside the issue/account transaction. [VERIFIED: backend/app/models/bond.py; backend/app/services/bond_trading.py]

```sql
SELECT trade_id, face_after
FROM public.bond_fill_facts
WHERE issue_id = :issue_id AND portfolio_id = :portfolio_id
  AND user_id = :user_id AND executed_at < :cutoff_utc
ORDER BY executed_at DESC, trade_id DESC
LIMIT 1
```

SQL assert parity with the repository money rule for both ties and ordinary eligible faces. Examples are synthetic tie fixtures, followed by the qualified Treasury and corporate lot arithmetic. [VERIFIED: 28-QUALIFICATION.md; 30-CONTEXT.md D-01]

```text
2.125 → 2.12         2.135 → 2.14
100 × 4.875 / 200 → 2.44
2000 × 4.150 / 200 → 41.50
```

## Environment Availability

| Dependency | Observed | Execution consideration |
|---|---|---|
| Local tools | uv 0.13.5, Node 24.22.1, Docker CLI 29.2.1, existing Python venv and node_modules | Use locked local tools and reusable guarded candidate harness. Launch an owned disposable database and cache, then check role and revision gates. |
| Context7 | MCP absent, CLI absent | Existing repository APIs plus official PostgreSQL and publisher docs suffice. |
| Production and archives | Phase 29 has retained evidence | No production or provider access needed for Phase 30 planning and local proofs. |

[VERIFIED: local tool paths and versions; backend/pyproject.toml; 29-VERIFICATION.md]

## Validation Architecture

Use the existing pinned PostgreSQL fixtures with isolated identity checks, locked pytest, existing frontend unit/types/lint commands and a guarded loopback Playwright run against the Vite build. Start the disposable 0031 PostgreSQL and Redis using the Phase 29 candidate setup. Pass their tested loopback `TEST_DATABASE_URL` and `TEST_REDIS_URL` through the guard before initializing the app. Candidate commands below describe suites to add or extend. Establish the exact chosen paths in the plans. [VERIFIED: backend/pyproject.toml; backend/tests/conftest.py and guard.py; deploy/tests/run-stock-browser.py; 29-CANDIDATE.md]

| Requirement | First proof and candidate command |
|---|---|
| BOND-12 | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_rules.py` with the two reviewed schedules, UTC/DST and cutoff equality, tie order, zero face, post-cutoff seller, holiday adjustment and half-even. |
| BOND-13 | `… pytest -q tests/test_bond_payments.py` against disposable pinned PostgreSQL, exact cash and face/basis, due final coupon and principal with two independent entries, transaction rollback. |
| BOND-14/15 | `… pytest -q tests/test_bond_payment_scheduler.py tests/test_bond_payment_schema.py` with real scheduler/app ACL identities, interruption, two contenders, lost response, replay after reopening the database session, conflict holds, cutoff seller and closure race. |
| BOND-16 | `… pytest -q tests/test_bond_portfolio_valuation.py tests/test_portfolio_daily_capture.py` across cutoff, paid/unpaid, missing price, mixed assets and prior snapshot preservation. |
| BOND-17 | `… pytest -q tests/test_bond_event_history.py tests/test_event_history_cursor.py tests/test_event_history_api.py` for private scoping, exact history facts/effective date, old cursors and same-time rows. |

For deterministic real-date cases use the 2028-04-15 Treasury nominal coupon paid 2028-04-17 and 2028-11-19 corporate nominal coupon paid 2028-11-20, plus the 2029-10-15/2030-11-19 nominal maturities with verified adjustment evidence. Use the candidate's reviewed clock control, including ordinary opens and a post-cutoff sale before delayed posting, and feed valid contract evidence with an absent/expired curve. Prove no generic direct balance edits are used to simulate payment. Exercise an intentionally interrupted scheduler, retry, lost response and stable settlement replay after restarting the candidate process. Phase 31 uses the retained facts for actual encrypted restoration. [VERIFIED: 28-QUALIFICATION.md; 30-CONTEXT.md; 29-VERIFICATION.md]

Extend the guarded `python3 deploy/tests/run-stock-browser.py --suite bonds` candidate with one account holding both categories, isolation from a sibling portfolio, live Portfolio and daily observation parity, and visible filtered History with ordered final events. Show the real database role and revision used for settlement. Verify desktop, mobile, keyboard, and native 200% zoom if available. If absent, record an equivalent reflow run and the outstanding native check accurately. [VERIFIED: frontend/e2e/bond-trades.spec.ts; deploy/tests/run-stock-browser.py; design-system/birja/MASTER.md]

## Security Domain

| Applicable ASVS area | Phase verification |
|---|---|
| Authentication/session | Existing authenticated private routes and session handling continue to gate new reads. |
| Authorization and data protection | Verify sibling/closed portfolio refusal, app read scope, fixed role permissions and scheduler definer boundary in real PostgreSQL. |
| Input validation and business logic | Revalidate owner, issue, active reviewed version, eligible face, dates and state after locks. Use immutable accounting and exact typed decimal values. |
| Cryptography | Reuse existing session and receipt infrastructure. Phase 31 verifies encrypted recovery with exact retained facts. |

[VERIFIED: AGENTS.md; CLAUDE.md; backend/alembic/sql/0029_stock_dividend_launch.sql and 0030_bond_trading.sql; 30-CONTEXT.md] [CITED: owasp.org/www-project-application-security-verification-standard/]

## Assumptions Log and Open Questions

- Current Phase 28 evidence scope is documentary. The plan must bind any renewed terms to reviewed source scope and use guarded fixtures for verification. Research makes no claim about external reuse permission or unqualified issues. [VERIFIED: 28-QUALIFICATION.md]
- Exact 0031 role fingerprints, SQL/Python amount parity, historical read compatibility and scheduler race behavior require candidate proofs. No unresolved product choice is needed before writing those plans. [VERIFIED: 30-CONTEXT.md; deploy/db/bootstrap-roles.sql]

## Sources

- Local primary evidence: [Phase 28 qualification](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md), [Phase 29 verification](../29-trade-bonds-in-existing-portfolios/29-VERIFICATION.md), [context](30-CONTEXT.md), [source pattern map](30-PATTERNS.md).
- Official primary evidence: [TreasuryDirect guide](https://www.treasurydirect.gov/indiv/help/treasurydirect-help/user-guide/201-210/), [Treasury auction regulations](https://treasurydirect.gov/files/laws-and-regulations/auction-regulations-uoc/31-cfr-part-356.pdf), [Northern Trust executed indenture](https://www.sec.gov/Archives/edgar/data/73124/000119312525288182/d830310dex41.htm), [PostgreSQL 18 locking](https://www.postgresql.org/docs/18/explicit-locking.html), [PostgreSQL 18 numeric](https://www.postgresql.org/docs/18/datatype-numeric.html).

## Metadata

**Source confidence** — HIGH for existing repo and qualified contractual facts. MEDIUM for the new proposed authority, projection and compatibility until isolated acceptance. Revalidate external review evidence by its own scope and expiry when activating.
