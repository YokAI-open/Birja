# Phase 28 bond source qualification

**Result:** PASS at 2026-12-06 19:46:18 UTC. Both USD issues qualified for
use as modeled simulator inputs. Each minimum lot fits a $10,000 portfolio.
[Normalized inputs](28-QUALIFICATION-INPUTS.json)

| Issue | Coupon | Maturity | Minimum face / increment | Clean per $100 | Dirty per $100 | Minimum dirty cash |
|---|---:|---|---:|---:|---:|---:|
| U.S. Treasury note 91282CRQ6 | 4.875% | 2029-10-15 | $100 / $100 | $99.95979370 | $100.65622227 | **$100.66** |
| Northern Trust Corporation senior note US665859AY02 | 4.150% | 2030-11-19 | $2,000 / $1,000 | $95.69712148 | $95.89309370 | **$1,917.86** |

## Issue terms and outstanding status

- **Treasury.** Fiscal Data v2 and legacy each returned one matching finalized
  original auction row for October 6, 2026. Issue and dated date were October
  15, 2026. The matching legacy row supplies April 15, 2027 as the first coupon.
  Coupons recur on April 15 and October 15. The rows agree on nominal,
  noncallable fixed-rate status, lot and maturity. No reopening appeared in
  either returned exact-issue result. The Treasury November 30 MSPD report
  identifies the same issue, coupon dates and $59,376 million outstanding in
  Table III page 5. Table V page 18 shows $59,376,204 thousand outstanding,
  held unstripped. The report SHA-256 is
  `3e5a57762d0cb4ecfc6f18570e11d58cbc046d4d03c648e25d251c3f1161fb62`.
  [Auction definitions](https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/) ·
  [November MSPD report](https://fiscaldata.treasury.gov/static-data/published-reports/mspd-entire/MonthlyStatementPublicDebt_Entire_202611.pdf#page=5)
- **Treasury payment and entitlement.** Nominal cash flows count actual days in
  the regular semiannual period. A nominal non-Fed business day pays on the
  next Fed business day without additional interest. Birja adopts the start of
  the fourth preceding Fed business day in New York as its conservative hold
  cutoff, informed by TreasuryDirect's closed-book convention. The simulator
  tracks the nominal coupon date, adjusted cash date and hold cutoff separately,
  including at maturity. For example, the April 15, 2028 nominal coupon pays
  April 17, and the simulator holds from April 11 New York midnight.
  [Treasury payment rule](https://www.govinfo.gov/content/pkg/CFR-2025-title31-vol2/pdf/CFR-2025-title31-vol2-sec356-31.pdf#page=1) ·
  [TreasuryDirect closed book](https://treasurydirect.gov/indiv/help/treasurydirect-help/user-guide/201-210/) ·
  [Fed holiday schedule](https://www.frbservices.org/about/holiday-schedules/)
- **Corporate.** The filed November 19, 2025 indenture identifies the exact
  issue and sets the USD book-entry minimum, 30/360 interest, maturity and
  noncallable terms. The issuer's November 2026 prospectus lists the 4.15%
  senior notes due 2030 among its outstanding senior debt. A public
  issue-level credit review for the matching CUSIP dated September 3, 2026
  supports high-grade HQM eligibility, corroborated by the issuer's current
  senior-debt rating table. The focused issuer/EDGAR review found no later
  contrary event. The retained outcome is the internal eligibility decision.
  [Executed indenture](https://www.sec.gov/Archives/edgar/data/73124/000119312525288182/d830310dex41.htm) ·
  [Issuer 2026 prospectus supplement](https://www.sec.gov/Archives/edgar/data/73124/000119312526453567/d121504d424b5.htm) ·
  [Exact issue disclosure](https://assets.fitchratings.com/downloadFile?reportType=doddFrank&sfReport=false&slug=banks%2Ffitch-affirms-northern-trust-corporation-idrs-at-aa-f1-outlook-stable-09-03-2026) ·
  [Issuer credit ratings](https://www.northerntrust.com/united-states/about-us/investor-relations/credit-ratings-analyst-coverage)
- **Corporate payment and entitlement.** Interest pays on May 19 and November
  19, starting May 19, 2026. Use the next New York banking business day for
  a nonbusiness nominal date. The contract records the holder at close of
  business May 4 or November 4, including a nonbusiness record date. The
  simulator encodes that clock as 17:00 New York and holds the entire cutoff
  date through payment. The contract specifies close of business without a
  clock hour. For example, record November 4, 2028 is a Saturday and remains
  November 4. The Sunday nominal coupon November 19 pays Monday November 20.
  [Indenture section 2.4 and form of note](https://www.sec.gov/Archives/edgar/data/73124/000119312525288182/d830310dex41.htm) ·
  [New York public holidays](https://www.nysenate.gov/legislation/laws/GCN/24)

## Bounded public campaign and permitted inputs

Collection began 2026-12-06 19:41:42 UTC. Four fixed HTTPS GETs returned 200
in four attempts. The output retained the exact paths, acquisition timestamps,
byte counts and response hashes. Primary documents were reviewed separately.
One issue-specific MSPD API lookup returned 404. The official report download
provided the alternate exact-issue corroboration above.

| Source version | Acquired UTC | Bytes | SHA-256 |
|---|---|---:|---|
| Fiscal Data `treasury_securities_auctions_v2` | 19:41:42.853612 | 27,276 | `ad8159647ad4c3adb4e2606912927bddfbb2688cceced7e21d4fee9faf38216a` |
| Fiscal Data `auctions_query` | 19:41:43.157799 | 15,303 | `e9d56a78c82dc49c4bfc3464dad1093f2bdf6e2ca6224707718bfc0cfbd9d1af` |
| Treasury CMT `treasury-cmt-monotone-convex-2025-02-18` | 19:41:43.537605 | 5,304 | `6a58e46ffa4f4e6ebc9c7c2d1c93d7de32c8f29c8864857da2d88e25ad1e3cbf` |
| Treasury HQM `hqmeom-24-28-xrm-2024-11-04` | 19:41:43.556149 | 73,216 | `b87130e49820b895742d21767f9771799c631cc4e92e4504ac5159a564385a01` |

| Material | Reviewed free-use scope |
|---|---|
| Fiscal Data auction inputs and MSPD | Free automated collection, factual display, adaptation for calculations, and retention under Fiscal Data's open-use terms. Keep source identity and distinguish the auction issuance result from the dated model inputs. |
| Treasury CMT and HQM EOM | Treasury publishes these government-created benchmark outputs for public access. Apply U.S. government-work scope to collection, display of the Treasury benchmark and derived model price, price derivation, and retention of the selected numbers. Underlying indicative quotes and other third-party inputs fall outside that scope. |
| Northern Trust public EDGAR filings | Free public access and reuse apply to the independently normalized filing facts. Retain accession, section link, issue contract fields and local review digest. Use the internal issue key for future presentation. This review grants no third-party identifier feed entitlement. |
| Fitch public disclosure | Manual observation of issue-level eligibility only. The retained reference is a source link, checked date and internal eligibility outcome. Reports, rating values and rating feed copies fall outside the qualified input scope. |

Working response bodies stayed in a disposable local directory. The repository
contains selected factual terms, curve observations, calendar rules, source
locators and hashes. The Treasury files and MSPD references carry byte hashes.
Manually reviewed document locators carry hashes of the normalized references.
Both terms hashes bind the normalized schedule and its source references.
[Fiscal Data reuse terms](https://fiscaldata.treasury.gov/api-documentation/#license-and-authorization) ·
[Treasury CMT feed](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) ·
[Treasury HQM publication](https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/) ·
[Copyright Office, government works](https://www.copyright.gov/comp3/chap300/ch300-copyrightable-authorship.pdf#page=36) ·
[SEC public reuse and exceptions](https://www.sec.gov/about/webmaster-frequently-asked-questions)

## Cadence and expiration

The producer's observations drive the clocks. The December CMT feed showed
December 1, 2 and 3. The missing December 4 data row remained missing despite
the December 4 Last-Modified header. Treasury usually publishes by 18:00
Eastern per trading day. This observation uses one publication slot of grace
and a separate seven-calendar-day cap. The weekend consumes zero slots.
[Treasury publication methodology](https://home.treasury.gov/policy-issues/treasury-borrowing/interest-rate-statistics/treasury-yield-curve-methodology)

The HQM workbook contained October and November 2026 observations and a
blank December column. The dated November file was available by December 6.
The SHA-256-verified xlrd 2.0.2 standalone reader ran under an isolated,
loopback-only network namespace. An independently transcribed read of
November Sheet1 AK7:AK14 matched the selected period and tenor extraction
in A7:A14. Rates for 0.5 through 4 years in 0.5-year steps were 4.72, 4.92,
5.09, 5.21, 5.29, 5.33, 5.36 and 5.38 percent. Birja uses 18:00 New York
on the tenth following-month business slot with two slots of grace and a
50-calendar-day cap. The observed monthly publication supports the
release pattern. The exact monthly cutoff is an operational policy.
[End-of-month Treasury workbook](https://home.treasury.gov/system/files/226/hqmeom_24_28.xls) ·
[Monthly methodology](https://home.treasury.gov/system/files/226/The-XRM-Yield-Curve-Methodology.pdf#page=14) ·
[Audited reader release](https://pypi.org/project/xlrd/2.0.2/)

| Category | Observation | Accepted example UTC | Exclusive expiry and refused example UTC |
|---|---|---|---|
| Treasury CMT | 2026-12-03 | 2026-12-06 19:46:18 | 2026-12-07 23:00:00 |
| Corporate HQM | 2026-11-30 | 2026-12-06 19:46:18 | 2026-12-16 23:00:00 |

The separate policy calendars cover November 25, 2026 through January 31,
2027, using eligible weekdays and published market and federal closings.
An expired replay refused the Treasury at its exact boundary while the
corporate price still qualified. At the corporate boundary it also refused.
The clock supplied to the offline evidence run measures source qualification.
Trading hours and price availability are handled by the later trading phase.
[Federal holiday schedule](https://www.frbservices.org/about/holiday-schedules/) ·
[SIFMA market recommendations](https://www.sifma.org/resources/general/holiday-schedule)

## Independent price reconstruction

Valuation date 2026-12-06 in New York. Sum the present values of remaining
nominal contractual coupon and principal amounts. Subtract accrued interest
from dirty for clean. Scale the unrounded dirty price by minimum face divided
by 100, then round the cash once to cents with half-even rounding.

**Treasury CMT YTM proxy `treasury_cmt_ytm_v1`.** The intermediate period is
130 remaining days out of 182. At `(5 + 130/182) / 2` years, linear
interpolation of December 3 CMT par rates of 4.86% and 4.89% at two and three
years gives 4.8857142857%. Use simple interest for the first fraction of the
semiannual period and a semiannual compound step thereafter. Accrued per
$100 is `2.4375 × 52 / 182 = 0.69642857`.
[Treasury XRM §4 Eq. 4.8](https://home.treasury.gov/system/files/226/The-XRM-Yield-Curve-Methodology.pdf#page=24)

| Nominal | Payment | Coupon | Principal | Discount factor | PV |
|---|---|---:|---:|---:|---:|
| 2027-04-15 | 2027-04-15 | 2.4375 | 0 | 0.98285027 | 2.39569752 |
| 2027-10-15 | 2027-10-15 | 2.4375 | 0 | 0.95941317 | 2.33856961 |
| 2028-04-15 | 2028-04-17 | 2.4375 | 0 | 0.93653496 | 2.28280397 |
| 2028-10-15 | 2028-10-16 | 2.4375 | 0 | 0.91420231 | 2.22836812 |
| 2029-04-15 | 2029-04-16 | 2.4375 | 0 | 0.89240219 | 2.17523035 |
| 2029-10-15 | 2029-10-15 | 2.4375 | 100 | 0.87112193 | 89.23555271 |

**Corporate HQM spot model `corporate_hqm_spot_v1`.** Interpolate the November
HQM benchmark at each adjusted cash date on an ACT/365 fixed horizon. The
sub-half-year cash flow uses the 0.5-year rate with simple interest.
Other cash flows use semiannual spot discounting. This is a high-grade
aggregate benchmark estimate. Accrued per $100 is
`2.075 × 17 / 180 = 0.19597222` under the issue's 30/360 rule.
[HQM spot discount conventions](https://home.treasury.gov/system/files/226/hqm_pres.pdf#page=13)

| Nominal | Payment | Coupon | Principal | Spot percent | Discount factor | PV |
|---|---|---:|---:|---:|---:|---:|
| 2027-05-19 | 2027-05-19 | 2.075 | 0 | 4.72000000 | 0.97923275 | 2.03190796 |
| 2027-11-19 | 2027-11-19 | 2.075 | 0 | 4.90136986 | 0.95488206 | 1.98138028 |
| 2028-05-19 | 2028-05-19 | 2.075 | 0 | 5.07369863 | 0.92982962 | 1.92939647 |
| 2028-11-19 | 2028-11-20 | 2.075 | 0 | 5.20013699 | 0.90432730 | 1.87647915 |
| 2029-05-19 | 2029-05-21 | 2.075 | 0 | 5.28320548 | 0.87972025 | 1.82541953 |
| 2029-11-19 | 2029-11-19 | 2.075 | 0 | 5.32649315 | 0.85607300 | 1.77635148 |
| 2030-05-19 | 2030-05-20 | 2.075 | 0 | 5.35728767 | 0.83306150 | 1.72860260 |
| 2030-11-19 | 2030-11-19 | 2.075 | 100 | 5.37824658 | 0.81061529 | 82.74355623 |

An independent 80-digit Decimal calculation, using separate interpolation
and exponential discount expressions, agreed with both replayed clean,
dirty and accrued values to eight decimal places and both minimum cash
amounts to cents. Rounded table rows are for inspection. Totals used the
unrounded factors.

## Offline replay receipt

Two invocations produced byte-identical complete results. Both verified a
loopback-only network namespace and used the locked Python environment.
Run from `backend/` after preparing that environment.

```bash
set -eu
input=../.planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json
as_of=2026-12-06T19:46:18+00:00
replay_dir=$(mktemp -d)
for attempt in first second; do
  unshare --net -- sh -c '
    set -eu
    python3 -I -c "import socket; assert {name for _, name in socket.if_nameindex()} == {\"lo\"}"
    exec ./.venv/bin/python -m app.tasks.bond_qualification replay --input "$1" --as-of "$2"
  ' sh "$input" "$as_of" > "$replay_dir/$attempt.json"
done
cmp "$replay_dir/first.json" "$replay_dir/second.json"
sha256sum "$input" "$replay_dir/first.json"
```

| Scope | SHA-256 |
|---|---|
| Accepted input and output's input digest | `a963fe962657af567cb3ba437876dc2ed651989c0efc162ee3d547a2297bd4ff` |
| Either complete replay output | `2edcd05ba6aa266ebf446569ca159879636f4c91ad6b41cddf914c156b59bba6` |
| Treasury normalized terms revision | `6bbacad79dbba7dff47694a4fb247d580fd4aa09f367a612714847ac8aa96fd4` |
| Corporate normalized terms revision | `72870f1444b81d65077a762b969ae4549736cf01e19eb41833e23a40479665ec` |

## Handoff

- Phase 29 can use `IssueTerms`, `CurveObservation`, `FreshnessPolicy`
  and `qualify_issue` from the same pure service for admission, price
  labels and exact input provenance. Treat the retained snapshot as historical
  evidence at its recorded clock. Runtime inputs and reviews require renewal.
  `QualificationEvidence.expires_at` bounds use of the inputs. Re-run
  `qualify_issue` at each preview and fill because the valuation date and
  entitlement window can change before that instant.
- During month rollover, collection can name the previous New York month in
  the reviewed `treasury_cmt_month` field. It still makes one request for the
  selected month's feed within the original request budget. Qualification
  independently applies the observation calendar to the data returned.
- Phase 31 can exercise the same qualification rule on both production-target
  cohorts and require an eligible fresh observation and exact source evidence
  before a rollout. Store the observation and model version for fill replay.

[Pure qualification contract](../../../backend/app/services/bond_qualification.py) ·
[Collector and replay entry point](../../../backend/app/tasks/bond_qualification.py)
