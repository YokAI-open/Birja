---
phase: 27-credit-dividends-and-verify-live-delivery
reviewed: 2026-12-05T18:23:56Z
depth: standard
files_reviewed: 32
files_reviewed_list:
  - .github/workflows/ci.yml
  - backend/alembic/sql/0029_stock_dividend_launch.sql
  - backend/alembic/versions/0029_stock_dividend_launch.py
  - backend/app/core/config.py
  - backend/app/db/dev_bootstrap.py
  - backend/app/db/portfolio_bootstrap.py
  - backend/app/db/portfolio_migrate.py
  - backend/app/db/schema_contract.py
  - backend/app/models/dividend.py
  - backend/app/services/access_list.py
  - backend/app/services/corporate_actions.py
  - backend/app/tasks/dividends.py
  - backend/app/tasks/scheduler.py
  - backend/app/tasks/stock_actions.py
  - backend/app/tasks/stock_catalog_import.py
  - backend/app/tasks/stock_dividend_activation.py
  - backend/tests/test_dividend_launch_authority.py
  - backend/tests/test_dividend_launch_recovery.py
  - backend/tests/test_dividend_scheduler.py
  - deploy/RUNBOOK.md
  - deploy/backup-manifest.sql
  - deploy/backup-snapshot.py
  - deploy/db/bootstrap-roles.sql
  - deploy/deploy-entrypoint.sh
  - deploy/deploy.sh
  - deploy/recovery-bundle.sh
  - deploy/smoke-prod.sh
  - deploy/tests/run-portfolio-validation.py
  - deploy/tests/test-deploy-compatibility.sh
  - deploy/tests/test-stock-catalog-finance-recovery.sh
  - deploy/verify-restore.py
  - frontend/e2e/stock-trade-fixture.py
findings:
  critical: 0
  warning: 0
  info: 0
  total: 0
status: clean
---

# Phase 27 code review

Reviewed dividend launch and posting authority, the worker, the 0029 schema and role profiles, and the same-archive recovery and release wiring. The baseline was `2327194`. The review covered the committed implementation through `9b6c9a25d90ba0ecabffeac534f6cfde492ced67` and the Plan 27-05 recovery runner, CI and browser fixture changes present during review.

The focused regression receipt shows all 34 scheduler and activation tests passed, including 21 restricted scheduler cases. The catalogue and TLS closure fingerprints were measured on PostgreSQL, including a quarantined dump and restore. The offline deployment compatibility suite passed. A local Compose config command also resolved the generated image name for the build-only scheduler service. The final same-archive campaign is a separate execution gate.

## Narrative Findings (AI reviewer)

No open findings in the reviewed scope.

## Resolved findings

### The calendar could reopen a resolved dividend correction

**Files** `backend/app/tasks/dividends.py:69`, `backend/alembic/sql/0029_stock_dividend_launch.sql:555`

After correcting a dividend, the payment retains its original revision fingerprint and the linked decision records the applied revision. As the calendar horizon advances, the new paid-anchor path treats the applied revision as unresolved because it compares only against the original. It can write a new `held_uncertain` History entry for that already reconciled revision. The same issue affects a revision with a verified no-change decision.

**Fix** In the new worker selection and restricted hold branch, look for a final `applied` or `verified_no_change` decision covering the current revision and latest entitlement. An already reconciled revision can age out of the calendar horizon without another History entry. Keep the existing no-cash hold behavior for a new revision or entitlement that still needs reconciliation.

**Disposition** `9b6c9a2` performs the exact decision check both at discovery and inside the locked transaction. The new scheduler case applies the correction, advances the calendar horizon, runs the cycle twice, and compares the full retained ledger and cash to the pre-rollover result.

### Previously missed reconciliation entries

**Files** `backend/app/tasks/dividends.py:45`, `backend/app/tasks/dividends.py:61`, `backend/app/tasks/dividends.py:152`, `backend/alembic/sql/0029_stock_dividend_launch.sql:454`, `backend/alembic/sql/0029_stock_dividend_launch.sql:539`, `backend/alembic/sql/0029_stock_dividend_launch.sql:546`

A provider correction can move a previously credited dividend's payable date before launch while the event keeps its supported classification and an eligible entitlement. The worker excludes the current terms from the verified page. The paid-anchor page treats the current healthy monitor and eligible entitlement as sufficient and skips the original. The restricted SQL likewise rejects applying the current terms and rejects a hold on the same row. The original credit stays in cash and History without a linked reconciliation entry.

The worker can also silently skip reconciliation when the ex-date of a revised, previously paid event falls outside the current rolling calendar evidence. The verified SQL rejects the historical cutoff. The worker counts the refusal and the paid-anchor selection can still omit the event because it sees an eligible entitlement and current action state. Phase 27 research calls for a specific hold when a historical cutoff falls outside current verified evidence.

**Fix** Evaluate post-credit revisions against the original's in-policy payable date and classify rejected corrections consistently at discovery and at the restricted hold boundary. Record a linked no-cash hold when the revised date falls before launch or the current evidence no longer covers the cutoff. Keep ordinary first credits subject to the launch floor. Exercise both cases with a paid original, a revised entitlement and a replay through the scheduler role. [Phase 27 decisions](27-CONTEXT.md) · [Research on recovery after source interruption](27-RESEARCH.md#open-evidence)

**Disposition** `683012f` selects both paid cases for the hold path and permits the restricted transaction to write the linked zero-change decision. The two real regression cases in `08ef02f` passed alongside the other scheduler tests.

### Running activation status could select the previous scheduler or database

**Files** `deploy/deploy.sh:520`, `deploy/deploy.sh:569`, `deploy/RUNBOOK.md:46`

The status command verifies the selected Git checkout and then accepts the activation response of the existing Compose scheduler. The command can print `ready` for a 0029 scheduler left running on a previous candidate with the same bound date after an interrupted same-schema rollout. Its checks cover the responding process's schema, role and settings. The command does not check the actual runtime image or selected datastore binding before the runbook uses it for the post-recreate status check.

**Fix** Verify the running datastore bindings and compare the scheduler container's immutable image ID with the selected built image before reporting a release-bound status. If the command is meant to report settings alone, make the separate routing and image readback explicit in the runbook's post-recreate step.

**Disposition** `683012f` requires the completed selected checkout, an absent pending marker, matching live datastore bindings and the exact scheduler image ID before reading activation status. The local synthetic `deploy/tests/test-deploy-compatibility.sh` suite passed, including each new readiness refusal. The exact recovery run is a separate execution gate.
