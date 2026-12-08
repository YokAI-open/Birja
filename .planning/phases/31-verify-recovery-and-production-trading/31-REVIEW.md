---
phase: 31-verify-recovery-and-production-trading
reviewed: 2026-12-07T15:57:12Z
depth: standard
files_reviewed: 38
files_reviewed_list:
  - .github/workflows/ci.yml
  - CLAUDE.md
  - backend/app/services/bond_markets.py
  - backend/app/tasks/bond_release_status.py
  - backend/app/tasks/scheduler.py
  - backend/tests/test_bond_payment_schema.py
  - backend/tests/test_bond_release_status.py
  - backend/tests/test_dividend_launch_recovery.py
  - backend/tests/test_scheduler_loop.py
  - deploy/BOND-INPUTS.md
  - deploy/RUNBOOK.md
  - deploy/backup-manifest.sql
  - deploy/backup-snapshot.py
  - deploy/bond-release-stage.py
  - deploy/configure-db.sh
  - deploy/deploy-entrypoint.sh
  - deploy/deploy.sh
  - deploy/recovery-bundle.sh
  - deploy/smoke-prod.sh
  - deploy/tests/bond-release-fixture.py
  - deploy/tests/ops-fixtures.py
  - deploy/tests/portfolio-retained-sources.json
  - deploy/tests/portfolio-smoke.py
  - deploy/tests/portfolio-sources.py
  - deploy/tests/run-portfolio-validation.py
  - deploy/tests/selected-cutover.py
  - deploy/tests/test-bond-release-fixture-contracts.py
  - deploy/tests/test-bond-snapshot-contracts.py
  - deploy/tests/test-ci-ops.py
  - deploy/tests/test-db-config.sh
  - deploy/tests/test-deploy-compatibility.sh
  - deploy/tests/test-portfolio-recovery-contracts.py
  - deploy/tests/test-portfolio-validation-contracts.py
  - deploy/tests/test-rollback-db-security.sh
  - deploy/tests/test-selected-cutover-contracts.py
  - deploy/tests/test-stock-catalog-finance-recovery.sh
  - deploy/tests/test-stock-recovery-contracts.py
  - deploy/verify-restore.py
findings:
  critical: 6
  warning: 0
  info: 0
  total: 6
status: issues_found
---

# Phase 31 Code Review

## Summary

Reviewed the operational, backend, CI and test changes from `7703a7b5` through `b0915cf9`, with documentation checked against the commands. The production supervisor has six blockers in routing, interruption recovery, backup verification and acceptance. The v10 and v11 profile labels match payload versions 9 and 10. Hosted verification checks the exact main checkout and run, and the required CI recovery step budgets 65 minutes for the serial seven-stage campaign. The previous 59-minute 44-second local aggregate at `be53100b` used v11 archive `1cfcb9a20e2dcb42cbeb1af0ba8d1c1c5c976d3d24cb16d25642fc5f3660c818`. That synthetic campaign exercised the shared supervisor through a fixture driver. Its result does not cover the production driver methods below. Findings come from static review and an isolated Decimal check.

## Narrative Findings (AI reviewer)

### CR-01 BLOCKER — The selected-volume overlay is invalid Compose input

**File** `deploy/bond-release-stage.py:797–809`, `deploy/bond-release-stage.py:390–392`, `deploy/datastore-bindings.py:181–202`

**Issue** — `select_binding()` writes the inner volume map as the entire `datastore-volumes.json`. Docker Compose expects the volume names beneath the top-level `volumes` key, as written by the existing binding helper. The next Compose invocation cannot start the copied PostgreSQL or Redis. Recovery invokes Compose with the invalid file before restoring the original selection, and its own `select_binding()` would write the same invalid shape.

**Fix** — Serialize with the existing `overlay_value()` implementation and keep the inner map for effective-config comparison. Persist the transition before writing either routing file. Under the operation lock, reconcile both files against the durable state and the actual container mounts before any Compose call that depends on them. Cover both cutover and recovery when the binding write succeeds and the overlay write is interrupted.

### CR-02 BLOCKER — A failure during the original backup can leave 0029 offline

**File** `deploy/bond-release-stage.py:514–540`, `deploy/bond-release-stage.py:742–764`, `deploy/bond-release-stage.py:933–957`

**Issue** — `fence()` stops both writers before `verify_original()` takes and verifies the fresh backup. A failure during that stop, backup or restore leaves the durable record without a completed `verify_original` entry. `recover_original()` exits immediately in that state, even when the running PostgreSQL and Redis and their original routes have never changed. The next invocation refuses the partial record before it can continue or reopen the old stack. A process interruption can leave the same state because completion evidence is written only after each action returns.

**Fix** — Persist intent and the pre-fence writer, route, release and recovery identities before stopping either writer. On a pre-copy failure or restart, verify old routing, active recovery and running datastore identity and restore the original writers if those original datastores are still intact. Once copying or routing may have started, verify and reconcile both actual routes against the durable original evidence before reopening. Start a fresh cutover only with a fresh locked handoff and empty approved candidates. Exercise the real driver's recovery for a partial stop and a failed original backup.

### CR-03 BLOCKER — The original manifest check uses stale B2 quota evidence

**File** `deploy/bond-release-stage.py:754–779`, `deploy/backup-snapshot.py:2223–2253`

**Issue** — `verify_original()` loads the backup config before `recover_snapshot()`. The retained backup, restore and recovery-gate helpers refresh the B2 quota during those operations. After they succeed, `verify_original()` creates a new v10 `Job` from the stale in-memory config and downloads the archived manifest. The new job's first Restic call requires quota evidence from the last 300 seconds. A daytime rollout after the scheduled nightly job can therefore fail after freezing writes and making a successful fresh backup and restore. The extra read also compares the decoded manifest without checking its bytes against the digest from the restore receipt.

**Fix** — Compare the canonical state against the same manifest authenticated by the recovery gate. If another read is necessary, refresh or reload quota evidence under the existing lock before the bounded read and verify the bytes against the validated restore manifest digest. Keep the existing B2 policy limits and snapshot binding.

### CR-04 BLOCKER — The protected retry can strand selected 0031 after the writer boundary

**File** `deploy/bond-release-stage.py:526–542`, `deploy/bond-release-stage.py:857–895`, `deploy/deploy-entrypoint.sh:141–152`

**Issue** — After `writes_may_have_started` is durable, the only permitted recovery is on the selected 0031 data. A writer can make changes and then stop before the supervisor journals `start_writers`. If both writers are stopped when the operator retries after packet expiry, the production guard rejects restarting them. An interruption between creating `ops/current.tmp` and replacing the pointer also blocks every retry because the activation helper rejects any existing temporary path. Either case leaves the selected database as the recovery authority with no successful protected restart path.

**Fix** — Recheck time-bound packet admission immediately before durably crossing the writer boundary. Treat recovery after that boundary as an idempotent restart of the already verified 0031 route, with the application continuing to refuse individual orders on stale or held issues. Close the OPS pointer interruption window using a tokenized temporary directory and atomic replacement, as the recovery pointer already does. Cover stopped writers with an unrecorded attempted start after expiry and interruption of the pointer swap.

### CR-05 BLOCKER — A refused issue can produce a successful trading-readiness receipt

**File** `deploy/bond-release-stage.py:898–905`, `deploy/bond-release-stage.py:997–1018`, `deploy/bond-release-stage.py:1047–1062`

**Issue** — `serving_evidence()` accepts exit 1 and a top-level refused result from `check-admitted`. It then returns `ready: true` as long as the scheduler reports a healthy cycle. It also never compares the running issue and contract digests with the admitted versions. A changed or expired cohort can therefore enter the successful maintenance receipt required by Plan 31-08, even though its order path refuses trades.

**Fix** — Record infrastructure readiness and trading readiness independently. Check both issue and contract digest pairs, current eligibility and next-open coverage using the existing `admission_evidence()` and `same_inputs()` logic at the protected first rollout. Keep compatible recovery available for the selected ledger when its market inputs lapse, and report a trading-readiness failure or hold until both cohorts pass again.

### CR-06 BLOCKER — Live receipt verification uses a different cents rule from execution

**File** `deploy/bond-release-stage.py:1124–1130`, `deploy/bond-release-stage.py:1166–1169`, `backend/app/services/bond_trade_math.py:22–27`, `backend/app/services/trade_math.py:46–47`

**Issue** — Actual receipts use round-half-even through `bond_amounts()`. The live reconciliation uses PostgreSQL's numeric `round()`, which rounds midpoint ties away from zero. The isolated check showed that `10.005` yields `10.00` with the ledger rule and `10.01` with half-up. A valid fill at this boundary can fail final verification, and the accrued-interest calculation inherits the incorrect cents result. The verifier also explicitly uses half-up when projecting partial-sale cost basis, while the ledger uses half-even.

**Fix** — Read the stored clean and dirty per-100 price facts and use the exact ledger projection and rounding for both cash components and basis. Check the recomputed total against the stored cash delta and the recorded receipt. Add a benign midpoint rounding case to the existing verification contracts.

---

_Reviewed by the independent GSD code reviewer._
