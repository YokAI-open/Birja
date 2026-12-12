---
phase: 35-verify-recovery-and-production-metal-trading
reviewed: 2026-12-11T09:02:18Z
reviewed_source: c2ba9439d5cc13fc79d4196654cfb01bb70eb2d0
diff_base: 6e83f71acfd6f1f70b3e95fc2945f5a8456404a3
depth: standard
files_reviewed: 2
files_reviewed_list:
  - deploy/metal-release-stage.py
  - deploy/tests/test-metal-cutover-contracts.py
findings:
  critical: 0
  warning: 1
  info: 0
  total: 1
status: issues_found
---

# Phase 35 Code Re-review

- **Reviewed** 2026-12-11T09:02:18Z
- **Source** `c2ba9439d5cc13fc79d4196654cfb01bb70eb2d0`
- **Status** No blockers found in the focused re-review

## Summary

The predecessor retry now distinguishes a durable original writer restart from an uncompleted route restoration. It requires the original binding, backup config digest, datastore mount identities and protected original image overlay before resuming the interrupted original writer set. The test drives a partial original restart, refuses a different running image and then finishes the expected predecessor restart with the original config. The successor writer boundary retains its separate forward-only path.

| Earlier finding | Re-review result |
| --- | --- |
| CR-01 Backup routing digest | Prior fix retained. |
| CR-02 Expired admission after durable successor marker | Prior fix retained. |
| CR-03 Maintenance fallback and partial original restart | Addressed in the reviewed source. The branch keyed by `original_writers_reopen_pending` checks the restored original route and avoids the all-writers-stopped guard on valid partial retries. |
| CR-04 Selected rollback and preflight evidence | CI scopes remain a live isolated Compose projection, modeled metals controller transitions and measured retained legacy Docker rollback. The actual metals host still needs its own preflight, cutover and recovery evidence. |
| CR-05 Historical packager invocation | Prior fix retained. |
| CR-06 Current readiness on completed rerun | Prior fix retained. |
| WR-01 Archived collector verification and WR-02 Inherited-state evidence | Prior fixes retained. |

This was a static re-review of two changed files and the affected recovery call chain. The execution agent reported 11 controller tests passed. The full exact-source campaign was still running. This review did not execute a hosted or production check.

## Narrative Findings (AI reviewer)

### WR-03: Partial writer identity checks omit the database role and TLS settings before restart

**Severity** WARNING

**File** `deploy/metal-release-stage.py:913`

The check on an already-running predecessor writer compares the pinned image and `POSTURE_FIELDS`. Those fields omit `ENV`, the CA file and the database URL. The final predecessor check verifies those values after starting the writer set, so a mismatch prevents successful completion. The earlier guard could detect a same-image writer with unexpected database settings before starting the other writer.

**Fix** Validate `ops.role_binding(env, service)` for the running predecessor writer before Compose restart. Keep the final predecessor check and add a same-image, wrong-role refusal to the partial-restart test.
