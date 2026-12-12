# Phase 34 — Pattern map

Mapped 2026-12-10 against baseline `d1f2f697`. Suggested names identify
new files. The cited files implement established behavior or provide the
closest local precedent. [Phase 34 research](34-RESEARCH.md)

## File classification

| Target | Role and flow | Closest analog |
| --- | --- | --- |
| `backend/alembic/versions/0033_portfolio_daily_metals.py` | Migration, file I/O | Checked companion SQL and safe downgrade in `0032_metal_trading.py` |
| `backend/alembic/sql/0033_portfolio_daily_metals.sql` | Migration, relational storage | Daily parent and root guard in `0028_portfolio_daily_values.sql`, typed accounting FKs in `0032_metal_trading.sql` |
| `backend/app/models/portfolio_daily_value.py` | Model, persistence | `PortfolioDailyValue` composite owner identity and `MetalObservation` exact same-coin association |
| `backend/app/db/portfolio_bootstrap.py`, `schema_contract.py` | Configuration and admission | Measured `0032` catalogue/ACL preflight and finite consumer sets |
| `backend/app/db/portfolio_migrate.py`, `dev_bootstrap.py`, `metal_bootstrap.py` | Migration and initialization | Checked file manifest, exact dev inventory, explicit migrator enrollment |
| `deploy/db/bootstrap-roles.sql` | Configuration, role lifecycle | `0032` exact predecessor and target ACL admission before role reconciliation |
| `backend/app/services/portfolio.py`, `portfolio_math.py` | Service, owned snapshot and transform | Current two-statement valuation and Decimal group totals |
| `backend/app/services/metal_markets.py`, `backend/app/schemas/portfolio.py` | Market evidence and wire | Latest published observation query, actual review scope, typed bond/metal holding shapes |
| `backend/app/services/portfolio_daily_values.py`, `backend/app/tasks/portfolio_daily_values.py` | Service and job, scheduled append | Existing 22:00 UTC append and private 30-day reader |
| `backend/app/schemas/portfolio_daily_values.py`, `backend/app/api/v2/portfolios.py` | Wire and route, owned read | Validated aggregate daily point and existing private value-history route |
| `backend/app/services/event_history.py`, `backend/app/schemas/event_history.py`, `backend/app/api/v2/history.py` | Service, wire and route, keyset read | Tagged bond fill through owned union, gated cursor versions and final fence |
| `backend/tests/test_metal_valuation.py`, `test_metal_daily_portfolio.py` | Test, money and concurrency | Existing metal incomplete portfolio, daily schema and daily capture fixtures |
| `backend/tests/test_metal_event_history.py` | Test, scoped request-response | Same-time mixed bond seek and old cursor wire fixtures |
| `backend/tests/test_portfolio_closure_races.py`, `test_metal_trading.py` | Test, parallel ledger actions | Closure-first and fill-first stock/crypto races, exact scoped metal fills |
| `frontend/src/api/portfolio.ts`, `portfolioValueHistory.ts` | Client utility, strict wire parsing | Existing class-dependent shapes, BigInt arithmetic, clock and completeness checks |
| `frontend/src/components/PortfolioHoldings.tsx`, `frontend/src/pages/PortfolioPage.tsx` | Components, owned views | Existing Metals filter and unpriced rows, bond marks and conditional allocation bars |
| `frontend/src/api/history.ts`, `eventHistory.ts`, `frontend/src/hooks/useEventHistory.ts` | Client and hook, owned paginated read | Canonical cursor decoder, typed bond event and scoped infinite query |
| `frontend/src/pages/HistoryPage.tsx`, `frontend/src/components/HistoryEventDetails.tsx` | Components, presentation | Existing asset/activity selectors, tagged descriptions and signed cash |
| `deploy/tests/test-dev-bootstrap.py`, `test-portfolio-validation-contracts.py` | Test, exact successor bootstrap | Explicit selectable `0031` and `0032` disposable demonstrations |
| `deploy/tests/run-stock-browser.py`, `test-portfolio-browser-contracts.py`, `dividend-execution-fixture.py` | Test, compiled integration | Existing required default runner, actual revision and authority assertions |
| `frontend/e2e/metal-price-fixture.py`, `stock-trade-fixture.py`, `metal-trades.spec.ts` | Test, synthetic fixture and browser journey | Qualified mark and fill workflow on real restricted database and compiled UI |

## Pattern assignments

### Daily child data, append and compatibility

Keep the parent uniqueness and foreign key from the existing migration.
Its checked capture window and shared root lock establish the transaction
scope for the child records.
[Parent schema and root trigger](../../../backend/alembic/sql/0028_portfolio_daily_values.sql#L1-L53)

```sql
CONSTRAINT uq_portfolio_daily_values_portfolio_day UNIQUE (portfolio_id,utc_day),
CONSTRAINT fk_portfolio_daily_values_owner FOREIGN KEY (portfolio_id,user_id)
 REFERENCES public.accounts (id,user_id) ON DELETE RESTRICT
```

Use the immutable `(id, coin_id)` observation key for priced child evidence
and a unique child `(daily_value_id, coin_id)` identity. A typed child with
null mark/value when the holding is unavailable preserves exact numeric and
foreign-key validation. Assert the configured three coin identities and
coherent nullability before admitting append. The existing bond routine
provides a precedent for granting only a narrow scheduler invocation. The
daily root routine provides the tighter `pg_catalog,pg_temp` search path
with qualified relations. Keep the existing root trigger active.
[Metal models](../../../backend/app/models/metal.py#L65-L101) · [Bond write function and revoke](../../../backend/alembic/sql/0031_bond_payments.sql#L265-L365)

Preserve the old aggregate path for the explicitly admitted earlier schema.
In `0033`, make the parent winner and its child inserts one guarded append and
remove the scheduler's alternate direct insert rights. Check the returned
parent identity before writing children. A duplicate day leaves its original
parent and children intact. A child validation failure rolls back the whole
append. Keep historical parents unchanged and reject a downgrade that would
discard captured detail.
[Existing insert and clock checks](../../../backend/app/services/portfolio_daily_values.py#L30-L77) · [Current grants](../../../backend/app/db/portfolio_bootstrap.py#L797-L810)

```python
.on_conflict_do_nothing(index_elements=["portfolio_id", "utc_day"])
.returning(PortfolioDailyValue.portfolio_id)
```

Use the checked Alembic companion manifest and measured preflight rather than
substituting a public schema lookup for role admission. Pin both new migration
files. Extend the finite migrations, table/function inventory, end-role
catalogue and allowed incoming ACL in both Python and canonical SQL. Preserve
the distinct `0032` catalogue, grants and source fingerprints as an explicit
predecessor when moving `CURRENT_PORTFOLIO_REVISION`. Retain `0032` where the
capability already existed (portfolio, daily, bond, bond payment, metal, stock
launch). Introduce the `0033` child capability separately. The verified dev
Python and canonical SQL stages need fresh and populated successor tests.
[Checked migration](../../../backend/alembic/versions/0032_metal_trading.py#L15-L48) · [Manifest and migrator](../../../backend/app/db/portfolio_migrate.py#L28-L55) · [Current preflight](../../../backend/app/db/portfolio_bootstrap.py#L709-L727) · [Consumer and ACL checks](../../../backend/app/db/schema_contract.py#L32-L108) · [Dev inventory and grants](../../../backend/app/db/dev_bootstrap.py#L136-L245) · [Canonical SQL role guard](../../../deploy/db/bootstrap-roles.sql#L315-L349)

Metal enrollment has independent literal `0032` checks on the measured
migrator connection and in the enrolled wrapper. Carry both forward as a
finite `0032` and `0033` contract. Adjust current-head dev/bootstrap and
disposable browser fixture pins while preserving true predecessor tests.
The legacy encrypted recovery proof binds its original source. Leave that
hosted ops profile to the Phase 35 successor release campaign and carry the
new daily rows across its required upgrade proof.
[Enrollment guard](../../../backend/app/db/metal_bootstrap.py#L86-L96) · [Enrolled wrapper](../../../backend/app/db/metal_bootstrap.py#L243-L269) · [Browser role and revision](../../../deploy/tests/run-stock-browser.py#L405-L439) · [Dev scenario selector](../../../deploy/tests/test-dev-bootstrap.py#L82) · [Frozen source predecessor evidence](../33-trade-precious-metals-in-existing-portfolios/33-07-SUMMARY.md)

### Portfolio snapshot, mark eligibility and money

The valuation core takes one bounded owned-root statement with positive
holdings and exact book amounts, then a later authority/membership check.
Extend the financial query with the original published metal observation
and review for owned coin IDs. Use the existing second statement to verify
the current review and active root against those facts. The final time is
read after both awaits. A newer observation can feed the next statement.
Substituting it into the earlier quantity/cash snapshot would mix times.
[Owned root and captured projection](../../../backend/app/services/portfolio.py#L153-L217) · [Final recheck](../../../backend/app/services/portfolio.py#L291-L376)

```python
current_roots = root_query.order_by(Account.id).limit(11)
if not daily_root_locked:
    current_roots = current_roots.with_for_update(read=True, of=Account)
```

The existing metal market query provides the bounded lateral selection of
the latest available immutable observation at `published_at <= as_of`. Its
display logic can retain a dated expired mark. For valuation, independently
prove the captured review and the current per-symbol display/valuation scope,
withdrawal status and both exclusive deadlines. The captured licensed price
is the daily close with its original UTC date and exact credit. A stale but
displayable price cannot feed current calculations. The stock valuation
path supplies a local pattern for separately checking current and durable
use, without importing stock freshness or quote semantics into metals.
[Metal market mark and review selection](../../../backend/app/services/metal_markets.py#L37-L123) · [Stock durable scope precedent](../../../backend/app/services/stock_valuation.py#L70-L94) · [Qualified valuation and retention](../32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION.md#L19-L33)

Extend the existing positive-unpriced metal branch only on the new finite
capability. Use the existing `Decimal` aggregation, missing-mark counts,
known value and incomplete-denominator behavior. Add a Metals class total
and allocation without folding it into another asset or rounding raw inputs
twice. The `PositionValue.cost_basis` output is rounded for display. Carry
the original `Holding.cost_basis` separately for typed daily details. A
known holding can retain its individual gain when another holding lacks a
price even though the portfolio-wide gain and allocations remain null.
[Unpriced metal projection](../../../backend/app/services/portfolio.py#L607-L665) · [Valuation and rounding](../../../backend/app/services/portfolio_math.py#L79-L190) · [Backend wire](../../../backend/app/schemas/portfolio.py#L48)

### Daily capture, closure and read authority

`load_daily_portfolio_snapshot` already takes the scheduled account root
share lock before reading any finances. Closure and metal settlement lock
the same account before changing ownership or cash. Keep that ordering. For
the append authority fence, use account before canonical metal-symbol locks,
then verify current authority and clock again without rereading holdings.
Collector and source review take symbol locks without waiting on accounts.
[Root hold](../../../backend/app/services/portfolio.py#L125-L150) · [Capture concurrency precedent](../../../backend/tests/test_portfolio_daily_capture.py#L473) · [Closure and lock](../../../backend/alembic/sql/0023_portfolio_closure.sql#L50-L60) · [Metal order lock direction](../../../backend/app/services/metal_trading.py#L309-L328)

Keep the existing per-book transaction in the bounded daily worker. The
read keeps the 30-day owned root/parent join and final owner fence. Add
typed children only through those scoped parents. Old points retain their
aggregate-only shape. Captured derived facts remain frozen on later expiry,
with no fresh exposure of a raw market history. On closure the read routes
still refuse the former target and leave retained facts available to their
existing administrative/recovery scope. Verify both commit orders for daily
capture versus closure and metal confirmation versus closure, plus unchanged
sibling amounts, positions and history.
[Worker transaction and fairness](../../../backend/app/tasks/portfolio_daily_values.py#L47-L103) · [Owned daily projection](../../../backend/app/services/portfolio_daily_values.py#L80-L136) · [Final root fence](../../../backend/app/services/portfolios.py#L55-L81) · [Closure proof and replay](../../../backend/app/services/portfolio_closure.py#L82-L146) · [Fill-first and close-first test analogs](../../../backend/tests/test_portfolio_closure_races.py#L355)

### Metal fills in the existing mixed History stream

Copy the bond event source and hydration pattern. Independently scope each
candidate and hydrated row to owner, portfolio and matching immutable facts.
Use the matching coin and retained fill, including original execution time
and signed cash, with an old observation join only when showing retained
price/date credit. Restrict the existing legacy rank-4 selector to crypto
and stock before admitting the `metal` asset filter. Otherwise the generic
single-asset path would also select a metal into the old typed lane. Keep
the existing trade-only `/history` wire and route scoped to crypto/stock.
[Bond source and hydration](../../../backend/app/services/event_history.py#L240-L330) · [Legacy candidate filter](../../../backend/app/services/event_history.py#L412-L431) · [Trade-only History](../../../backend/app/services/history.py#L135-L157) · [Private mixed route](../../../backend/app/api/v2/history.py#L54-L85)

Add the metal source before the tuple seek and `limit + 1`. Rank 8 takes
version 6. Preserve exact v3/v4/v5 encoding for ranks 1–7 and their original
filter binding. A metal-only page accepts only rank 8 and applies Buy/Sell
before lookahead. Scope the boundary to the exact active portfolio and filter,
verify tie continuation across ranks, raise on missing projection and keep the
final owner check before response. Mirror rank and version admission in the
frontend cursor parser, not only in the event parser.
[Cursor guards](../../../backend/app/services/event_history.py#L67-L191) · [Seek and ordering](../../../backend/app/services/event_history.py#L442-L480) · [Hydration finish](../../../backend/app/services/event_history.py#L687-L701) · [Previous cursor tests](../../../backend/tests/test_event_history_cursor.py#L53) · [Mixed owned bond fixture](../../../backend/tests/test_bond_event_history.py#L27)

```python
stmt = stmt.order_by(
    sources.c.recorded_at.desc(), sources.c.kind_rank.desc(), sources.c.source_id.desc()
).limit(limit + 1)
```

### Existing private Portfolio and History UI

- Extend the existing class-specific exact Parsers with the new additive
  shapes while accepting the prior shapes as before. Use the validated Phase
  33 symbols, numeric text, UTC date and approved source credit for present
  marks. Continue using existing BigInt totals and allocation invariants.
  The chart retains `utc_day`, `captured_at`, `total_value` and `valuation_complete`
  behavior. Add typed daily metal details to its private parser without
  introducing a separate chart request or projecting today onto old points.
  [Holdings and totals parser](../../../frontend/src/api/portfolio.ts#L249-L515) · [Metal parser and formatters](../../../frontend/src/api/metals.ts#L91-L145) · [Daily parser](../../../frontend/src/api/portfolioValueHistory.ts#L41-L99) · [Existing sparkline](../../../frontend/src/components/PortfolioValueSparkline.tsx)
- Reuse the existing Metals filter, holding cards, quantity/accent layout,
  known-value treatment and portfolio selector. Add the Metals bar and
  linked credit only when warranted by the approved state. Use the owned
  metal route helper when the trade action is available. One concrete
  missing-price reason keeps the incomplete row useful.
  [Holdings cards](../../../frontend/src/components/PortfolioHoldings.tsx#L276-L458) · [Portfolio incomplete state](../../../frontend/src/pages/PortfolioPage.tsx#L156) · [Owned metal route helper](../../../frontend/src/api/metals.ts#L218-L225) · [Phase 34 UI contract](34-UI-SPEC.md)
- Extend canonical cursor decoding, exact event discriminators and the
  existing History action/asset controls; the stable target-keyed infinite
  query already aborts and rejects prior owner/filter responses. Use the
  current time, signed cash and disclosure patterns for metal fills.
  [Cursor and filter definitions](../../../frontend/src/api/history.ts#L16) · [Mixed event parsing](../../../frontend/src/api/eventHistory.ts#L309-L467) · [Query scope and abort](../../../frontend/src/hooks/useEventHistory.ts#L40-L98) · [History controls](../../../frontend/src/pages/HistoryPage.tsx#L30) · [Existing row details](../../../frontend/src/components/HistoryEventDetails.tsx#L13-L69)

## Shared verification patterns

- The existing test database helpers exercise real PostgreSQL grants, exact
  current/predecessor migration lanes, mixed History pagination and both
  closure commit orders. Retain the Phase 33 synthetic fixture and source
  qualification. Use default compiled Metals, mixed History and strategy
  deletion selectors. Exercise keyboard and native Chromium 200% zoom with
  the existing owned fixture. Reuse measured results for unchanged surfaces
  and preserve the required CI jobs and thresholds.
  [Daily schema fixtures](../../../backend/tests/test_portfolio_daily_schema.py#L109) · [Browser selector](../../../deploy/tests/run-stock-browser.py#L42-L54) · [Compiled metal journey](../../../frontend/e2e/metal-trades.spec.ts) · [Phase 33 evidence](../33-trade-precious-metals-in-existing-portfolios/33-CANDIDATE.md)
- Capture independent Decimal amounts from the same authorized mark and
  actual owned ledger. Recompute known value and all applicable allocations
  from raw exact values with half-even only at the eventual accounting
  boundary. Supply backend exact and frontend read fixtures for complete,
  partial, old aggregate-only and closed states.
  [Math implementation](../../../backend/app/services/portfolio_math.py#L79-L190) · [Phase 34 arithmetic and coverage](34-VALIDATION.md)

## No direct analog

| Target | Gap |
| --- | --- |
| Typed daily metal child plus atomic parent/child append | Daily capture has an aggregate parent and conflict handling. Bond posting offers a guarded immutable multi-row precedent. The new child relationship and single daily append contract require the Phase 34 design and explicit grant tests. |
| History metal fill rank 8 / v6 | Existing typed fills cover assets through rank 7. Extend the exact local pattern with the new kind and preserve old cursor bytes and valid seeks. |
| Metal valuation-purpose policy | The qualified Phase 33 market/receipt path and stock durable valuation provide partial analogs. The Phase 34 Price/Portfolio decision governs fresh valuation scope and retention. |
