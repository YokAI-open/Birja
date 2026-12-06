# Phase 28 — Qualify bond sources and prices

**Mapped on** — 2026-12-06

The paths below are candidates for the planner. The phase needs a pure
decision and price calculation, a standalone command, targeted tests and
qualification evidence.

## File classification

| Candidate file | Role | Data flow | Closest analog |
|---|---|---|---|
| `backend/app/services/bond_qualification.py` | Service | Typed input → decision and price | `stock_admission.py` for evidence, `stock_trade_math.py` for money |
| `backend/app/tasks/bond_qualification.py` | Utility | Bounded public reads or local replay → receipt | `stock_catalog_inventory.py` for separate modes and bounded I/O |
| `backend/tests/test_bond_qualification.py` | Test | Fixed inputs and HTTP responses → assertions | `test_stock_quote_rules.py` and `test_stock_catalog_inventory.py` |
| Phase 28 dated qualification report and normalized inputs | Evidence | Terms and source observations → independent reproduction | Use the phase research for the bond-specific contents |

## Pattern assignments

### Pure terms, price and freshness

**Evidence contract** — `backend/app/services/stock_admission.py:115-142,203-249`.
Use an immutable value, an explicit calculation clock, bounded reviewed
evidence and reasons a decision can refuse. The current stock input shows
the four rights separately. Keep the Treasury and corporate evidence rules
independent of stock feed, account, deployment and calendar defaults.

```python
@dataclass(frozen=True)
class AdmissionDecision:
    allowed: bool
    reason: str
    generation: int | None = None
    valid_until: datetime | None = None
    attribution: str = ""
```

In `evaluate_admission`, the interval is explicit and end exclusive:

```python
cast(datetime, evidence.reviewed_at) <= now
and cast(datetime, evidence.valid_from) <= now < cast(datetime, evidence.valid_until)
```

Apply the pattern with distinct review, retrieval and observation dates.
The daily Treasury calendar and the monthly Treasury HQM calendar each
need their own eligibility and expiry decisions. Validate the bound source
and terms revision before pricing.

**Money precision** — `backend/app/services/stock_trade_math.py:7-15,43-50,76-95`.
Reuse the common cent quantum `Q2` from
`backend/app/services/trade_math.py:31-32`. Reject non-finite numerics
before arithmetic. Use a fixed local context for cash flows and retain
full intermediate precision. The established cents boundary is:

```python
with localcontext() as ctx:
    ctx.prec = 64
    # Exact calculation omitted.
    notional = raw_notional.quantize(Q2, rounding=ROUND_HALF_EVEN)
```

For bonds, calculate the actual minimum cash from the dirty price per
`Decimal("100")` and the minimum face lot. The existing `$10,000.00` starting
amount is also recorded as `STARTING_CASH` in
`backend/app/services/accounts.py:10`. Keep accrued interest, clean price
and projected payments distinct. The Treasury CMT and corporate HQM
discount rules are covered in the research and require independent
calculation checks.

### Standalone qualification command

**Read and replay** — `backend/app/tasks/stock_catalog_inventory.py:320-339,347-365,578-591,613-647`.
Copy the boundary: mode selection, explicit replay timestamp, finite source
requests, stable structured output and a nonzero incomplete result.
Prefer one narrow runner, with no scheduler integration. Read local replay
files with a byte limit. In live mode scope allowed public HTTPS GETs to the
named source URLs, with no automatic redirects or credentials. The existing
request reads within a timeout and checks the accumulated bytes:

```python
async with asyncio.timeout(_DEADLINE), client.stream(method, url, json=jobs) as response:
    # Status handling omitted.
    raw = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=16 * 1024):
        if len(raw) + len(chunk) > limit:
            raise CatalogSourceError("Official source exceeds its response size limit")
        raw.extend(chunk)
    return bytes(raw)
```

On the bond command, bind normalized source cells and terms to dates,
document revisions and digests before pricing. Separate inputs and output.
The existing `_write_model` stages a sibling temporary file and uses
`os.replace`, which is appropriate if the runner writes a receipt to disk.
Use a reviewed normalization step for the legacy HQM workbook if the
existing toolchain cannot parse it. The report should record where the exact
used cells came from and what can be retained.

### Focused verification

**Deterministic values and dates** — `backend/tests/test_stock_quote_rules.py:16-24,34-45,113-138`.
Build a frozen base input, vary one field or instant with
`dataclasses.replace` and check exact decimal output and timestamps.
`test_exact_age_boundary` covers immediately before, at and after
the boundary. Cover those cases for each bond cohort and include a repeated
download of an old observation.

**HTTP boundary** — `backend/tests/test_stock_catalog_inventory.py:129-153`.
The existing test injects an HTTP client and inspects observed requests:

```python
async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
    # Supply incomplete rights, then exercise the read-only inventory.
    with pytest.raises(CatalogSourceError, match="explicit rights required for otherlisted"):
        await inventory(args, client, AS_OF)
    assert requested == []
```

Add focused coverage for disabled requests on unresolved collection scope,
source failures, size or request budget, replay with no network client, and
one independently calculated clean and dirty result for each model.

**Normal test setup** — Run the focused suite using the locked backend
toolchain and the repository's isolated test stack.
`backend/tests/conftest.py:18-30,67-83,165-169` guards the database and has
autouse Postgres and Redis fixtures even for pure tests. Keep those
fixtures. The standalone replay can run independently of the test
datastores and live sources.

## Shared patterns

- Pass evidence, dates and calendar bounds to the pure rule. Use UTC for
  instants and the relevant publication or payment timezone for date logic.
- Retain exact decimal strings, input identity, source observation and
  model version for reproducing the price. Use bounded, stable refusal
  reasons in receipts.
- Keep current public source reads separate from network-free test
  fixtures and the deterministic replay.

## No direct analog

The repo has no bond cash-flow model or bond qualification receipt. Use
`28-RESEARCH.md` for day counts, coupon dates, adjustment and ownership
cutoff conventions, discount formulas, workbook lineage and per-source
publication limits. Use synthetic backend fixtures and the separately
reviewed dated evidence for actual admission.
