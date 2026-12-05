---
phase: 27
plan: "06"
status: hosted_checks_failed
updated: 2026-12-05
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
| Feature publication and PR | Owner approved push and PR. [PR #64](https://github.com/YokAI-open/Birja/pull/64) is open into `develop` at `4abd9e0`. |
| Required PR, release and main CI | [CI run 47568127097](https://github.com/YokAI-open/Birja/actions/runs/47568127097) finished with `e2e` and `ops` successful. `backend`, `frontend`, `image` and the aggregate `ci-pass` failed. |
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
- The three local correction commits await publication with the image
  remediation. The tested cash transaction and migration are unchanged.

## Resume boundary

Qualify the image remediation and reviewed follow-up before updating
PR #64 and rerunning required CI. Retain the release and archive identities. Recheck exact live
source scope and official date-aligned inputs with the Phase 26 campaign.
Bind the launch date only once the protected staged deployment and current
source qualification pass. Reconcile a naturally due credit from read-only
cash and private History evidence when eligible. Keep the specific missing
condition pending until verified.

[Execution plan](27-06-PLAN.md) ·
[Phase 26 live qualification](../26-restore-verified-dividend-coverage-and-eligibility/26-LIVE-QUALIFICATION.md)
