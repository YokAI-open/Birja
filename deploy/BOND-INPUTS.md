# Review and publish bond inputs

The simulator uses reviewed Treasury CMT and Treasury HQM observations for
its two registered bonds. Phase 28 preserved the approved terms, references
and price replay. Renew each issue independently with a current observation
and reviewed scope. [Phase 28 qualification](../.planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md)

| Issue key for Markets | Registry symbol used by the ledger | Model |
|---|---|---|
| `us-treasury-note-2029-10-15-4875` | `BONDUST1` | `treasury_cmt_ytm_v1` |
| `northern-trust-note-2030-11-19-4150` | `BONDNTRS1` | `corporate_hqm_spot_v1` |

Use the displayed issue key when looking up an issue. The normalized packet
keeps the matched instrument identifier for controlled evidence replay.

## First production admission

On the approved host, protect `/etc/birja/bond-inputs` and its `ci` directory
as root-owned mode `0700`. Store `treasury-quote.json`, `treasury-contract.json`,
`corporate-quote.json`, `corporate-contract.json` and `cutover.json` as root-owned
mode `0600`. The protected CI receipt directory includes the exact verified
`recovery.tar.gz` and the associated hosted verification records.

The cutover request contains `format: 1`, `approved_host` equal to the host
name, the full `release` commit, `hosted_run_id`, `archive_sha256`,
`receipt_sha256`, `previous_archive_sha256`, `previous_ops_sha256` and
`packet_sha256`. The last object maps the four packet basenames to their
reviewed SHA-256 values. `volumes` maps `pgdata` and `redisdata` to distinct
`original` and `candidate` records. Each record contains `name`, `created_at`,
`driver: local` and `scope: local`. Use the measured running originals and
the authorized existing empty candidate pair. [Protected cutover](RUNBOOK.md#bond-release-cutover-0031)

The preflight compares protected packet hashes, reviewed input expiry and the
next covered trading session. The candidate publisher runs once against the
verified TLS migrator on selected schema `0031`. It compares the committed
input and contract digests using the application role before writer startup.
Read `birja-deploy --bond-status` after rollout for the current accepted
observations, hold reasons, next covered opens and exclusive deadlines.

## Collect and normalize

1. Review the current issue status, terms and source use. Prepare a local
   `collection-review.json` that uses the Phase 28 collector contract
   `schema_version`, `treasury_identifier` and four `grants`. Each grant has
   `source_id`, `scope_reference`, `reviewed_at`, `valid_until` and `purposes`.
   Use the reviewed permissions for collection, display, derivation and
   retention. Place the file in a directory restricted to the operator.
2. From `backend/`, run the bounded collection command below. Near month
   rollover, the collector accepts the immediately previous New York month
   in `treasury_cmt_month`, formatted `YYYYMM`, as well as the current month.
   Eligibility uses the actual observation date after either selection.

   ```bash
   uv run --offline --locked --no-sync python -m app.tasks.bond_qualification collect \
     --review /secure/bond-inputs/collection-review.json \
     --output-dir /secure/bond-inputs/current-collection
   ```

3. Use the reviewed nominal coupon dates, adjusted cash dates, entitlement
   cutoffs and tradeable lot. Confirm the original Treasury auction terms
   against both reviewed datasets and preserve the original issue on a reopening.
   For CMT, use the actual date on the selected XML row. HQM uses the actual
   month-end date in the selected Treasury end-of-month workbook. Use the
   Phase 28 checksum-verified local workbook read and independently check the
   selected column and decimal cells. Keep permitted normalized terms, tenor
   and rate values, exact source URL and locators, and SHA-256 of the acquired
   bytes. Exclude provider payloads and private operator data from the database.
   [Workbook read and source evidence](../.planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION.md#bounded-public-campaign-and-permitted-inputs)
4. Prepare one JSON packet per issue. Include `schema_version: 1`, `issue`
   with the Phase 28 `ReplayIssue` fields (`terms`, `terms_sources`,
   `observation`, `benchmark`, `policy`) and a separate `order_calendar`.
   Keep money, rates and face lots as Decimal strings. Use timezone-aware
   UTC for acquisition and reviews. The one-issue `review` command below
   validates the same data consumed by `publish`.

The terms hash uses the existing `terms_revision` function after normalizing
contract facts and allowed source locators. Record its result in both
`terms.terms_revision` and `terms.review.terms_revision`. Supply a current
source-use review from `observation.use_review` with matching source ID
and version. Supply the benchmark source locator and digest matching the
observation. Preserve `policy.business_days` as sorted unique approved
publication dates and include every date needed to determine expiry.

| Source | New York publication deadline | Grace | Maximum age |
|---|---|---|---|
| Daily Treasury CMT | 18:00 at the following reviewed business slot | One additional publication slot | Seven calendar days |
| Monthly Treasury HQM | 18:00 at the tenth reviewed business slot of the following month | Two additional publication slots | 50 calendar days |

The earlier effective deadline is exclusive. Terms and source-use review
expiry can disable an issue sooner. Fetch time determines whether the
observation existed at evaluation time.

The `order_calendar` contains `version`, `source_url`, `reviewed_at`,
`valid_until`, `coverage_start`, `coverage_end`, `closed_dates` and
`early_closes` entries with `day` and local `at`. Use the reviewed U.S.
settings at `https://www.sifma.org/resources/guidelines/holiday-schedule`.
Birja orders open at 09:30 and close at 16:00 New York local time on covered
weekdays, subject to the reviewed full and earlier closures. The opening
instant is inclusive and the close instant is exclusive. The order calendar
uses its own effective dates. The benchmark publication clock and each
issue's contractual payment and entitlement calendar govern their respective
checks. [SIFMA U.S. recommendations](https://www.sifma.org/resources/guidelines/holiday-schedule)

For example, Birja uses 14:00 on December 24 and December 31, 2026 and a full
closure on January 1, 2027 when those dates are reviewed and covered.
[SIFMA 2026 and 2027 fixed-income schedules](https://www.sifma.org/news/press-releases/sifma-issues-2026-and-2027-fixed-income-recommendations-for-full-early-holiday-closes-in-the-u-s-u-k-and-japan)

## Review, publish and read back

Run the publisher on an admitted schema 0031 target via the existing
authenticated `birja_migrator` identity. Set `BIRJA_BOND_DATABASE_URL`
through the protected operator environment and use the trusted
`DATABASE_SSL_CA_FILE`. Keep connection credentials out of commands,
artifacts and terminal recordings. The `review` command performs a local
check at the current clock independently of the database.

```bash
uv run --offline --locked --no-sync python -m app.tasks.bond_publish review \
  /secure/bond-inputs/current-issue.json
uv run --offline --locked --no-sync python -m app.tasks.bond_publish publish \
  /secure/bond-inputs/current-issue.json \
  --contract /secure/bond-inputs/current-contract.json
```

Keep the issue key, input digest and version ID from the receipt. An identical
current packet returns `changed: false` and the existing version ID. Check
`version_id` and `refusal` after combined publication. An independently
reviewed contract may commit even if the price is refused. When the contract
is already admitted, publish a matching current quote without `--contract`.
Earlier observations, conflicting revisions and expired scope are refused. Publish a
reviewed correction for the same observation with its new acquisition or
review. The application reads the new active pointer per request and keeps prior
versions available for receipt replay. Verify the signed-in readback at
`GET /api/v2/bonds/{issue_key}`. Compare the source, observation date, modeled
price and state with the intended active record. `GET /api/v2/bonds?q=...`
searches issuer and public issue key.

An empty database returns an empty list until publication. Missing or expired
input, unknown calendar coverage and an unresolved entitlement window block
a new order. A verified closure gives an opening time only within the reviewed
calendar. Closed-market display can retain the dated authorized mark through
its valid display scope. Release preflight must establish readiness for each
issue at its actual clock and report any expired or withdrawn authority as
unavailable. The Phase 28 archive is for reproduction at its recorded clock.

## Review contractual payments

Prepare a separate contract packet for each issue. Use the same reviewed
`terms` and `terms_sources` structure as the quote packet. Verify scope for
use in virtual payments and retention, exact issue identity, terms and
standing, the full semiannual schedule, and coverage through adjusted
redemption. Renew the review before its exclusive expiry, with at most
31 days between `terms.review.reviewed_at` and `terms.review.valid_until`.
Use an affirmative review of the unchanged contractual amounts or document
any conflicting evidence. Where the final due date has passed, review the
same maturity and payment terms for catch-up.

| Packet field | Value |
|---|---|
| `schema_version` | `1` |
| `terms`, `terms_sources` | Normalized issue terms, current issue review and exact scoped source references |
| `review_scope` | `terms_payments_and_retention` |
| `banking_calendar.kind` | `federal_reserve` for Treasury or `new_york_banking` for corporate |
| `banking_calendar.source` | A reviewed source reference, in the same shape as each `terms_sources` entry |
| `banking_calendar.coverage_start`, `coverage_end` | Inclusive dates covering every cutoff and adjusted payment |
| `banking_calendar.closed_dates` | Sorted unique weekday banking closures in the covered interval |
| `resolves_review_id` | Omit for routine publication. Give the current hold review ID for an explicit resolution. |

Use the [Federal Reserve holiday schedule](https://www.frbservices.org/about/holiday-schedules/)
or [New York banking calendar's statutory holidays](https://www.nysenate.gov/legislation/laws/GCN/24)
as applicable. Compare the actual reviewed closure dates and independently
confirm each date in the issue schedule. Treasury uses New York midnight
on the fourth preceding Fed business day before the adjusted payment.
Corporate reviews encode the nominal record date at 17:00 New York, including
nonbusiness dates. Payments may start at New York midnight on the adjusted
payable date. The last coupon and principal have separate obligation IDs.

```bash
uv run --offline --locked --no-sync python -m app.tasks.bond_publish review-contract \
  /secure/bond-inputs/current-contract.json
uv run --offline --locked --no-sync python -m app.tasks.bond_publish publish-contract \
  /secure/bond-inputs/current-contract.json
```

The terms-only command takes no quote, yield or trading-calendar evidence.
`review-contract` reports the economic fingerprint, obligation count and any
hold on the reviewed terms. A verified loss of outstanding status before the
scheduled final payment holds that issue for reconciliation.
`publish-contract` returns the recorded review ID, whether the head changed
and whether the issue is held. A held contract or refused price exits with
status 2 even when the restricted evidence was saved. An equivalent renewal preserves original
obligation IDs. For an upgraded 0030 issue, the first admitted contract
must match the retained input's confirmed terms. A separately reviewed
conflict preserves the proposed evidence and holds the issue. Resolve an
erroneous hold with a more recent, independently confirmed review of the
original economics and the exact held review ID. A quote-only update
cannot remove a hold or renew expired terms. Retain the review IDs with
the restricted evidence record.

## Isolated candidate contract

The guarded candidate uses `BondInputPacket.model_validate_json` and the same
transactional `publish_bond_input(db, packet, contract=contract, clock=...)`
under the admitted migrator identity. Controlled order and review clocks
belong to the test process. Settlement always uses the database clock.
The CLI uses the current UTC clock. Tightly scoped fixture examples for both
issues live in [bond_payment_fixtures.py](../backend/tests/bond_payment_fixtures.py).
