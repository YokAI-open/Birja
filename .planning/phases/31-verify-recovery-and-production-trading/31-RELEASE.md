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

## Published Birja 0.12.0

The owner confirmed the exact merge of release [PR #68](https://github.com/YokAI-open/Birja/pull/68)
with head `928ef0c9c858a277fe0286816e9c2be4d5a8f89e` into `main`. GitHub merged it on
December 8, 2026 with both intended parents and an identical tree to its
reviewed head. All six required jobs passed on the actual resulting main
commit. The owner separately confirmed the creation and publication of the
tag and GitHub Release. The annotated tag resolves to `13282395af9888544911f512c0e032499e08accc`.
[GitHub Release v0.12.0](https://github.com/YokAI-open/Birja/releases/tag/v0.12.0)

| Verified GitHub run | Checked head | Exact recovery artifact ID | Result |
| --- | --- | --- | --- |
| [Push to develop](https://github.com/YokAI-open/Birja/actions/runs/48006394001) | `11498fb22a0cb7c9c9ca6556be78a74d829fd3e7` | `16146472772` | All six passed |
| [PR #68](https://github.com/YokAI-open/Birja/actions/runs/48006639463) | `928ef0c9c858a277fe0286816e9c2be4d5a8f89e` | `16146062118` | All six passed |
| [Push to main](https://github.com/YokAI-open/Birja/actions/runs/48038011344) | `13282395af9888544911f512c0e032499e08accc` | `16158678350` | All six passed |

### Exact main recovery proof

The downloaded artifact was independently checked with the repository's
Phase 31 verifier from the clean main checkout. The verifier confirmed all
seven authenticated stages, the bound stock and bond evidence, locked
inputs, and the image inventory for recovery profile v11, payload 10 and
schema `0031`. Retain this artifact for the protected host handoff.

| Identity | Value |
| --- | --- |
| Main source tree | `3bf587a3107668af1cd2b47ef770a69cc826ac46` |
| Backend app tree | `a232a5311aa5c5d20bb22e0ccc8d190070709eb8` |
| Sealed backend context SHA-256 | `f4a1a99bc137db4bc808dea3c750147b783f9784578b50c6d8b3057de81ebbe0` |
| GitHub artifact digest | `sha256:b429a5bf30d082eeb5c6bff95507179601ce8970a24d216b19da28692cdb95ef` |
| Recovery archive SHA-256 | `5561317b50fd3eb63c63f48302aaeb165ac842a7299d8dc8d4658fc75b7a6b8f` |
| Recovery receipt SHA-256 | `d8d992dcc70765ab5d73227a54622257e122a372b766c34f81c4dced05eb77f6` |
| Bond evidence SHA-256 | `5cf79c68ed3c1ebb9a5112cc94584cc7a421d247f9625a0c6908cf0e82365bcf` |
| Verified CI runtime image | `sha256:268e31fd24b91c5f37b982a568cf230026edf9248c2693c23881cb3292df6b27` |
| PostgreSQL image | `sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis image | `sha256:0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |
| Backend release lock SHA-256 | `2ebf2eaafcdb0c94949fc1943b594640ca39e6fa6b9fc50946e3af3bf5cf7cf0` |
| Frontend release lock SHA-256 | `1fd1954fe0264691e3719281337b9eb5ffb8d2cb85e4b12a554b47e72198aec5` |

Plans 31-08 and 31-09 track host qualification, cutover and the real-source
acceptance cases. The release back-merge carries this verified record to
`develop` through the same required PR checks.

### Back-merge verified

The owner approved back-merge head
`ff83356d0a78977a298ca3aee7783a8c3a8f33b3` into `develop` after the six
required jobs passed. The first run stopped in Docker runner setup before
the recovery tests. A targeted retry on the same head completed recovery
and ci-pass. All six effective checks were verified against
[run 48051642447, attempt 2](https://github.com/YokAI-open/Birja/actions/runs/48051642447/attempts/2).
GitHub merged [PR #69](https://github.com/YokAI-open/Birja/pull/69) on December 8, 2026
at `398ff523c36425251d2028ec254b254c1deb41cb`. The exact tree and both
intended parents matched the reviewed PR, and the published main commit
is an ancestor of the synchronized develop tip.
