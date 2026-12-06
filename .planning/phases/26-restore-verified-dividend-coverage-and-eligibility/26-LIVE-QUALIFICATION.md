---
phase: 26
status: pending
observed: 2026-12-06
---

# Phase 26 live source qualification

The bounded campaign is pending. The 2026-12-05 production observation
found that the featured action and reference grants expired on
2026-12-01 at 21:30:09 UTC. All 9,688 recorded catalog action admissions
had also expired. No action-state row met both the validity and current
health conditions. The separate calendar grant was current when checked.

| Required evidence | Observed result |
|---|---|
| Current private account scope and reviewed use of action data | No current qualifying grant was found in the committed state or the retained local renewal packet |
| REST discovery and exact event lookup | Pending current scope and exact inputs. The current campaign made zero provider requests |
| Finite all-US replay and terminal proof | Pending current replay scope and measured quota |
| AAPL featured event | Public issuer corroboration is available. The exact provider event, verified cutoff and qualifying ownership journal range remain pending |
| ORCL catalog event | The latest published terms located refer to a historical cutoff. A fresh December promotion needs a retained earlier journal or a post-origin event |
| Existing first renewal failure | The service exited 1 during guarded restore. The exact failing assertion was unavailable in the retained records |
| Cash and History comparison | Pending for the live run. The synthetic two-cohort campaign completed with equal financial state |

The retained restore log matched the 2026-11-28 05:13:14 UTC service
exit. It recorded the running restore image and the exact marker
`recovery=false step=guard-or-verification`. A separate restore
succeeded at 16:12:05 UTC that day. [Renewal log summary](26-RENEWAL-REHEARSAL.md)

The November 25 private probes are dated evidence. Public sources
corroborate Apple’s USD 0.27 common-stock dividend with a November 12
record date and November 16 payable date, and Oracle’s USD 0.50 dividend
with October 9 record and October 23 payable dates.
[Apple announcement](https://www.apple.com/newsroom/2026/11/apple-reports-fourth-quarter-results/) ·
[Oracle announcement](https://investor.oracle.com/files/content_files/1q27-pressrelease-September_FINAL.pdf#page=3)

Merck’s announced USD 0.88 dividend has a December 15 ex-date and a
January 8 payable date. It is a possible catalog subject for a later
exact scope and listing review. [Merck declaration](https://www.merck.com/news/merck-announces-first-quarter-2027-dividend/) ·
[Merck ex-date](https://www.merck.com/investor-relations/stock-info/)

The selected private manifest will be named
`phase26-stock-action-qualification.json` in reviewed local custody.
It requires the exact tested source and store bindings, current grants
and field purposes, qualifying event IDs and journal origins, separately
reviewed REST and replay windows, and the private destination. The
manifest is pending those inputs. The command limits the campaign to
15 minutes, 24 combined attempts, eight per cycle and four replay attempts,
subject to any lower currently admitted limit. [Qualification command and contract](26-03-SUMMARY.md#qualification-handoff)

## Renewal recheck on December 5

The operator located the retained renewal tooling and the November 25
owner attestation and measured provider receipt. The previous packet
builder limits local validity to the reviewed rights window and the recent
official directory material. The paper account returned HTTP 200 on a
read-only status check and reported active, unblocked access. The live
Birja scheduler matched the existing deployment and sole-owner scope.
[Prior scope and provider receipt](../21-verify-release-and-activate-stock-trading/21-LIVE-QUALIFICATION.md)

The public reference refresh stopped at the NYSE request. The Nasdaq and
CAT files independently validated for December 4 in New York. The matching
NYSE production file returned HTTP 404. The official index listed
`NYSESymbolMapping_20261205.txt`, which validated for its own date. The
same-date reference check remains pending. [NYSE production index](https://ftp.nyse.com/NYSESymbolMapping/)

The deployed `ad67c34` scheduler runs both ingestion and cash posting under
its enabled stock-actions setting. It lacks the Phase 26 independent
posting switch. The reviewed renewal remains scoped to isolated qualification
until the launch-date policy and cash authority are available in the
deployment. This recheck used one account status read and zero
corporate-action data requests. No new grant was applied.

Production deployment and cash activation belong to Phase 27.

## Public sources before release on December 6

The official reference files passed the repository parsers. Their trade
dates are in New York time.

| Reference | Observed trade date | Parsed rows |
|---|---|---:|
| NYSE Pillar production mapping | December 7, 2026 | 8,481 NYSE and Nasdaq rows after filtering |
| Nasdaq Trader Listed | December 4, 2026 | 5,604 |
| FINRA CAT start of day | December 4, 2026 | 31,781 |
| FINRA CAT end of day | December 4, 2026 | 31,789 |

The NYSE production and public historical sample URLs for December 4
both returned HTTP 404. Same-date reference proof remains pending.
FINRA CAT schedules its next business-day opening file for 06:00 New York
time. On December 7 that is 12:00 Amsterdam time. Recheck the dates in both
the CAT and Nasdaq files after publication.
[NYSE mapping](https://ftp.nyse.com/NYSESymbolMapping/) ·
[Nasdaq Listed](https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt) ·
[FINRA CAT schedule](https://www.catnmsplan.com/reference-data)

Merck's issuer pages confirm a USD 0.88 cash dividend, a December 15
ex-date and a January 8 payable date. MRK is a public candidate for an
exact catalog review. Alpaca event identity, current authority and genuine
ownership journal coverage remain pending. The private Alpaca campaign
made zero requests during this check.
[Merck dividend declaration](https://www.merck.com/news/merck-announces-first-quarter-2027-dividend/) ·
[Merck stock information](https://www.merck.com/investor-relations/stock-info/)
