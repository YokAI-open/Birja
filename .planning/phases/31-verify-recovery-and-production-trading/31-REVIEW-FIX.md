---
phase: 31-verify-recovery-and-production-trading
fixed_at: 2026-12-07T16:25:20Z
review_path: .planning/phases/31-verify-recovery-and-production-trading/31-REVIEW.md
iteration: 2
findings_in_scope: 6
fixed: 6
corrections_awaiting_re_review: 0
skipped: 0
status: all_fixed
---

# Phase 31 Code Review Fix Report

The first correction pass builds on `89cd5da2f1033d6665fae0b2e3dd19f73c0062a3` and ends at `3ac4aceebf3c1268037f1ee2d1f15002d82110f9`. Independent re-review accepted four findings and required two further corrections. The second pass and its final independent re-review are recorded below.

## Fixed issues

### CR-01 Compose overlay and interrupted routing

Commit `566c2540` updates `deploy/bond-release-stage.py` and `deploy/tests/test-selected-cutover-contracts.py`. The supervisor journals the selection before changing either routing file and uses the retained binding tool's complete Compose overlay. A fixture interrupted the second file write, and the real Compose parser accepted the reconciled overlay.

### CR-02 Recovery before a possible write

Commit `0ce10c04` updates `deploy/bond-release-stage.py` and `deploy/tests/test-selected-cutover-contracts.py`. The fence records the original writer, volume, deployment, and recovery identities before stopping either writer. Recovery verifies intact original datastores after a partial stop or failed backup. After copying or routing, it checks the observed mounts and frozen original evidence before starting the old writers. The mixed-mount reverse regression and completed-recovery retry check are in `3ac4acee`.

### CR-03 Fresh inventory and authenticated original manifest

Commit `0988e0a9` updates `deploy/bond-release-stage.py` and `deploy/tests/test-selected-cutover-contracts.py`. The frozen-ledger comparison loads the quota refreshed by the retained recovery gate under the same lock, verifies the exact snapshot and manifest digest, and compares the authenticated payload with the original canonical state. The contract rejects a changed byte before decoding the payload.

### CR-04 Restart of selected 0031 after the writer boundary

Commit `129e2c22` updates `deploy/bond-release-stage.py`, `deploy/deploy-entrypoint.sh`, `deploy/tests/ops-fixtures.py`, and `deploy/tests/test-selected-cutover-contracts.py`. The supervisor checks live admission immediately before recording the writer boundary. A stopped successor can then restart on its verified selected volumes even if the original admission expires. Retained OPS activation can retry an interrupted pointer swap using an independent temporary path. The guarded rehearsal driver also performs the extra admission readback.

### CR-05 Runtime, recovery, and trading readiness

Commit `b7435ddf` updates `deploy/bond-release-stage.py`, `deploy/RUNBOOK.md`, and `deploy/tests/test-selected-cutover-contracts.py`. The first trading proof must match the admitted issue and contract digests and next opening. The supervisor can still activate compatible recovery for the serving selected ledger when bond admission is held. The maintenance verifier and status command report holds and return a nonzero exit where trading evidence is required.

### CR-06 Live ledger cents and partial basis

Commit `4ac6f023` updates `deploy/bond-release-stage.py` and `deploy/tests/test-selected-cutover-contracts.py`. Reconciliation projects the stored clean and dirty prices using the ledger's Decimal precision and half-even rounding, checks the signed cash and recorded balance, and applies the same partial-sale basis rule. The receipt contract covers the midpoint with an existing position and a dirty price that differs from the clean price beyond ordinary Decimal precision.

## Verification

- Selected cutover contracts passed all 24 cases, including real Compose configuration, forward and reverse routing, fence interruption, expired admission, and exact ledger reconciliation.
- The CI, portfolio recovery, portfolio validation, bond snapshot, and bond fixture suites passed 120, 21, 48, 4, and 8 contracts respectively. Deploy compatibility and the isolated retained installer self-test also passed.
- Ruff's syntax and name checks, shell syntax, and Git whitespace checks passed.
- The prior aggregate validation belongs to the earlier source and archive. Exact-source recovery and live acceptance evidence remain separate.

## Independent re-review

Reviewed exact source `3ac4aceebf3c1268037f1ee2d1f15002d82110f9` against `89cd5da2f1033d6665fae0b2e3dd19f73c0062a3`. **Verdict: changes required.** CR-01, CR-02, CR-03 and CR-06 pass static re-review. CR-04 and CR-05 retain blocking cases.

- CR-01 uses the retained binding tool's complete Compose overlay. Recovery journals the chosen route and rewrites both files from observed mounts before rerendering Compose.
- CR-02 records the original writer, datastore and retained-tool identities before stopping the writers. Before copy it can reopen the verified intact original route after a partial stop or failed backup. After copy or routing it stops candidate instances, restores both routing files and verifies the frozen original before reopening. The possible-writer marker continues to forbid reopening the original.
- CR-03 reloads the v10 configuration after the recovery gate refreshes its quota under the inherited lock. It verifies the fetched manifest digest before decoding or comparing values.
- CR-04 removes expiry from the post-marker writer restart and gives the retained OPS pointer an interruption-safe temporary path. A separate checkout handoff can still prevent resumption.
- CR-05 keeps compatible v11 backup activation available for a healthy successor with held bond inputs. Current order confirmation still loads current eligible market state and checks the preview deadline. The initial trading proof still mishandles a regular session transition.
- CR-06 reads both original numeric prices and uses the ledger's precision 100 and half-even rule. The signed cash delta and matching stored cash are independently checked. Partial basis uses half-even at precision 50, with a separate full-sale case.

### CR-04 BLOCKER — Interrupted source handoff can strand the selected release

**File** `deploy/bond-release-stage.py:955–962`, `deploy/deploy.sh:378–416`

**Issue** — The production restart calls `checkout_source` after the possible-writer marker. That helper removes the sparse launcher's current file before changing the checkout. If the process is interrupted before checkout updates HEAD, the next call reaches `launcher.lstat()` and fails because the file is absent. If HEAD was already updated, `start_writers()` skips checkout and the launcher is never restored. The fixed `deploy.sh.handoff` temporary filename is also refused if a previous attempt left it behind. The revised OPS symlink swap does not repair this earlier handoff.

**Fix** — Persist protected intent for the exact source handoff before removing the launcher. Reconcile the expected launcher and the approved checkout under the existing lock on both original and target HEAD. Use a unique temporary path and verify the sparse patterns and checkout before restoring the exact wrapper. Cover both interruption positions in an isolated regression.

### CR-05 BLOCKER — An ordinary session opening invalidates the first trading proof

**File** `deploy/bond-release-stage.py:920–928`, `deploy/bond-release-stage.py:1122–1132`, `deploy/bond-release-stage.py:1192–1199`, `backend/app/services/bond_markets.py:89–105`

**Issue** — Full dictionary equality includes `reason` and `next_open_at`, which change when the same qualified issues move from `market_closed` into `open`. If the writer boundary is recorded just before the expected opening and serving readback runs just after it, both original issue and contract digests are still correctly admitted. The code nevertheless records a hold, never persists the first serving admission, and rejects maintenance proof. Checking the host and database clocks across the same boundary can also cause two successful prewriter readings to disagree on those fields.

**Fix** — Validate each read for its own current eligible session and coverage using `admission_evidence()`. Match the two immutable issue identities, input and contract digests, and expiry with `same_inputs()`. Store both timestamped session results and accept a genuine closed-to-open transition on the same reviewed inputs. Keep changed input or contract digests and invalid current coverage as refusals. Add the expected session transition to the serving test and preserve the changed-contract and invalid-expiry cases.

Re-review used static source and the recorded targeted checks. The recorded 24 selected and 201 adjacent contracts were run by the fixer. The earlier full synthetic aggregate remains attributed to `be53100b` and its v11 archive. The changed supervisor and recovery fixture are part of the v11 payload and must be qualified from the final source for the hosted-main handoff. No real host, provider, or remote operation ran in this review.

## Second correction pass

The candidate source is `c7757e3b211044a830da48885103c177270f429d`. Both changes have the status `fixed: requires human verification` pending independent re-review.

### CR-04 Restartable sparse source handoff

Commit `46f049d6` adds a bond-only handoff. After the writer boundary, it verifies the sparse patterns, working tree, and root-owned managed launcher and persists the old source, tested source tree, retained OPS identity, and launcher digest before unlinking. It accepts a missing launcher only with the matching pending intent, and restores the verified bytes from a unique private temporary file. The legacy checkout helper remains in use for ordinary deploy and rollback.

Real temporary Git clones proved continuation after abrupt process exit on either side of the actual HEAD change. Stale temporary artifacts and repeated successful calls preserve the expected launcher. A missing launcher without pending intent and an unrelated source change both refuse. Commit `c7757e3b` also proves that the original HEAD recovers the exact launcher when a retry's Git checkout fails before changing HEAD.

### CR-05 Admission across a regular session opening

Commit `eb726836` validates each packet, staged app, and serving app report for its own observed session. Comparison uses the immutable issue, quote digest, contract digest, and expiry. The journal keeps each report's checked time and session reason, and the maintenance receipt recognizes independently qualified evidence across an opening. The current report still rejects changed input or contract digests, expired evidence, and invalid reopening coverage.

All 27 selected cutover contracts passed, including the real sparse Git interruptions, Compose configuration, closed-to-open writer and serving evidence, and maintenance receipt. The bond snapshot and release fixture contracts, retained installer self-test, deploy compatibility, Ruff syntax and name checks, shell syntax, and Git whitespace checks also passed. The full exact-source aggregate and the live rollout acceptance remain pending.

## Final independent re-review

**Verdict: both remaining blockers are resolved in `c7757e3b211044a830da48885103c177270f429d`.** Reviewed the delta from `3ac4aceebf3c1268037f1ee2d1f15002d82110f9` and the linked retained checkout and admission interfaces.

- CR-04 records the exact source, tree, OPS release and launcher digest before unlinking. A matching pending handoff can repair an absent launcher on either approved HEAD. A failed checkout on the old HEAD restores the launcher and preserves the pending intent. A retry already on the successor verifies its tree, restores the exact launcher when needed and marks the handoff complete. The temporary launch file has a unique private path. Missing intent, unrelated checkout changes and mismatched identities still refuse.
- CR-05 compares issue identity, quote and contract digests, and normalized expiry while recording each report's own checked time and session state. The writer and serving evidence can span an ordinary opening. Invalid coverage, expired evidence or changed digests still refuse, while the verified selected ledger can restart and activate compatible recovery independently of trading readiness.

The fixer recorded 27 guarded contracts on this source, including temporary Git clones on both sides of the HEAD change and closed-to-open admission and maintenance receipts. This independent pass used static source and the recorded results. The earlier full synthetic aggregate remains bound to `be53100b` and its v11 archive. The exact-source aggregate, hosted main artifact and live rollout verification are pending.
