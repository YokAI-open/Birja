---
phase: 27-credit-dividends-and-verify-live-delivery
plan: "04"
subsystem: postgres-recovery
tags: [postgresql, dividends, backup, restore, recovery]
requires:
  - phase: 27-01
    provides: Exact 0029 schema, protected launch policy and restricted cash authority
  - phase: 27-02
    provides: Read-only activation check and bounded dividend worker
provides:
  - Exact deploy-recovery-v10 payload 9 for schema 0029
  - Immutable 0028 predecessor source in the successor package
  - Verified launch policy, original, correction and accepted replay after restore
  - Canonical source and restore authority fingerprints for 0029
affects: [27-05, 27-06]
tech-stack:
  added: []
  patterns: [exact archived payload, canonical manifest equality, no-ACL quarantine]
key-files:
  created:
    - backend/tests/test_dividend_launch_recovery.py
  modified:
    - deploy/backup-snapshot.py
    - deploy/backup-manifest.sql
    - deploy/verify-restore.py
    - deploy/recovery-bundle.sh
    - deploy/tests/portfolio-sources.py
    - deploy/tests/portfolio-retained-sources.json
    - deploy/tests/test-portfolio-recovery-contracts.py
    - deploy/tests/test-stock-recovery-contracts.py
key-decisions:
  - "Select 0029 via deploy-recovery-v10 and payload 9 with the 0028 predecessor held as a fixed separate source archive."
  - "Compare launch day and binding timestamp with the canonical policy digest before the fixed 0029 privilege regrant."
  - "Require a selected accepted worker cycle and exact prior receipt after restoration. Compare all canonical tables and sequences after replay."
requirements-completed: [DIV-09, DIV-11, DIV-12]
duration: approximately 23 min
completed: 2026-12-05
---

# Phase 27 Plan 04 — Verified launch-bound recovery

The 0029 producer preserves the protected New York launch day and
binding timestamp, dividend ledger and daily values in a canonical
backup. The verifier authenticates the no-ACL clone and then restores
its reviewed privileges. An accepted dividend replay returns the prior
receipts with identical financial state.

## Task commits

| Task | Result | Commits |
|---|---|---|
| 27-04-01 | Verified a complete `deploy-recovery-v10` artifact and independently authenticated the retained v9 artifact. | `c554b46`, `2a01d18` |
| 27-04-02 | Verified the 0029 launch policy and ledger before restoring grants. Restored a real logical snapshot and replayed the preserved dividend and correction. | `35ece18`, `dd17900` |

## Evidence

- Portfolio recovery contracts passed 19 cases. Run the checked-in Python suite at `deploy/tests/test-portfolio-recovery-contracts.py`.
- `deploy/tests/test-stock-recovery-contracts.py` with `--postgres` covered
  33 cases across 31 passes and a successful targeted rerun of both retained
  fresh-cluster cases. The offline test daemon needed the authenticated
  recovery image alias and a default bridge for these two cases.
- `deploy/tests/test-restore-safety.sh` passed six cases.
- `backend/tests/test_dividend_launch_recovery.py` passed in 23.97s on
  an owned PostgreSQL and Redis stack. The exact snapshot restored with
  posting off and retained one payment, one correction and $101.50 cash.
  After a fresh synthetic observation of the same economic revision, the
  normal worker accepted one selected item. Direct restricted replay
  returned the same payment and correction receipt IDs. All canonical
  tables, financial totals, dated policy and identity sequences matched
  the pre-replay clone. Ruff, format and diff checks passed.
- The complete 0029 test tool archive from `dd17900` authenticated as
  `deploy-recovery-v10`, payload 9. Its SHA-256 is
  `3d263e13640a42131767fae83c066c27a08a673c96903eed121552542068cfd1`.
  The existing 0028 v9 artifact authenticated with SHA-256
  `005b0db88ebcbcf8bbffbc2007b6acf2934849ddab0758a1ca3373ef881f5f87`.
  Both used the same checksum-verified, cached PostgreSQL image manifests.
- The selected production predecessor commit
  `ad67c345da074258e3907082331c44721bece68a` has its own complete source
  archive digest `c98456565ef32d2f74170973232418223050791bed1e4f3e6e8c5c55f12686b2`.

## Deviations

The retained source matrix JSON gained a separate 0028 entry so the
successor has the exact released predecessor bytes. Existing older
payload inventories keep their historical membership. The real snapshot
fixture found that 0029 also needs `daily_value_state`, which now uses
explicit 0028 and 0029 dispatch. The targeted clone proof uses the checked-in
local synthetic role configuration. Plan 27-05 qualifies the release with
separate TLS and selected rollback stages of the same-archive campaign.

## Next plan

Plan 27-05 can select `bundle-v9` or `recovery-bundle.sh package-v10`,
`profile_for('0029')`, and `sources/portfolio0028.tar`. The successor
profile still needs the exact release cutover, image and CI campaign.

## Self-Check: PASSED

The implementation and verification commits exist, the new PostgreSQL
regression is tracked, and all probe databases belonged to disposable
local namespaces.
