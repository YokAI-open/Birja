---
phase: 35
slug: verify-recovery-and-production-metal-trading
status: planned
nyquist_compliant: true
wave_0_complete: false
created: 2026-12-11
---

# Phase 35 Validation Strategy

## Infrastructure

| Scope | Existing entry point | Evidence |
| --- | --- | --- |
| Source, exact ledger and role contracts | Backend `uv run pytest` against the dedicated PostgreSQL and Redis stack | Fixture rows, observed schema, grants, exact `Decimal` deltas and preserved receipts |
| Existing built candidate paths | `python3 deploy/tests/run-stock-browser.py --suite metals` | Compiler and image identity, Playwright cases and API/ledger comparisons |
| Required build and hosted release checks | `.github/workflows/ci.yml` | `backend`, `frontend`, `image`, `e2e`, `ops` and `ci-pass` at each applicable tested SHA |
| Current recovery and retained predecessors | `deploy/tests/run-portfolio-validation.py`, `deploy/recovery-bundle.sh`, `deploy/backup-snapshot.py`, `deploy/verify-restore.py` | Manifest, source, migration and image identities, one matching archive across relevant current stages and unchanged retained historical source |
| Actual target and serving release | `deploy/RUNBOOK.md`, retained `birja-deploy`, `birja-backup-status` and `birja-restore-check` | Protected preflight and rollout evidence, sanitized serving receipt, later cycle and independent restore |

## Sampling

- Run the shortest affected contract or service checks after each change.
  Check changed bits again in the relevant built or protected integration
  environment before promotion.
- Reuse evidence when its source, stack, input and contract hashes still match.
  Record when a change invalidates prior evidence.
- At each required release boundary, wait for the full hosted run on that SHA.
  Inspect every required job and bind release evidence to the exact candidate
  that passed. Keep the current coverage, image and recovery gates.
- Use bounded commands, single-run receipts and finite status checks. Resume
  a pending source slot or operational step from its durable evidence.
  Record actual scope and reason for a refusal or pending production check.

## Verification obligations

| Requirement | Outcome | Evidence required |
| --- | --- | --- |
| METAL-14 | Six orders, exact money, stale and repriced refusal, cross-asset contention, original receipt recovery and scheduler restart | Required hosted built-app and PostgreSQL evidence. Run production without CI inputs. |
| METAL-15 | Both populated upgrades, historical identity, `0033` archive and exact restored money and market records | Archived `0031` binding and current profile receipt, exact before/after comparison, private History and duplicate receipt readback. |
| METAL-16 | On-host released candidate configuration, source, prices, ability to advance and window | Bound preflight output with refusal coverage and fresh recheck before writers open. |
| METAL-17 | Serving buy and sell for each metal, later distinct accepted day and independent restore | Six scoped immutable receipts and private reconciliation, persisted collector evidence, exact restored state and signed release/target evidence. |

## Per-task verification map

Each linked task carries the exact command and its acceptance criteria. New
tests are created in the owning plan before downstream use. The task
summaries retain measured results and evidence scope.

| Task | Wave | Requirements | Focused proof |
| --- | --- | --- | --- |
| [35-01-01](35-01-PLAN.md) | 1 | METAL-15 | Exact profile/source refusal and retained v11 |
| [35-01-02](35-01-PLAN.md) | 1 | METAL-15 | 0033 canonical state, authority and sequence parity |
| [35-02-01](35-02-PLAN.md) | 3 | METAL-15 | Two populated PostgreSQL migrations and exact balances |
| [35-02-02](35-02-PLAN.md) | 3 | METAL-15 | Exact encrypted cold restore and normal original receipt replay |
| [35-03-01](35-03-PLAN.md) | 1 | METAL-14, METAL-16 | Normal eligibility and immutable market evidence |
| [35-03-02](35-03-PLAN.md) | 1 | METAL-14, METAL-16 | Effective flag, authorized slot match and rollover refusal |
| [35-04-01](35-04-PLAN.md) | 2 | METAL-14, METAL-16 | Six built fills, price refusal, contention and exact cash |
| [35-04-02](35-04-PLAN.md) | 2 | METAL-14, METAL-16 | Real scheduler restart with no duplicate slot |
| [35-05-01](35-05-PLAN.md) | 2 | METAL-15, METAL-16 | Exact target binding and complete supervisor package |
| [35-05-02](35-05-PLAN.md) | 2 | METAL-15, METAL-16 | Protected claim, candidate fallback and writer boundary |
| [35-05-03](35-05-PLAN.md) | 2 | METAL-15, METAL-16 | Scoped six-fill and later-cycle evidence verifier |
| [35-06-01](35-06-PLAN.md) | 4 | METAL-14, METAL-15, METAL-16 | Exact same-archive current campaign and bounded preflight |
| [35-06-02](35-06-PLAN.md) | 4 | METAL-14, METAL-15, METAL-16 | Full hosted gates, affected local rehearsal and review |
| [35-07-01](35-07-PLAN.md) | 5 | METAL-14, METAL-15, METAL-16 | Read-only checked feature identity for publication |
| [35-07-02](35-07-PLAN.md) | 5 | METAL-14, METAL-15, METAL-16 | Required tested merge and exact release PR checks |
| [35-07-03](35-07-PLAN.md) | 5 | METAL-14, METAL-15, METAL-16 | Required main checks and matched retained artifact |
| [35-08-01](35-08-PLAN.md) | 6 | METAL-15, METAL-16, METAL-17 | Measured target and private recovery prerequisites |
| [35-08-02](35-08-PLAN.md) | 6 | METAL-15, METAL-16, METAL-17 | Exact production and restore scope |
| [35-08-03](35-08-PLAN.md) | 6 | METAL-15, METAL-16, METAL-17 | Real candidate preflight before serving, then isolated successor recovery |
| [35-09-01](35-09-PLAN.md) | 7 | METAL-15, METAL-17 | Scoped normal private session and real mark readiness |
| [35-09-02](35-09-PLAN.md) | 7 | METAL-15, METAL-17 | Six real-source fills and exact reconciled outcomes |
| [35-09-03](35-09-PLAN.md) | 7 | METAL-15, METAL-17 | Distinct later collection, independent restore and requirement closeout |

## Execution checkpoints

- Use the existing locked test environment. Wave 1 adds profile and readiness
  contracts. Wave 2 builds the complete package before Wave 3 uses it for the
  populated upgrades and recovery proofs. No separate bootstrap phase is needed.
- Publication and rollover use the actions authorized for the exact release.
  Reuse approval where it already covers the measured step. Use the private
  acceptance flow and its existing ownership checks for the serving proof.
- On the actual host, record the present owner, real slot and usable observed
  dates. Apply the same predicates used by CI. Preserve status and next
  permissible check when the real provider cycle has not happened yet.

## Sign-off

- [x] Every task has an executable check and acceptance criteria.
- [x] All four requirements and all seven context decisions map to concrete evidence. Independent planning review passed across nine plans and 22 tasks.
- [ ] Runtime results are recorded on the exact candidate and serving release.
