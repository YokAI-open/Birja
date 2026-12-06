---
phase: 27
plan: "06"
status: release_preparation
updated: 2026-12-06
---

# Phase 27 live delivery

## Local entry evidence

The exact tested source `12ad69cb9ef1a33c5ae6e1c784f5367b77470054`
passed all seven same-archive recovery stages. A detached-source read-only
check independently authenticated the archive and receipt. Required hosted
CI will verify the eventual PR and released source. [Candidate](27-CANDIDATE.md)

## Release and activation status

| Condition | Status |
|---|---|
| Feature publication and PR | [PR #64](https://github.com/YokAI-open/Birja/pull/64) merged into `develop` at `6425e4e`. |
| Required PR, release and main CI | All six required checks passed on `2410299`. Release and main CI are pending. [CI run 47633857426](https://github.com/YokAI-open/Birja/actions/runs/47633857426) |
| Selected production recovery and staged deployment | Pending a tested release and protected host readiness. The staged scheduler starts with posting disabled. |
| Current featured and catalog qualification | Pending Phase 26 plan 06. The latest recorded attempt could not verify the same-date NYSE reference input. The existing active paper account check does not establish current coverage. |
| Fixed New York launch date and first eligible payable | Pending production activation and observation. |

## Initial hosted findings

- Backend stopped on the retained rounding vector for zero eligible shares.
  The current 0029 effect correctly refused a new original. Local commit
  `7246098` verifies the refusal, unchanged cash and zero payment rows.
  The isolated authority, rounding and launch suites passed 120 cases.
- The frontend audit flagged `cross-spawn` 7.0.6. Local commit `b8e3cf9`
  updates the one lock resolution to 7.1.2. The isolated install, audit
  contracts, production build and 1,447 component tests passed. The live
  registry audit reported zero high or critical findings.
- All five image scans reported OpenSSL 4.0.3-r8 findings. The scanner
  lists Wolfi 4.0.4-r0 as fixed. The Node toolchain also reported bundled
  tar 7.5.22 findings. The current public PostgreSQL `latest` tag is on
  major 19, and the registry lacks `18` and `18.7` in that channel. Preserve
  the repository's 18.7 compatibility and exact retained archive lanes.
  npm 12.2.3 was independently confirmed to still bundle tar 7.5.22.
  The controlled tar 8.0.2 replacement failed the same locked `npm ci`
  under both npm 11.21.2 and 12.2.3. Both original-toolchain controls
  installed 592 packages. The upstream migration remains tracked in
  [npm CLI issue 10404](https://github.com/npm/cli/issues/10404).
- The first hosted backend job stopped before its Python audit. The
  independent current audit flagged filelock 4.2.4. Local commit `20db24b`
  updates only filelock to the PyPI 4.3.0 wheel with SHA-256
  `f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`.
  The locked install and audit passed across 81 packages.
- The three correction commits were published with the image remediation.

## Verified image remediation on December 6

- Commit `1ac2495364790ea62123e692c5c9278f1bfa6c59` uses OpenSSL 4.0.4
  in the backend, test builder, Node toolchain, PostgreSQL 18.7 and
  Redis 8.10.3. All five images passed the strict HIGH/CRITICAL scan.
- The signed pnpm release preserved exact dependency integrity and
  produced byte-identical static output. All 1,447 frontend tests passed.
- The isolated released v0.10.0 transition retained PostgreSQL data and
  its Redis AOF key. The current v10 archive restored SQL rows using the
  exact patched image, and the retained v10 reader remained available.
- Independent review closed both deployment blockers. Current image,
  scope, install, recovery and runbook evidence are linked in the debug
  record. The follow-up PR checks are the next release criterion.

## Docker runner compatibility

- The hosted backend and browser jobs now select the same Buildx driver as
  the image job. Legacy Docker image inspection verifies the exact config
  and platform. Recovery still requires the exact platform manifest.
- The database fixture reads the approved local datastore IDs and checks
  the running containers against those IDs. It passed 175 cases against an
  isolated Docker daemon with the patched PostgreSQL and Redis images.

## Shared account quota in the backend fixture

- The hosted forecast test exhausted its synthetic account's rolling
  20-request quota after the renewal and payable fixtures ran on the same
  Redis instance. An isolated three-case replay reproduced the two quota
  refusals and the resulting `source_error` at the forecast assertion.
- The reusable catalog fixture now requests the shared quota reset before
  and after each test. The tests still execute the actual Redis quota checks.
- The Phase 26 qualification integration test now migrates to `0028`, the
  exact schema required by that campaign and by Plan 27-06. The six
  qualification, renewal and status cases passed after the fixture fix.

## Retained rollback and portfolio fixtures

- [CI run 47631182690](https://github.com/YokAI-open/Birja/actions/runs/47631182690)
  passed frontend, browser tests, the image scan and six recovery stages.
  The final rollback's exact dependency comparison still expected the old
  filelock. It now verifies the complete old and approved new records.
- The offline retained installer fixture carries the two datastore build
  files its installer requires. CI runs that lock and installer check
  before the serial recovery stages.
- The closure privacy test now calls the current correction helper. The
  post-split ownership test records a fresh completed observation before
  comparing historical dividend quantities in pre-split units.
- All 26 closure privacy cases and the corrected split regression passed.
  Additional focused runs passed 204 stock/scheduler cases and 292 portfolio
  cases alongside the one split fixture error corrected above.
- The hosted recovery job verified the same archive across all seven
  stages. Its SHA-256 is
  `b68723c0b073774539032f514f6638158e147b359ab01bcf352f59f9f177f1e9`.
  [Recovery job](https://github.com/YokAI-open/Birja/actions/runs/47633857426/job/146032328423)
- The hosted backend passed 4,363 tests, with 93.07% overall coverage and
  100% on the critical paths. The locked Python dependency audit passed.
  [Backend job](https://github.com/YokAI-open/Birja/actions/runs/47633857426/job/146032328629)

[Debug record](../../debug/pr64-container-scans.md) ·
[Independent review](../../debug/pr64-container-review.md)

## Release order approved on December 6

The owner approved releasing and activating the single-user simulator
before the independent live source campaign. Stage with posting off for
the migration, then bind the actual New York date and enable posting
after the protected recovery and scheduler readiness checks. The worker
and database still require current source and eligibility proof for each
payment. Expired authority and unverifiable events remain ineligible.

Recheck current scope and date-aligned inputs after release. Report the
first verified credit only after reconciling its private History entry
and the correct portfolio's cash. Keep outstanding Phase 26 and 27
acceptance items pending until verified.

[Execution plan](27-06-PLAN.md) ·
[Phase 26 live qualification](../26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)
