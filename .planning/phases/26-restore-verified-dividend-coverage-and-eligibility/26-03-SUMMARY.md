---
phase: 26-restore-verified-dividend-coverage-and-eligibility
plan: "03"
subsystem: stock-actions
tags: [postgresql, pagination, replay, dividends, qualification]
requires:
  - phase: 26-01
    provides: Independent default-off dividend posting
  - phase: 26-02
    provides: Reviewed terms and exact known-ID observation proof
provides:
  - Durable independent discovery, known-ID and finite replay progress
  - Completed source coverage and last-attempt diagnostics
  - Private source-only qualification command with shared bounded ledger
affects: [26-04, 26-05, 26-06, 27]
tech-stack:
  added: []
  patterns: [fixed membership, terminal replay witness, durable attempt charge]
key-files:
  created:
    - backend/app/tasks/stock_action_qualification.py
    - backend/tests/test_stock_action_qualification.py
  modified:
    - backend/app/services/alpaca_actions.py
    - backend/app/tasks/stock_actions.py
    - backend/tests/test_alpaca_actions.py
    - backend/tests/test_stock_action_monitoring.py
key-decisions:
  - "Freeze canonical source membership after accepted discovery and publish only complete scopes."
  - "Keep the accepted replay range separate from later REST progress."
  - "Charge the protected campaign before egress and preserve the ledger through restart."
requirements-completed: [DIV-06, DIV-07]
duration: approximately 37 min
completed: 2026-12-05
---

# Phase 26 Plan 03 — Completed source coverage and guarded qualification

**Both stock collectors resume bounded provider work from PostgreSQL and
publish a current lease only after discovery, exact known-ID rechecks and
finite replay complete under the same authority.**

## Execution

| Task | Result | Commits |
| --- | --- | --- |
| 26-03-01 | Bound known-ID tokens to exact request and evidence. Distinguish matches, uncertainty and exhausted absence. Honor smaller observed provider limits while they apply. | `3b8b6b6`, `180bbe5` |
| 26-03-02 | Freeze at most 1,000 known IDs and resume 32-ID chunks. Retain the completed replay proof and record a separate attempt outcome. Share available cycle capacity across stock cohorts. | `1d2a02d`, `98d2ad1` |
| 26-03-03 | Add a protected manifest command with HTTP-free preflight, exact request allowlists, financial no-op verification and one restartable provider budget. Retain accepted fingerprints when restarting a rejected chunk. | `0e82372`, `f39bbc2` |

## Stored coverage

- `staged_continuation.last_completed` records the scope fingerprint,
  `start`, `end`, `checked_at`, `observations`, `quiet`, exact
  `known_sweep_key` and `known_count`, `calendar_generation` and the
  accepted `replay` range with its terminal witness. Renewal keeps the
  earlier completed record available for diagnostics while new evidence
  is pending.
- `last_attempt` records `started_at`, last accepted `progress_at`,
  `checked_at`, attempt and observation counts, `outcome`, and the
  bounded outcome `reason`. The current lease still comes from the
  authoritative state and its matching catalog coverage row.
- A fixed target retains `next_date`, the exact page token, replay
  frontier and `replay_terminal`, frozen `known_sweep` membership and
  chunk markers, refused-token retry state, and the checkpoint epoch.
  Complete replay evidence serves the remaining REST-only cycles for
  that target. Missing-ID witnesses are emitted after every frozen chunk
  exhausts. Positive identity uncertainty holds the affected coin
  during collection.

## Verification

- The final adapter, admission, repeated known-page and command
  selectors passed all 252 cases. The command's module help, Ruff lint,
  Ruff formatting and mypy passed.
- All 50 planned monitoring and stock-session selectors passed during
  integration. Five additional checks passed after allowing the
  featured collector to use the available budget for several segments.
- The broad monitoring and session run had 111 passing tests and two
  earlier fixture expectations tied to deferring the first known-ID
  sweep. Both adjusted cases passed on targeted reruns, along with the
  mixed-cohort quota contract.
- The command's integrated PostgreSQL/Redis test uses both actual
  collector paths with the 90-day horizon and 31-day segments. The
  preflight charges zero requests and initially estimates 14 required
  requests. Four independent REST probes, a refused page token, a
  process interruption and a resumed campaign exercised the ledger.
  The run used two replay attempts and stayed within 24 total and
  eight per cycle. The financial snapshot matched exactly, and repeated
  invocation returned the already recorded result. REST-only, missing
  attempt headroom and foreign PostgreSQL identity cases refused the
  affected work.

## Qualification handoff

Run `python -m app.tasks.stock_action_qualification --manifest PATH
--check-only` against the specific owned disposable stack. The manifest
binds its PostgreSQL system identifier, Redis server run ID, current
source digest, account and server, the exact featured and selected
catalog representatives, their immutable provider event IDs, REST probe
dates, private destination reference, quota and expiry. The schema guard
expects revision 0028 with runtime grants and the stock scheduler's
allowlist must name the exact reserved synthetic owner
`phase26-qualification@example.com`.

The `--run` mode derives provider destinations from the existing fixed
REST and replay routes. A protected sibling campaign receipt retains
charges, probe outcomes and the financial snapshot digest. In REST-only
mode the command runs the independently available probes, keeps replay
pending and skips collector publication. The catalog probe requires the
existing typed catalog action policy. The action-only collector entry
skips the effect handlers, including the entitlement and split paths.

Plan 26-04 can consume the safe status fields. Plan 26-05 reads completed
calendar and known-ID witnesses and the retained historical journal.
Current private credentials, exact production-equivalent qualification,
candidate-wide coverage and recovery receipts remain Plan 26-06 work.

## Execution adjustments

- The standalone protocol test reused the existing terminal replay
  regression after the exact known-ID continuation test exposed the
  missing state.
- The real test fixture uses the standard disposable connection and
  revision 0028 grants. Its reserved example.com email passes the
  existing access-list validator.
- Existing monitor fixtures now answer the first known-ID request with
  the facts they have just returned through discovery. Missing evidence
  is tested in the later confirmed-gap run.

## Self-Check: PASSED
