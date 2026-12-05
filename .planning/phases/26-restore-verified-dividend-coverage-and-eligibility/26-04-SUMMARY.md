---
phase: 26-restore-verified-dividend-coverage-and-eligibility
plan: "04"
subsystem: stock-actions
tags: [operator, postgresql, source-coverage, renewal]
requires:
  - phase: 26-03
    provides: Durable attempt and completed coverage projections with resumable known-ID and replay evidence
provides:
  - Private read-only source health and limiting admission deadlines
  - Reviewed same-store renewal rehearsal and dated first-failure evidence
affects: [26-05, 26-06, 27]
tech-stack:
  added: []
  patterns: [bounded operator read, exact predecessor and replacement verification]
key-files:
  created:
    - backend/app/tasks/stock_action_status.py
    - backend/tests/test_stock_action_status.py
    - backend/tests/test_stock_action_renewal.py
    - .planning/phases/26-restore-verified-dividend-coverage-and-eligibility/26-RENEWAL-REHEARSAL.md
  modified:
    - backend/app/tasks/stock_actions.py
    - deploy/STOCK-DATA-ADMISSION.md
key-decisions:
  - "Use the existing restricted migrator connection with verified TLS for private read-only source status."
  - "Keep the latest completed interval separate from activity, dispatch and admission expiry."
  - "Report the original guarded restore failure and the available evidence gap separately from the later successful restore."
requirements-completed: [DIV-07]
duration: approximately 17 min
completed: 2026-12-05
---

# Phase 26 Plan 04 — Source health and reviewed renewal

**The operator can identify the authority that expires first and see
the last completed coverage. The PostgreSQL rehearsal restored both
collectors under reviewed replacement authority and preserved the
original event, revision, eligible shares and financial records.**

## Execution

| Task | Result | Commits |
|---|---|---|
| 26-04-01 | Added the private `stock_action_status` command with bounded catalog pages, expiry, fresh and completed coverage, latest activity and dispatch status | `2a41766`, `c9bfc21` |
| 26-04-02 | Documented the 15-minute candidate cadence and rehearsed missed expiry, refusal, exact replacement and both re-observations in the same store | `e21b18d` |

## Verification

- Four status tests passed. The featured collector's quiet proof matched
  the reported current coverage. Changed reference authority made the
  earlier proof stale. Expired catalog scope remained inspectable with
  dispatch disabled. The catalog current lease, refusal, bounded cursor,
  read-only PostgreSQL transaction and redacted projection were exercised.
- Four renewal, exact reviewed admission, atomic calendar and retained
  catalog monitor tests passed. The same-store rehearsal used revision
  0028 with authenticated restricted migrator and scheduler connections.
  Expired input produced zero mock provider requests. Wrong or expired
  packets refused and review left the predecessor unchanged. Replacement
  atomically published 272 calendar session rows with matching generation.
- Both collectors rechecked their exact retained event ID. The fresh
  observation matched the new grant and the completed sweep key on the
  original revision. Historical rederivation kept both original entitlement
  IDs, fingerprints and quantities. The restricted cash method refused
  both older-generation inputs, and the ledger and event identities
  matched their original snapshots.
- Ruff, format checks, mypy for both affected task modules and module
  help passed.

## Adjustments

- Factored the original featured fingerprint expression and exposed the
  existing catalog fingerprint's two configuration inputs. The hash
  input order, values and serialization are unchanged. The status tests
  exercised collector-produced proof and changed reference evidence.
- The same-store test uses the existing runtime and operator functions.
  Fixture corrections authenticated the owner bootstrap as migrator,
  used integer revocation IDs and put each final eligibility check in
  its own restricted scheduler transaction.

## Handoff

- The first-renewal guarded restore failure is verified. Its exact failing
  assertion and exception were absent from the retained evidence. A later
  restore succeeded. [Dated evidence and rehearsal](26-RENEWAL-REHEARSAL.md)
- Phase 27 can adopt the documented recurrence through the existing
  approved release and operator setup. Current source authorization,
  actual provider qualification and release-wide gates belong to
  Plan 26-06. [Operator procedure](../../../deploy/STOCK-DATA-ADMISSION.md#recurring-action-source-review)

## Self-Check: PASSED
