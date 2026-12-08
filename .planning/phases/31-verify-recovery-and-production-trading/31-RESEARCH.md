# Phase 31 — Verify recovery and production trading

**Researched** 2026-12-07

**Domain** Exact PostgreSQL recovery, required release CI, and Birja production acceptance

**Confidence** High for source, interfaces and recovery design. Live target identity and data readiness await their authorized checks.

## User Constraints

- BOND-18 requires an isolated upgrade from populated `0029`, encrypted recovery of existing and bond facts, and exact fill and payment replay. BOND-19 requires production-shaped tests in required CI and a fail-closed check of actual rollout configuration and both categories' usable inputs. BOND-20 requires a serving-release simulated buy and sell in each category and scheduler readiness. Controlled due dates prove posting on the isolated stack. Observe a naturally due production coupon separately when eligible. [VERIFIED: REQUIREMENTS.md and ROADMAP.md]
- Use free, reviewed data for the registered Treasury and reviewed high-grade corporate issue, with disclosed model prices, virtual USD and existing private portfolios. Preserve dated source and execution evidence. Cash and position effects remain exact and replayable. [VERIFIED: PROJECT.md, REQUIREMENTS.md, Phase 28 qualification]
- Use proportionate checks after small changes and the full required release jobs at their real boundary. Keep previously authorized stock, crypto and dividend behavior and historical recovery tests. Publication, merges and host operations follow the project authorization rules. [VERIFIED: CLAUDE.md, AGENTS.md, STATE.md]

## Summary

Create one explicit authenticated `0031` successor recovery family and carry its exact release candidate through the existing required recovery job. Use that job's production-shaped isolated rehearsal to test the same application admission and candidate staging that the retained deploy path will run on the actual host. Reconcile production buy and sell receipts only after the actual released deployment is serving. [VERIFIED: ROADMAP.md, deploy/tests/run-portfolio-validation.py, deploy/deploy.sh]

Phase 30 already verified production build output through Chromium, the real restricted scheduler, exact payments, prior- and post-payment Portfolio and History, concurrent retry, and logical restore. Its browser wrapper is `ENV=dev`; the local logical restore is neither the encrypted recovery artifact nor readiness of the serving host. Reuse its fixtures and scoped checks while proving release-specific behavior. [VERIFIED: 30-VERIFICATION.md, 30-CANDIDATE.md, deploy/tests/run-stock-browser.py]

## Architectural Responsibility Map

| Capability | Owner | Reuse |
|---|---|---|
| Terms, quotes and payment admission | Restricted app and migrator, PostgreSQL | `bond_qualification.py`, `bond_publish.py`, `bond_markets.py`, reviewed operator packet |
| Serialized posting, exact restore and replays | PostgreSQL, scheduler and recovery producer/consumer | `0030`/ `0031`, `portfolio_bootstrap.py`, `bond_payments.py`, authenticated Restic snapshot and fresh verifier |
| Release test, exact artifact and identity | Existing GitHub Actions ops job | Seven-stage successor runner, sealed archive, image binding and verified receipt |
| Host preflight and cutover | Authenticated retained shell tooling under its operation lock | Selected datastore bindings, 0031 migration, restricted readbacks, post-migration/pre-writer guard |
| Serving user acceptance | Existing authenticated routes | Private owner portfolio, order preview/confirmation, Ledger/Portfolio/History, read-only scheduler report |

[VERIFIED: file entry points above, Phase 30 plans and Phase 27 runbook]

## Phase requirements

<phase_requirements>

| ID | Coverage required from plans |
|---|---|
| BOND-18 | Retain exact 0029 predecessor, replay 0029→0030→0031 on the selected clone, encrypt and restore 0031 into fresh quarantined PostgreSQL, compare exact canonical state, repeat fill and payment requests without additional effects. |
| BOND-19 | Wire qualified both-category previews, fills, refusal, due cash and encrypted recovery into the required job. Run the same 0031 admission outcomes against actual effective host configuration before writers start. |
| BOND-20 | Use current reviewed real inputs and an owned acceptance portfolio. Verify running exact source, readiness, four virtual fills and their receipts, cash/face/value and History. Record a first live eligible coupon separately. |

</phase_requirements>

## Project Constraints (from AGENTS.md)

- Use the existing GSD state and the applicable planning and verification roles. Preserve shared CLAUDE.md rules, exact financial invariants and historical plans. Scope independent checks to the authorized work and use static/benign isolated regression checks. [VERIFIED: AGENTS.md, CLAUDE.md]
- Phase 31 consumes the approved Markets, Portfolio, History and trade workspaces for acceptance. No new UI is required by the roadmap. If a necessary UI adjustment emerges, `frontend-design` is the sole design skill per the recorded milestone policy. [VERIFIED: REQUIREMENTS.md and ROADMAP.md]
- Keep host credentials, eligibility lists, private source reviews, session cookies and actual ledger rows out of Git, CI artifacts and terminal reports. Keep separate app, migrator and scheduler TLS logins, existing private access and current CI policies. [VERIFIED: CLAUDE.md, docker-compose.prod.yml, deploy/RUNBOOK.md]

## Standard Stack

| Component | Current verified baseline |
|---|---|
| App and tests | Locked Python 3.14.9, FastAPI 0.162.0, SQLAlchemy 2.0.55, Alembic 1.20.1, Pydantic 2.14.1, pytest 9.1.1 and HTTPX 0.28.1. [VERIFIED: backend/uv.lock, backend/.venv/bin/python --version] |
| Storage and backup | Reviewed PostgreSQL 18.7 and Redis 8.10.3 datastore images in the recorded runtime, Restic 0.19.1 with the existing signed provenance and binary SHA-256 `20d41426…`. [VERIFIED: deploy/datastores/build.sh, .github/workflows/ci.yml, 30-CANDIDATE.md, local restic sha256sum] |
| Build and release | Existing Docker/Buildx, verified OCI manifest and image IDs, Node 24, six required jobs including `ci-pass`. Local tool executables report Docker 29.2.1, Compose v5.0.0, Node v24.22.1 and uv 0.13.5. [VERIFIED: .github/workflows/ci.yml and local version commands] |

Use the checked-in dependency locks and reviewed tools. Phase 28's audited standalone workbook reader or independently checked manual normalization already supports the published HQM file. No dependency installation or provider substitution is necessary for this plan. [VERIFIED: 28-QUALIFICATION.md, deploy/BOND-INPUTS.md]

## Recovery design and exact baseline

**Keep profile history exact.** The current required recovery preflight still selects phase 27, `deploy-recovery-v10`, payload `9`, revision `0029`. Static SHA-256 recomputation against all 42 `DIVIDEND_LAUNCH_SOURCE_SHA256` files matches both `664a3952` and released `c558d7d4`. At Phase 31 planning HEAD `0f9b1449`, nine differ: `backend/app/db/{dev_bootstrap,portfolio_bootstrap,portfolio_migrate,schema_contract}.py`, `backend/app/models/{__init__,price}.py`, `backend/app/tasks/{stock_dividend_activation,scheduler}.py` and `deploy/db/bootstrap-roles.sql`. The 30-02 eight-file measurement preceded the scheduler change. Preserve the 0029 profile and historical rights/roles. Add an exact `deploy-recovery-v11` / payload `10` / `0031` variant if keeping the existing numbering. [VERIFIED: .github/workflows/ci.yml, deploy/backup-snapshot.py, git-show hashes; 30-02-SUMMARY.md]

**Retained predecessor.** For a `portfolio0029` lane, the recorded serving release candidate in Git is `c558d7d4deb2e13d005013033c6ae74d3ddffe4e`, app tree `40945d8611bda2ca3fb2a1097e21cd4b14d8e456`, Alembic tree `6adf5f15afc817e08aeeca08034ba70c1d631ad7`, full `git archive --format=tar` SHA-256 `840cbc2837ca25eb225205569da3e940f9c90e083bd1c5104324ad34c67569c4`. The v1.6 handoff records production on that release and 0029 with dividend scheduling ready. All statements about the host come from retained records. Measure its actual source, revision, images and volumes during authorized execution. [VERIFIED: git objects, v1.6-OPEN-HANDOFF.md, 27-LIVE-DELIVERY.md]

**Plan the explicit dispatch.** Extend the finite maps in `deploy/recovery-bundle.sh`, `deploy/backup-snapshot.py`, `deploy/verify-restore.py`, `deploy/tests/portfolio-{sources,smoke}.py`, `portfolio-retained-sources.json`, `ops-fixtures.py`, the successor runner, and affected contract tests. Audit exact-index arithmetic such as `CLOSURE_REVISIONS[payload_version - 3]`, accepted profile lists, patched-image selection and image tags. Intermediate 0030 is a migration stage. It does not need its own encrypted archive family absent an approved reason. Keep the existing patched datastore platform and build provenance from the approved release and explicitly authenticate it for the new variant. Use the retained 0029 packaged source when exercising its exact assertions. The five closure source errors recorded by Phase 29/30 need identification and rerun in the complete affected contract suite. For any historical test still deriving 0029 from current working files, point the fixture at the authenticated retained tree. Keep its exact refusal and tampering assertions. [VERIFIED: producer `_bundle_package`, verifier `portfolio_payload_files`, `successor_postgres`, `verify_contract_inventory`; Phase 29/30 evidence and `test-portfolio-recovery-contracts.py:test_current_source_tampering_refuses_before_authority_import`]

**Snapshot and restore the whole ledger.** Reuse the exported repeatable-read snapshot shared by manifest and `pg_dump`. Include all new tables and actual identity sequences, `bond_issues`, `bond_input_versions`, `bond_fill_facts`, `bond_contract_reviews`, `bond_contract_heads`, `bond_obligations`, `bond_payment_receipts`, plus prior accounts, holdings and trades, historical stock/dividend/daily and closure records. Use canonical rows/key order, fingerprints, referential consistency, exact active heads, hold status and immutable receipts. Compare complete before/after state in the isolated fixture, manifest counts and hashes, sequences, dates, source terms, price lineage and History through authorized reads. Retain the dividend launch policy as a separate exact inherited manifest field. Phase 30's measured schema catalogue `fa810f30…`, runtime ACL `780155d8…` and defaults `4f53cda1…` are starting anchors. Measure both complete and quarantined 0031 authority fingerprints rather than copying an earlier profile. The existing restored-schema check precedes installing fixed grants. Restore into an independent labelled server with verified roles/TLS, no serving app writers or unknown privilege grants. Replay an original authorized fill with original key and the scheduler's receipt/obligation, preserving IDs, cash, face, basis and rows. [VERIFIED: producer `Job.snapshot`, `closure_manifest_sql` and `validate_closure_manifest`; `verify-restore.py:restore_closure_authority`, Phase 30 schema and logical restore evidence, bond ORM and migration SQL] [CITED: https://www.postgresql.org/docs/18/app-pgdump.html]

**Same archive.** Preserve image-transition, retained-roundtrip, current cold encrypted restore with settlement and exact replay, roles, upgraded TLS, fresh TLS and selected rollback. Protect the current and predecessor archive provenance, complete Git tree, application build context, selected image IDs, archive hash and receipt hash before and after each stage. The CI staging step must independently authenticate the completed 0031 receipt before exporting synthetic tooling. Restic restore uses an exact snapshot ID and a private owned target. GitHub's built-in artifact mismatch may surface as a warning, so keep Birja's explicit fail-closed checksum and exact run/commit checks. [VERIFIED: deploy/tests/run-portfolio-validation.py and .github/workflows/ci.yml] [CITED: https://restic.readthedocs.io/en/v0.19.1/050_restore.html] [CITED: https://docs.github.com/en/actions/tutorials/store-and-share-data#validating-artifacts]

## Shared admission and serving configuration

**Reuse domain rules in two trust environments.** The conditional `BondMarketState.decision` separates healthy session state from eligibility failures; a dated price may remain visible after expiry while closed. Use actual qualification, the current contract grade, matching active version and contract review, valid adjusted schedule, immutable source/terms digests and calendar horizon, approved policy expiry, and verified target revision/TLS roles. Since `BondMarketState.valid_until` is nullable when closed, calculate freshness from qualification evidence and all policy expiries rather than treating a quote's displayed mark or the session field as readiness. A verified closure can pass staged readiness if both current facts and the next admissible open still qualify. Missing calendar coverage, stale/held inputs, an unqualified next open, wrong target or source mismatch fail before writers. Recheck daily evidence at start and trade time. [VERIFIED: backend/app/services/bond_markets.py, bond_authority.py, bond_qualification.py, bond_payment_rules.py]

**CI must be faithful and bounded.** `run-stock-browser.py --suite bonds` still proves compiled private flows, parent guards and real scheduler posting in a synthetic developer environment. Add the required release witness within the authenticated successor campaign, exercising the exact runtime image and effective production-style role, configuration and source admission, not merely a dev browser re-run. Reuse current restricted-app/scheduler TLS fixtures and synthetic transport for adjacent providers. To avoid a working-hours dependency in CI, inject the order clock only in the independently guarded test process invoking the current application image and normal auth/preview/confirmation logic. Keep real post-lock PostgreSQL settlement time and the production process entrypoint free of fixture knobs, secrets and test routes. Exercise exact preview and buy/sell in both categories, current/closed/stale/held/incompatible cases, replay and distinct due receipts, then prove a healthy running unmodified scheduler and production-shaped runtime. A fixture packet/target can never be accepted as the host's real-evidence receipt. [VERIFIED: deploy/tests/run-stock-browser.py, deploy/tests/test-stock-catalog-finance-recovery.sh, frontend/e2e/bond-*.spec.ts, backend/app/services/bond_trading.py, 0031_bond_payments.sql; implementation recommendation]

**Add the staging seam before writers.** `deploy/deploy.sh` recognizes any source with the 0029 migration marker as the dividend launch profile, pins it to 0029, stages stock posting off and asserts 0029 in its status tool. Every 0031 descendant contains that marker. Dispatch the explicit 0031 profile first. Retain the original 0029 dispatch, and verify 0031 compatibility immediately after the authorized role-separated migration into the selected candidate, before backend/scheduler start. Validate current real packets before downtime; under the existing host lock and original/candidate isolation, run the exact-image migrator publisher in the selected migrated 0031 volume, reread the committed publications and check both categories with shared read-only acceptance. Require the exact approved packet digest and actual release/build/role/datastore binding. Gate every writer start path including restart/rollback as appropriate; leave post-migration failure recoverable with an exact writer state receipt. Initial protected staging does not publish to the old 0029 database. Preserve existing stock launch date, posting choice and restricted-source policy for the bond release. The prior 0029 first-launch staging rule stays exact on its own lane. [VERIFIED: deploy/deploy.sh `admit_application_source`, `do_deploy`, `do_rollback`, `dividend_status`; deploy/configure-db.sh, deploy/RUNBOOK.md]

**Sufficient readiness evidence.** Bond activity currently has no enable flag. Publish prerequisites make an empty database or absent review naturally unavailable; the 0031 scheduler invokes an independent bounded due scan. The general healthy container heartbeat advances even on a failed price cycle. A read-only readiness result should verify the exact running scheduler/container binding, verified TLS login and installed routine/grants with a no-write bounded read, return a clear neutral result for an empty valid queue and prove the real scheduler cycle without inserting a fake due item on production. Preserve the existing daily/cash and stock dividend lanes, and log only sanitized states and proof hashes. [VERIFIED: docker-compose.prod.yml, scheduler.py `run` and `settlement_cycle`, bond_payments.py, schema_contract.py]

**Daily capture.** The production Compose default sets `PORTFOLIO_DAILY_CAPTURE_ENABLED=true`. The current scheduler processes bond payments before daily capture in one callback and checks capture admission at startup. Measure and preserve the effective host setting, require it in the appropriate synthetic successor witness, and prove a new daily value after posting/restart while existing closed or terminal observations remain unchanged. Configuration acceptance needs the measured value, since a schema-only read cannot tell whether daily capture is active. [VERIFIED: docker-compose.prod.yml, backend/app/tasks/scheduler.py, 30-VERIFICATION.md]

## Source readiness beyond launch

- **Current inputs.** Phase 28 qualified Treasury `91282CRQ6` and Northern Trust `US665859AY02`, using Treasury CMT and HQM EOM. Its CMT observation was Dec 3 with exclusive expiry Dec 7 23:00 UTC, and HQM Nov 30 expired Dec 16 23:00 UTC under that recorded calendar. December 4's HTTP timestamp did not turn missing XML rows into observations. Obtain fresh reviewed packets at execution. Keep official browser-visible selected facts and normalized hashes only under reviewed scope. The corporate level review remains a manual documented eligibility decision. Underlying price feeds, copied rating data and unreviewed sources stay outside evidence scope. [VERIFIED: 28-QUALIFICATION.md, deploy/BOND-INPUTS.md] [CITED: https://home.treasury.gov/treasury-daily-interest-rate-xml-feed] [CITED: https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/]
- **Current automation.** The existing bounded four-input collector verifies exact scoped grants, allowed CMT month, content type, size, retry and total time before retaining acquisition evidence. It does not build/apply a new reviewed contract or decide grade. The retained publisher atomically verifies price/contract evidence and publishes it as `birja_migrator`, with documented retained holds and nonzero refusal even when hold evidence commits. The scheduler settles admitted effects and captures daily values. It has no source-collection or renewal loop. [VERIFIED: backend/app/tasks/bond_{qualification,publish,payments}.py, deploy/BOND-INPUTS.md, scheduler.py]
- **Sustained operation.** Add a small bounded operational lane using the existing collector, normalization rules, reviewed term/calendar packets and restricted publication. Measure actual expiry per source, contract review and calendar. Schedule a read-only readiness check in the existing operational cadence and ensure an actionable result reaches the owner before the next relevant session would be missed. Document and exercise renewal after the eligible daily CMT publication slot, the monthly HQM expected slot and before calendar/contract/grant validity ends. Use a held or withdrawn issue's real documented review, without renewing by changing a validation clock. Corporate workbook normalization and standing remain manual reviewed inputs. Test idempotent rerun, newer observation and stale/held/no-new-row outcomes and demonstrate an actual host renewal/readback while preserving existing rows. Record the next covered session, earliest exclusive deadline, owner action and successful recurring status. A launch-day screenshot alone cannot establish continuity. Use the existing scoped operation lock for mutating host steps, with no dependency or subscription added. [VERIFIED: source cadence and 31-day term limit in deploy/BOND-INPUTS.md, Phase 28 review and existing backup runbook; implementation recommendation]

## Deployment and acceptance

- **Before downtime:** inspect the actual serving identities and effective selected settings, exact 0029 original and approved candidate volumes, backup/snapshot and B2 policy headroom, immutable release/runtime and installed manifest. Verify the fresh original snapshot through isolated restore. Keep original PostgreSQL and Redis untouched by successor migrations; use the established selected-volume protocol and verify candidate PostgreSQL plus Redis continuity. Include a bounded recoverable restart test and scope credentials to current retention. [VERIFIED: deploy/RUNBOOK.md, deploy/datastore-bindings.py, deploy/verify-restore.py, .planning/phases/27-*/27-LIVE-DELIVERY.md]
- **Boundary:** before first candidate financial writer, verified original 0029 source, own archive and original routing can be reopened after a documented prewrite failure. After either app or scheduler may have started, keep 0031 data/routing and exact 0031-compatible recovery. Restore only to isolated verification copies unless a separately authorized incident procedure selects the recovery target. No downgrade or rewind of original receipts. [VERIFIED: ROADMAP.md, retained deploy and recovery runbook/fixture patterns]
- **Run the actual release:** prove all required jobs and exact merge commit/tree and receipt hashes at the published head. With an explicitly authorized release operation, verify before/after writer boundary, post-rollout fresh encrypted backup and isolated restore, and actual origin/public smoke. Execute normal simulated buys and sells in both categories in an owned dedicated acceptance portfolio while qualified and open. Compare exact preview and immutable receipts, source/valuation dates, model, nominal face, cash before/after, cost basis and signed eligible History. A closed market is a timed acceptance blocker, not a reason to manipulate a clock or bypass confirmation. Do not copy private session material into evidence. Separate verification of natural first coupon, and use only read-only evidence if none is due. [VERIFIED: BOND-18–20, deploy/BOND-INPUTS.md, deploy/smoke-prod.sh and existing active portfolio/bond routes]

## Runtime State Inventory

| Category | Observed record | Required execution check |
|---|---|---|
| Stored data | Retained 0029 launch date, existing stock and crypto ledgers, daily and closed portfolio state. 0031 adds bond financial and proof rows. | Verify actual host contents through sanitized manifest, exact roles and isolated restore. Never assume a historical status still holds. |
| Effective service config | Production distinct logins, mounted CA, Redis routing, shell-retained manifests, stock private access and dividend policy. | Verify actual rendered identity and allowlisted fields without printing env values. |
| Registered operations | Nightly backup timer plus retained deploy, backup and restore wrappers documented in the runbook. | Authenticate package, verify service/timer state and exclusive continuity. Scope any renewal scheduling to the existing operating pattern. |
| Private custody | Root-owned protected config, reviewed evidence and encryption key custody, existing B2 policy. | Resolve actual authorized source review and recovery headroom privately. No secrets to CI or Git. |
| Build artifacts | 0029 v10/payload 9, exact release Git source, patched OCI profiles, 0031 Phase 30 isolated candidate recorded. | Bind successor tooling and tested images to exact hosted SHA and readbacks on every transition. |

[VERIFIED: deploy/RUNBOOK.md, docker-compose.prod.yml, deploy/systemd, 27-LIVE-DELIVERY.md, 30-CANDIDATE.md]

## Don't Hand-Roll

| Reuse | Avoid |
|---|---|
| PostgreSQL exported snapshot, authenticated `pg_dump`/ `pg_restore`, Restic and exact manifests | Another untested recovery format or mixing rows read at different snapshots |
| Review and qualification domain functions plus existing pay/preview/receipt paths | Second computation that approves stale or held inputs independently |
| Selected-datastore routing, lock and fixed release/source matrix | Repointing a serving volume or widening historical revision ranges |
| Existing exact release runner and GitHub aggregate | Optional green substitute, rebuilding a different archive after the qualifying run, or equating individual green jobs with a passing released CHECK |

[VERIFIED: source and constraints above] [CITED: https://www.postgresql.org/docs/18/app-pgrestore.html]

## Security Domain

| Boundary | Defensive check |
|---|---|
| Actual target authorization and TLS | Restrict role/session identity, allowlisted host/volume labels, stage routing, explicit incompatible source refusal and existing public trust anchors. |
| Same-archive and image integrity | Fail closed on missing/wrong manifest, retained file, source/commit, profile and image binding. Test with benign mismatched fixtures. |
| Snapshot quarantine and money | Restore without unrestricted inherited access, authenticate canonical state first, apply only fixed grants; prove once-only effects under the original constrained identities. |
| Real evidence and host records | Reject synthetic provenance for host acceptance, require current reviewed scope, keep private inputs out of evidence artifacts; separate finance refusal from reporting. |

[VERIFIED: AGENTS.md, CLAUDE.md, existing recovery producer/consumer and role contracts]

## Environment Availability and Open Questions

- Local version-only checks found installed Python 3.14.9, Node 24.22.1, uv 0.13.5, Docker 29.2.1, Compose v5.0.0, nginx 1.24.0 and the exact binary hash of Restic 0.19.1. No target, Docker daemon state or provider credentials were probed in research. Installed current source and the actual available host DB/cache must be measured by the subsequent gated task. [VERIFIED: local tool output and retained CI preflight]
- Exact new 0031 clone authority digests and first new official observation dates remain to be measured during execution. If current approved corporate grade, terms or newest eligible curve is absent, fail closed for that issue and keep production acceptance pending while resolving the permitted evidence. Preserve the source clocks. [VERIFIED: 30-VERIFICATION.md, deploy/BOND-INPUTS.md]
- Align the actual launch window and next renewal with both verified session rules and earliest expiry. Plan an operator-owned fallback within the same data/terms policy if no newer observation is yet published. Record an explicit retry path. [VERIFIED: service order window and Phase 28 cadence; implementation recommendation]

## Validation Architecture

Use guarded tests, owned PostgreSQL/Redis, one authenticated release archive and the existing CI workflow. Tests use synthetic inputs. Host proof uses actual authorized input and serving identity. [VERIFIED: CLAUDE.md, .github/workflows/ci.yml, current recovery harness]

| Outcome | Existing entry point and expected evidence | Planned delta |
|---|---|---|
| BOND-18 and Roadmap 1 | `python3 deploy/tests/test-stock-recovery-contracts.py`, `python3 deploy/tests/test-portfolio-recovery-contracts.py`, `python3 deploy/tests/test-ci-ops.py`; exact historical producer/consumer and source checks. | Extend with explicit 0031 package, populated 0029 migration and real encrypted restore, exact new rows/sequence/role and repeat unchanged cash/face/receipts. Full runner `--phase 31 --suite recovery-successor` and `--verify-successor-receipt TESTED_SHA` after implementing phase 31 dispatch. |
| BOND-19 and Roadmap 2 | From `backend/`, run `uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py tests/test_bond_payments.py tests/test_bond_trading.py` with the existing guard. `python3 deploy/tests/run-stock-browser.py --suite bonds --verify-bond-bootstrap` proves the Phase 30 local built slice. | Assert production-shaped effective source, TLS identities, exact quotes/preview/four fills or refusals, controlled dates with true database settlement clock, completion of all seven stages and same archive. Full hosted release checks and negative fixture cases remain required. |
| BOND-19 and Roadmap 3 | `python3 deploy/tests/test-selected-cutover-contracts.py`; guarded deploy/recovery operations and current stock dividend status check. | Extend actual deploy sequence assertions for new profile choice, expiry/closed decisions, mismatch/failed publication before either writer, inherited stock policy, and no backwards routing after writers. Verify sanitized actual-host preflight receipt, exact staged scope and successful renewal path. |
| BOND-20 and Roadmap 4 | `deploy/smoke-prod.sh` plus normal private read and public build evidence when authorized. | Verify current running scheduler/routing plus authenticated production four-fill receipt, exact owned cash/face/value/History, fresh post-rollout encrypted recovery, bounded renewal/readback and separate pending/observed natural coupon evidence. |

The new successor fixture, 0031 controlled-source shared admission/staging and recovery tests need implementing. The existing phase31 runner invocation becomes executable when those files and profile dispatch are added. Use fast structural or focused tests per change and one full source-bound integrated campaign at the release boundary. Independently review rollback and proof wiring. [VERIFIED: current test files and successor plan scope]

## Implementation order

1. Define 0031 exact manifest, quarantine/runtime authority and 0029 retained source, then add sealed versioned producer/consumer and fixture literal tests.
2. Build the production-shaped current admission evaluator and bounded operational freshness checks using the existing qualification and restricted publisher. In parallel where file ownership permits, adapt the isolated successor fixture, TLS and rollback evidence to both phases and the real clocks.
3. Join the same acceptance to the retained deploy pre-writer stage and the required CI recovery runner. Complete the source-bound sealed recovery campaign and review, retaining current tests and exact historical compatibility.
4. Prepare real reviewed source inputs and host facts, verify exact green hosted artifacts and authorize the release transition under project rules. Publish, stage, cut over and confirm actual serving proof, continuing source readiness and independent fresh recovery.

[VERIFIED: dependencies from current exact release runner, approved roadmap and Phase 30 candidate; implementation recommendation]
