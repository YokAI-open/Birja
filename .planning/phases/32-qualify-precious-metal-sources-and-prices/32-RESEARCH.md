# Phase 32 — Qualify precious-metal sources and prices

- **Researched** — 2026-12-10
- **Domain** — Free source qualification and price eligibility for XAU, XAG and XPT
- **Confidence** — High for arithmetic, response shape and the repository pattern. Medium for the source shortlist. Source eligibility remains open.

<user_constraints>

## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01** — Qualify USD per troy ounce for gold (XAU), silver (XAG) and
  platinum (XPT) and prefer intraday prices with delay up to 15 minutes.
- **D-02** — A clearly identified daily reference is acceptable when suitable
  free intraday coverage is unavailable. Establish its own observation clock,
  publication schedule and age limit. An expired intraday price cannot satisfy
  the daily policy.
- **D-03** — Qualify free display, simulated execution, valuation and minimum
  durable receipt and encrypted-backup use for the exact feed and price basis.
  Preserve any attribution the chosen source requires.
- **D-04** — Use exact decimal price and cash arithmetic. Check the proposed
  `0.001` troy-ounce increment and affordability for all three metals before
  the trading phase. Added fees and spread are zero.
- **D-05** — The broader milestone trades in existing private portfolios and
  requires actual production readiness and trading verification for every metal.
  Phase 32 records evidence and eligibility rules for those later checks.

### Delegated decisions

- Select the strongest qualifying free source and documented price basis for
  each metal. Use a single batched feed where it meets the requirements.
- Specify the sampling cadence, request budget, permissible staleness and
  rejection cases that the evidence supports for the selected mode.

### Deferred ideas

Historical metal charts need separate qualification of data and retention.
Additional metals, other currencies, physical custody and leverage remain
outside v1.8.

</user_constraints>

<phase_requirements>

## Phase requirements

| ID | Outcome | Research support |
| --- | --- | --- |
| METAL-01 | A bounded real-source qualification verifies free data for all three metals, timing, price basis, quota, and the complete intended use and receipt lifecycle. | Candidate response receipts, documented usage matrix and sampling protocol below. |
| METAL-02 | The price policy reproduces USD per troy ounce, prefers qualified intraday data and permits a separately qualified daily observation when needed. | Explicit clock and mode rules, exact Decimal arithmetic and deterministic replay. |

[Approved requirements](../../REQUIREMENTS.md#prices-and-trading-availability)

</phase_requirements>

## Project Constraints (from AGENTS.md)

- Use GSD and preserve its state and evidence. Follow the shared rules in
  CLAUDE.md and keep publications, merges and deployments under their existing
  approval rules. Commit approved planning artifacts in the authorized scope.
- Use exact decimals, aware UTC and proportionate tests. Keep routine CI
  isolated and mock external HTTP. Separate real-source evidence from fixture
  results. Avoid unrelated dependencies and speculative service changes.
- Later interface work uses `frontend-design` per the current owner direction.
  Phase 32 covers headless qualification and does not require a UI contract.
  Defensive validation uses bounded benign refusal cases.

[Project instructions](../../../AGENTS.md) · [Shared rules](../../../CLAUDE.md) ·
[GSD adapter](../../../.codex/GSD-ADAPTER.md) · [Approved phase boundary](32-CONTEXT.md)

## Summary

Begin with Standard Bullion's first-party indicative dealer feed as the only
examined candidate with both sides and an apparently recent bundle time for
all three symbols in the new probe. Prove what that timestamp means for every
row before using it. Evaluate Standard Bullion's separately published recent
daily close if needed. The goldprice.dev free feed serves all three symbols,
but its documented delay, measured original source times and upstream rights
make an all-metals intraday pass unproven. Public reachability, a fresh
response timestamp and a saleable quote are separate evidence. [CITED:
standardbullion.com/market-data] [CITED: goldprice.dev/docs/endpoints/prices]
[Bounded observation below](#bounded-public-observation)

**Recommendation** — Implement a pure eligibility and replay contract, plus
a separate bounded qualification command. Prove each exact source, basis,
mode and symbol against measurements and documented purposes. Record a scoped
hold for an unresolved instrument instead of marking it qualified. Follow
Phase 28's source digest and independent replay pattern. Bind the historical
receipt to its recorded clock. [CITED: Phase 28 qualification]
[Phase 28 evidence](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Rationale |
| --- | --- | --- | --- |
| Review and public sample | Explicit offline/operator CLI | Source HTTPS service | Scopes bounded network use and creates a per-attempt receipt. |
| Normalize and qualify | Pure backend service | Local retained reviewed packet | Same logic checks sample, later collector observations and later rollout readiness. |
| Price and cash replay | Pure backend service and offline CLI | Permitted evidence file | Recompute without provider or DB access at a fixed clock. |
| Recurring collection, private orders and restore | Phases 33–35 | Existing scheduler and ledger | Phase 32 hands over a price contract, evidence and known gaps. |

[CITED: architecture map and Phase 32 roadmap]
[Architecture research](../../research/v1.8/ARCHITECTURE.md) ·
[Roadmap](../../ROADMAP.md#phase-32-qualify-precious-metal-sources-and-prices)

## Standard Stack

| Component | Available baseline | Phase 32 use |
| --- | --- | --- |
| Project Python | Locked range `>=3.14,<3.15`; uv-managed 3.14 exists on this host | `decimal`, `datetime`, `zoneinfo`, `json`, `hashlib`, `argparse` and `pathlib`. |
| Pydantic and HTTPX | Existing pins 2.14.1 and 0.28.1 | Strict retained input shape if following the existing evidence model and one bounded HTTPS collector. |
| Pytest and RESpx | Existing pins 9.1.1 and 0.23.1 | Fast pure tests and mocked HTTP transport. |
| Network namespace | Existing Phase 28 replay precedent; recheck `unshare --net` capability at execution | Independent offline rerun when available. An offline command with network use hard-refused in tests and run under a verified alternative egress-denied environment is equivalent. |

Use the existing lock and the scoped commands below. The bare system
`python3` measured here is 3.12.3, which is outside the backend's runtime
range. Use the existing locked project Python for imported application code.
The scratch checkout has no `backend/.venv` at research time. The existing
uv cache can be checked with `uv run --offline --locked`; report an actual
missing locked environment before preparing it under project rules. No new
package is needed. [CITED: backend pyproject, uv.lock and host inventory]
[Backend pins](../../../backend/pyproject.toml) · [Lockfile](../../../backend/uv.lock) ·
[Existing replay command](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#offline-replay-receipt)

## Source candidates and intended use

| Lane | Documented capabilities | Phase 32 decision evidence |
| --- | --- | --- |
| Standard Bullion live dealer | `/spot-prices.json` bundles indicative bid and ask in USD per troy ounce with a bundle `updated`; keyless shared IP limit is 120/min; initial histories use separately sampled observations. | The producer ties continuous updates to market hours and describes its wholesale feed. Establish that bundle time certifies all three rows, including a partially stalled source, through the documented contract or per-symbol source evidence. Correlated movements support ongoing delivery without proving the timestamp association. Keep linked attribution where required. [CITED: standardbullion.com/market-data] [CITED: standardbullion.com/gold-price-api] |
| Standard Bullion daily close | `/api/v1/market/history?metal=XAU&range=3m` returned `grain=daily`. Its API guide describes promotion of the last recorded capture of each day and inherited pre-capture daily/monthly history. | Consider current first-party captured closes only once the recent sample's provenance, effective publication time and exact retention scope are supportable. Calendar dates appear on weekends too. Determine whether those are fresh closes or carry-forward labels before advancing expiry. [CITED: standardbullion.com/gold-price-api] [Observed below](#bounded-public-observation) |
| goldprice.dev Free or keyless | Bundled `/v1/prices?include=sources` gives a decimal `price`, `computed_at`, `is_stale`, declared delay and the served source clocks. XPT uses an adjustment from futures. The keyless limit is shared 10/min and 100/hour per IP. | Grade by the verified market observation or conservative basis clock, publish the actual basis, and treat newer computed/transport clocks as separate. Its first-party terms allow certain app/own-record uses and require Free attribution. Section 6 reserves upstream rights, and the provider states it holds no exchange/dealer licenses. Determine whether the exact price basis and simulated-use/receipt scope fit those terms. [CITED: goldprice.dev/docs/endpoints/prices] [CITED: goldprice.dev/methodology] [CITED: goldprice.dev/terms] |
| Other daily reference | MetalAPI documents a free daily lane and direct `rates.USDXAU` plus its reciprocal, with the same symbol pattern for other metals. Its terms require an account and govern derived values and the licence ending. Public monthly series, an exchange fix and stale spot are materially different data. | Keep keyed, title- or scope-unclear sources as alternatives with explicit reason. A 30-request monthly lane cannot sustain 31 calendar-day polls plus retries. Check an applicable first-party data grant and actual schedule before selecting it. ICE documents separate licensing of the official LBMA benchmarks. [CITED: metalapi.com/docs] [CITED: metalapi.com/terms] [CITED: ice.com/iba/lbma-precious-metals] |

For each exact provider, endpoint, tier, basis and symbol, record separate
outcomes for programmatic collection, scoped display, indicative simulated
pricing, valuation, and the minimum durable receipt (including restricted
encrypted backup/restore and treatment after source retirement). Source facts
can support a restricted path via the primary published terms. An extra
provider sign-off is unnecessary when those terms cover that exact path. If
the terms are silent or reserve a relevant upstream right, document the
ambiguity, compare supported alternative or narrower uses, and leave the
affected execution scope unqualified unless the intended receipt can be
reproduced from permitted fields. Record source link, version/date or digest,
review time, attribution, and the policy's review/expiry behavior. Avoid a raw
feed archive or relay. [CITED: provider terms and Birja D-03]
[Standard Bullion terms](https://standardbullion.com/market-data#terms-of-use) ·
[goldprice.dev version 0.8.1](https://goldprice.dev/terms) ·
[MetalAPI terms](https://metalapi.com/terms) ·
[ICE licensing](https://www.ice.com/iba/lbma-precious-metals) ·
[Birja source-use precedent](../../../deploy/STOCK-DATA-ADMISSION.md)

## Bounded public observation

Five keyless HTTPS GETs from the research host on 2026-12-10 at 12:56:19–20 UTC
returned HTTP 200. This one observation confirms shape and candidate
differences. The probe used a five-second timeout, 64 KiB cap and no redirect,
proxy credentials or retry. It emitted only response metadata and times.
[VERIFIED: direct HTTPS observation] [Previous research](../../research/v1.8/STACK.md#bounded-public-observation)

| Response | Observed shape and timing | Bytes and body SHA-256 |
| --- | --- | --- |
| Standard Bullion current | XAU, XAG, XPT each had `bid` and `ask`; top-level `updated=12:56:09.640Z`, about 9.5 seconds old. No per-metal timestamp or stale flag in the rows. | 1247 · `e4e3b4fa90cfa6f9f82886e8fca13a6a1bde84587f70af93973da783cb54338c` |
| goldprice.dev current with source clocks | XAU, XAG, XPT all had `is_stale=false` and `computed_at=12:41:00.613476Z`, about 919 seconds old. Included source time was 12:40 UTC for XAU/XAG and 12:39 UTC for XPT, about 979 and 1,039 seconds old respectively. The declared delay was 15 minutes. | 15518 · `22bb28c35952f8bc5f92c32c9d32420a6002fe439bb69e611889e8e8f4ee4ca2` |
| Standard Bullion daily, XAG | `grain=daily`, 84 dates; recent rows ran December 3–9 inclusive. | 3894 · `60f8ae89709b812b00d78667e853c7fe67e85eb7b7e9792dd4bea8f33f3ee571` |
| Standard Bullion daily, XAU | Same date pattern and grain. | 4046 · `19c3575d29cd3314c40fd026a75e2687da6b1c141b61ef3168ce958b6c5d71a0` |
| Standard Bullion daily, XPT | Same date pattern and grain. December 5 and 6 were Saturday and Sunday. | 4055 · `5fd1da9755011878fbe6d7cc9fd0bf06744a36fad298da881a351f860523d088` |

Each daily row identifies a date at `00:00Z`, not a measured publication
time. The earlier gold-api.com HTTP 200 observations were over five hours
old. Treat this probe and the first probe as dated research, not recurring
coverage or deployment placement evidence. [VERIFIED: direct HTTPS observation]
[Standard Bullion live route](https://standardbullion.com/spot-prices.json) ·
[Historical endpoint documentation](https://standardbullion.com/market-data) ·
[Goldprice.dev served-source clocks](https://goldprice.dev/methodology#staleness-per-source)

## Implementation and evidence pattern

### Scope the measured run

Use a documented no-secret source catalog and a one-shot command with fixed
HTTPS routes, explicit candidate/lane, and one attempt per route in a round.
Start with Standard Bullion plus one useful alternative during at least two
in-session windows. Take two or three batched reads 60–180 seconds apart in
each window, so they exceed the documented 15-second Standard Bullion cache
and can show each metal's source advance. Choose separate trading windows
within a day when useful. Add samples around a documented close/reopen or
daily cutoff when the selected policy depends on it. Use a dated cutoff
example and narrow history evidence where that establishes the behavior.
Keep daily history probes conditional on needing a daily path. Suggested
campaign ceiling is 24 total price HTTPS attempts and at most 5 seconds and
64 KiB per response, no tight poll or implicit retry. Respect rate-limit
responses and leave untouched calls available for further corroboration.
Record UTC boundaries, date/window, per-route attempted/accepted counts,
confirmation of all three, measured age range, advancing upstream evidence,
and projected high-volume host cadence including retries and shared-IP
headroom. The ceiling is an implementation starting point, not a phase
duration or a provider SLA. Phase 35 must rerun the acceptance rule with
current actual-host inputs. [CITED: Standard Bullion and goldprice.dev limits]
[Provider capacity notes](../../research/v1.8/STACK.md#free-source-comparison)

### Validate the source time and mode

Normalize metal identity, explicit currency/unit and price kind once. Parse
numbers as finite, bounded `Decimal`, require `0 < bid <= ask` for a
two-sided quote and refuse mixed complete/incomplete shapes or mismatched
symbol/unit. Represent `observed_at` and `retrieved_at` separately and carry
provider `computed_at` or HTTP clock only as supporting metadata. Validate
`observed_at <= retrieved_at <= as_of` with aware UTC and a conservative
clock basis when a price mixes observations. Do not refresh a repeated
source observation on reread. The default intraday limit accepts ages from
zero through 900 seconds inclusive, subject to a stricter qualified source
limit. Judge the measured effective age before preferring a
candidate. A provider-advertised 15-minute delay is a source characteristic,
not an age reset or a reason to double-count a known delay. A batch clock
requires positive row-level coverage evidence under the provider contract.
[CITED: D-01/D-02 and provider clock documentation]
[Price response fields](https://goldprice.dev/docs/endpoints/prices) ·
[Standard Bullion freshness](https://standardbullion.com/gold-price-api)

For daily eligibility require the immutable price date/period and price
kind from a qualified daily endpoint. Establish the publication zone, next
expected publication, a bounded grace interval and a hard age cap from
real evidence. Keep their precision explicit when the source provides a
date but no reliable exact time. A nonpublishing day can retain the final
previous eligible mark where the policy supports it. A carry-forward or
missing expected observation cannot reset expiry. A stale intraday quote
remains its original mode. Recompute at explicit accepted and refused
clocks, including expiry equality and a date gap appropriate to the
qualified schedule. [CITED: D-02 and Phase 28 cadence precedent]
[Cadence precedent](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#cadence-and-expiration)

### Compute reproducible affordability and summarize the result

Prefer positive direct USD/toz. If a reviewed source uses grams, multiply
USD/gram by `Decimal("31.1034768")` within an explicit local precision;
inverse quotations invert prices and swap side order. Keep the price
precision that leaves the receipt reproducible under the future storage
contract. For proposed `Decimal("0.001")` troy ounces calculate both buy
and sell amounts from the correct price. Use ask and bid respectively for
the two-sided lane and the same reference for each side for a qualified
single reference. Apply existing `q2` once to the computed cash amount,
check that it is positive and the minimum purchase fits the existing
USD 10,000 starting cash, and compare with an independent Decimal
expression. Test zero-cent rejection with a fixture and choose a different
increment only if measured affordability demands it. [CITED: D-04 and repo
arithmetic] [NIST Handbook 44](https://nvlpubs.nist.gov/nistpubs/hb/2026/NIST.HB.44-2026.pdf#page=541) ·
[Repo stock side and cash rounding](../../../backend/app/services/stock_trade_math.py) ·
[Shared cash precision](../../../backend/app/services/trade_math.py) ·
[Starting cash](../../../backend/app/services/accounts.py)

### Concrete artifacts and commands

Follow the Phase 28 split with a small `backend/app/services/metal_qualification.py`
pure qualification contract, `backend/app/tasks/metal_qualification.py`
for `collect` and `replay`, and `backend/tests/test_metal_qualification.py`
for synthetic inputs and mocked transport. Keep the rules in the pure service.
The collector receives the exact approved candidate and window, fetches only
allowed requests and writes a limited local result without provider payloads
or credentials. The reusable offline packet represents the scope and minimum
allowed normalized values and UTC source and retrieval times. Clearly mark
synthetic fixtures and use them only for offline behavior when retention is
unresolved. Their results cannot qualify a live source. Keep raw response
bodies transient, and record a versioned compact input and output
hash, per-attempt source URI/checked UTC/status/byte count/content digest,
selected basis, reviewed permissions and the applicable clock rules. Useful
deliverables are `32-QUALIFICATION.md` and `32-QUALIFICATION-INPUTS.json` with
the all-three acceptance/refusal results and handoff, rather than a runtime
toggle. If one metal remains unresolved, report its result and the exact
missing evidence. [CITED: Phase 28 collector, replay and checks]
[Existing task](../../../backend/app/tasks/bond_qualification.py) ·
[Existing focused tests](../../../backend/tests/test_bond_qualification.py)

Suggested command forms to implement and lock in the plans, from `backend/`:

```bash
uv run --offline --locked pytest tests/test_metal_qualification.py -q
uv run --offline --locked python -m app.tasks.metal_qualification replay \
  --input <permitted-packet> --as-of <recorded-UTC-time>
```

Run the same offline packet twice at its declared clock and `cmp` the complete
results. Hash the exact inputs and compare required monetary outcomes against
an independently computed expression. CI tests never need live endpoints.
[CITED: Phase 28 offline replay receipt and CLAUDE.md]
[Existing replay command](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#offline-replay-receipt)

## Don't Hand-Roll

| Problem | Reuse |
| --- | --- |
| Currency cents and range boundaries | `Decimal`, existing `q2`, documented post-lock convention when consumed in Phase 33. |
| HTTP transport and data integrity | Existing HTTPX, standard TLS verification, `hashlib` and locked test stack. |
| Offer periods and missing daily publication | `zoneinfo` and a documented supplier schedule, including its qualified calendar; no invented general metals calendar. |
| Reserve-budget semantics, grants and replay | Adapt the shape and independent checks of Phase 28 narrowly; no live background runner, ledger or recovery changes in Phase 32. |

[CITED: repo implementation and milestone research]
[Phase 28 service](../../../backend/app/services/bond_qualification.py) ·
[Phase 28 collector](../../../backend/app/tasks/bond_qualification.py) ·
[Source pitfalls](../../research/v1.8/PITFALLS.md)

## Validation Architecture

| Delivery task | Requirement | Fast automated check | Actual evidence |
| --- | --- | --- | --- |
| Strict response parsing, unit and side arithmetic | METAL-02 | `uv run --offline --locked pytest tests/test_metal_qualification.py -q` with three symbols, crossed/invalid prices, direct/inverse inputs, wrong units, quantity, zero-cent and half-even ties. | Independently reproduce minimum affordable simulated cash for each of the three. |
| Timestamp, source-mode and receipt admission | METAL-01/02 | Same isolated suite with required uses and source identity, unavailable/mismatched evidence, delayed/stale/unadvancing/future/ambiguous clocks, expiry equality, daily publication and a carried date. | Record what the selected source's clocks and limits support, including its dated examples and minimum durable receipt fields. |
| Bounded transport and retained evidence | METAL-01 | Same isolated suite with mocked temporary failure, provider limiting, disallowed redirect, oversize response, byte/hash checks, and exact three-symbol completeness. | Explicit bounded measurement campaign and linked reviewed terms with per-symbol decision. |
| Offline reproducibility | METAL-02 | Two complete replays at the same `as_of`, exact output comparison, known expired clock and independent recomputation. | Git-safe compact packet and verifiable qualification report with explicit blocked outcomes where evidence is missing. |

Add the isolated test module as part of the pure qualification work. No
database fixture is necessary for the new pure routines and mock transport.
Check the focused suite per task. Before phase completion, confirm reports
distinguish the bounded research host evidence and future serving acceptance.
[CITED: Phase 28 focused tests, approval and recovery precedent]
[Validation predecessor](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)

## Security Domain

| Control area | Applicable phase control |
| --- | --- |
| Input validation | Accept known HTTPS origins/paths and bounded JSON, typed timestamps and positive supported prices. Define expected content type and process Decimal values directly. |
| External communication | Use keyless GETs, standard TLS, time and size limits and verified provider limits. Decline arbitrary redirect destinations and retain stable failure reasons. |
| Provenance and durable records | Link reviewed intended-use evidence, hash exact compact bytes and retain only allowed observations. Use existing encrypted recovery later for permitted receipt fields. |
| App auth, sessions, ledger and migration | Unaffected by Phase 32's offline work. Shared auth and protected delivery checks apply to later phases. |

[CITED: repo security rules and Phase 28 precedent]
[Shared rules](../../../CLAUDE.md) · [Phase 28 task](../../../backend/app/tasks/bond_qualification.py)

## Open qualification questions

1. Can Standard Bullion's shared timestamp be shown to attest to each row
   and what source event bounds it? A fresh timestamp or changed values in
   two samples cannot establish the contractual scope by themselves.
2. Which current daily rows are final own-capture prices, and when exactly
   do they become available? Are weekend rows carried forward? Record a
   cutoff observation and policy boundary before accepting that lane.
3. Do the candidate's published terms cover the exact indicative simulated
   use and minimal receipt across private retention and encrypted recovery?
   For goldprice.dev especially, distinguish its app grant from its upstream
   reservation and the futures-derived XPT basis.

These are execution evidence questions, independent of evidence for the
prototype response shape. Preserve per-symbol uncertainty and avoid a
positive qualification on a failed or incomplete lane.

## Primary sources

- [Standard Bullion market data](https://standardbullion.com/market-data) and [API guide](https://standardbullion.com/gold-price-api)
- [goldprice.dev spot response](https://goldprice.dev/docs/endpoints/prices), [methodology](https://goldprice.dev/methodology) and [terms](https://goldprice.dev/terms)
- [MetalAPI documentation](https://metalapi.com/docs) and [terms](https://metalapi.com/terms)
- [ICE precious-metal benchmarks](https://www.ice.com/iba/lbma-precious-metals) and [NIST Handbook 44 units](https://nvlpubs.nist.gov/nistpubs/hb/2026/NIST.HB.44-2026.pdf#page=541)
- [Exact prior Birja qualification and replay](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)
