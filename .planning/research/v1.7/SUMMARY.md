# Birja v1.7 research summary

**Project** Birja · **Domain** Private fixed-income trading simulation · **Researched** 2026-12-06 · **Confidence** Medium-high

## Executive summary

Support a curated set of outstanding fixed-coupon USD Treasury notes and bonds and reviewed U.S. corporate issues. Each issue trades in the selected private portfolio using its existing virtual USD. Holders see the position, value, coupons and principal repayment in the existing Portfolio and History. The owner accepts explicitly labelled prices calculated from market yields.

Start with Treasury Fiscal Data terms and the daily nominal Treasury par curve for government issues. For suitable A, AA or AAA corporate issues, verify terms in issuer filings and use a dated price calculated from Treasury's monthly high-quality market (HQM) spot curve. HQM represents a credit-quality group. The resulting price estimates the reviewed issue's cash flows against that benchmark. Phase 28 must independently reproduce a price for one real issue in each category and establish data scope, timely access and the supported terms before enabling execution. [Treasury auction terms](https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/) · [Treasury curve methodology](https://home.treasury.gov/policy-issues/treasury-borrowing/interest-rate-statistics/treasury-yield-curve-methodology) · [HQM data](https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/)

The main accounting risk is paying or valuing the same coupon twice when a sale falls between record date and payment. Version the terms and price evidence, bind previews to the exact economic inputs, and derive payments from the historical face amount at the contractual cutoff. Use exact cash reconciliation and replay in isolated tests with controlled dates. Use a separate production acceptance check to prove buy and sell for both categories using current qualified source inputs. [FINRA accrued interest and coupon adjustment](https://www.finra.org/rules-guidance/rulebooks/finra-rules/11620) · [Birja architecture research](ARCHITECTURE.md)

## Key findings

### Sources and stack

| Input | Recommended starting point | Phase 28 evidence |
|---|---|---|
| Treasury issue terms | Treasury Fiscal Data auction records with original issue and reopening reconciliation | Check the legacy and replacement dataset coverage, validate all required terms and retain dated revisions. The anonymous sample included a complete note and a recent row with a null coupon. |
| Treasury price inputs | Daily Treasury nominal par curve and a disclosed calculation for the individual issue | Pin the remaining-maturity approximation or derive discount factors before discounting individual cash flows. Measure calendar and publication grace. The December 6 XML sample ended at December 3 while its HTTP Last-Modified header said December 4. |
| Corporate issue terms | Curated SEC filings and issuer or trustee notices | Verify current credit eligibility, regular payment schedule, day count, record dates, minimum and increments and any provisions that can affect principal or coupon. Confirm an issue fits ordinary Birja starting funds. |
| Corporate price inputs | Direct monthly Treasury HQM end-of-month spot curve for the supported high-grade cohort | Confirm model and compounding, date convention, allowed ages and maturity coverage. On December 6 the HQM workbook reached November and the Treasury Nominal Coupon workbook reached October. A future paired-spread model would use one common observation month. |

Use the existing HTTP and validation code, Python `Decimal`, PostgreSQL and scheduler. Keep issuer terms and the dated benchmark or price inputs in a reviewed, replayable format. A reviewed normalized government workbook import is enough to start. Add automatic workbook parsing only if needed. Public access was observed for the government inputs. Verify scope for display, derivation and retention on each adopted source, including third-party identifiers and ratings. An automated free per-issue quote path remains unverified. FINRA's covered API and separately licensed TRACE products have their own terms. [Source comparisons and anonymous probes](STACK.md)

### Product and accounting

- Add issue search to Markets by issuer and supported issue identifier. Display coupon, maturity, applicable lot, clean USD price per $100 face, source, observation date and price type. Each modeled price shows its method. Preserve a clear distinction between coupon rate and displayed yield.
- Preview buys and sells in face amounts that respect the issue's minimum and increments. Show the clean amount, accrued interest, any applicable signed coupon adjustment, and exact USD debit or credit. Recommend immediate virtual settlement and zero fees as explicit simulator conventions for requirements approval.
- Show bond exposure in Portfolio and show fills, coupons and principal repayments in private History. Keep cash and observed values visible when a mark is unavailable and identify the overall valuation as incomplete. On payment or redemption, move value to cash without duplicating unpaid entitlement or principal.
- Start with supported fixed-coupon bullet issues. Defer special instrument classes, real routing or settlement, taxes and modeled call or default settlements. An unresolved contractual event holds affected trade, mark or payment actions. A temporary price outage can coexist with a verified contractual cash obligation. [Feature and payment research](FEATURES.md) · [Failure and recovery cases](PITFALLS.md)

### Architecture

Extend the common registry, holdings, fills and shared account and replay checks with an explicit bond asset class. Keep versioned issue terms, typed observations, face movements and payment facts in bond-specific records. Confirm against owned cash and position atomically. Use a durable obligation key and the existing restricted scheduler pattern so a retry, restart or restore produces the same cash, face and History. Cover races with other asset classes and portfolio closure. Extend the explicit Portfolio and History types, filters and cursors. Keep old snapshot meaning intact and proof-test the 0029 schema successor with the stock dividend scheduler and existing recovery rules. [Repository integration map](ARCHITECTURE.md)

### Critical pitfalls

1. **Stale inputs appear current after refresh.** Preserve observation and retrieval times separately. Recheck source age and terms at confirmation and require a new preview when relevant inputs change.
2. **Cash settles on the wrong amount.** Use explicit price-per-$100 and face units, verified issue lot rules and period conventions, and the project's half-even cash rounding boundary.
3. **Coupons are paid or valued twice.** Preserve the owner at the defined cutoff and verify any between-record-and-payment settlement adjustment. Keep final coupon and principal distinct and clear face when principal is paid. Serialize payment, execution and portfolio closure using the same account boundary.
4. **CI passes with an unavailable deployed source.** Keep deterministic accounting and restore in isolated CI. Verify actual admissions, runtime configuration, observation freshness and both-category trading on the serving deployment before closure. [Minimum regression matrix](PITFALLS.md)

## Implications for roadmap

| Phase | Deliverable | Why this order |
|---|---|---|
| **28 · Qualify bond sources and prices** | A supported Treasury issue and corporate issue with reproduced prices, verified terms, source provenance and use scope. Pin price units, model and freshness rules, lifecycle cutoffs, and a repeatable availability check. | Trading depends on an admissible issue and reproducible price for each category. |
| **29 · Trade bonds in existing portfolios** | Minimal discovery and preview/confirm, typed positions, exact cash and lot handling, re-preview, and immutable fill receipts for both categories. Test concurrent cash use, retries and changed inputs on the candidate stack. | Establish owned face movements and the shared cash contract before paying obligations. |
| **30 · Settle coupons and redemption** | Durable coupon and principal posting with the restricted scheduler, combined valuations and mixed History. Verify cutoff sales, coupon adjustments, payments on nonbusiness days, maturity and closed portfolios using a deterministic clock. | Both payment ownership and value reconciliation depend on the face and cash movements from Phase 29. |
| **31 · Verify recovery and production trading** | Promote the exact release after CI proves a PostgreSQL upgrade from 0029, authorized runtime roles, encrypted restore and replay. After authorized deployment, record a real-source simulated buy and sell in each category, reconcile cash, position and History, and verify scheduler/data readiness. | Production round trips and successor recovery demonstrate that the integrated release works. Deterministic isolated evidence covers coupons and maturity before an ordinary production payment falls due. |

### Research flags

- **Phase 28** needs targeted source research on the replacement auction schema, observed publication cadence, release-use scope, real corporate candidates and model fixtures.
- **Phase 29** can follow the existing portfolio-bound transaction and replay patterns once source semantics and settlement policy are fixed.
- **Phase 30** needs targeted verification of supported issue cutoff, payment, calendar and record-to-payment conventions. Use the established portfolio and History patterns.
- **Phase 31** can extend the existing release harness. Recheck live source coverage and effective configuration when the candidate and deployment are known.

## Confidence assessment

| Area | Confidence | Evidence |
|---|---|---|
| Sources and stack | High for public benchmark access, medium for release eligibility | Anonymous responses and issuer documentation establish candidate inputs. Approved scope, calendar lag and an eligible corporate issue still need release-specific evidence. |
| Features | High for ordinary fixed-coupon mechanics, medium for recommended conventions | Treasury, FINRA and issuer terms establish the core economics. Immediate settlement and zero fees are proposed product decisions. |
| Architecture | High for the current boundaries, medium for the successor | The repository already has shared cash, replay, ownership and recovery patterns. Bond schema, projections and exact 0029 successor evidence remain to be demonstrated. |
| Pitfalls | High for risks and deterministic examples | The documented examples establish observable refusal, cutoff, valuation and restore acceptance. Thresholds, real issues and exact approval scope belong to Phase 28 or the relevant later plan. |

### Gaps to address

- Establish one currently tradable issue per category with complete verified terms, suitable lot and reproducible model outputs. Validate whether a per-issue quote source is usable before adding it.
- Adopt one model per pricing lane at launch. Set observation-age limits, missing-data behavior, publication grace, and terms review intervals against the actual inputs.
- Confirm simulator settlement and fee conventions in the requirements. Pin cutoff, payment-day roll, applicable coupon adjustment and support limits from real terms in phase planning.
- Qualify the successor recovery contract and isolated release proof. Preserve v1.6's open live stock dividend acceptance as carried work. [Dividend handoff](../../milestones/v1.6-OPEN-HANDOFF.md)

## Sources

- Original public-source observations and usage boundaries. [Stack research](STACK.md)
- Instrument terms, day-count and settlement examples. [Features research](FEATURES.md) · [Treasury pricing overview](https://treasurydirect.gov/marketable-securities/understanding-pricing/) · [FINRA delivery](https://www.finra.org/rules-guidance/rulebooks/finra-rules/11320)
- Existing repository contracts and verification examples. [Architecture research](ARCHITECTURE.md) · [Pitfalls research](PITFALLS.md)

---
*Research completed 2026-12-06. Ready for requirements and roadmap drafting.*
