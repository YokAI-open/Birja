# Phase 32 precious-metal price qualification

**Qualified for daily simulated pricing on 2026-12-10.** Gold (XAU), silver (XAG) and platinum (XPT) each use the independently dated, USD-per-troy-ounce daily composite close from WorldSpotRate. Free intraday sources remain ineligible. Phase 33 must wire collection and Phase 35 must verify the live production route and each supported trade path.

## Selected daily reference

| Metal | Original dated row (UTC) | USD per troy ounce, both sides | 0.001 toz buy | 0.001 toz sell |
| --- | --- | ---: | ---: | ---: |
| XAU | 2026-12-09 | 3832.465 | $3.83 | $3.83 |
| XAG | 2026-12-09 | 46.9825 | $0.05 | $0.05 |
| XPT | 2026-12-09 | 1390.015 | $1.39 | $1.39 |

Data by [WorldSpotRate](https://worldspotrate.com/data/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The table selects three unmodified closes and derives the simulator cash amounts from them. An independent calculation read the CSV directly, multiplied each exact close in `Decimal` by `0.001`, and rounded once to cents with `ROUND_HALF_EVEN`. Every amount matched replay, was positive and fit the $10,000.00 starting balance. Birja adds zero fees and spread.

Use the keyless HTTPS `GET https://worldspotrate.com/api/data/metals-daily.csv` only for this lane. WorldSpotRate publishes its own validated multi-source composite. It collects observations during a UTC date, creates an OHLC record once the UTC date finishes, and licenses that daily record for use in apps. The daily terms describe finality and after-midnight publication. They give no exact minute or service-level guarantee. Separate live pages, widget and third-party data have separate scope. [Daily dataset and licence](https://worldspotrate.com/data/) · [Composite method](https://worldspotrate.com/methodology/) · [General site terms, updated 2026-11-19](https://worldspotrate.com/terms/)

The December 10 response held 24 dated rows through December 9. On December 9 all three metals had positive OHLC values, a high greater than the low, and a close distinct from December 8. This demonstrates that the selected dates contained movement and were different from the preceding saved close. A preliminary read at `13:39:35.612916Z` and the bounded collector read at `13:42:32.670756Z` returned the same complete 3,820-byte CSV (HTTP 200, SHA-256 `c4b0ddd4e623e8cca6ab8fa7beef73dc7f0cf94da9644104e40f4653f69216c4`). The first read supplied the independent cash check. The packet binds the collector response.

| Purpose | Evidence and application |
| --- | --- |
| Collection | Download the daily CSV through its documented link. Review covered the exact dataset and route on December 10. Run a shared fetch for all three symbols. |
| Display and attribution | Display the original UTC date and “Daily reference” and include a visible WorldSpotRate link and a CC BY 4.0 link wherever a sourced value is displayed. Identify the selected close and the simulator's computations. |
| Simulated execution and valuation | CC BY 4.0 licenses reproduction and adaptations in apps. Use the date's indicative close for virtual buys, sells and valuation. Identify the model as simulated pricing. |
| Receipt and recovery | Retain symbol, exact USD price, observation date and clock, price basis and source/licence identity alongside ordinary order data. Restore those fields within restricted encrypted recovery. The grant covers previously licensed rows while its terms are followed. Stop new collection when the feed, business terms, source or price basis changes and verify its scope again. |

The recorded review validity in the packet applies to new observation admission. Its expiry does not change rights to compliant receipts already sourced under the stated CC BY 4.0 grant. The usage review and daily CSV licence cover the dataset author's composite close. The upstream readings that informed that composite have separate conditions. [CC BY 4.0 §§2–3, 6](https://creativecommons.org/licenses/by/4.0/legalcode.en)

### Daily publication and failure rules

- Require the latest distinct final date to be the previous UTC calendar day. Verify consecutive dated rows, a valid OHLC range and a different last close. Refuse late, unchanged or flat rows when they cannot distinguish a new observation from carry. WorldSpotRate documents a calendar-day series. Use the same rule on weekends and holidays. If the source carries the prior close, keep the already admitted mark within its own deadline and never relabel it as a new day's price.
- Store the observation clock conservatively as `00:00:00Z` on its authored price date. `published_at` represents the verified upper bound when the final dated row was collected. The date must finish at the next UTC midnight before this source can qualify. Birja expects the following calendar-day row after the next UTC midnight and allows four hours for it to arrive. On this sample the next expected row was due after December 11 `00:00Z`, with grace ending at `04:00Z`. Hard age is 52 hours from the observation date's midnight, exclusive. Admit the known final row only inside that interval.
- Plan a shared attempt at `00:15Z` and a single retry at `03:55Z` if the new row is missing or invalid. Both times are Birja's conservative allowance for the provider's unspecified after-midnight window. Total budget is two CSV reads per UTC day for all three symbols including retries and failed attempts. Keep a single refresh owner for a shared IP. The dataset gives a daily cadence with no numeric CSV quota. The separate public JSON API asks clients to cache and wait at least a minute between requests. A quota or HTTP failure cannot extend the admitted date's deadline. [CSV publishing schedule and separate API guidance](https://worldspotrate.com/data/)
- Retain the last admitted observation in its original form through its validity window. Reject stale, missing, flat or carried daily data and any fresh-looking date derived from an expired intraday price. Futures, fallback-to-zero, estimates and a current-clock relabel are ineligible.

## Candidates measured

Two Thursday windows within Standard Bullion's documented Sunday evening through Friday afternoon Eastern market hours sampled three batched intraday routes. All four batched replies per candidate arrived successfully. Each raw Standard Bullion row had the same `stonex` provenance marker and the same per-sample timestamp as the other metals. The per-row clock advanced 74.959 seconds in the first window and 72.791 in the second for all three symbols. Goldprice.dev's oldest constituent clock advanced 60 seconds per window and remained older than 900 seconds for all three. No unadmitted prices were copied into the qualification packet. [Standard Bullion latest price documentation](https://standardbullion.com/gold-price-api) · [Goldprice.dev source methodology](https://goldprice.dev/methodology)

| Round on December 10 UTC | Checked at, raw Standard Bullion | All three raw row ages (s) | All three Goldprice.dev source ages (s) |
| --- | --- | ---: | ---: |
| First window 1 | 13:37:28.183210 | 5.501 | 988.491 |
| First window 2 | 13:38:37.692478 | 0.051 | 997.958 |
| Second window 1 | 13:40:42.195489 | 5.551 | 1002.483 |
| Second window 2 | 13:41:51.821737 | 2.386 | 1012.080 |

| Candidate | Result for XAU, XAG and XPT |
| --- | --- |
| Standard Bullion raw wholesale dealer bid/ask | Four rounds each returned the required three rows. The publisher documents continuously updated raw prices in USD per troy ounce. The payload supplies `prices.<symbol>.updatedAt`; the guide does not establish that field as the time of an upstream quote. The API terms allow attributed product use with no bulk redistribution. General terms reserve third-party rights, and the raw rows identify StoneX. The exact upstream clock and durable receipt and recovery scope remain unconfirmed. At one shared batched fetch per minute plus up to two counted retries, three requests per minute would use 2.5% of the documented shared keyless 120/min/IP limit. [API guide](https://standardbullion.com/gold-price-api) · [Market data terms](https://standardbullion.com/market-data#terms-of-use) · [General terms, updated 2026-05-23](https://standardbullion.com/terms-and-conditions) |
| Standard Bullion `/spot-prices.json` | Four successful rounds. Its single bundle clock cannot establish each metal's original price age. The route remains refused. [Market data guide](https://standardbullion.com/market-data) |
| Goldprice.dev spot composite | Four successful rounds with 12 age failures. Conservative USD observation ages were 988.491–1012.080 seconds. Source terms reserve applicable upstream rights. Gold and silver use venue composites, and platinum uses a futures-adjusted spot estimate. The >900-second result alone makes these measured observations ineligible regardless of rights. [Methodology](https://goldprice.dev/methodology) · [Terms v0.8.1, reviewed 2026-12-10](https://goldprice.dev/terms) |
| Standard Bullion daily history | One successful `range=3m` read per metal returned 84 dated history points. The clock marks each series date. The exact publication cutoff, finality at that cutoff, carry behavior and upstream retention scope remain unverified. [History and upstream sources](https://standardbullion.com/gold-price-api) |
| WorldSpotRate final daily CSV | Qualified USD daily composite close for all three metals, with observed finality, a distinct previous date, applicable CC BY 4.0 rights and an independent arithmetic check. [Daily dataset](https://worldspotrate.com/data/) |

Gold API remains an intraday alternative to investigate if a later phase needs it. Its general commercial-use clause is public and the documentation notes fallback among data providers. The exact upstream clock and data scope for a durable receipt were outside these measurements. The ounceprice daily dataset publishes a schedule and CC BY 4.0 terms. Its spot prices are drawn from a single named dealer's public header, so this qualification used the separately authored WorldSpotRate composite with an observed final dated row. [Gold API terms](https://gold-api.com/terms) · [ounceprice methodology](https://ounceprice.com/methodology)

The main campaign reserved 15 attempts, and the newly documented CSV had one reserved follow-up in an independently bound review. Five preliminary reads were counted against the same approved 24-attempt ceiling. Total is 21 attempts including preliminary requests, with no automatic retries. The two immutable review files and round receipts used private paths and contain no credentials.

Later campaigns can schedule all seven routes under one 24-attempt reservation store. Recheck the grant immediately before each dispatch. A `429` suppresses subsequent routes on that hostname for the rest of the round. The round receipt reports the number of dispatched requests and identifies skips. Skipped slots still count against the durable campaign reservation.

## Offline replay receipt

| Evidence | Value |
| --- | --- |
| Archived explicit clock | `2026-12-10T13:42:32.670756+00:00` |
| [Exact qualification input](32-QUALIFICATION-INPUTS.json) SHA-256 | `e84f4c438b2e5aa5fbb140ff8062d4bce06be929a135198c6c0efe108dc72e70` |
| Both byte-identical complete outputs SHA-256 | `e13a74348c80509229a7a82f654bfd6b556c463ae18fae4d0f9dfdc1ba73f869` |
| Exact expiry output SHA-256 | `b8bfccf0c5f3a7f7d2b6be22874847f717c33be85b938a05f4a5412f0433a8a5` |

From `backend/` with the locked runtime already present, the same namespace command proved loopback-only interfaces and ran both replays. Both exits were zero. Updating only a temporary copy's `as_of` to `2026-12-11T04:00:00+00:00` returned exit 2 with `daily_expired` for all three metals. The isolated automated tests also refuse repurposing an expired intraday quote as a daily one.

```bash
input=../.planning/phases/32-qualify-precious-metal-sources-and-prices/32-QUALIFICATION-INPUTS.json
as_of=2026-12-10T13:42:32.670756+00:00
project_python=$(uv run --offline --locked --no-sync python -c 'import sys; print(sys.executable)')
replay_dir=$(mktemp -d)
isolate=(/usr/bin/sudo -n -- /usr/bin/unshare --net --)
"${isolate[@]}" /usr/bin/python3 -I -c 'import socket; assert {name for _, name in socket.if_nameindex()} == {"lo"}'
"${isolate[@]}" "$project_python" -m app.tasks.metal_qualification replay --input "$input" --as-of "$as_of" > "$replay_dir/first.json"
"${isolate[@]}" "$project_python" -m app.tasks.metal_qualification replay --input "$input" --as-of "$as_of" > "$replay_dir/second.json"
cmp "$replay_dir/first.json" "$replay_dir/second.json"
sha256sum "$input" "$replay_dir/first.json" "$replay_dir/second.json"
```

Phase 33 must bind the display, valuation and scheduler to this exact selected daily basis, show its date and attribution, preserve the original expiry, and report a missing new close. Phase 35 must verify actual production access and policy/output, the expected dated price, and one simulated buy and sell per metal plus History and encrypted recovery. Daily qualification is sufficient for Phase 32; intraday requires new measured evidence before activation.

### Phase 33 production download bound

The campaign's 64 KiB cap covers evidence collection. WorldSpotRate's full CSV grew to 3,820 bytes across 24 rows and adds one row per day. At that density the campaign cap would last roughly 410 rows. For production, first verify whether the publisher offers a documented date-window route for the same licensed final daily data. If it does, fetch only the rows needed to establish freshness and carry status. Otherwise use a separate streaming response cap for the full CSV. Size it for at least three years of headroom after deployment, using the widest verified row and CSV header rather than the sample mean. Alert before the full CSV reaches the cap and record an explicit oversized-response state if it exceeds the bound. The two-request daily limit and original observation expiry apply to either transport.
