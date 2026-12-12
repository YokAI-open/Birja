# Phase 35 local release qualification

## Required hosted checks

The release workflow still requires backend, frontend, image, e2e, ops and
ci-pass. Its ordinary browser lane includes all six metal orders. The ops job
requires the exact Phase 35 v12 toolkit and populated `0031 → 0032 → 0033`
and `0032 → 0033` lanes. It verifies a separate encrypted `0033` snapshot,
clone authority, private readback, repeat confirmations, and both fresh and
upgraded TLS before it stages `verified-recovery-tooling`. The artifact
binds the tested source, tree, image builds, archive, receipt and GitHub run.
The required verification refuses missing or partial stage, image or snapshot
evidence. The older `0031` source and recovery profile remain distinct.

## Measured during Plan 35-06

- The combined local campaign uses the clean source
  `c2ba9439d5cc13fc79d4196654cfb01bb70eb2d0`. Its exact v12 toolkit SHA-256
  is `b96f592b5d4866a6ca40d63bd094960ad462fedd4e500abd6232438175732c7c`.
  The separate toolkit repackaged from pinned `0031` source is v11 with
  SHA-256 `0de7f98bff107705350983cfde9c74cdd54517dedff000ae07bc0c24b3651057`.
- The owned DB/TLS preflight passed 176 checks using the isolated fixture
  namespace. The local Docker engine reported 29.2.1 and Compose 5.0.0.
  The hosted workflow retains its exact Compose 5.7.0 requirement.
- The current source passed 11 metal-controller, 27 retained controller,
  54 portfolio runner, 16 browser runner and 5 metal archive contracts.
  All 128 workflow contracts passed. They retain the 100 percent coverage
  gate for the 74 named critical modules.
- The controller tests exercise preflight refusal, isolated Compose
  projection, timed subprocess cleanup with real frozen files, original
  writer recovery, forward-only continuation after writer intent, and
  fresh readback after cutover. Docker process and recovery-pointer calls
  in the controller tests use owned test doubles. The separate historical
  rollback uses real disposable Docker services. Actual production Compose
  handoff and recovery activation are measured by Plan 35-08.
- Plan 35-04 measured all six browser fills, shared-cash contention,
  stale and repriced refusals and three actual isolated scheduler
  starts on the same ledger. Its execution receipts track the built runtime
  inputs. Plan 35-02 measured both populated origins and a real isolated
  restic restore with 55 tables, 36 identity sequences and zero additional
  ledger effects on replay. The packaged binary is the existing signed and
  checksum-verified restic 0.19.1. Neither prior package nor prior snapshot
  can satisfy the release-source witness.

## Serial rehearsal and rollback replay

The exact local serial campaign completed eight operations, including the
image transition, retained round trip, both populated migrations, the
independent encrypted cold restore and replay, restricted roles, and the
fresh and upgraded TLS lanes. Both exact upgrade origins reached `0033`.
The role fixture measured 63 denied operations. Both TLS fixtures measured
verified application, scheduler and migrator sessions, credential-mount
isolation and renewal.

The ninth operation stopped before starting Docker because the isolated
clone lacked the existing `v0.4.0` Git tag. The primary checkout's tag was
imported locally after verifying its immutable `46d24c8` commit. The two
retained tags used by rollback resolved to `0107706` (`v0.3.1`) and
`46d24c8` (`v0.4.0`). The source and both toolkit archives remained the
same. The hosted ops checkout uses `fetch-depth: 0`.

The local serial status is retained at
`/tmp/birja-backup-test-phase35-proof/status.json` with `ok: false`.
Its SHA-256 is
`49f6927ce29aa832bc6b9de05a06f640ee8f48a29c68eb8220b30798499aaace`.

The standalone ninth-stage replay exited zero on the same clean source and
both authenticated archives. Real Docker rollback retained revision `0008`
and the same installed archive. The selected `0014` fixture refused the
unsupported rollback, preserved the original fingerprints and quarantine,
and returned to the tested source after the failed attempt. Missing admission
caused zero mutation calls. All five named metals controller and preflight
cases passed. The wrapper rechecked the source and both archive bindings
after the replay. Only a fully authenticated hosted nine-stage receipt can
authorize release promotion.

## Independent review

The release code was reviewed from `fef66d0a` and followed through each
blocking repair. The final focused re-review found no release blocker at
`c2ba9439`. It recorded one nonblocking note about checking role and TLS
settings earlier during a partially restarted predecessor recovery. The
final recovery acceptance already verifies those settings and refuses a
mismatch. [Code review](35-REVIEW.md)

## Hosted and serving evidence

Plan 35-07 must measure green GitHub results at the relevant merged source
and reverify the hosted archive and artifact. Plan 35-08 owns the measured
predecessor and successor on the approved host. Plan 35-09 owns all six
serving fills, the later collection event, and the independent post-rollout
restore. METAL-14 through METAL-17 remain pending those measurements.

- [Populated recovery and encrypted restore](35-02-SUMMARY.md)
- [Compiled browser and scheduler results](35-04-SUMMARY.md)
