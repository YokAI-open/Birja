# Phase 29 bond trading candidate

## Runtime and source scope

The guarded browser runner uses a disposable Compose project with PostgreSQL
and Redis on temporary filesystems, a dynamically assigned loopback web port,
and the existing email-code and cookie flow. The dedicated `bonds` selection
builds the Vite frontend and serves the compiled output. The default browser
selection also includes the bond journey.

The browser wrapper runs under `ENV=dev` with the disposable `birja` database
session. The holder of the restricted `birja_migrator` session publishes the
two reviewed Phase 28 packets through `publish_bond_input` on revision 0030.
The paired locked PostgreSQL tests exercise the restricted `birja_app` and
`birja_migrator` roles against the same application source. Those tests prove
the isolated runtime grants, competing publication and order serialization,
mixed instruments on one cash row, and exact immutable receipt rows. See
[schema and role evidence](29-01-SUMMARY.md), [publication evidence](29-03-SUMMARY.md)
and [financial transaction evidence](29-06-SUMMARY.md).

The test clock runs at 16:00 UTC on December 7, 2026 for open trading, 22:00 UTC
for the closed check, and 16:00 UTC on December 9 for expired evidence. Only
the guarded fixture imports that clock. The replacement Treasury input has a
synthetic 20-basis-point increase and comes through the same authenticated
publication path. The corporate input remains unchanged during reprice.

Reproduce the candidate from `a5f95f17634aeb60bb9117ce1dd53c11b99739d1` with
`python3 deploy/tests/run-stock-browser.py --suite bonds`. The December 7 run
completed the unfiltered journey in 16.3 seconds. Its manifest verifies 416
source SHA-256 values against the Git tree. Docker reported these actual
running image IDs.

| Component | Image SHA-256 |
| --- | --- |
| Backend | `0278c07aee3364c1930754214b3b4517de557d28349d099eaeef71c18a03d0a0` |
| Frontend | `b1e51fb8c177e2a7a52c09c35886e18ce1a1a55a79f9434dbeb658ab8b0cb30e` |
| Scheduler | `352d71056c266f9f588948a2ea9c4213ad5c6112a299d7bfafc7c5d48883abca` |
| PostgreSQL | `cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis | `0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

The normalized Phase 28 input SHA-256 is
`a963fe962657af567cb3ba437876dc2ed651989c0efc162ee3d547a2297bd4ff`.
Plan 29-03's loopback replay independently reproduced the historical model
output digest recorded in its summary. The browser published these input
versions under authenticated `birja_migrator`.

| Issue | Input version | Version digest |
| --- | ---: | --- |
| `us-treasury-note-2029-10-15-4875` | 1 | `9d3a954015e28b6ddc1ed5f89e05685061f19427bc033f2c88475dfe41ad7976` |
| `northern-trust-note-2030-11-19-4150` | 2 | `8651d9907b9e5ea2b12196185439d52b69e063bf9930628d7122b388f638577d` |
| `us-treasury-note-2029-10-15-4875` | 3 | `fb10602eee0ca6ef56cf30b1f6e194671cdab19fc0a0d77e72e43c420595165c` |

## Browser orders and refusals

The compiled Chromium journey discovered both issues in Markets and opened their
tickets through the existing portfolio picker. The signed-in browser completed
four HTTP 201 confirmations in the selected `Income strategy` portfolio. All
values below are virtual USD. Face and cash values came from the committed
receipts.

| Receipt | Action | Face before → after | Clean | Interest | Total | Cash before → after |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Buy Treasury | 0 → 100 | 99.43 | 0.71 | 100.14 | 10,000.00 → 9,899.86 |
| 2 | Sell Treasury | 100 → 0 | 99.43 | 0.71 | 100.14 | 9,899.86 → 10,000.00 |
| 3 | Buy corporate | 0 → 2,000 | 1,914.00 | 4.15 | 1,918.15 | 10,000.00 → 8,081.85 |
| 4 | Sell corporate | 2,000 → 0 | 1,914.00 | 4.15 | 1,918.15 | 8,081.85 → 10,000.00 |

- The original $100.67 Treasury preview received HTTP 409 `preview_changed`
  after input replacement, with zero holdings and $10,000 cash on follow-up.
  The new $100.14 total required a fresh preview and separate confirmation.
- The browser lost receipt 1's response after the real server commit. “Check
  trade” retrieved the identical receipt using the original idempotency key
  with zero additional confirmation requests. The receipt heading received
  keyboard focus. A receipt lookup in the sibling portfolio returned HTTP 404,
  and that portfolio kept $10,000 cash and zero face throughout.
- The invalid $1,000 corporate lot returned HTTP 422 `invalid_face`. In the
  closed window, the Treasury ticket displayed its retained $99.43 modeled
  price and offered zero preview actions. The expired input returned
  `observation_expired` with a null executable price and zero preview actions.
- Portfolio showed the expected cash with one unvalued bond after the buy, and
  the legacy mixed History request remained readable. Bond History entries
  belong to Phase 30. The same browser still showed BTC and AAPL in Markets.

## Responsive verification

At 1280, 640 and 375 CSS pixels, Chromium reported scroll widths equal to the
viewport widths and reduced motion enabled. The confirm control was enabled,
reachable and focusable at each width. The measured 1280→640px reflow exercises
the available-width effect of 200% zoom. This run used headless viewport
resizing at device pixel ratio 1. Native browser zoom remains unverified.

The selected evidence files are in the private local directory
`/tmp/birja-phase29-candidate-br77zcj_`. The receipt IDs and values in these
files belong to the synthetic fixture. The harness removed its containers,
networks and volumes after the run.

| File | SHA-256 |
| --- | --- |
| `bond-candidate.json` | `d380bb3d1ba9b9c7002205e98c26454a700ebe640c894327922434a2463ba79d` |
| `bond-browser-evidence.json` | `30adf848fc7d04fcca7d4fa5eee6f6aed169d5f92ca35e1ed8e9bb73b0d8a912` |
| `browser-bonds.log` | `ec9574954e0d25112773a1b93ee3845a0653a5e751451a5dfe125c247a3e849c` |
| `bond-preview-1280.png` | `057985b37bbc3a84b2dbb6c79f4ddd621ab680562450498bbb56e75a12d47d28` |
| `bond-preview-640.png` | `827fab62c74c78da2a0b151180cdea1f75810b88e2d779de70b996da8b4c0d05` |
| `bond-preview-375.png` | `6d98ffb02e19c4ad04edb9246db5687e870715356ae2eb3847519113742a0d35` |
| `bond-recovered-receipt-375.png` | `390671deb73d387d5d17797572053a2c94e7eb4b56b732eccca15c2cd7bd80ff` |

## Locked checks

The isolated PostgreSQL and Redis pair was reused for the following commands
with the test settings in [the schema proof](29-01-SUMMARY.md).

```bash
cd backend
uv run --offline --locked --no-sync pytest -q --cov=app --cov-branch --cov-fail-under=0 \
  tests/test_bond_schema.py tests/test_bond_qualification.py tests/test_bond_publish.py \
  tests/test_bond_markets_api.py tests/test_bond_trade_math.py tests/test_bond_trading.py \
  tests/test_bond_trade_api.py tests/test_bond_portfolio_compatibility.py \
  tests/test_bond_history_compatibility.py
uv run --offline --locked --no-sync coverage report \
  --include=app/services/bond_trade_math.py,app/services/bond_trading.py --fail-under=100
uv run --offline --locked --no-sync pytest -q tests/test_critical_coverage_config.py
```

- 99 focused tests passed. The two-module result was 100% across 196 statements
  and 42 branches. The 0030 schema, publication, market rules, lot sizing,
  exact cash movement, idempotency, and existing History/Portfolio checks all
  passed in that run.
- All three fixed-inventory tests and both scoped CI gate contracts passed.
  CI retains the 80% aggregate and 100% strict branch thresholds. The strict
  selector keeps its previous 65 paths and adds both bond financial services.
- The frontend type check, scoped TypeScript lint and formatting, and Vite
  build passed. Vite reported the existing chunk-size warning.
- All 13 browser runner contracts passed.

## Release boundary

Phase 30 covers recurring coupons, maturities, bond marks and combined History
accounting. Phase 31 covers the successor bond-aware encrypted recovery and
production acceptance. The existing required recovery preflight still
authenticates the retained Phase 27 `0029` source pin. That pin matches
`664a3952` and rejects the candidate with eight changed pinned files. The
local aggregate CI operations suite also reports five exact-source assertion
errors in its retained closure image fixtures. The rollout checks remain
enforced. See the [retained recovery boundary](29-02-SUMMARY.md) for the exact
Phase 27 distinction.
