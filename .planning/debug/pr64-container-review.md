---
phase: 27-credit-dividends-and-verify-live-delivery
reviewed: 2026-12-06T08:30:51Z
depth: standard
files_reviewed: 25
files_reviewed_list:
  - .github/workflows/ci.yml
  - backend/Dockerfile
  - backend/tests/guard.py
  - deploy/backup-snapshot.py
  - deploy/configure-db.sh
  - deploy/datastore-bindings.py
  - deploy/datastores/Dockerfile
  - deploy/datastores/build.sh
  - deploy/datastores/restore.compose.yml
  - deploy/deploy-entrypoint.sh
  - deploy/deploy.sh
  - deploy/scan-images.py
  - deploy/tests/run-portfolio-validation.py
  - deploy/tests/selected-cutover.py
  - deploy/tests/test-ci-ops.py
  - deploy/tests/test-datastore-bindings.py
  - deploy/tests/test-image-contracts.py
  - deploy/tests/test-stock-catalog-finance-recovery.sh
  - deploy/verify-restore.py
  - docker-compose.prod.yml
  - docker-compose.test.yml
  - docker-compose.yml
  - frontend/.prettierignore
  - frontend/Dockerfile
  - frontend/pnpm-lock.yaml
findings:
  critical: 0
  warning: 1
  info: 0
  total: 1
status: issues_found
---

# Phase 27 PR #64 container remediation review

## Summary

The review covers the image remediation relative to `34a7adb` and its deployment, recovery, fixture, and scan paths. The current patch preserves the five-target HIGH/CRITICAL scan, uses pinned base images and signed-package repository checks, and authenticates the successor PostgreSQL archive separately from historical v10. Both frontend lockfiles have the same 622 unique package/version pairs with identical integrity values. The final focused run passed 21 deploy prerequisites, 18 image contracts, four CI and runner contracts, and two datastore identity and HBA contracts. Three filesystem ownership cases from the broader datastore suite require a sandbox that permits `chown` to the service UIDs.

## Narrative Findings (AI reviewer)

### WR-01 [WARNING] New recovery inventory carries ambiguous registry provenance

**Files** `deploy/backup-snapshot.py:2608`, `deploy/verify-restore.py:418`, `deploy/verify-restore.py:632`, `deploy/RUNBOOK.md:265`

For patched v10, `registry_reference` and `registry_index_digest` identify the historical PostgreSQL base while `platform_manifest_digest` identifies the built image. The artifact called `images/platform-manifest.json` contains the historical base manifest. The producer documents and authenticates both identities. An operator comparing the files against the inventory still needs that distinction in the runbook. The runbook's frontend build notes also still refer to `npm ci`.

**Fix** Document the base and built-image digest distinction and the new pnpm and containerd prerequisites in the runbook. Existing authenticated archive bytes can remain unchanged.

**Disposition** The production runbook records the two verified identities,
the containerd requirement and the exact frozen pnpm build command.

## Resolved during review

- **CR-01** The read-only upgrade gate now accepts the exact released v0.10.0 (`ad67c345`) image and prior retained HBA policy after authentication. Verified the previous Git object's PostgreSQL and Redis refs and HBA checksum. The same-image lane checks the previous retained manifest's Compose image and HBA. After quiescing writers and recreating datastores, the gate requires the exact current image and mounted HBA. The focused HBA fixture covers both valid prior manifest paths and refusal on a changed policy or image.
- **CR-02** Both retained startup paths now call the datastore build with `--require-manifest`, so a classic-store config ID fails before any running writers stop. The recovery CI job requires containerd and the manifest ID. Scan and development jobs can accept the exact config ID for the same image filesystem.
- The installed v10 archive still requires its authenticated inventory when the patched Compose override is present. The synthetic direct-checkout lane is explicit and the existing 21 prerequisite contracts pass.
