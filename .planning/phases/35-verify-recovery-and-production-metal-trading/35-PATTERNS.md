# Phase 35 Pattern Map

**Mapped:** 2026-12-11

**Source:** `ea08c3ad2ccc00b9e66cb7eeedc86382a045bdfd`

## File classification

| Target files or responsibility | Role | Data flow | Closest analog | Match |
| --- | --- | --- | --- | --- |
| `deploy/backup-snapshot.py`, `deploy/backup-manifest.sql` | Backup producer and validation | Snapshot and file I/O | Existing v11 `bond_payload_inventory`, `closure_manifest_sql`, `validate_closure_manifest` | Exact role |
| `deploy/verify-restore.py` | Restore and staged activation | File I/O and transactions | Existing v11 `bundle_verify`, `activate_staged`, `restore_closure_authority` | Exact role |
| `deploy/tests/portfolio-sources.py`, `deploy/tests/portfolio-retained-sources.json`, `deploy/tests/portfolio-smoke.py` | Release source and image contracts | Batch bindings | Finite revision entries, `profile_for`, `build_selected_runtime` | Exact role |
| `deploy/tests/run-portfolio-validation.py`, `deploy/tests/ops-fixtures.py`, recovery tests | Owned recovery orchestration | Serial stages | Existing `BOND_STAGES`, `execute_recovery`, `BondRecoveryCampaign` and `bond_recovery_campaign` | Exact role |
| `deploy/tests/test-dev-bootstrap.py`, new metal recovery witness test or fixture | Database integration | Upgrade and readback | `financial_program`, `stage_program`, populated `0032` upgrade branch | Exact role |
| `.github/workflows/ci.yml`, `deploy/tests/test-ci-ops.py` | Hosted job and contract | Build and proof artifact | Existing `ops` stages and `ci-pass` aggregation | Exact role |
| `deploy/tests/run-stock-browser.py`, `frontend/e2e/metal-trades.spec.ts`, `frontend/e2e/metal-price-fixture.py` | Built candidate acceptance | Authenticated request-response and durable jobs | Existing `--suite metals`, six fills, restricted ledger comparison | Exact role |
| `docker-compose.prod.yml`, `deploy/deploy-entrypoint.sh`, `deploy/deploy.sh`, retained metal cutover or readiness commands | Protected configuration and control | Host file I/O, Compose, DB readback | `ProductionCutover`, retained `stage_ops`, protected bond preflight | Role match |
| `backend/app/db/metal_bootstrap.py`, `backend/app/tasks/metal_scheduler.py`, `backend/app/services/metal_markets.py` consumers | Source authority and ready-state check | Migrator transaction, durable scheduler reservation, read-only queries | Existing `apply_metal_source_review`, `run_metal_cycle`, availability/deadline state | Exact rules |
| `deploy/RUNBOOK.md`, Phase 35 release and serving evidence | Operator procedure | Staged cutover and reconciliation | Existing bond maintenance receipt, live verifier, restore gate | Role match |

## Recovery profile and state

**`deploy/backup-snapshot.py:346–354`** builds a profile payload from a finite revision and a validated source, then hashes each expected file. Model the new producer on that pattern and leave prior version/revision/profile values intact.

```python
require_closure_source(root, revision='0031', allow_successor=False)
# The fixed payload list is verified one path at a time.
return {'version': 10, 'revision': '0031', 'sha256': hashes}
```

Review `identity_tables` and `contract_columns` (`:665–762`), `closure_manifest_sql` (`:1478–1589`), `validate_closure_manifest` (`:1609–1700`) and the `BOND_INTEGRITY` section in `deploy/backup-manifest.sql`. Extend the finite `0033` branch with metal source reviews, observations, collection slots, fill facts and typed daily parent and child values. Use independently verified schema, ACL and identity expectations. Compare exact canonical Decimal and UTC fields and identity sequence state, then exercise the normal History and replay paths against the restored records. `backend/app/db/schema_contract.py:45–53,98–100` already identifies metal consumers and their reviewed ACLs. The underlying Alembic files are `0031_bond_payments.py`, `0032_metal_trading.py` and `0033_portfolio_daily_metal_values.py`.

**`deploy/verify-restore.py:600–673,761–830`** enforces the profile tuple, tar allowlist, finite schema contract and exact payload inventory. The current allowlist ends at payload 10 and permits `tested_source` at version 10. Update coupled checks for the new version and preserve historical behavior. `bundle_stage` and `activate_staged` (`:1064–1127`) currently hard-code the v11 profile and `0031` transition. Extend via explicit profile dispatch. Reuse matching source, archive bytes and `serving_ready` checks for the profile in force. `restore_closure_authority` (`:1701–1761`) supplies the quarantine, least-privilege app/scheduler restoration and verification order.

**`deploy/backup-snapshot.py:1938–2007`** binds restored data to the toolchain and production configuration. The check requires a real snapshot ID, config release, schema revision, project, repository and bundle hashes. `deploy/RUNBOOK.md:978–997` uses this gate before copy and after selecting the new release. Record both artifacts accurately. The hosted `recovery.tar.gz` is the checksum-pinned tooling archive. The encrypted restic snapshot carries database and protected configuration data. Bind proof of the same tooling bytes at every campaign stage to the exact snapshot and clone restore checks where applicable.

**Canonical evidence and isolation.** `backup-snapshot.py:693–711` obtains `identity_state` from the allowlisted dump `SEQUENCE SET` records. `canonical_hash` at `:1059–1060` uses stable JSON and `Job.snapshot` at `:2337–2397` binds a `REPEATABLE READ READ ONLY` UTC manifest query and `pg_dump` to the same exported snapshot. `bond-release-stage.py:741–755,825–859` compares that manifest and sequence state to the fenced original and records `canonical_sha256`; it runs `birja-restore-check --snapshot <id> --approved-clone` and the installed backup `recovery-gate` on the **same snapshot ID**. `verify-restore.py:1359–1394,1683–1758` independently rebuilds canonical state, verifies sequence next values and authenticates ACLs before and after the reviewed grants. The `0033` counterparts are `PREFLIGHT_0033_SQL`, `GRANTS_0033_SQL` and `ACL_0033_SHA256` in `backend/app/db/portfolio_bootstrap.py`. `verify-restore.py:1280–1315,1872–1955` enforces the approved `birja-restore-check` project, a private internal network, exact pinned image, tmpfs and no source bind mounts or published ports. The clone reads the named snapshot from restic, writes its own disposable data and removes the isolated project after comparing the exact dump, manifest and recovery hashes. The serving database is read only for canonical capture. Use the existing lock and quota rules around reads and snapshots.

## Owned upgrade and hosted evidence

**`deploy/tests/portfolio-sources.py:70–103`** uses immutable source commit, archive checksum, app and Alembic tree for a predecessor, with explicit `profile_for` cases. Extend `deploy/tests/portfolio-retained-sources.json` for actual `0031` and `0032` predecessor source identity as required. Existing `0031` is currently a dynamic successor entry, and `0032` is outside this finite recovery source matrix. Bind runtime images through `deploy/tests/portfolio-smoke.py:136–228` using the matching payload profile and exact build context. Build and verify each relevant runtime from its own authenticated source, with the historical v11 lane still pinned to the original source.

Phase 31’s `31-RELEASE.md` records v0.12.0’s exact main commit, app and tree identity, hosted run and v11 artifact. Phase 33’s `33-VERIFICATION.md` identifies the verified `0032` source, and `33-CANDIDATE.md` records the runtime and qualification inputs. Select predecessor fixture identities from these receipts. Measure the actual serving predecessor and its installed artifacts separately before using a production cutover route.

**`deploy/tests/test-dev-bootstrap.py:110–177,227–278,355–406`** creates predecessor metal finance and aggregate rows before the real `0033` upgrade, checks role grants and compares the resulting authority. Use the same canonical data shape in the direct `0032` fixture. The `0031` path additionally needs populated pre-metal financial state and evidence at both transitions. A standalone bootstrap diagnostic complements the required encrypted round trip. `deploy/tests/ops-fixtures.py:39–68` chooses the profile-specific packaging function. The authenticated predecessor-to-current workflow in `bond_recovery_campaign` (`:827` onward) supplies the close precedent for a source-bound, populated restore and replay witness.

**`deploy/tests/run-portfolio-validation.py:40–54,477–534,776–862,866–923`** compares the archive/source/image inputs and stage set explicitly. Reuse this pattern with a Phase 35 receipt. At each stage reauthenticate the original archive, current source and all expected image bindings. Both populated upgrade origins and the metal witness must be individually represented in the receipt. Keep the final authentication and hosted run ID checks before returning the two staging digests.

```python
if set(operations) != set(stages):
    raise ValueError("missing or unrecognized recovery stage")
```

**`.github/workflows/ci.yml:374–444`** serializes one successor campaign, verifies the receipt against `GITHUB_SHA` and stages the archive with checksums and image bindings before upload. Mirror the workflow contract in `deploy/tests/test-ci-ops.py` and `deploy/tests/test-portfolio-validation-contracts.py`. Keep `ci-pass` requiring `backend`, `frontend`, `image`, `e2e` and `ops` success (`:449–465`). Keep archived profile-specific clock workarounds attached to their own fixture, and test the new synthetic UTC fixture without an unnecessary wall-clock sleep.

## Built trading acceptance

**`deploy/tests/run-stock-browser.py:41–53,426–468`** already includes `metal-trades` and `metal-portfolio` in `all` and `metals`, checks exact `0033` roles, verifies the qualified input digest and captures the runtime image. The test invocation injects the metal setting into a one-off scheduler command. For a restart proof, also check effective Compose startup config, organization of the real scheduler lifecycle and durable observations after restart. Reuse the repository’s HTTP-boundary fixture in `frontend/e2e/metal-price-fixture.py` for isolated tests. `frontend/e2e/metal-trades.spec.ts:168` onward exercises all six fills and reconciles the restricted ledger and immutable receipt after a price replacement. `backend/tests/test_metal_trading.py:187` tests shared cash competition and cross-asset idempotency. Bring the required contention, stale and repriced refusal and replay assertions into the built proof with deterministic state and exact balance readback.

**`backend/app/api/v2/metal_trades.py:25–124`**, `backend/app/api/v2/metals.py:20–44` and `backend/app/api/v2/history.py:37–69` use the ordinary current-user dependency and owned portfolio APIs. Relevant operations include `preview`, `confirm`, `receipts/{idempotency_key}` and private History. Use `backend/app/services/metal_trading.py:53–59,202–240,301–365` for availability and immutable receipt semantics. A successful replay reads the original confirmation and leaves the ledger intact. Exercise this again against the restored `0033` state. Production evidence comes from normal private sign-in, one authorized strategy and a bounded buy and sell of each metal. Keep the actual body, tokens and ownership coordinates protected, with sanitized hashes and aggregate results in tracked evidence.

## Actual host preparation and cutover

**`deploy/bond-release-stage.py:181–239,545–565`** checks exact staged ops/recovery inventories, authenticated hosted run and checkout, image and datastore role/configuration on the real host. A launch readiness command should additionally run the candidate against protected app and scheduler identities, validate all three usable marks, and attest effective collection and next window. `docker-compose.prod.yml:179` starts the scheduler but currently lacks the metal setting that `docker-compose.yml:149` passes. Wire the effective value through the retained Compose path and preserve other asset admission and access settings.

**`deploy/bond-release-stage.py:568–599,944–979,1043–1061`** is the closest durable state machine. It rechecks admission at the actual writer boundary and persists the marker before starting either writer. On failure it reopens the old source only if the marker is false and original custody is verified. After it is true, the selected database is authoritative and retained state must survive continuation; see `deploy/RUNBOOK.md:999–1018`.

```python
record["writer_admission"] = driver.confirm_admission(record)
record["writes_may_have_started"] = True
driver.save(record)
```

The installed launcher requires explicit dispatch. `deploy/deploy-entrypoint.sh:99–143,181–223` stages and routes the existing protected `bond-*` operations. `deploy/deploy.sh:922–940` refuses generic deploy or rollback while the bond supervisor is in the retained manifest. Add and test the applicable metals route or extend the selected operation, retaining existing bond status/runtime and dividend behavior. `deploy/tests/test-selected-cutover-contracts.py` and `deploy/tests/selected-cutover.py` supply isolated fence, volume routing, rollback and authority analogs.

**Backup metadata handoff.** `ProductionCutover.select_recovery` in `deploy/bond-release-stage.py:1072–1099` runs after serving verification under the operation lock. It replaces only the superseded retained ops `MANIFEST.json` reference in the private inventory, updates the release SHA, confirms candidate routing and passes the exact source schema, config digest and selected volumes to staged tool activation. The `0033` path must select the current exact source/profile when the new schema becomes authoritative. Before that boundary the established predecessor profile and config verify original snapshots. After it, the same qualified `0033` tooling verifies a successor snapshot from the selected volumes; preserve predecessor tooling and the proved original snapshot where recovery policy permits.

**`backend/app/db/metal_bootstrap.py:202–224,228–267`** is the protected migrator path for a bounded reviewed JSON. The CLI requires true Compose identity and exact `0032` or `0033`. **`backend/app/services/metal_markets.py:47–88`** already determines admission, mark availability and deadline. **`backend/app/tasks/metal_scheduler.py:102–154,302–357`** commits the UTC day/slot reservation before the one bounded fetch, and spends the reserved slot across restart or failed publication. Reuse these rules for CI and host readback. A candidate and serving host with independent databases must preserve one logical attempt lineage through the transition. Verify distinct candidate and serving targets, the same accepted observations and reservation state across any transfer, and a later genuine row for a distinct completed UTC day. Avoid extending the policy, handing a staging fixture to production or obtaining a fresh quote outside the regular collector.

`metal_markets._state` can return `publication_pending` while still giving the retained mark a valid deadline. `metal_trading._eligible` checks the usable mark and deadline. The readiness result can report the pending publication and applicable window, and must derive executability from the same deadline rule rather than matching only the display label `ready`.

## Shared patterns

- **Local isolation.** Reuse the owned test Compose projects, explicit image/source/volume bindings, verified restricted roles and exact failure receipts. Select required e2e projects explicitly for an affected local check and let the normal required hosted suite run at the release boundary.
- **Bounded recovery.** Keep root-owned read-only inputs, existing lock discipline and atomic receipt updates. Apply production quota and custody rules, preserving the previously verified snapshot until successor recovery succeeds.
- **Active authority.** Use current PostgreSQL state, genuine provider publication and real UTC time. Refuse mismatched or expired state with a sanitized cause and next permissible check. Track the distinct later collection independently of a successful round trip.

## No direct analog

| Target | Closest partial analog | Gap |
| --- | --- | --- |
| Passing actual-host preflight with three scheduler-produced daily marks before serving cutover | Bond preflight validates already available reviewed packets | The predecessor can serve before a metal collector exists. The new flow needs one bound candidate reservation lineage through final copy and retry, with the failed preflight leaving prior serving authority intact. |
| One archived `0033` metal restore reproducing typed daily child records and original trade receipts | v11 bond witness plus Phase 34 `0033` bootstrap/valuation checks | A metal witness and rigorous exact-source staging for a new profile are required. |

**Scope searched:** deployment and recovery entry points, hosted workflow, owned Compose fixtures, metal APIs and services, qualification, and Phase 34 candidate evidence.
