# Phase 26 action renewal rehearsal

## Production observation

The original 2026-12-04 read-only observation on v0.10.0 (`ad67c34`)
recorded lapsed action and reference grants, stale coverage and no dividend
entitlements or payments. The 2026-12-05 follow-up inspected admissions,
unit state and retained receipts. [Dated production baseline](../../PROJECT.md#current-milestone-v16-live-stock-dividends)

- `birja-stock-first-renewal.service` started on 2026-11-28 at 05:10:12 UTC
  and exited with status 1 at 05:13:14 UTC. Its persistent one-shot timer
  is elapsed with no future trigger. The separate calendar timer was waiting
  for its next run.
- The unit and exact invocation journal retained zero records. A private
  restore log matched the exit time to within one second. It included
  running restore-image attestation and the guarded failure marker
  `recovery=false step=guard-or-verification`. The wrapper runs guarded
  restore before writing its final catalog restore receipt. These facts
  establish the failing restore stage. The exact underlying assertion
  and exception are unavailable. Diagnosis at that level requires the
  matching unredacted private restore failure detail or a reproduction
  against the same reviewed inputs.
- A separate success receipt on 2026-11-28 at 16:12:05 UTC matched the
  snapshot, release, revision 0028 and selected bundle. It establishes
  that later restore result.
- At inspection, featured actions generation 2 and reference generation 3
  had expired at 2026-12-01 21:30:09 UTC. All 9,688 recorded catalog action
  admissions and the one catalog coverage row were expired. The canonical
  action state table had no row with both a current deadline and current
  health. The calendar lease was current until 2026-12-06 04:20:29 UTC.
- The retained first-renewal packet also has expired authority. Its
  recorded upper review bound was 2026-12-01 22:30:00 UTC, separate from
  the committed grants.

The follow-up was read-only. Current source authorization and actual
provider coverage remain separate measurements for Plan 26-06.

## Isolated replacement result

The rehearsal used one guarded disposable PostgreSQL store at revision
0028, its isolated Redis and two synthetic cash dividend events. A real
authenticated migrator applied the exact reviewed catalog and calendar
packets. A real authenticated scheduler ran both collectors against mocked
provider responses. The private command separately passed its PostgreSQL
read-only and projection tests.

| Step | Measured result |
|---|---|
| Before expiry | Featured and catalog source coverage completed. The retained journal qualified two shares for each dividend. |
| Missed renewal | With the old action and calendar leases expired, the scheduler refused work and issued zero mock provider requests. Event and economic snapshots still matched the baseline. |
| Refused or reviewed replacements | An expired packet, an expired predecessor in the current revocation list and wrong catalog or calendar packet digests refused. Preview left the same grants and session rows unchanged. |
| Exact applied replacement | The expired catalog grant stayed retained in its old window. The reviewed replacement kept the exact event corroboration. Calendar authority and 272 matching sessions committed together. Featured authority advanced its own generation. |
| Resumed collection | Both collectors performed exact known-ID checks and published completed coverage. Each fresh observation carried the new grant and sweep key and linked to its original revision. The original journal origin and cutoff remained usable. |
| Retained accounting | Both original entitlement IDs, quantities and fingerprints matched after rederivation. The economic snapshot and event/revision and resolution identities matched throughout. The restricted cash procedure refused both rollover inputs. |

This rehearsal verified a synthetic first missed renewal and recovery.
The same-store fixture starts with unposted dividends and preserved
ownership, and the earlier action-resolution tests separately cover
retained hold disposition. Phase 27 can adopt the recurrence with the
existing release and private approval procedure. [Recurring action procedure](../../../deploy/STOCK-DATA-ADMISSION.md#recurring-action-source-review)
