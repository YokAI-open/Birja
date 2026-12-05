---
phase: 26-restore-verified-dividend-coverage-and-eligibility
plan: "02"
subsystem: stock-actions
tags: [dividends, alpaca, source-admission, postgresql]
requires:
  - phase: 08-corporate-action-safe-ownership
    provides: Immutable observations, revisions, historical ownership and operator dispositions
provides:
  - Event-specific reviewed ordinary USD dividend facts on both stock paths
  - Admitted regular-session cutoff and deferred first snapshots for forecasts
  - Exact observation proof for economically unchanged revisions after renewal
affects: [26-03, 26-04, 26-05, 26-06, 27]
tech-stack:
  added: []
  patterns: [typed reviewed evidence, immutable revision, scoped known-ID observation]
key-files:
  created:
    - backend/app/services/dividend_source_evidence.py
    - backend/tests/test_dividend_source_evidence.py
  modified:
    - backend/app/services/alpaca_actions.py
    - backend/app/services/corporate_action_rules.py
    - backend/app/services/corporate_actions.py
    - backend/app/services/stock_action_reconciliation.py
    - backend/app/services/stock_catalog_actions.py
    - backend/app/tasks/stock_actions.py
    - backend/app/tasks/stock_catalog_import.py
    - backend/tests/test_alpaca_actions.py
    - backend/tests/test_stock_action_monitoring.py
    - backend/tests/test_stock_catalog_financial_actions.py
key-decisions:
  - "The current action grant owns reviewed dividend evidence, including the exact provider event, mapped issue and separate date, rate and classification facts."
  - "A completed scoped known-ID sweep can renew unchanged Python eligibility through the original revision. The retained cash procedure still checks the original revision generation."
requirements-completed: [DIV-06, DIV-07]
duration: approximately 30 min
completed: 2026-12-05
---

# Phase 26 Plan 02: Verified dividend terms and immutable renewal summary

**Both stock collectors retained an exact reviewed ordinary USD dividend in
PostgreSQL. A completed known-ID recheck restored eligibility under a new
grant while preserving the original event, revision and historical snapshot.**

## Execution

| Task | Result | Commits |
|---|---|---|
| 26-02-01 | Bound typed evidence to the exact event, mapped listing and current permitted fields | `a8aa4f9`, `1695ff3` |
| 26-02-02 | Normalized wire-shaped records and proved exact regular-session cutoffs on both collectors | `64c3e93`, `3f62832` |
| 26-02-03 | Retained the original revision and entitlement through a current exact known-ID observation | `ea7e13e`, `34fadf2` |

## Evidence and retained lineage

- The optional `scope.dividend_evidence` member contains bounded reviewed
  records with an event UUID, provider asset, symbol, exchange, exact catalog
  issue/listing when applicable, explicit dates, Decimal rate, ordinary USD
  classification, false foreign/special/due-bill decisions, opaque reference,
  digest and UTC validity. An optional reviewed CUSIP or ISIN corroborates
  the source identifier. Parent scope supplies account, server and admitted
  field purposes.
- The featured collector passes its verified calendar to REST discovery,
  known-ID and finite replay normalization. The catalog collector supplies
  its exact admitted listing, aliases and calendar. Rate, currency, dates
  or identity contradictions remain held. Source-event UUID and replay
  mutation ID remain independent.
- Forecasts and unresolved first observations remain in action history.
  The collector defers their first entitlement until it has a proved past
  cutoff. Existing entitlement histories still process later supersession
  and holds, and all dividend events count toward the capacity limit.
- The restricted operator accepted the exact prospective corrected
  disposition on both paths after an uncertain observation or a missing
  known ID. An absent qualifying correction refused. A subsequent missing
  observation reopened the scope hold. Existing audit lists, cutoffs,
  ownership and money rows remained verifiable.

## Verification

- 140 evidence, admission and catalog enrollment tests passed. The expanded
  focused evidence tests passed all 15 cases.
- 270 normalization, action rule and monitoring cases passed in the broad
  run before an existing capacity assertion failed. Eight affected collector,
  capacity and operator cases passed after the bounded selector fix.
- Nine current renewal, operator and legacy rename-correction cases passed.
  The positive cases kept the entitlement ID and revision across both
  paths. A repeated sweep reused its observation. Stale replay and
  mismatched completion markers failed the current proof check. The
  isolated retained accounting procedure refused both requalified
  old-generation inputs.
- 159 action-resolution, corporate-action and restricted dividend-authority
  tests passed. Seven existing exact restricted featured and catalog fill
  regressions passed. The nine remaining catalog split, cutoff and
  authority cases passed separately.
- Ruff, format checks and mypy passed. Checks used an offline locked Python
  environment and independently owned PostgreSQL/Redis Docker namespaces.
  External source responses came from HTTP mocks.

## Execution adjustments

- The monitor candidate query keeps the original 1,000-row cap before
  deferring first unproved and future entitlements. Its catalog overflow
  regression now intercepts the updated read shape.
- The private reconciliation service also checks the event-specific review
  deadline before accepting a corrected revision. The existing grant can
  outlast the event review. The SQL operator authority retains its exact
  prospective preconditions. Existing catalog correction behavior through
  a separately verified rename remains intact.

## Consumer handoff

Plan 26-03 passes `known_sweep_key=<SHA-256>` to `persist_action_batch`
along with an exact `ActionCoverage("known_id", id, id, True, "matched")`
witness for each positively accepted record. The collector publishes
`last_completed.known_sweep_key` and `last_completed.calendar_generation`
in the exact completed scope. In-progress sweeps and replayed emissions
cannot satisfy the current reader. Plan 26-05 consumes the completed
proof through `current_dividend_revision` and validates the historical
launch boundary. At this stage the completed witness is seeded in isolated
renewal tests.

Phase 27 needs an immutable cash-authority successor with featured/catalog
parity, restricted-role and exact recovery proof. Phase 26's credentialed
source qualification and candidate-wide coverage and recovery gates
remain tracked in Plan 26-06.

## Self-Check: PASSED
