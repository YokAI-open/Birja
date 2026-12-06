---
status: resolved
trigger: "обнови и реши оставшиеся проблемы"
created: 2026-12-06
updated: 2026-12-06
---

# PR 64 strict image scans

## Current Focus

- The updated OpenSSL packages and the verified pnpm toolchain passed the
  hosted five-image scan. PostgreSQL restore, TLS and old-image rollback
  passed on the same PR head.

## Symptoms

- Expected: The five actual CI images pass the current HIGH/CRITICAL scan, browser checks and isolated recovery workflow.
- Actual: Pinned OpenSSL 4.0.3-r8 failed in all five images. npm bundles tar 7.5.22 and the Node toolchain scan failed.
- Reproduction: [PR 64 CI](https://github.com/YokAI-open/Birja/actions/runs/47568127097). No hostile test inputs are needed.
- Previous evidence: The browser suite and full OCI archive recovery passed. The zero-share SQL test, cross-spawn and filelock fixes are verified local commits.
- Boundaries: Preserve PostgreSQL 18, existing authenticated recovery profiles, required CI and real deployment preflight. Use synthetic data for qualification. Keep provider and production changes behind their existing release prerequisites.

## Evidence

[Phase 27 release record](../phases/27-credit-dividends-and-verify-live-delivery/27-LIVE-DELIVERY.md)

- timestamp: 2026-12-06T08:08:51Z
  observation: OpenSSL 4.0.4-r0 installed from the signed package repository in both actual backend stages. Both passed the pinned Trivy scan.
- timestamp: 2026-12-06T08:08:53Z
  observation: The pinned pnpm 12.27.0 release bundle passed GitHub release attestation checks and the actual toolchain image scan. The complete npm and pnpm locks contain the same 622 name/version/integrity entries. The Linux installs resolved the same 576 package versions and dependency edges, and their static output matched byte for byte. All 1,447 frontend tests passed under pnpm. The release build and the exact supported v0.3.1 frontend fallback each ran as UID 1000.
- timestamp: 2026-12-06T08:21:28Z
  observation: PostgreSQL 18.7 and Redis 8.10.3 accept the signed two-library update while retaining the existing physical data layout. Same-version PostgreSQL read, write, TLS, and rollback passed. Same-version Redis read, write, AOF rewrite, restart and predecessor rollback passed. Redis 8.12.1 changed the retained checkpoint format and was rejected.
- timestamp: 2026-12-06T08:21:35Z
  observation: The existing scan producer reported zero HIGH and CRITICAL findings on all five exact local image candidates. The new v10 image variant was packaged, authenticated, installed into an owned temporary host root and started by exact platform identity. Synthetic logical dump and restore matched. The prior candidate v10 archive still authenticates under its historical reader.
- timestamp: 2026-12-06T08:25:23Z
  observation: A second BuildKit driver reproduced the same image config and compressed layer bytes but exported different media types and metadata. Exact identity validation caught the descriptor mismatch. Normal deploy review also found old datastore and HBA identities needed an explicit predecessor check before the image replacement.

- timestamp: 2026-12-06T08:32:20Z
  observation: Explicit Docker manifest media types reproduce the exact PostgreSQL and Redis builds across the tested BuildKit exporters. Production and the hosted recovery job require usable local manifest IDs. The actual v0.10.0 predecessor images and sealed HBA passed the read-only transition guard on disposable volumes. The strict running check rejected them and refused a changed HBA. After replacement with the exact patched images, PostgreSQL's 0028 marker and Redis's persisted key survived. The launcher contract verified both writers stop before datastore replacement and start after the current-image check and migration.

- timestamp: 2026-12-06T10:18:25Z
  observation: Hosted CI on PR head 2410299 passed the five-image scan and all seven recovery stages. The recovery gate verified the same archive with SHA-256 b68723c0b073774539032f514f6638158e147b359ab01bcf352f59f9f177f1e9 and published the archive and its authenticated receipt.


## Resolution

- root_cause: Pinned OpenSSL packages in the current images and the npm distribution's embedded tar library fail the current required scan.
- fix: Upgrade the signed OpenSSL libraries, use the verified pnpm distribution with the equivalent frozen dependency graph, and bind the actual local datastore builds to their source and recovery paths.
- verification: Local image, archive, transition and contract checks pass.
  The hosted scan and full recovery receipts for the same PR head are
  recorded in [CI run 47633857426](https://github.com/YokAI-open/Birja/actions/runs/47633857426).
