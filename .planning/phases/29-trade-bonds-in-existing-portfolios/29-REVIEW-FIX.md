---
phase: 29
fixed_at: 2026-12-07T00:27:19Z
review_path: 29-REVIEW.md
iteration: 1
findings_in_scope: 2
fixed: 2
skipped: 0
status: all_fixed
---

# Phase 29 code review fixes

## WR-01 — Return to the draft after an authoritative refusal

Commit `19d9c959` adds `not_filled` to authoritative confirmation refusals
after rollback. The bond client validates that outcome and returns to the
draft, including when an original retry is refused at maturity. An ambiguous
transport, authentication, or receipt failure stays in recovery with the
original confirmation key and payload.

The guarded API test verifies that the maturity refusal leaves cash, face,
and the missing receipt unchanged. The frontend test recovers a missing
receipt after connection loss and retries exactly the original confirmation.

## WR-02 — Withdraw the Markets Trade action at cutoff

Commit `3a6f35c1` exposes the bond market's verified order cutoff as
`valid_until`. Markets measures elapsed request time from the server's
`as_of`, removes the trade action at cutoff, and rechecks the selected issue
through its existing query. The verified closing mark remains visible when
the server returns it. The timer test covers a device clock set years ahead.

## Verification

- 15 tests passed in the guarded bond Markets and trade HTTP suites.
- 51 tests passed across the affected frontend API, hook, ticket, and Markets
  suites. TypeScript, scoped ESLint and Prettier, Ruff and mypy passed.
- The refreshed built candidate at `3a6f35c1` passed the four-fill Chromium journey.
  The final frontend suite passed 1,479 tests and the scoped backend rerun passed
  54 cases with 100% branch coverage on both critical services.
  [Final candidate](29-CANDIDATE.md)
