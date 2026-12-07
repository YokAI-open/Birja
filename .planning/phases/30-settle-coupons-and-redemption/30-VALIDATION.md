---
phase: 30
slug: settle-coupons-and-redemption
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-07
---

# Phase 30 — Validation strategy

| Tool | Scope |
|---|---|
| Locked backend | Run the targeted `uv run --offline --locked --no-sync pytest -q` commands from `backend/` with the disposable pinned PostgreSQL/Redis guard. Use distinct test URLs and project identity when existing default ports are occupied. |
| Browser unit | Use `npm test --` with the affected Portfolio, History, parser and query tests from `frontend/`, then typecheck and lint against the existing lock. |
| Candidate | Extend `python3 deploy/tests/run-stock-browser.py --suite bonds` with the actual scheduler and due-date Portfolio/History journey on 0031. Pair the ordinary compiled browser proof with restricted scheduler/app PostgreSQL evidence. |

## Required evidence

| Behavior | Requirements | First proof |
|---|---|---|
| Contract-only admission and cutoff face | BOND-12, BOND-15 | Reviewed contractual and adjusted dates, UTC/DST and cutoff equality, identical review and conflicting revisions, no positive face now but eligible at cutoff, exact half-even USD. |
| Atomic coupon and par | BOND-12, BOND-13 | Guarded 0031 under actual scheduler privileges, final coupon and principal distinct and co-due, exact cash and retired face/basis, no duplicate compound posting, rollback leaves all facts unchanged. |
| Durable scheduling and closure | BOND-14, BOND-15 | Bounded due catch-up, quote outage, contested publication/close/posting, lost response and replay after reopening; isolated restored data preserves the same one-effect identity. Phase 31 adds the encrypted release proof. |
| Mixed current and daily value | BOND-16 | Same scoped financial snapshot before cutoff, earned/unposted, after payment, matured/unposted and redeemed; sold-out seller, incomplete other asset, no missed or double amounts, unchanged prior snapshots. |
| Compatible private History | BOND-17 | Exact filters, effective dates and signed cash across buy/sell/coupon/principal; prior rows and cursors, same-time pagination, isolated owned target and built browser. |

## Sampling

Run affected files per task and the guarded real database checks after schema,
contract and cash changes. Retained 0029 and 0030 proofs have deliberate
revision-specific inputs. Replay only the scope affected when exact unchanged
evidence is reusable. Record the locked candidate source and build receipts.
Keep the existing aggregate and strict FINANCE coverage thresholds active and
add targeted branch coverage for new critical financial paths.

## Wave 0 and local evidence

The existing locked tools and fixtures suffice. Control the clock through the
existing test-only harness. Use reviewed fixture contract dates for Treasury
and corporate bonds, including moved payment dates and final coupon with
principal. Automated tests use no provider calls and touch only owned test
datastores. Use the real candidate publication and scheduler paths.

## Validation sign-off

- [ ] Every task refers to a guarded executable check and its test fixtures.
- [ ] Ordinary 0031 startup and populated 0030→0031 preserve existing rows and grants.
- [ ] One exact coupon and principal effect survive retry, concurrency and replay.
- [ ] Mixed live/daily valuation and old and new History pages reconcile.
- [ ] Built candidate passes private desktop/mobile and 200%-width or native zoom proof.
