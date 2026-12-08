# Phase 31 hosted release verification

The owner approved publication of the reviewed bond candidate as Birja
`v0.12.0` on December 7, 2026. The approval covers the feature PR to
`develop`, the release PR to `main`, the release and tag, and the back-merge
PR to `develop`. Each merge requires the exact approved head and all six
successful CI jobs. Independently reviewed and tested CI, fixture and
planning corrections are within the approved scope.

## Feature PR

[PR #67](https://github.com/YokAI-open/Birja/pull/67) opened into `develop`
at `7eeae51d0b5bdb3069cd468597509b8b247907e8`. This includes the reviewed
and locally qualified runtime from `2a6cf55b` and the final documentation.
The verified starting `develop` commit is
`eb92186af3cdaba8fb90b80c895f89bf4e4dc35f`. [Local qualification](31-CANDIDATE.md)

### Recovery runner permissions

The first hosted run stopped during retained round-trip staging. The
private archive verifier rejected implicit parent directories created
with mode `0755` when the test runner inherited umask `022`.
[Failed job](https://github.com/YokAI-open/Birja/actions/runs/47906486180/job/146932242736)

The recovery test CLI now sets umask `077` before staging, matching the
private mode already applied by the production recovery CLI and bond cutover.
A regression test starts the test CLI under umask `022` and checks that
implicit staging parents have mode `0700`. Replaying staging with the actual
locally qualified v11 archive reproduced the refusal under `022` and
verified staged contents under the corrected CLI. This focused check used
an image-load double. All 121 CI contracts passed, including 49 recovery
runner contracts. Independent review confirmed the change is limited to
the test runner and preserves the archive checks. The next hosted run
exercises the actual image load and all seven recovery stages.

### Historical image binding in artifact staging

The next [ops job](https://github.com/YokAI-open/Birja/actions/runs/47911531702/job/146950276115)
passed all seven serial stages on archive SHA-256
`5561317b50fd3eb63c63f48302aaeb165ac842a7299d8dc8d4658fc75b7a6b8f`.
It stopped in the subsequent artifact staging step. The filename pattern
excluded the verified `retained0017-refusal-image-binding.json` record.

The staging pattern now accepts dash-separated alphanumeric binding names.
The regression executes the actual staging step with the historical
record and verifies its copied bytes. It also checks that a filename
containing a space is refused. Replaying the corrected staging step with
the previously verified local archive and receipt preserved all eight
binding records and passed both checksum checks. All 121 CI contracts
passed. The hosted release still requires its own successful artifact upload.

### Browser sign-out synchronization

The [next browser job](https://github.com/YokAI-open/Birja/actions/runs/47918367463/job/146974692786)
passed 115 cases and timed out in the returning portfolio identity case.
The Playwright trace shows a navigation immediately after clicking Sign out.
The logout request was interrupted and the test then loaded an authenticated
page without the Email field it expected.

Both portfolio strategy tests that sign in immediately after sign-out now
wait for the actual signed-out Email field before navigating. The targeted
Chromium run passed both cases on the isolated stack. Prettier, TypeScript
and independent review passed. The tests retain the original OTP,
portfolio balance and identity isolation assertions.

### Feature integration

The owner explicitly approved merging [PR #67](https://github.com/YokAI-open/Birja/pull/67)
with head `264ceb68e42c352caa2d79f1d81346af632000cd` into `develop`.
[CI run 47922218662](https://github.com/YokAI-open/Birja/actions/runs/47922218662)
passed backend, frontend, image, e2e, ops and ci-pass. The required ci-pass
check pointed to that run. The verified recovery tooling artifact is ID
`16109390181`. On December 8, 2026 GitHub created merge commit
`11498fb22a0cb7c9c9ca6556be78a74d829fd3e7`. The local readback matched both
intended parents and the tested feature tree. This PR artifact qualifies the
feature integration. The published release requires the artifact from main CI.
