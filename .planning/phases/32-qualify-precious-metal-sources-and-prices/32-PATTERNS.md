# Phase 32 — Price qualification pattern map

- **Mapped** — 2026-12-10
- **Requirements** — METAL-01 and METAL-02
- **Coverage** — Five outputs have close Phase 28 analogs. The metal-specific
  observation and daily publication rules come from this phase's research.

## File classification

| Target | Role | Data flow | Closest analog |
| --- | --- | --- | --- |
| `backend/app/services/metal_qualification.py` | Pure service | Evidence transformation | `backend/app/services/bond_qualification.py` |
| `backend/app/tasks/metal_qualification.py` | Standalone command | Bounded HTTPS reads and offline file replay | `backend/app/tasks/bond_qualification.py` |
| `backend/tests/test_metal_qualification.py` | Focused tests | Fixed-clock calculation, process output and mocked transport | `backend/tests/test_bond_qualification.py` |
| `32-QUALIFICATION-INPUTS.json` | Versioned evidence | Bounded read and deterministic replay | `28-QUALIFICATION-INPUTS.json` |
| `32-QUALIFICATION.md` | Evidence report | Source receipts, decisions and reproducibility | `28-QUALIFICATION.md` |

## Pure qualification service

`backend/app/services/bond_qualification.py:35-49,91-125,474-489,546-604`
shows strict evidence models, separate reviewed source and version, an explicit
`as_of`, and a reasoned result. The qualification validates source identity,
scope and observation clocks before price arithmetic and caps the result by
both source and review expiry. Bind the exact metal, candidate endpoint and
tier, price basis and each allowed use to the evidence passed into the pure
rule. Keep the upstream observation and local acquisition clocks separate.

```python
use_review = _validate_source_use(observation, as_of)
valuation_date = as_of.astimezone(_NEW_YORK).date()
source_expiry = _source_expiry(observation, policy, valuation_date)
if as_of >= source_expiry:
    raise BondRefused("observation_expired")
```

`backend/app/services/bond_qualification.py:492-543` bounds daily or monthly
eligibility by both the documented release calendar and the absolute age cap.
Apply the structure with the qualified metal feed's publication zone, cadence,
date and stale rules. Model daily evidence explicitly and carry the original
date across nonpublishing days. METAL-02's intraday policy keys off the
original market observation and never extends eligibility from a reread.
[Pure qualification](../../../backend/app/services/bond_qualification.py#L474) ·
[Phase 32 timing research](32-RESEARCH.md#validate-the-source-time-and-mode)

`backend/app/services/stock_trade_math.py:76-95` selects buy ask and sell bid,
then computes `raw_notional = quantity * exec_price` in a bounded Decimal
context. Use the existing `q2` from `backend/app/services/trade_math.py:31-47`
once for final cash. Take `STARTING_CASH` from `backend/app/services/accounts.py:10`
for the affordability check. Keep metal price basis and unit explicit. Adapt
the proposed `0.001` toz check and test zero-cent outcomes for both sides.
Stock's integer quantity rule is specific to its own instrument class.
[Side selection](../../../backend/app/services/stock_trade_math.py#L76) ·
[Cash rounding](../../../backend/app/services/trade_math.py#L46) ·
[Starting cash](../../../backend/app/services/accounts.py#L10)

## Standalone command and evidence

`backend/app/tasks/bond_qualification.py:32-74,160-172,224-270,273-330`
provides a typed allowlist of public endpoints, scope checks, and bounded
streaming. Verify documentary permission before collection where the intended
use requires it. Use the approved metal campaign's per-attempt timeout, byte
cap and total attempt budget. Give each route one attempt per round and
retain only permitted normalized fields plus source metadata. Phase 28
stores raw bodies for its reviewed sources. Phase 32 should use transient body
bytes and record the SHA-256, byte count, source URI, checked UTC and result.

```python
client.cookies.clear()
async with (
    asyncio.timeout(_REQUEST_TIMEOUT),
    client.stream("GET", source.url, params=parameters) as response,
):
    status = response.status_code
```

Keep the client's `trust_env=False`, `follow_redirects=False`, standard TLS
verification, identity encoding and no credential headers. The stream check
in `backend/app/tasks/bond_qualification.py:239-266` applies the size cap
both before and during the read. Provider quote numbers can be parsed as
`Decimal` at ingestion. The separate replay packet should only admit decimal
strings for monetary fields and reject duplicate keys and nonfinite numbers.
[Collector](../../../backend/app/tasks/bond_qualification.py#L224) ·
[Phase 32 campaign](32-RESEARCH.md#scope-the-measured-run)

`backend/app/tasks/bond_qualification.py:105-156,333-355` bounds local input,
requires a matching explicit clock, hashes exact packet bytes, serializes
sorted JSON, and returns a stable completion status. Require one outcome
for each of XAU, XAG and XPT. Check exact cardinality and uniqueness as well
as membership. Replay performs no network reads, rejects an unsupported or
expired observation with a reason, and reproduces quote basis and cash from
allowed input facts. Use two executions with the same fixed clock, `cmp`
their outputs and record exact hashes alongside independent cash arithmetic.
[Replay and exact digest](../../../backend/app/tasks/bond_qualification.py#L124) ·
[Phase 28 input](../28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json) ·
[Phase 28 replay receipt](../28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#offline-replay-receipt)

## Focused validation

`backend/tests/test_bond_qualification.py:342-366,442-480,528-605` gives
focused patterns for disabling network clients during replay, checking
determinism and exact hashes, exercising transport with `respx`, asserting
credentials are absent and proving that expiry equality refuses a reread.
Adapt them for three-symbol completeness, metal-specific unit and side rules,
independent daily evidence, and price and receipt eligibility. Keep live
source sampling separate from tests. The campaign report records exact
observations and explicitly blocked per-metal results where warranted.
[Replay test](../../../backend/tests/test_bond_qualification.py#L342) ·
[Transport test](../../../backend/tests/test_bond_qualification.py#L459) ·
[Freshness test](../../../backend/tests/test_bond_qualification.py#L557)

From `backend/`, run `uv run --offline --locked pytest tests/test_metal_qualification.py -q`
after preparing the locked environment and the repository's isolated test
PostgreSQL and Redis. The new tests need no feature-specific datastore
fixtures. The shared `conftest.py` still provisions the test migration owner
and cleans test Redis automatically. The CLI replay has no such datastore
dependency. [PostgreSQL fixture](../../../backend/tests/conftest.py#L67) ·
[Redis fixture](../../../backend/tests/conftest.py#L165)

## No direct analog

No existing parser or freshness authority handles these metals feeds. The
bond calendar, metal provider clock semantics and rights review remain
separate inputs. The documented phase-specific response shapes and sampled
publication behavior determine those rules.
[Source candidates](32-RESEARCH.md#source-candidates-and-intended-use) ·
[Measured responses](32-RESEARCH.md#bounded-public-observation)
