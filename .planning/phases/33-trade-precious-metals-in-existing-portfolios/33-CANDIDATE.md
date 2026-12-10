# Phase 33 built candidate

## Browser and ledger evidence

The named Chromium suite completed both journeys against the compiled Vite
frontend and migrated PostgreSQL `0032`. The app and scheduler authenticated as
`birja_app` and `birja_scheduler`. The restricted `birja_migrator` enrolled the
fixture's source review. The ordinary scheduler process consumed one controlled
HTTP response and published all three marks. The fixture used the audited Phase 32
input with SHA-256 `e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70`.

An independent read-only SQL reconciliation confirmed these sequential fills at
`2026-12-10T00:16:00Z`, using the dated close from December 9, 2026.

| Instrument | Side | Quantity in troy ounces | USD change | Cash after |
| --- | --- | ---: | ---: | ---: |
| Gold (XAU) | Buy | 0.001 | -3.83 | 9,996.17 |
| Silver (XAG) | Buy | 0.001 | -0.05 | 9,996.12 |
| Platinum (XPT) | Buy | 0.001 | -1.39 | 9,994.73 |
| Gold (XAU) | Sell | 0.001 | +3.83 | 9,998.56 |
| Silver (XAG) | Sell | 0.001 | +0.05 | 9,998.61 |
| Platinum (XPT) | Sell | 0.001 | +1.39 | 10,000.00 |

The selected strategy ended with zero ounces and cost basis. The second
strategy retained $10,000.00 and had zero writes. Withholding the committed
first confirmation response while switching strategies left the second strategy
unchanged. Returning to the original strategy recovered the original receipt.
Another collector process found the first slot already consumed and made zero
provider requests. A later slot advanced the marks. An old preview returned
`not_filled`, the replacement required a new confirmation, and expiry disabled
the ticket. Replaying the original command after expiry returned an identical
receipt and the ledger still contained exactly six distinct fills.

The 375px layout allowed keyboard access to the amount and preview. Chromium's
native tab zoom reported factor 2 and halved the layout viewport from 1280px to
640px. Content width remained 640px at the preview, and the device pixel ratio
increased from 1 to 2. This was the browser's page zoom setting.

## Evidence identity

Named browser artifacts are in `/tmp/birja-phase09-browser-hogblsxn`.
`metal-candidate.json` contains the exact SHA-256 of every build and fixture
input, and `metal-settlement.json` contains both SQL reconciliations and the
durable slot inventory. The independent re-review matched all 450 evidence
source inputs to `74beb449472b32a94afd3eba9adeea4e3a69db21`.

| Evidence | SHA-256 |
| --- | --- |
| Named candidate manifest | `4d3a20bb1ece010aba9553d5b2f14b9c185ed4806f2358c40e29a1f7c811812e` |
| Independent settlement receipt | `b1e6a9c0d0ae991f7f82e5b41fb723356a43d42912a1364bf7247ac7cfa50c20` |
| Named zoom geometry | `e8c158ef48a054f80d3961da61e23633874874cb56ef33c5768ffdd8b5d13a2e` |
| Backend runtime | `7b8c4d7e144494bc914efa7e415b7744ed6a32d02e76f002c148275dd6ca15ae` |
| Scheduler runtime | `69251bbc6c274e75b21ee188603dfa3d6efb713301f4ec856970bb538a9cabb0` |
| Frontend runtime | `eed761a2a1858e9e4edcd9ac6e56e33b7d53469c2d19cc905c061339cda99320` |
| PostgreSQL image | `cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis image | `0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

## Future release verification

Phase 35 binds the retained recovery campaign to the exact current `0032`
application and migration source, qualifies the protected production transport,
and records same-archive restoration and the required hosted ops result.
The current required hosted ops job retains its source-bound `0031` profile.

## Final source and regression gates

The final application and harness revision is
`05df1ca318834c0a4b3cb0244eb0cf9c2d48fb94`. Review found no unresolved
issues. The normal dev Compose flag now reaches the collector. The Markets
view uses the latest server evidence for each symbol and suppresses prices
and trade controls when the latest response withdraws permission.

- The six backend shards exercised the full inventory of 4,800 tests. Initial
  receipts showed four failures and fourteen Redis setup errors. The critical
  coverage inventory, exact owned dividend test configuration and private
  route inventory were corrected. The existing stock scheduler timing case
  and all affected stock authority and isolation tests passed in a new
  disposable stack. The final targeted replay passed all 34 selected tests.
  The initial receipts already cover all 33 authentication-session and 36
  portfolio-management cases, including their clock- or input-dependent IDs.
- Combined backend branch-aware coverage passed at 92.76% overall, above the
  configured 80% floor. The full critical allowlist passed at 100%, with
  8,514 lines and 2,772 branches. Ruff reported 422 files formatted and mypy
  checked 183 source modules. The targeted 34-case sample alone did not meet
  the global 80% floor. The combined campaign satisfies the gate.
- The full frontend suite passed 1,524 tests and measured 91.22% branch
  coverage. Whole-project lint, formatting, types and the production build
  passed. The build issued its JavaScript chunk-size advisory.
- The exact image passed the fresh and populated `0031` to `0032` Docker
  startup tests with canonical database roles. The authenticated predecessor
  snapshot and restore lanes passed separately. The local browser and
  validation runner contracts passed 15 and 51 assertions respectively.
- An early default Chromium invocation ran all 119 cases. It recorded 108
  passes, ten failures tied to the old dividend fixture and a radio timing
  issue, and one expected skip for the production-only CSP case. The three
  affected specs passed all 18 cases after corrections, using the default
  `all` runner. All 14 compiled asset hashes matched the original run. Before
  temporary directory cleanup, the corrective manifest's 450 input hashes
  matched the final tree, and its native 200% preview screenshot measured
  1280 physical pixels without clipped controls. The captured manifest SHA-256
  was `37c114ca67f2d8f648f7c2ec8b8a45e25c23e422e550a88fb7ea3d20a00706e7`.

The combined coverage data and selective backend receipt are retained under
`/tmp/birja-phase33-final-evidence.EsVn4A`. The corrected combined report
SHA-256 is `c546bb7a2f0f17c57718da2103528ae2a0e74119638834fc1c9b789911967df2`.

### Final unfiltered Chromium replay

`python3 deploy/tests/run-stock-browser.py` passed on
`05df1ca318834c0a4b3cb0244eb0cf9c2d48fb94`. It selected all 17 specs with no
filter and executed 119 cases. The result was 118 passed and one expected
production-only CSP skip in 18.9 minutes. Teardown succeeded and the owned
containers, network and volumes were empty afterward. Every one of the 450
manifest source hashes matched. The exact final sanitized files are in
`/tmp/birja-phase33-final-evidence.EsVn4A`.

| Artifact | SHA-256 |
| --- | --- |
| `browser-all.log` | `16de482b9a84baa5ef4a29e86517d7942e100a9156415c40abab8baf556db843` |
| `metal-candidate.json` | `b2306e31c29ef66d3493f80d40b4bf1d5b6accbc1101571a7a98b67a4402dc6f` |
| `metal-settlement.json` | `956fdbe5432b7ae98f387b94f6bc480ad7b2b9dbb38ccd2dfddea9232d1c1d03` |
| `metal-native-zoom.json` | `e8c158ef48a054f80d3961da61e23633874874cb56ef33c5768ffdd8b5d13a2e` |
| `metal-native-200.png` | `a6f9ea17672f50b60d257164556ef7e5b1afe050bef12c509431078c7a90df65` |
