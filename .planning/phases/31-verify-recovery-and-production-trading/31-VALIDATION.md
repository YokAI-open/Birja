---
phase: 31
slug: verify-recovery-and-production-trading
status: release-verified-production-pending
nyquist_compliant: false
wave_0_complete: true
created: 2026-12-07
---

# Phase 31 — Validation strategy

| Layer | Evidence |
| --- | --- |
| Source and contract checks | Exact versioned package, immutable retained 0029 fixture, exact 0031 source and image bindings, bounded supported revision and release router tests. |
| Guarded PostgreSQL and Redis | Real populated 0029 clone, restricted migration, verified TLS roles, exact schema, authenticated encrypted backup and independent restore, no second receipt or financial effect on retry. |
| Candidate and required CI | Same scoped admission rules and guarded runner against the tested production-shaped image. Preserve six required jobs, strict finance coverage, isolated due-date proof, build and exact archive receipts. |
| Production | Actual selected candidate on the authorized host, reviewed current source packets and safe startup order, post-rollout recovery and exact normal authenticated simulated round trips, plus verified readiness and renewal. |

## Sampling

Run finite source and fixture checks after each affected task. Reuse passing
evidence for unchanged inputs. Run the full source-bound same-archive
campaign and required hosted CI at their release boundaries. Every
maintained predecessor profile remains testable against its own source.

Use scoped, existing disposable toolchains. Rendered production
configuration and effective privileges are measured with sanitized
outputs. Live acceptance uses the application's existing private routes,
the actual order clock and normal trade confirmation. It requires the
actual staged release, verified hosted artifact and authorization for the
operation.

## Wave 0

Use the existing locked project tools, retained 0029 commit and exact
historical manifests. Plan tasks establish new 0031 guarded witnesses
before later tasks rely on them. Currently available repository tools
are recorded in [phase research](31-RESEARCH.md).

## Required evidence

| Requirement | Observable result |
| --- | --- |
| BOND-18 | Old ledgers and dividend policy survive populated upgrade, with exact restored roles, sequences and complete bond facts. Two replays preserve the original fill/payment receipts and leave state unchanged. |
| BOND-19 | Exact CI candidate passes the required recovery and ordinary checks. Both categories pass preflight on the actual staged target. Benign failures prevent startup and retain the correct routing at the writer boundary. |
| BOND-20 | The serving release reports actual scheduler readiness. Four authorized simulated fills across both categories reconcile to the private ledger and History, with a successful fresh restore and documented source renewal. The first naturally due eligible production coupon is observed separately. |

## Task verification map

The commands below run in the stated environments. Tasks 31-01 through
31-06 use bounded existing contract suites and owned test infrastructure.
Tasks 31-07 through 31-09 verify exact external receipts after the
applicable authorization. Set release, run, snapshot and receipt IDs from
the named prior authenticated outputs, keeping protected source and receipt
paths private. Scheduled backup status alone does not establish a fresh
independent restore. The protected maintenance receipt binds the one-lock
original freeze, exact PostgreSQL/Redis copy, original and successor runtime
identity, conservative first possible writer mark and active recovery
transition.

| Task | Wave | Requirements | Automated verification | Status |
| --- | ---: | --- | --- | --- |
| 31-01-01 Define the canonical 0031 ledger inventory | 1 | BOND-18 | `python3 deploy/tests/test-bond-snapshot-contracts.py` | Passed locally |
| 31-01-02 Authenticate real snapshot evidence and historical boundaries | 1 | BOND-18 | `python3 deploy/tests/test-bond-snapshot-contracts.py`<br>`cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py` | Passed locally |
| 31-02-01 Evaluate both categories with shared order admission | 1 | BOND-19, BOND-20 | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_release_status.py tests/test_bond_markets_api.py` | Passed locally |
| 31-02-02 Measure the bond scheduler's own completed cycle | 1 | BOND-19, BOND-20 | `cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_release_status.py tests/test_scheduler_loop.py tests/test_bond_payment_scheduler.py` | Passed locally |
| 31-03-01 Separate the successor archive and historical sources | 2 | BOND-18, BOND-19 | `bash -n deploy/recovery-bundle.sh && python3 deploy/tests/test-portfolio-recovery-contracts.py`<br>`python3 deploy/tests/test-stock-recovery-contracts.py` | Passed locally |
| 31-03-02 Verify 0031 recovery before exact grant reconstruction | 2 | BOND-18, BOND-19 | `python3 deploy/tests/test-portfolio-recovery-contracts.py && python3 deploy/tests/test-stock-recovery-contracts.py`<br>`bash deploy/tests/test-restore-safety.sh` | Passed locally |
| 31-04-01 Implement protected production-shaped order witness | 2 | BOND-18, BOND-19, BOND-20 | `python3 deploy/tests/test-bond-release-fixture-contracts.py` | Passed locally |
| 31-04-02 Prepare due cohorts and restored once-only comparisons | 2 | BOND-18, BOND-19, BOND-20 | `python3 deploy/tests/test-bond-release-fixture-contracts.py`<br>`cd backend && uv run --offline --locked --no-sync pytest -q tests/test_bond_payment_schema.py tests/test_bond_payments.py tests/test_bond_trading.py` | Passed locally |
| 31-05-01 Build protected source and candidate admission controls | 3 | BOND-18, BOND-19, BOND-20 | `python3 deploy/tests/test-selected-cutover-contracts.py`<br>`bash deploy/tests/test-rollback-db-security.sh --self-test-retained-install` | Passed locally |
| 31-05-02 Wire exact stage into every writer-start and recovery path | 3 | BOND-18, BOND-19, BOND-20 | `bash -n deploy/deploy.sh && bash -n deploy/configure-db.sh && bash -n deploy/deploy-entrypoint.sh`<br>`bash deploy/tests/test-deploy-compatibility.sh && python3 deploy/tests/test-selected-cutover-contracts.py` | Passed locally |
| 31-05-03 Describe and verify the serving diagnostic and rollout receipts | 3 | BOND-18, BOND-19, BOND-20 | `bash -n deploy/smoke-prod.sh && python3 -m py_compile deploy/bond-release-stage.py`<br>`python3 deploy/tests/test-selected-cutover-contracts.py && bash deploy/tests/test-deploy-compatibility.sh` | Passed locally |
| 31-06-01 Integrate 0031 into the existing recovery runner and child lanes | 4 | BOND-18, BOND-19 | `python3 deploy/tests/test-portfolio-validation-contracts.py`<br>`python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --dry-run && python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --preflight` | Passed locally |
| 31-06-02 Keep all required release gates and verify the uploaded proof | 4 | BOND-18, BOND-19 | `python3 deploy/tests/test-ci-ops.py`<br>`python3 deploy/tests/test-bond-snapshot-contracts.py && python3 deploy/tests/test-bond-release-fixture-contracts.py`<br>`python3 deploy/tests/test-portfolio-validation-contracts.py && git diff --check` | Passed locally |
| 31-06-03 Qualify and record the clean exact local candidate | 4 | BOND-18, BOND-19 | `python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor`<br>`python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --verify-successor-receipt "$(git rev-parse HEAD)"` | Passed locally |
| 31-07-01 Confirm the exact publication and merge scope | 5 | BOND-19, BOND-20 | `python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --verify-successor-receipt "$BIRJA_TESTED_SOURCE"` | Passed |
| 31-07-02 Require actual green checks before proving the main artifact | 5 | BOND-19, BOND-20 | `gh pr view "$BIRJA_RELEASE_PR" --json headRefOid,mergeCommit,state && gh pr checks "$BIRJA_RELEASE_PR" --required && gh run watch "$BIRJA_RELEASE_CI_RUN" --exit-status && gh run view "$BIRJA_RELEASE_CI_RUN" --json headSha,status,conclusion,jobs,workflowName,event`<br>`python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --verify-successor-receipt "$BIRJA_RELEASE_SHA"` | Passed |
| 31-08-01 Confirm the authorized exact release and host operation | 6 | BOND-18, BOND-19, BOND-20 | `python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor --verify-successor-receipt "$BIRJA_RELEASE_SHA"` | Verified exact main and host scope |
| 31-08-02 Qualify both real sources and measure the serving host before downtime | 6 | BOND-18, BOND-19, BOND-20 | `cd backend && uv run --offline --locked --no-sync python -m app.tasks.bond_qualification collect --review "$BIRJA_BOND_REVIEW" --output-dir "$BIRJA_BOND_COLLECTION"`<br>`python3 deploy/bond-release-stage.py --bond-preflight --tested-source "$BIRJA_RELEASE_SHA"`<br>`/usr/local/sbin/birja-backup-status` | Passed actual VDS preflight and source review |
| 31-08-03 Run one locked cutover and independently recover the new live state | 6 | BOND-18, BOND-19, BOND-20 | `bash deploy/deploy-entrypoint.sh --bond-cutover --approved-operation bond-0031-cutover --tested-source "$BIRJA_RELEASE_SHA"`<br>`python3 /var/lib/birja/ops/current/deploy/bond-release-stage.py --verify-maintenance-receipt "$BIRJA_BOND_MAINTENANCE_RECEIPT"`<br>`bash /var/lib/birja/ops/current/deploy/smoke-prod.sh && bash /var/lib/birja/ops/current/deploy/smoke-prod.sh --public && /usr/local/sbin/birja-deploy --bond-status`<br>`/usr/local/sbin/birja-backup && /usr/local/sbin/birja-backup-status`<br>`/usr/local/sbin/birja-restore-check --snapshot "$BIRJA_POSTROLLOUT_SNAPSHOT_ID" --approved-clone` | Verified on production. Public 9/9. Origin 38/41 with [targeted checks and host attribution](31-PRODUCTION.md#smoke-results-and-follow-up). Exact encrypted restores passed. |
| 31-09-01 Confirm any outstanding authority for the owned acceptance portfolio | 7 | BOND-18, BOND-19, BOND-20 | `/usr/local/sbin/birja-deploy --bond-status`<br>`gh run view "$BIRJA_RELEASE_CI_RUN" --json headSha,status,conclusion,jobs` | Pending |
| 31-09-02 Execute and reconcile the four real-source simulated fills | 7 | BOND-18, BOND-19, BOND-20 | `/usr/local/sbin/birja-deploy --bond-status`<br>`bash /var/lib/birja/ops/current/deploy/smoke-prod.sh --public` | Pending |
| 31-09-03 Verify recurring readiness and record the naturally due outcome | 7 | BOND-18, BOND-19, BOND-20 | `systemctl show birja-backup.timer -p LastTriggerUSec -p NextElapseUSecRealtime && systemctl show birja-backup.service -p Result -p ExecMainStatus -p ExecMainStartTimestamp && /usr/local/sbin/birja-deploy --bond-status`<br>`/usr/local/sbin/birja-backup-status && /usr/local/sbin/birja-restore-check --snapshot "$BIRJA_ACCEPTANCE_SNAPSHOT_ID" --approved-clone`<br>`python3 /var/lib/birja/ops/current/deploy/bond-release-stage.py --verify-live-receipt "$BIRJA_LIVE_BOND_RECEIPT"` | Pending |

## Environment and receipt ownership

| Plans | Required environment and receipt owner |
| --- | --- |
| 31-01 to 31-03 | Owned fixtures and locked local tools. Exact 0029 archives validate against authenticated predecessor sources. The v11 producer supplies complete 0031 snapshot and authority inputs to the restore consumer and an authenticated side-by-side stage for the maintenance owner. |
| 31-04 to 31-06 | The existing guarded candidate runner owns isolated PostgreSQL/Redis, exact OCI and source IDs, TLS identities, genuine PostgreSQL cash posting, the shared same-lock supervisor with current and original pointer checks, and the authenticated seven-stage status receipt. Bind exact datastore image identities, tested app sources and locked build inputs separately from isolated application image IDs. The checkout must be clean and the archive exclusive. |
| 31-07 | Protected exact PR heads, approval and successful required checks for every merge. The actual main workflow and same-source v11 recovery receipt precede any rollout. |
| 31-08 | Read-only host preparation first. The protected `$BIRJA_BOND_MAINTENANCE_RECEIPT` binds the quiesced original snapshot and isolated restore, exact frozen-source PostgreSQL/Redis copy, inherited ledger continuity, post-migrate real admission, actual host-built app/served asset and exact datastore identities and the successful v11 pointer transition. Verify post-rollout smoke and fresh `$BIRJA_POSTROLLOUT_SNAPSHOT_ID` backup/clone proof. |
| 31-09 | Four normal signed-in simulated confirmations in the dedicated owned portfolio, checked against their original preview, immutable receipt, Portfolio and signed event History. The observed daily backup-review trigger, owner review, scheduler/renewal and independent `$BIRJA_ACCEPTANCE_SNAPSHOT_ID` evidence bind to the private typed acceptance receipt. |

## Source coverage audit

| Source | Scope | Plans | Status |
| --- | --- | --- | --- |
| Roadmap goal and BOND-18 | Retain populated 0029 behavior through 0030 and 0031, authenticate encrypted evidence and replay actual fill/payment once | 31-01, 31-03, 31-04, 31-06, 31-08, 31-09 | Covered |
| Roadmap outcome 2 and BOND-19 | Real production-shaped CI, both categories' exact orders/refusals and controlled due effects, one authenticated release archive | 31-02, 31-04, 31-06, 31-07 | Covered |
| Roadmap outcome 3 and BOND-19 | Same release admission and next eligible window on the exact selected actual host before either writer, with fail-closed routing | 31-02, 31-05, 31-08 | Covered |
| Roadmap outcome 4 and BOND-20 | Serving readiness, both real-source virtual round trips, exact receipts, final recovery and separate natural coupon observation | 31-02, 31-08, 31-09 | Covered |
| Research | Nine of 42 measured current source differences, five historical fixture failures, retained v10 and explicit v11 witness | 31-01, 31-03, 31-06 | Covered |
| Research | Guarded production-shaped TLS and test-only order clock, real DB time, exact hosted main receipt, preserved stock and dividend settings | 31-02, 31-04, 31-05, 31-06, 31-07 | Covered |
| Research | Actual reviewed data availability and bounded ongoing readiness/renewal, preserved source, existing releases and backup quota | 31-02, 31-05, 31-08, 31-09 | Covered |
| Context D-01 | Upgrade, recovery and replay of both financial action types | 31-01, 31-03, 31-04, 31-05, 31-06, 31-08, 31-09 | Covered |
| Context D-02 | Required CI and shared production admission | 31-02, 31-04, 31-05, 31-06, 31-07, 31-08 | Covered |
| Context D-03 | Live virtual trade and scheduler acceptance, with controlled due proof and separate natural event | 31-02, 31-04, 31-08, 31-09 | Covered |
| Context D-04 | Reviewed free real terms/inputs and existing order and source gates | 31-02, 31-04, 31-05, 31-08, 31-09 | Covered |
| Context D-05 | Operate retained exact source/recovery and private authorization safely | 31-01, 31-03, 31-05, 31-06, 31-07, 31-08, 31-09 | Covered |


## Plan review

Independent recheck passed on 2026-12-07. Nine plans and 22 tasks cover
BOND-18 through BOND-20, all four roadmap outcomes and all five context
decisions. Both initial blockers and three warnings were resolved. The
recheck verified one continuously locked copy/cutover, side-by-side v11
staging and guarded activation, exact host build provenance, required CI
contract commands and a witnessed daily readiness review. The local execution receipts are recorded in the plan summaries and the
[reviewed candidate](31-CANDIDATE.md). Hosted CI and the exact release archive are verified. Serving outcomes remain pending.

## Validation sign-off

- [ ] Every automated task has a bounded command and its inputs exist by its execution wave.
- [x] Encrypted restore and complete-state replay use the same locally qualified archive.
- [x] Hosted all-job evidence binds to the published source and exact release artifacts.
- [ ] The actual host's readiness and four production receipts reconcile.
- [ ] Verification distinguishes simulated due-date tests and a naturally due production coupon.
