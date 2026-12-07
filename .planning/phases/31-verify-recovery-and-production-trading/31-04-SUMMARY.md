---
phase: 31-verify-recovery-and-production-trading
plan: "04"
subsystem: bond-release-verification
tags: [bonds, trading, settlement, postgresql, tls, recovery]
requires:
  - phase: 31-verify-recovery-and-production-trading
    provides: Exact 0031 runtime authority, release status checks and restored bond ledger
provides:
  - Source-bound synthetic bond order and settlement witness for the release recovery campaign
  - Exact order, coupon, redemption, daily valuation and restored replay evidence
affects: [31-06, 31-07]
tech-stack:
  added: []
  patterns: [Owned internal Docker fixture, verified TLS roles, authenticated route transactions]
key-files:
  created: [deploy/tests/bond-release-fixture.py, deploy/tests/test-bond-release-fixture-contracts.py]
  modified: []
key-decisions:
  - Keep synthetic market inputs, email delivery and order clocks within the isolated test process.
  - Settle on the normal scheduler using PostgreSQL time, then check original receipts and zero ledger delta after replay.
requirements-completed: [BOND-18, BOND-19, BOND-20]
duration: 25min
completed: 2026-12-07
---

# Phase 31 Plan 04 — Production-Shaped Bond Witness

**Authenticated Treasury and corporate orders, three ordinary settlement receipts and exact restore replay run in a source-bound, verified-TLS fixture.**

| Task | Failing tests | Implementation |
| --- | --- | --- |
| Bind and exercise the release order runtime | `061d083d` | `62ed9966` |
| Settle and replay bonds after recovery | `41908738` | `b29b77a1`, `5a201538` |

## Verification

- Eight standalone witness contracts passed. The focused real PostgreSQL suite passed all 32 schema, payment and trading tests.
- The exact application code in the pinned candidate runtime at `5a201538` used normal email-code authentication and both stock and crypto routes. The two base issues completed four normal simulated fills. The same HTTP routes also booked three fills for the payment fixture. The witness checked exact clean consideration, accrued interest, cash, face and cost basis and exercised closed, stale, held, changed-preview, wrong-portfolio, lot, cash and face refusals.
- The ordinary candidate scheduler posted three receipts in two groups under `birja_scheduler`. The Treasury seller received `$2.44` after selling all face following the cutoff. The matured corporate holding received a final `$41.50` coupon and a distinct `$2,000.00` principal receipt in the same settlement. The total cash increase was `$2,043.94`. The frozen portfolio and sibling cash were preserved. One complete daily observation and separate History events matched the ledger.
- The separate guarded `birja_restore_test` logical clone replayed seven original order receipts and three payment receipts with identical IDs, amounts and dates and no changes to the canonical evidence. The release-integrated encrypted Restic campaign and preservation of its populated predecessor stock/dividend fixture are Plan 31-06 evidence.

## Plan 31-06 handoff

Run the witness from the sealed candidate source. Use private files below a mode-`0700` directory beneath `/tmp`. The binding and raw receipt use mode `0600`. The fixture CA may have a separate read-only copy mounted into the scheduler with the same bytes. No production host action calls this witness.

```bash
python3 deploy/tests/bond-release-fixture.py run prepare \
  --binding "$fixture_binding" --ca "$fixture_ca" --receipt "$private_receipt"
python3 deploy/tests/bond-release-fixture.py run settled \
  --binding "$fixture_binding" --ca "$fixture_ca" --receipt "$private_receipt" \
  --scheduler "$scheduler_container_id"
python3 deploy/tests/bond-release-fixture.py run replay \
  --binding "$restored_fixture_binding" --ca "$fixture_ca" --receipt "$private_receipt"
```

- The binding fields are `version: 1`, a 32-hex `fixture_id`, exact 64-hex Docker `network`, `postgres` and `redis` IDs, exact `postgres_image` and `redis_image` IDs prefixed with `sha256:`, and `image` from `portfolio-sources.py:image_binding`. Bind the selected `source_commit`, `app_tree`, candidate build context, image configuration and rootFS. Every operation checks the same sealed image on replay.
- The internal bridge and its services carry `org.birja.fixture=bond-release` and `org.birja.fixture.id=<fixture_id>`. Attach only PostgreSQL and Redis, with DNS aliases `postgres` and `redis`. Start the normal scheduler after preparation and attach it as `scheduler`. Use no published ports or privileged containers. Use `ENV=prod`, `PORTFOLIO_DAILY_CAPTURE_ENABLED=true`, the synthetic fixture Redis password `test-redis`, and the ordinary `python -m app.tasks.scheduler` command. The scheduler CA is read-only and byte-equal to the witness CA. Confirm normal `check-scheduler --prestart` at `0031` before startup. `settled` reads the real current scheduler container’s `check-scheduler` output and requires a completed ready cycle with an empty due queue.
- Use separate actual `birja_app`, `birja_migrator` and `birja_scheduler` identities with the test-only credentials in `ROLE_PASSWORDS`, and PostgreSQL verified TLS for the `postgres` DNS name. Before `prepare` and `settled`, set the `birja_test` database comment to `birja-bond-release:<fixture_id>:birja_test`. After restoring the isolated clone and the `0031` grants, set `birja_restore_test` to `birja-bond-release:<fixture_id>:birja_restore_test`. Provide its exact internal Docker binding without the scheduler attached. The verified clone must retain the original app session state.
- Export only the bounded stdout JSON summaries. The private receipt includes synthetic session cookies, preview tokens, ledger digests and raw fixture evidence. Keep it restricted to the owned campaign. `prepare` writes the receipt, `settled` atomically replaces it with the post-settlement evidence, and `replay` reads that evidence. The integrated campaign supplies the populated prior stock and dividend records whose digests this witness then checks.

## Deviations and remaining verification

- [Rule 1] The mounted Python witness needed `/app` on its module search path. The changed-price test advances only 10 seconds because the ordinary confirmation preview expires in 45 seconds. Synthetic due issues update the linked review identity as well as the issue identity. These corrections were confined to the fixture.
- The order witness uses a controlled, earlier date so it can exercise the existing approved corporate yield expiry. The last month-end HQM observation can expire in the 12th eligible business slot of the following month. Evaluate actual observation validity and the next usable window in live preflight. The fixture date supplies no live qualification.
- Settlement used the actual PostgreSQL clock. The local verification scheduled the daily observation within the service’s UTC capture window using a fixture-only clock after settlement. That control affects observation timing and never payment eligibility.

## Self-Check: PASSED

Both planned source files and all five task commits are present on the phase branch. The scoped changes contain no tracked deletions. The final guarded launcher completed `prepare`, normal scheduler prestart and current-cycle readiness, `settled` and `replay`.
