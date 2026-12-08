# Phase 28 — Qualify bond sources and prices

**Researched** — 2026-12-06

**Confidence** — High for instrument terms and published model conventions. Medium for current admissibility and exact release timing until the execution campaign records dated evidence.

<user_constraints>

## User constraints from CONTEXT.md

### Locked decisions

- D-01: Qualify both an outstanding nominal USD Treasury note or bond and a
  reviewed outstanding U.S. corporate USD fixed-coupon issue. Each category
  needs at least one issue whose minimum buy fits a new $10,000 portfolio.
- D-02: Use free inputs with documented use scope, dated observations and
  source versions. A permitted issue quote or a clearly identified model price
  is acceptable. Keep the Treasury daily curve and monthly Treasury HQM curve
  as candidate inputs subject to qualification.
- D-03: Reproduce the accepted clean prices and establish separate freshness
  limits and grace intervals using observation dates, cadence and applicable
  calendars. Require examples of acceptable and expired inputs.

### Deferred

Phase 29 handles the trading interface, previews and fills. Phase 30 handles
payments, Portfolio and History. Phase 31 handles full release and recovery
verification and live production acceptance.

</user_constraints>

## Summary

Qualify Treasury 4.875% 2029 `91282CRQ6` and Northern Trust 4.150% 2030
`US665859AY02` first. The latter is a USD noncallable senior note with a
$2,000 face minimum and a published instrument-level A+ assessment. Use two
explicitly modeled price bases. Treasury daily constant-maturity par yields
provide an interpolated yield-to-maturity proxy. Treasury's separate monthly
end-of-month HQM series supplies the corporate spot curve. Each requires an
immutable input receipt, contractual cash-flow calculation and a cadence-based
expiry. The planning samples establish feasibility. The Phase 28 campaign
establishes actual qualifying status and minimum dirty cash. [VERIFIED:
retained Treasury sample and official documents below]

## Architectural Responsibility Map

| Capability | Owner | Planned boundary |
|---|---|---|
| Terms and rights review | Read-only qualification runner plus documented issue review | Fetch allowed public inputs, reconcile exact issue and revision, retain only permitted evidence |
| Source freshness and calculation | Pure backend functions | Version clocks, discount conventions and decimal arithmetic. Same replay contract can be called by Phase 29 and Phase 31 |
| Repeatability and independent reference | Local qualification report and fixture tests | Separate one bounded live run from deterministic tests with no network calls |

## Candidate terms

| Field | Treasury note | Northern Trust senior note |
|---|---|---|
| Exact issue | U.S. Treasury `91282CRQ6`, originally auctioned 2026-10-06, dated and issued 2026-10-15 | Northern Trust Corporation `US665859AY02`, CUSIP `665859AY0`, issued 2025-11-19 |
| USD coupon and maturity | 4.875% fixed, April 15 and October 15, first coupon 2027-04-15, stated maturity 2029-10-15 | 4.150% fixed, May 19 and November 19, first coupon 2026-05-19, stated maturity 2030-11-19 |
| Face lot | $100 minimum and $100 multiples | $2,000 minimum, then integral $1,000 increments |
| Accrual and payment | Actual days in the contractual semiannual period. Principal and interest move to the next Fed business day when required, without extra interest | 30/360 with twelve 30-day months. Pay next New York banking business day when required, without extra interest |
| Entitlement and restrictions | Capture the specific payment and entitlement convention before admission. The TreasuryDirect four-business-day closed-book window is venue-specific. If using it as Birja's conservative simulator protection, document and test that choice. Verify current note status, original terms and any reopening entries | May 4 and November 4 at close of business, even on a non-business day. Start with a conservative hold from cutoff until payment when no contractual adjustment is implemented. Senior unsecured, book-entry, noncallable. Recheck current issue and rating against amendments and issuer/trustee filings |

[VERIFIED: original candidate row from the retained Fiscal Data sample, including
`dated_date`, `first_int_payment_date`, `int_rate`, `min_bid_amt`,
`multiples_to_issue` and U.S. flags]. [Treasury auction dataset](https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/) ·
[Treasury notes](https://treasurydirect.gov/marketable-securities/treasury-notes/) ·
[31 CFR Part 356, § 356.30 and Appendix B](https://www.govinfo.gov/content/pkg/CFR-2025-title31-vol2/xhtml/CFR-2025-title31-vol2-part356.html) ·
[TreasuryDirect closed-book rule](https://www.treasurydirect.gov/indiv/help/treasurydirect-help/user-guide/201-210/) ·
[Fedwire guide, p. 29](https://www.frbservices.org/wp-content/uploads/fedwire-services-securities-guide.pdf#page=29).

[CITED: Northern Trust 424B5, 2025-11-19 closing 8-K, executed indenture § 2.4,
§ 2.5 and Note annex, annual report Note 12, and September 2026 Fitch exact issue
rating]. [Prospectus](https://www.sec.gov/Archives/edgar/data/73124/000119312525280388/d94936d424b5.htm) ·
[8-K](https://www.sec.gov/Archives/edgar/data/73124/000119312525288182/d830310d8k.htm) ·
[Indenture](https://www.sec.gov/Archives/edgar/data/73124/000119312525288182/d830310dex41.htm) ·
[Annual report](https://www.sec.gov/Archives/edgar/data/73124/000007312426000016/ntrs-20251231.htm) ·
[Fitch issue report](https://assets.fitchratings.com/downloadFile?reportType=doddFrank&sfReport=false&slug=banks%2Ffitch-affirms-northern-trust-corporation-idrs-at-aa-f1-outlook-stable-09-03-2026).

Use the 2030 note first. If it fails the current status review, the same
issuer's 5.300% Senior Notes issued November 10, 2026 provide a backup candidate.
Qualify exact current issue rating, denominations, terms, restrictions and
price independently. Start with a single admitted issue in each category.
[CITED: Northern Trust November 2026 8-K and executed supplement].
[Backup issue 8-K](https://www.sec.gov/Archives/edgar/data/73124/000119312526455429/d120704d8k.htm) ·
[Backup issue indenture](https://www.sec.gov/Archives/edgar/data/73124/000119312526455429/d120704dex41.htm).

## Sources and documented use

| Input | Fetch and use review |
|---|---|
| Treasury auction | Use Fiscal Data v2 as the primary current contract. Compare exact CUSIP rows with the legacy endpoint during overlap, and use legacy explicitly for pre-October 2026 coverage only if v2 history is absent and legacy terms are complete. Preserve announced, dated, issue, first interest, reopening and maturity semantics separately. Require a finalized issued row. A null coupon in a pre-auction row and conflicts across overlapping finalized records block the affected candidate. Fiscal Data's API documents open collection, adaptation and redistribution. Confirm any source-specific identifier exception with the evidence record. [CITED: Fiscal Data API documentation and transition notice] |
| Treasury CMT and HQM | Use Treasury-generated published tables and keep exact used observations and checksums, subject to recorded free collection, derived-price display and retention scope. Record the publisher and exact file/series. Treasury CMT is a government-produced par series built from indicative inputs. HQM is Treasury's aggregate model output. Use those published results, and exclude underlying market quotes and third-party material. The U.S. Copyright Office's § 105 guidance concerns federal government works. Check the specific first-party files and any applicable notices during qualification. [CITED: USCO; Treasury CMT methodology; Treasury HQM methodology] |
| Corporate terms | Review a small number of public EDGAR filings manually or with documented SEC Fair Access. Capture accession, exhibit/section and normalized facts. SEC documents free access and reuse for EDGAR filings, with exceptions for some materials. Use the filed issue identifier within the review. Prefer an internal stable issue key and issuer/contract terms for the later UI when identifier display rights are unresolved. [CITED: SEC FAQ and dissemination policy] |
| Corporate credit review | Use a current issuer or agency issue-level assessment as eligibility evidence. A public Fitch page verifies the exact issue was A+ at its report date. Link to it, avoid retaining or distributing rating feeds or report text, and retain only the source link, checked date and internal eligibility outcome within applicable documented scope. Verify current status and any intervening event notices before admitting. [CITED: Fitch report and issuer ratings page] |

[Fiscal Data API license](https://fiscaldata.treasury.gov/api-documentation/) ·
[Transition and versions](https://fiscaldata.treasury.gov/featured-content/treasury-auctions-data-updates-enhancements/) ·
[USCO § 313.6(C)](https://www.copyright.gov/comp3/chap300/ch300-copyrightable-authorship.pdf) ·
[SEC FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) ·
[SEC site dissemination](https://www.sec.gov/about/privacy-information#dissemination) ·
[SEC automated data access](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) ·
[Issuer credit ratings](https://www.northerntrust.com/united-kingdom/about-us/investor-relations/credit-ratings-analyst-coverage).

Use one bounded, logged campaign during execution with a fixed source allowlist,
bounded byte limits and request timeouts, small fixed request budget, no credentials,
and no background refresh or test-suite network dependency. Record acquisition
UTC, source observation date or period, immutable version/digest, expected
cadence, use scope, validations, and refusal reason when not admitted.
Check both price inputs live in the campaign. Obtain any independent archived
observations needed for cadence without waiting for a full monthly cycle.

## Pricing and calendars

1. **Treasury model.** Linearly interpolate the bracketing CMT tenors at
   remaining term, using an explicit term convention, then apply the single
   benchmark yield as a YTM proxy to the eligible note's cash flows. Use the
   Treasury first-partial-period convention from XRM § 4, Equation 4.8, or the
   corresponding Treasury auction appendix after checking the precise date
   conventions. Label the model as a CMT-based estimate. Do not treat each par
   yield as a zero rate or reuse the original auction price as a live mark.
   The retained 2026-12-03 row has 4.86% and 4.89% at two and three years.
   [VERIFIED: retained official daily CMT XML]. [Daily XML](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) ·
   [Treasury CMT FAQ](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/interest-rates-frequently-asked-questions) ·
   [XRM § 4](https://home.treasury.gov/system/files/226/The-XRM-Yield-Curve-Methodology.pdf#page=22).
2. **Corporate model.** Use direct EOM HQM spot rates mapped to each future
   payment horizon with versioned interpolation. HQM blends A, AA and AAA
   corporate issues. It estimates the high-grade benchmark, without an
   individual issuer liquidity or spread adjustment. Treasury's spot convention
   uses semiannual compounding at and beyond half a year and simple interest
   below a half-year. For `t < 0.5`, prescribe a 0.5-year spot proxy for the
   otherwise uncovered short rate, label it as model policy and test the
   half-year boundary. Use positive, finite discount factors. Hold any
   cash-flow horizon beyond approved coverage or any missing input. The retained
   EOM workbook observation is November 2026. Preserve the file SHA, labeled
   observation period, sheet/cell coordinates and independently transcribed
   decimal cells required for the selected schedule. Use the reviewed,
   offline extraction procedure below. A distinct IRS monthly
   **average** series is a research alternative with new semantics and
   model version. [CITED: Treasury HQM XRM; retained EOM sample].
   [HQM data](https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/) ·
   [EOM workbook](https://home.treasury.gov/system/files/226/hqmeom_24_28.xls) ·
   [Treasury spot discount formula](https://home.treasury.gov/system/files/226/hqm_pres.pdf#page=13) ·
   [IRS alternative](https://www.irs.gov/retirement-plans/monthly-yield-curve-tables).
3. **Money and repeatability.** Sum discounted cash flows per $100, including
   final principal exactly once, to get dirty price. Subtract issue-specific
   accrued interest for clean price. Keep nominal coupon/accrual dates distinct
   from adjusted cash dates and ownership cutoffs. Set explicit valuation date,
   benchmark observation date or month, terms/digest and model version.
   Calculate the minimum virtual cash as dirty price × face / 100 with decimal
   strings and one explicit half-even cents boundary. Reproduce the clean price
   and affordability from archived inputs and an independently tabulated
   cash-flow/discount calculation. Test regular coupon, accrued and clean/dirty
   reconciliation, maturity principal, calendar boundaries and unsupported
   inputs. [CITED: CLAUDE.md money rules; 31 CFR Part 356 Appendix B; XRM § 4
   and § 14; filed corporate indenture].
4. **Treasury expiry candidate.** The daily publisher ordinarily posts by
   18:00 New York time on a trading day. The prior 2026-12-06 fetch ended with
   December 3 although its HTTP Last-Modified header said December 4. Consider
   a single missed publication day of grace after reviewing actual recent dates
   and the official table. Compare to the expected completed observation at
   the explicit clock. A weekend consumes no observation slots. Demonstrate
   that a wall-clock refresh of the same XML does not extend eligibility.
   [VERIFIED: retained XML and headers]. [Treasury methodology](https://home.treasury.gov/policy-issues/treasury-borrowing/interest-rate-statistics/treasury-yield-curve-methodology).
5. **Corporate expiry candidate.** Compare release periods. November EOM was
   reachable by December 6. Treat each month as its own dated observation.
   Determine a finite New York release deadline from documented frequency
   and available dated samples, then cap grace and total age separately.
   A starting design is the next month's 10th US business day plus two business
   days of grace, with a 50-calendar-day absolute observation cap. Validate or
   revise these values with observed evidence before binding the policy. Treasury
   has no verified fixed EOM posting deadline in the reviewed methodology, so
   label any operational cutoff as Birja policy. An older observation beyond its
   admitted deadline cannot be replaced by retrieval time or the average series.
   [CITED: Treasury HQM monthly publication description]. [XRM § 2](https://home.treasury.gov/system/files/226/The-XRM-Yield-Curve-Methodology.pdf#page=14).

Treat publication calendar, bond payout calendar and order hours as distinct
inputs. Use authoritative Fed service dates and verify publication observations.
For payment use the Fed business-day and New York banking definitions
confirmed for the chosen issues. Use SIFMA's recommendations as corroboration
for market days where relevant. These recommendations are distinct from a
publisher service contract. Hold on unknown calendar range, future observation,
changed terms, unavailable evidence or retried stale response.
[CITED: Treasury methodology, indenture, SIFMA publication and Fed schedule].
[SIFMA calendar](https://www.sifma.org/resources/general/holiday-schedule) ·
[Fedwire schedule](https://www.frbservices.org/resources/financial-services/fedwire-securities-resources/fedwire-securities-service-schedule-fedpayments-manager-securities-hours-availability/).

### HQM workbook extraction

Use the official pure-Python xlrd 2.0.2 wheel as a standalone reader in a
network-isolated process. It has no runtime dependencies. The archive hash
and package metadata were verified. PyPI supplies no provenance attestation
for this wheel. Use the existing temporary copy, or retrieve the exact
wheel URL once if the copy is unavailable. Add no installed dependency,
repository file or lockfile entry. [PyPI release](https://pypi.org/project/xlrd/2.0.2/) ·
[Official wheel](https://files.pythonhosted.org/packages/1a/62/c8d562e7766786ba6587d09c5a8ba9f718ed3fa8af7f4553e8f91c36f302/xlrd-2.0.2-py2.py3-none-any.whl).

Set `hq_workbook` to the freshly collected bounded XLS for this campaign.
Verify the wheel hash and record the workbook hash before reading `Sheet1`.
The sheet title identifies end-of-month spot rates in percent. The fourth row
starts each year, the fifth row lists the months, and column A lists maturities.
Use these labels to locate the chosen year and month, then read the required
spot rates by tenor and record their coordinates. In the example command, replace
`2026` and `Nov` with the selected period.

```bash
xlrd_wheel=/tmp/birja-phase28-xlrd-2.0.2-py2.py3-none-any.whl
printf '%s  %s\n' ea762c3d29f4cca48d82df517b6d89fbce4db3107f9d78713e48cd321d5c9aa9 "$xlrd_wheel" | sha256sum --check &&
sha256sum "$hq_workbook" &&
unshare --net -- python3 -I -c '
import sys
from decimal import Decimal

sys.path.insert(0, sys.argv[1])
import xlrd

book = xlrd.open_workbook(sys.argv[2], on_demand=True)
sheet = book.sheet_by_name("Sheet1")
assert "End of Month Spot Rates, Percent" in sheet.cell_value(1, 0)
year = ""
columns = []
for col in range(2, sheet.ncols):
    year = str(sheet.cell_value(3, col) or year)
    if year == sys.argv[3] and sheet.cell_value(4, col) == sys.argv[4]:
        columns.append(col)
assert len(columns) == 1
col = columns[0]
for row in range(6, sheet.nrows):
    tenor = sheet.cell(row, 0)
    rate = sheet.cell(row, col)
    if tenor.ctype == xlrd.XL_CELL_NUMBER and rate.ctype == xlrd.XL_CELL_NUMBER:
        print(f"row={row + 1} col={col + 1}", Decimal(str(tenor.value)), Decimal(str(rate.value)))
' "$xlrd_wheel" "$hq_workbook" 2026 Nov
```

Compare each used row, column and decimal rate with a separate direct
cell-address read of the same workbook and the manually prepared normalized
input. Retain the selected period, coordinates, workbook digest and approved
decimal strings. Refuse an empty period or a missing required tenor.

The retained planning workbook SHA-256 was
`b87130e49820b895742d21767f9771799c631cc4e92e4504ac5159a564385a01`.
In this sample November 2026 had AK7 = 4.72%, AK10 = 5.21% and AK16 = 5.43%.
The December column AL was blank. These values demonstrate extraction.
The execution campaign must retrieve and qualify its own current observations.

## Standard stack and existing patterns

- Use locked Python 3.14, `Decimal`, `datetime` and `zoneinfo`; parse
  bounded Treasury JSON/XML with existing primitives. Use existing
  `httpx` 0.28.1 and local fixture testing with `pytest` 9.1.1 and `respx`
  0.23.1. [VERIFIED: `backend/pyproject.toml`, `backend/uv.lock` and
  Python 3.14.9 available locally]. New package audit is inapplicable because
  no new package is proposed. System Python 3.12 is separate from target.
- Reuse decision-with-reason and expiry evidence from
  `backend/app/services/stock_admission.py` and validation boundaries from
  `stock_quote_rules.py`. Use the precision pattern from `stock_trade_math.py`
  without stock-specific quantity or fee logic. Keep a small new module for
  pure bond price/qualification rules and a standalone replay/qualification
  entry point. The existing `deploy/tests/run-portfolio-validation.py`
  is a later release harness reference. [VERIFIED: repository code].
- The default sandbox lacked DNS for a new direct auction query at research
  time. There are retained anonymous Treasury samples from milestone research.
  Published SEC texts and methodology were available through official web
  sources in this review. A recorded live fetch using actual routable public
  endpoints remains a Phase 28 execution check. [VERIFIED: tool probe and
  retained source payloads]. None of these research checks used accounts or
  production.

## Project constraints from AGENTS.md

Use the GSD artifacts, shared precision rules and focused isolated
verification. Mock network at the HTTP boundary in automated tests.
Keep this phase in the read-only local qualification scope.
Retain an honest blocked outcome for a category lacking eligible
data rather than inferring a quote or allowing unavailable inputs.

<phase_requirements>

## Phase requirements

| ID | Research support |
|---|---|
| BOND-01 | Two exact issue identities with primary-source terms, supported cash flows, an eligibility review, and a $10,000 minimum dirty-cash proof for each |
| BOND-02 | Bounded current public reads, free-use receipt, version and observation evidence for both cohorts, two reproduced clean prices, and source-specific expiry |

</phase_requirements>

## Validation Architecture

| Purpose | Existing or planned check |
|---|---|
| Fast offline suite | From `backend/`, `uv run --locked pytest -q tests/test_bond_qualification.py` using the locked test config and targeted new cases on the isolated test stack |
| BOND-01, terms and lots | Admission cases for eligible output, original vs reopening/null/conflicting Treasury records, matched noncallable corporate terms and valid current evidence, coupon dates/cutoffs, and affordable minimum dirty cash |
| BOND-02, provenance and reproducibility | Deterministic Decimal golden vectors plus date cases for daily and monthly acceptance/expiry, a holiday crossing, future observations, version mismatch, and repeated retrieval of an old row |
| BOND-02, public sources | One standalone bounded campaign outside ordinary tests. Verify both issue terms and dated rates, note actual rights scope and hashes, replay the exact retained normalized inputs twice and reconcile to an independent cash-flow table for both categories |
| Handoff | Standalone value/reason contract, deterministic fixtures and a dated receipts schema for Phase 29 shared arithmetic and later Phase 31 actual-host verification |

Plan the new tests alongside the qualification code and run the focused suite
per implementation task. Run the full focused suite and live evidence replay at
Phase 28 acceptance. Repository-wide required CI applies when a release
candidate reaches the relevant branch gate.

## Remaining qualification decisions

The bounded execution run must settle current issue status, evidence age and
terms review cadence, exact source versions and permissions, documented
Treasury cutoff convention, accepted publication clocks and price replay. If an
issue or input fails, attempt only a documented eligible substitute within the
same category and report the blocking evidence if every candidate fails.
Confidence is high for the public methodology, filed terms and model choices.
The actual admission decision belongs to Phase 28 execution.
