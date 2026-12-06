# Phase 26 source coverage audit

| Source | ID | Scope item | Tasks | Status |
|---|---|---|---|---|
| Goal | ROADMAP | Verified eligibility for featured and supported catalog stocks | 26-02-01 through 03, 26-05-01 and 02, 26-06-02 | Covered |
| Goal | Success 1 | Current live ordinary USD event for each path with stable identity, exact terms, source and revision | 26-02-01 through 03, 26-06-01 and 02 | Covered. Live proof pending execution |
| Goal | Success 2 | Impending expiry, quiet versus stall, authorized bounded refresh and saved progress | 26-03-01 and 02, 26-04-01 and 02, 26-06-02 | Covered |
| Goal | Success 3 | Stale, incomplete or conflicting evidence withholds new eligibility | 26-02-01 through 03, 26-03-02, 26-05-01 and 02 | Covered |
| Goal | Success 4 | Fixed New York payable lower bound and historical ownership with split and cutoff semantics | 26-01-01, 26-05-01 and 02 | Covered |
| Requirement | DIV-06 | Featured and catalog ordinary USD facts, retained identity/revision and live qualification | 26-02-01 through 03, 26-05-02, 26-06-02 | Covered |
| Requirement | DIV-07 | Effective expiry, bounded current authority, restart recovery, quiet/stalled distinction and refusal | 26-02-03, 26-03-01 and 02, 26-04-01 and 02, 26-06-02 | Covered |
| Requirement | DIV-08 | New York launch-date persistence and verified historical quantity | 26-01-01, 26-05-01 and 02 | Covered |
| Research | Source contract | Distinct REST discovery and known-ID access, inclusive pages, separate finite all-US replay and terminal proof | 26-02-02, 26-03-01 and 02, 26-06-02 | Covered |
| Research | Source contract | Reviewed wire semantics, exact corroboration and ambiguous holds, stable issue, dated alias, calendar and immutable revision | 26-02-01 through 03, 26-05-01, 26-06-02 | Covered |
| Research | Requalification | Fresh exact observation tied to current scope and the unchanged revision, matched resolution and entitlement, with held later uncertainty and current cash refusal | 26-02-02 and 03, 26-04-02, 26-05-01 | Covered |
| Research | Isolation | Independent default-off posting, due regression and existing isolated payout scenarios | 26-01-01 through 03, 26-05-02, 26-06-01 and 02 | Covered |
| Research | Coverage | Exact completed frontier, independent latest activity, frozen known-ID/page evidence and terminal replay witness across restart, bounded rejected-token recovery, shared limits and feasibility checks | 26-03-01 and 02, 26-04-01 | Covered |
| Research | Renewal | Diagnose actual one-off failure, inspect limiting expiry, recur within current authority and rehearse exact replacement retaining corroboration | 26-04-01 and 02, 26-06-02 | Covered. Actual failure diagnosis pending permitted evidence |
| Research | Ownership | Calendar-derived exclusive cutoff, both coverage bounds, processed split epoch, retained snapshots and existing historical fill resolution | 26-05-01 and 02 | Covered |
| Research | Handoff and testing | Separate forecast, held, launch-excluded and verified, guarded PostgreSQL, exact candidate recovery, and a source-only live invocation with checked catalog journal origin | 26-03-03, 26-05-02, 26-06-01 through 03 | Covered |
| Context | D-01 | Exact verified evidence for both stock paths under current private review and source scope | 26-02-01 through 03, 26-03-02, 26-05-01, 26-06-01 and 02 | Covered |
| Context | D-02 | Observable expiry/stall, quiet success, bounded restart and renewed proof | 26-02-03, 26-03-01 and 02, 26-04-01 and 02, 26-06-02 | Covered |
| Context | D-03 | Fixed date controlled by scheduler release configuration with inclusive payable bound | 26-01-01, 26-05-02, 26-06-03 | Covered |
| Context | D-04 | Quantity and retained history at verified cutoff with existing split treatment | 26-05-01 and 02, 26-06-03 | Covered |
| Context | D-05 | Phase 26 source and eligibility only, with Phase 27 contract | 26-01-01 through 03, 26-03-03, 26-05-02, 26-06-01 through 03 | Covered |

## Dependencies

| Wave | Plans | Predecessors and ownership |
|---|---|---|
| 1 | 26-01, 26-02 | Independent settings/posting and source/persistence files. |
| 2 | 26-03 | Requires 26-01 posting controls for the qualification command and 26-02 changes to the adapter, action task and monitoring tests. |
| 3 | 26-04, 26-05 | Operations reads 26-03 status. Eligibility reads 26-01 config and 26-02/03 source and coverage contracts. Operations and eligibility own different files. |
| 4 | 26-06 | Requires the operations rehearsal and eligibility contract. Performs integration review and the explicit source-only qualification checkpoint. |

Serialize guarded tests that use the same local database and Redis ports.
Use 26-VALIDATION.md as the sampling contract. Plans identify the named tests
and observable evidence. No missing test framework requires a Wave 0 plan.

Phase 27 owns the real launch date, production scheduling/activation, cash and
History, corrections and first real credit. The plans preserve retained cash
and split anchors, historical snapshots and existing trade resolution. The
first-failure cause and current real authorization, exact qualifying events,
effective coverage and quota remain conditional on the explicit checkpoint.
