# Phase 35 — Verify recovery and production metal trading

**Researched** 2026-12-11 UTC

**Baseline** `ea08c3ad2ccc00b9e66cb7eeedc86382a045bdfd`

**Confidence** High for repository contracts. The actual host state and next provider publication require observation during execution.

<user_constraints>

## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01:** Required hosted release CI exercises all six metal buys and sells through the built application, exact cash, stale and repriced refusal, cross-asset contention, original receipt replay and a compatible collector restart. Existing required checks stay in force.
- **D-02:** Qualify a separate recovery profile bound to the exact candidate source and schema `0033`. Preserve the historical `0031` profile and its retained source. Exercise the populated `0031 → 0032 → 0033` and direct populated `0032 → 0033` paths. Reconcile one identified encrypted archive across the applicable restore stages, including daily records, cash, holdings, receipts and private History. Same-key replay must leave exactly one ledger effect.
- **D-03:** Run an automated preflight on the real production target against the launch candidate and its protected configuration. Reuse CI's admission, three-price, collector and window predicates. Check the target and stage the candidate while the predecessor serves. Complete the real-price check on the isolated final candidate before the serving switch. Bind the result to the release, configuration and observed data, and recheck mutable readiness before writers open. A failed, stale or mismatched preflight blocks rollout.
- **D-04:** Use the reviewed WorldSpotRate completed-day USD close covered by Phase 32. Follow source attribution, active admission, timestamp, 52-hour freshness and shared attempt limits. Keep the existing observation and collection policy, including its recognized retry window and record identity. Maintain one logical slot ledger across the predecessor, final candidate and retained attempt evidence. Real production evidence must come from real observations.
- **D-05:** Use the existing release, backup, isolated restore, volume routing and rollback procedure. Verify current state before changing it, exercise rollback across the applicable write boundary and preserve accepted production effects if writers have opened. External publication and deployment follow the project authorization rules, with related steps grouped where policy permits.
- **D-06:** Exercise six private, real-source virtual fills on the serving release through normal authentication and portfolio ownership. Use an authorized verification portfolio and reconcile cash, holdings, each receipt and private History on the approved UI. Check existing asset flows through the normal entry points.
- **D-07:** Observe a later successful collection for a distinct completed UTC day, reconcile the post-rollout state in an independent encrypted restore and report actual evidence for each requirement before closing the phase. Retain a resumable state if an observation or release gate is still pending.

### Scope fence

Keep the accepted interface and product rules. Use existing infrastructure and release checks. Fix a demonstrated release or recovery gap within the phase. Product expansion, paid sources, unrelated dependency changes and deferred work from prior milestones are outside this phase.

</user_constraints>

## Summary

The compiled browser runner already exercises the Phase 33 trade ticket and Phase 34 portfolio and History on `0033`. Its default lane loads the metals fixture. It proves six fixtures fills plus repricing, expiry and receipt retention. PostgreSQL tests separately prove cross-asset cash contention and collector restart behavior. Host qualification still needs the required release campaign to bind these proofs to one candidate, run production-shaped configuration acceptance, and capture old-source restore compatibility. [VERIFIED: `deploy/tests/run-stock-browser.py`, `frontend/e2e/metal-trades.spec.ts`, `frontend/e2e/metal-portfolio.spec.ts`, `backend/tests/test_metal_trading.py`, `backend/tests/test_metal_scheduler.py`, `34-CANDIDATE.md`]

The ops campaign still selects Phase 31 and `deploy-recovery-v11`, payload 10, revision `0031`. The production scheduler does not receive `METAL_COLLECTION_ENABLED`; its application default is false. Plan a separate authenticated recovery profile for `0033`, effective production scheduler configuration, and a release gate on the actual launch candidate. An old production deployment can remain online for the host, release, custody and configuration checks. The least moving parts full provider gate runs against the authoritative isolated candidate before the serving switch. It uses the same durable source lineage that production will keep. [VERIFIED: `.github/workflows/ci.yml`, `deploy/tests/run-portfolio-validation.py`, `docker-compose.prod.yml`, `docker-compose.yml`, `backend/app/core/config.py`, `deploy/RUNBOOK.md`; proposed ordering implements D-02–D-05]

**Primary recommendation** Extend the existing retained recovery and supervisor contracts. Make hosted CI and actual-host preflight call the same read-only readiness predicates. Use one protected, eligible collector pass on the authoritative candidate and the normal private trading routes after activation.

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Evidence |
| --- | --- | --- | --- |
| Display and six virtual fills | Built browser and private API | PostgreSQL account, holdings and receipt transaction | [VERIFIED: `frontend/e2e/metal-trades.spec.ts`, `backend/app/api/v2/metal_trades.py`, `backend/app/services/metal_trading.py`] |
| Source authority and quote readiness | Migrator and application predicates | PostgreSQL review, observation and slot tables | [VERIFIED: `backend/app/db/metal_bootstrap.py`, `backend/app/services/metal_markets.py`, `backend/app/tasks/metal_scheduler.py`] |
| Upgrade and exact cold restore | Checked migrator and retained operations | Verified TLS, finite SQL contract, restic and independent PostgreSQL | [VERIFIED: `backend/app/db/portfolio_migrate.py`, `deploy/backup-snapshot.py`, `deploy/verify-restore.py`] |
| Preflight and safe serving switch | Protected host supervisor | Normal candidate images, retained evidence, volume router and deploy lock | [VERIFIED: `deploy/deploy-entrypoint.sh`, `deploy/bond-release-stage.py`, `deploy/RUNBOOK.md`; Phase 35 path proposed] |
| Follow-through | Serving scheduler and ordinary authenticated account | Same release provenance and independently restored ledger | [VERIFIED: `backend/app/tasks/scheduler.py`, `deploy/restore-check.sh`; Phase 35 evidence pending] |

## Project Constraints (from AGENTS.md)

- Read `CLAUDE.md` and the shared planning artifacts first. Use the GSD adapter and preserve `.planning/`, prior outcomes, reviews and checkpoints. Use existing repo tools and permission rules. [VERIFIED: `AGENTS.md`, `.codex/GSD-ADAPTER.md`]
- Use `frontend-design` and the established design system for any frontend work. Existing pages are the baseline for this verification phase. Keep defensive checks within the project and exercise realistic isolated refusals. [VERIFIED: `AGENTS.md`]
- Keep `Decimal`, exact cents and authored UTC clocks, restricted verified TLS roles and private OTP/session/CSRF. Follow feature → `develop` → release/main with merge commits, explicit project approvals and full required CI. Reuse valid exact-scope checks and repeat broad campaign gates at the release boundaries. [VERIFIED: `CLAUDE.md`, `.github/workflows/ci.yml`]

<phase_requirements>

## Phase Requirements

| ID | Outcome | Research support |
| --- | --- | --- |
| METAL-14 | Six fills, exact cash, refusal, cash contention, receipt replay and collector restart in required CI | Built browser lane, PostgreSQL service tests and common candidate receipt |
| METAL-15 | Populated upgrade and exact encrypted restore, including no duplicate ledger effect | Two predecessor paths, distinct recovery identities, canonical rows, sequence and authority checks |
| METAL-16 | On-host preflight for effective configuration, source, all three marks, collection and trading | Shared predicate, protected staging and single collector lineage before serving switch |
| METAL-17 | Six private serving fills, later collection and independent restore | Exact serving receipt/History/cash reconciliation across a subsequent authored day and matching snapshot |

[VERIFIED: `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md`]

</phase_requirements>

## Standard Stack

| Existing component | Exact repo version or profile | Phase use |
| --- | --- | --- |
| Python / Alembic / SQLAlchemy / asyncpg | 3.14 / 1.20.1 / 2.0.55 / 0.32.0 | Checked migrations and real database contracts |
| FastAPI / httpx | 0.162.0 / 0.28.1 | Normal scoped trade endpoints and bounded data collection |
| pytest / Playwright / Vitest | 9.1.1 / 1.64.1 / 5.0.5 | Restricted PostgreSQL proofs, built Chromium journeys and frontend tests |
| Compose / restic | CI-pinned Docker 29.2.1, Compose 5.7.0 and signed restic 0.19.1 | Existing fixture, recovery and release paths |

[VERIFIED: `backend/.python-version`, `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, `.github/workflows/ci.yml`]. No dependency additions are proposed. Use locked tooling already specified by CI and the runbook.

## Architecture Patterns

```mermaid
flowchart LR
  a[Retained predecessor and current release source] --> b[Owned built CI candidate]
  b --> c{Upgrade, restore and release CI pass}
  c -->|Pass| d[Actual target and launch-candidate preparation]
  d --> e[Verified backup and authoritative isolated candidate]
  e --> f[Single slot owner and reviewed daily product]
  f --> g{Shared readiness passes on target}
  g -->|Pass| h[Serving release and private six-fill journey]
  g -->|Refused| i[Preserve predecessor and spent-slot evidence]
  h --> j[Later distinct collection and independent restore]
```

### Recovery source, state and roles

- `deploy/recovery-bundle.sh`, `deploy/backup-snapshot.py`, `deploy/verify-restore.py` and `deploy/tests/portfolio-sources.py` are the packaging, manifest, restore and source dispatch boundary. Add a finite, independent `0033` payload/profile (the next identifiers would be payload 11 and `deploy-recovery-v12`) and its exact revision, migration SQL, Compose and authority source binding. Keep `0031` v11 and legacy packaging under their existing exact maps. Phase 31 recorded published commit `13282395af9888544911f512c0e032499e08accc` and a matching v11 artifact. Pin verified retained source and archive bytes when creating the new test lane. The checkout already contains that commit. `require_closure_source` and `closure_source` intentionally distinguish exact package source from compatible readable successor contracts. [VERIFIED: listed files, `31-01-SUMMARY.md`, `31-RELEASE.md`, `git cat-file -t 13282395af9888544911f512c0e032499e08accc`]
- Use the `run-portfolio-validation.py` sequence and guards around source tree, backend archive, current/retained image IDs, the package and stage evidence. `successor_source_identity`, `require_successor_image` and `authenticate` are the existing patterns. `successor_recovery_operations` checks a retained predecessor, current cold snapshot, restricted roles, fresh and upgraded verified TLS, and rollback. Preserve those assurances and bind the Phase 35 stages and hosted artifact to the current source, exact job and run, while retaining historical source dispatch. Scope unchanged historical verification to its retained source and evidence so the historical wall-clock workaround does not become a new current-stage requirement. [VERIFIED: `deploy/tests/run-portfolio-validation.py`, `.github/workflows/ci.yml`]
- `portfolio_migrate.require_source`, `require_migrator`, and `migrate` already check `0032` and `0033` file pins and finite authority, invoke Alembic, validate `0033` and enroll the metal roster. Populate `0031` with existing mixed assets, preserve them through both migrations, and require a second actual populated `0032` fixture with reviewed source, observations, spent slot state, receipts and positions. Compare predecessor exact row and sequence state, then verify intentional new structures and `0033` daily append. Use the checked migrator in both paths and existing restricted role startup. [VERIFIED: `backend/app/db/portfolio_migrate.py`, `backend/app/db/portfolio_bootstrap.py`, `backend/tests/test_metal_daily_schema.py`, `deploy/tests/test-dev-bootstrap.py`]
- Extend canonical rows to `metal_source_reviews`, `metal_observations`, `metal_collection_slots`, `metal_fill_facts` and `portfolio_daily_metal_values`. Preserve all existing bond, dividend, daily-value, ownership, cash, holding, trade and sequence evidence. `metal_observations.id` is the new generated identity. Slot identity is `(utc_day, slot)`. The daily child key is `(daily_value_id, coin_id)`, with owner and day bound through its parent. Keep deterministic total order across repeated parent IDs and dates. Preserve exact decimal strings, used price and limits, original source/review, collection results, receipt ownership/confirmation digest, open and frozen daily data, and old parent and child semantics. Compare independent restore before and after the checked regrant with schema, catalogue, function inventory, ACLs and default ACLs. Derive and verify fresh `0033` manifest measurements, including quarantine fingerprints. `GRANTS_0033_SQL` limits scheduler daily capture to the guarded append. [VERIFIED: `backend/alembic/sql/0032_metal_trading.sql`, `backend/alembic/sql/0033_portfolio_daily_metal_values.sql`, `backend/app/models/metal.py`, `backend/app/db/portfolio_bootstrap.py`, `deploy/backup-snapshot.py`, `deploy/verify-restore.py`]
- Retained tooling archive and encrypted restic snapshot are separate evidence objects. Use one checksum-bound tooling archive for its required CI stages and one identified encrypted successor snapshot for source/clone parity and replay. Capture/verify temporary pre- and post-rollout backup snapshots as distinct chronological states. Inspect a read-only approved clone before any replay. Where testing same-key replay requires serving a restricted application, use an independently isolated fixture clone with real matching app authority after canonical readback. Check original reconstructed receipt exactly and compare ledger/cash/position/History counts and hashes before and after. Keep production independent restores quarantined under `--approved-clone`. [VERIFIED: `deploy/tests/ops-fixtures.py`, `deploy/tests/run-portfolio-validation.py`, `deploy/restore-check.sh`, `deploy/verify-restore.py`, `backend/app/services/metal_trading.py`; proposed evidence sequence]

### Source state and shared readiness

- Reviewed runtime product is the keyless WorldSpotRate daily CSV, fixed endpoint and `utc_daily_composite_close`, three exact roster symbols, source links and CC BY 4.0 attribution. Phase 32 recorded the qualified December 9 price rows and review expiry `2027-01-09T13:42:31.598464Z`. That packet is a qualification fixture. Production admission needs the reviewed, correctly scoped typed `MetalReviewInput` passed to `python -m app.db.metal_bootstrap <review-file>` using exact Compose migrator identity and image, `reviewed_at <= now < valid_until`, and bounded file permissions. Distinguish the already reviewed input from a fresh real collection. The CLI applies the review, and `portfolio_migrate` enrolls the fixed roster. App reads and trade execution need restricted schema access and no data key. [VERIFIED: `32-QUALIFICATION.md`, `32-QUALIFICATION-INPUTS.json`, `backend/app/db/metal_bootstrap.py`, `backend/app/db/portfolio_migrate.py`, `backend/app/api/v2/metals.py`]
- `run_metal_cycle` durably reserves `(utc_day, slot)` in PostgreSQL under the existing advisory lock before one HTTP call shared by all three. Slot 1 is `[00:15, 03:55)` UTC, slot 2 is `[03:55, 04:00)` UTC when roster observations for the completed date are still missing. A cancellation or crash leaves its slot spent. HTTP is bounded to five seconds and 2 MiB with the fixed endpoint and checked response. `completed_rows` requires the immediately preceding UTC date and its predecessor. `daily_reference` checks exact numeric bounds and distinct varying OHLC evidence. Observation time stays midnight on the authored date. The next publication expectation is its second following midnight and hard expiry is 52 hours from observed midnight. `_publish` rechecks review and reservation within the deadline, retains partial per-symbol results and never advances a carried close. [VERIFIED: `backend/app/tasks/metal_scheduler.py`, `backend/app/services/metal_daily.py`, `backend/app/services/metal_qualification.py`, `backend/tests/test_metal_scheduler.py`]
- Implement shared preflight as a small read-only use of `require_schema`, current review validation, `list_metal_markets`, ordinary trade eligibility and an inspectable slot/collector check. Include all three issued identities, reviewed source digest and expiry, marks and original deadlines, evidence of successful candidate collector admission or pending valid capacity, checked UTC, next eligible slot and serving/config/image identities. Surface per-symbol refusal reasons. `metal_trading._eligible` accepts `publication_pending` within the earliest valid deadline, so avoid a `state == 'ready'` check. The collection slot and the simulator's trade window are different. The latter is determined by admitted mark/review deadlines and has no separate securities-session predicate here. Confirm child snapshots and receipt shape through normal reads. [VERIFIED: `backend/app/services/metal_markets.py`, `backend/app/services/metal_trading.py`, `backend/app/db/schema_contract.py`, `backend/app/tasks/metal_scheduler.py`; proposed shared report]

### Actual host preflight and one collector lineage

1. **Prepare while the predecessor serves.** Use the exact green main release and its own ops artifact via a separate protected clean checkout as in the bond cutover. Read actual serving schema, datastore/container/volume and image identities, running collector flag and writer inventory, checked roles/TLS, protected config and custody, clock, capacity and restic/clone readiness. Build and verify the release-shaped app, migrator and scheduler, and effective Compose model, including explicit production `METAL_COLLECTION_ENABLED` on the scheduler. Check eligible window and authorized maintenance bound from the actual host. This part can run before writer interruption and uses no provider attempt. Merely rendering a candidate model cannot prove real marks. [VERIFIED: `deploy/RUNBOOK.md`, `deploy/bond-release-stage.py`, `docker-compose.prod.yml`, `docker-compose.yml`, `backend/app/core/config.py`; proposed Phase 35 ordering]
2. **Preferred full preflight before serving switch.** Under the approved maintenance scope and same operation lock, fence business writers, verify a fresh predecessor snapshot in the approved isolated clone, check originals and cold-copy only to verified empty targets. Migrate the selected authoritative candidate and apply reviewed source with the existing migrator. Run one bounded instance of the same scheduler metal cycle with the checked candidate scheduler role and config, with other business-writing loops fenced. Reuse that candidate's slot/observation DB as the serving source. Re-check the shared report on the actual host against the exact release, routing, review digest and current time. Switch only after all three marks are eligible and real collector evidence is present. Schedule the writer fence so the remaining allowed slot can support one candidate pass. An earlier preliminary check or maintenance approval cannot turn a failed full preflight into a pass. [VERIFIED: predecessor lock/fence/cold copy pattern in `deploy/bond-release-stage.py`, candidate `run_metal_cycle`, `deploy/RUNBOOK.md`; proposed Phase 35 ordering]
3. **Interrupted, restored or reverted operations.** Bind attempt ownership to real `(source, UTC day, slot)` before launch in the protected operation receipt independent of a discardable candidate. Retain exact candidate state through a resume if the predecessor is still fenced and source, volumes and configuration match. Recheck mutable eligibility before switching. If predecessor writers reopened, require a new verified snapshot/copy when there is canonical drift, and retain every spent-slot fact across the fallback. Refuse another attempt for any previously owned slot. After a successful complete collection, a discarded candidate cannot make the corresponding retry eligible again. Resume on the next distinct eligible day if accurate accepted rows cannot be retained. If old runtime already collects (a possible applied `0032`), consume its admitted evidence and preserve that same lineage during the final copy. If the selected authority cannot safely prove slot lineage and fresh marks, return to the predecessor before the write marker and resume in the next admissible window. Keep failed stage evidence private. After opening business writers, any recovery must retain the selected candidate's subsequent ledger. [VERIFIED: durable slots in `backend/app/tasks/metal_scheduler.py`, existing status/rollback patterns in `deploy/bond-release-stage.py`, `deploy/RUNBOOK.md`; proposed Phase 35 guards]

The alternative of running complete collection in a separate rehearsal while predecessor writers still run would require its collector to own the sole provider lineage, plus a protected transactional transfer to the eventual final copy. That transfer would need to authenticate the exact review, original clocks, roster, observations and every spent slot against actual candidate evidence and refuse conflicts. An unvalidated copy of observation rows would skip normal admission and could free a spent slot. The authoritative candidate path above meets D-03 with one durable lineage. [VERIFIED: `backend/app/db/metal_bootstrap.py`, `backend/app/models/metal.py`, `backend/app/tasks/metal_scheduler.py`; design comparison]

### Serving acceptance and closeout

Use the protected normal allowlist and email-code login plus CSRF and owned portfolio authorization. Reuse the owner's existing private authenticated path or an already approved verification identity. If the session requires a real owner authentication action, keep that action private. With actual `0033` deployed and checked active, buy and sell `0.001` toz per symbol only when the normal output proves the amount is positive and affordable. Process fills in an identifiable order and continue from confirmed originals after interruption. Compare preview, immutable receipt, original UTC date and exact Decimal price, signed cash, quantity/basis before and after, current Portfolio and private History. Preserve a restricted detailed evidence file and commit only sanitized status and digest. After a later successful scheduler cycle admits a distinct authored day, reconcile the per-symbol results, including legitimate partial publication. Demonstrate updated marks where admitted, original receipt and History invariance, and exact independent clone restore of the post-action snapshot. Match B2 guardrails and reuse an already current matching snapshot/clone when valid. If there is a provider carry, observe the refused date and next valid slot, and keep the mandatory renewal proof open. [VERIFIED: `backend/app/api/v2/metal_trades.py`, `backend/app/services/metal_trading.py`, `frontend/e2e/metal-trades.spec.ts`, `34-VERIFICATION.md`, `deploy/RUNBOOK.md`, `31-09-PLAN.md`; Phase 35 live observations pending]

## Don't Hand-Roll

| Use existing boundary | Keep the behavior |
| --- | --- |
| Source review CLI, bounded `fetch_daily_csv`, `run_metal_cycle` and `list_metal_markets` | One reviewed endpoint, actual timestamps, durable attempt lineage and identical execution semantics |
| `portfolio_migrate`, role SQL, `backup-snapshot.py`, `verify-restore.py` and retained operations | Finite source/revision, independent encrypted recovery, exact identity state and narrow TLS authority |
| `run-stock-browser.py` and `run-portfolio-validation.py` | Owned disposable stacks, actual built code, required job and source/receipt authentication |
| Project release and production supervisors | Explicit operating scope, OS-backed operation lock and correct rollback boundary |

[VERIFIED: named repo files and project rules]. Plan new code only for gaps in their contracts.

## Runtime State Inventory

| Category | Observed repository state and action |
| --- | --- |
| Stored data | `0032` creates source review, observations, slots and immutable fill facts. `0033` adds typed daily children. The initial/staged/serving schema on production must be measured. Preserve source, balances, lifecycle, mixed History and sequences through both migrations. |
| Live service configuration | Current production Compose passes stock and portfolio flags and omits the metal collection flag. Add explicit scheduler config and validate the actual candidate env, restricted TLS roles and volume routing privately. |
| OS-registered state | Existing backup/restore wrappers and `birja-backup.timer` use retained tools, lock, routing and inventory. Adapt activation under that procedure and preserve prior tooling for rollback. The in-app daily loop needs no new timer. |
| Secrets and env vars | Metal source is keyless. Existing app, scheduler and migrator credentials, the CA, private app env, allowlist and encrypted backup custody remain required. Inspect digests and projected nonsecret fields only. |
| Built artifacts | Required CI tests current compiled app but packages v11/`0031`. Bind `0033` to its tested current archive, source tree, images, migration hashes, exact CI run and protected host manifest. Keep released v11 immutable and use authorized storage/headroom for staging. |

[VERIFIED: metal migrations, `docker-compose.prod.yml`, `backend/app/tasks/scheduler.py`, `.github/workflows/ci.yml`, `deploy/RUNBOOK.md`]. No production or provider access was performed for this research.

## Common Pitfalls

- Treating `publication_pending` as closed hides valid prices. Match the real preview/execute predicate and exclusive minimum deadline. Distinguish a complete looking slot with refusals from three actually admitted marks. `run_metal_cycle` can report success when there was no slot to run. [VERIFIED: `metal_trading._eligible`, `metal_markets._state`, `metal_scheduler.run_metal_cycle`]
- A wrong-source v11 exception is a correct refusal. Keep exact source profiles and version-scoped tests. Each restored `0033` table and sequence must appear in inventory, canonical row comparisons, epoch/timestamp handling, authority and refusal proofs. Only the stage that used the identified snapshot may claim it. [VERIFIED: `require_closure_source`, `identity_tables` and `closure_manifest_sql` in `deploy/backup-snapshot.py`, `restore_closure_authority` in `deploy/verify-restore.py`]
- Staging against a separate slot DB, running unrestricted loops before writer opening or restarting from a backup after serving writes can introduce duplicate collection or financial loss. Test prior-slot ownership, killed collector, failed readiness, fallback, partial switch and post-marker resume. [VERIFIED: native reservation and prior retained supervisor behavior above; proposed refusal checks]
- A successful CI run is for its own commit and trusted synthetic fixtures. Match exact preflight source and artifact, restic protected scope and effective production config before any serving switch. Do not classify an unchanged date, held quote or deferred private acceptance as completion. [VERIFIED: CI guard, `31-09-PLAN.md`, `35-CONTEXT.md`]

## Code and command references

The current [`e2e` job](../../../.github/workflows/ci.yml) runs `python3 deploy/tests/run-stock-browser.py`, which builds the controlled app and Chromium test fixture. `--suite metals` bounds affected replays. The exact existing Phase 31 recovery command is `sudo -- python3 deploy/tests/run-portfolio-validation.py --phase 31 --suite recovery-successor`, with `--preflight` and `--verify-successor-receipt <source>` for its corresponding stages. Implement and use equivalent new selection `--phase 35` for the separate successor profile. Use `--phase 31` with its exact retained checkout and archive identity for the historical proof. [VERIFIED: `.github/workflows/ci.yml`, `deploy/tests/run-stock-browser.py`, `deploy/tests/run-portfolio-validation.py`]

The existing production backup/restore sequence uses `/usr/local/sbin/birja-backup-status` and `/usr/local/sbin/birja-restore-check --snapshot <approved-id> --approved-clone`, and follows separate authority for root-only tools, B2 quotas, custody and real financial-row verification. These are execution work after the exact gates. [VERIFIED: `deploy/RUNBOOK.md`]

## Environment Availability

| Component | Planning environment | Execution check |
| --- | --- | --- |
| Python, Git, uv, Node, GSD and `gh` | Tools found. uv 0.13.5 and Node 24.22.1 reported. Historical 0031 release object exists locally. | Bind chosen source and lockfiles to its actual build. |
| Docker and Compose CLI | Docker 29.2.1, Compose v5.0.0 reported locally. | Hosted recovery explicitly checks Compose v5.7.0. Test required image/Compose features before local full operations and verify actual VDS tooling at its approved preflight. |
| restic and live prerequisites | Hosted pinned signed installation specified. No live probes performed. | Verify actual protected tooling, quota, clone, source review, effective flag, clock, and acceptable private session during execution. |

[VERIFIED: local tool versions, `git cat-file`, `.github/workflows/ci.yml`, `deploy/RUNBOOK.md`]. No new package is proposed.

## Validation Architecture

| Requirement | Existing runnable basis in an owned test stack | Required expansion or release evidence |
| --- | --- | --- |
| METAL-14 | `python3 deploy/tests/run-stock-browser.py --suite metals` and `cd backend && uv run pytest -q tests/test_metal_trade_api.py tests/test_metal_trading.py tests/test_metal_scheduler.py` | Bind compiled A/B controls, actual six fills, cross-asset contention, restart and refusal to mandatory release `e2e`/`backend` and protected production-shaped configuration coverage. |
| METAL-15 | `cd backend && uv run pytest -q tests/test_metal_daily_schema.py tests/test_metal_successor.py` and `python3 deploy/tests/test-bond-snapshot-contracts.py` | Extend inspected `run-portfolio-validation.py` selector, contracts and profile to `--phase 35 --suite recovery-successor`. Include two populated migrations, exact restic snapshot clone, readback and replay, immutable `0031` artifacts, role/TLS parity and rollback. |
| METAL-16 | `python3 deploy/tests/test-ci-ops.py`, `python3 deploy/tests/test-selected-cutover-contracts.py` and `bash deploy/tests/test-deploy-compatibility.sh` | Add same shared candidate probe to required CI with tests for missing flag/source/mark, partial results, repeat, stale receipt, different config, exhausted slot and rollback. Run the new protected probe in read-only/staged mode on the exact authorized VDS release and validate its freshness before serving switch. |
| METAL-17 | `/usr/local/sbin/birja-backup-status`, `/usr/local/sbin/birja-restore-check --snapshot <approved-id> --approved-clone` on the authorized host | Use the normal authenticated API/browser for six real-source virtual fills, verify each immutable receipt and ledger rendering, show later distinct admitted day and match the isolated restored snapshot. CI exercises the same verification/checker shape with private synthetic evidence. |

Quick checks are pure operational contract tests, `git diff --check` and static script validation. Run affected owned PostgreSQL and browser integration for each code change. Require the complete six hosted job results (`backend`, `frontend`, `image`, `e2e`, `ops`, `ci-pass`) at the merge and release boundaries. Execute live checks once per eligible need and resume from verified state for a bounded retry. [VERIFIED: local test filenames, CI definitions, `CLAUDE.md`; proposed additions explicitly indicated]

### Wave 0 gaps

- A new `0033` recovery fixture, exact current artifact verifier and locked contract tests need implementation.
- The production env flag and shared candidate readiness/report path require an effective Compose check, report verifier and fenced step integration tests.
- Project tests already cover metal settlement, simultaneous cash spend, age and exact replay through the built and PostgreSQL lanes. Fill remaining release proof gaps in those lanes rather than adding a second browser platform.

[VERIFIED: current CI, Compose, existing metal tests and missing `0033` recovery selection]

## Security Domain

| Concern | Existing or planned control |
| --- | --- |
| Authentication, sessions and ownership | Normal email OTP, existing allowlist and CSRF, scoped verification identity, `CurrentUserDep` and portfolio route authorization. Real tokens, OTP values and private ledger evidence stay private. |
| Source and file integrity | Existing fixed endpoint and bounded CSV parser, exact review JSON validation, root-owned protected artifacts, SHA-bound archive and release, durable spent-slot checks and no candidate source substitution. |
| Data and operational confidentiality | Verified-TLS roles, encrypted restic provider, independent quarantine flow, private hashed receipts, redacted CI and project status; use the existing global operation lock. |
| Financial correctness and rollback | Checked `Decimal` and immutable receipts, role-limited transaction, deterministic manifests, backup/clone before and after the boundary, safe fall back before serving writes and preserve successor effects afterward. |

[VERIFIED: `CLAUDE.md`, `backend/app/api/v2/metal_trades.py`, `backend/app/db/metal_bootstrap.py`, `deploy/verify-restore.py`, `deploy/RUNBOOK.md`; planned controls linked above]

## Open execution observations

1. Read the actual server state before planning an exact maintenance command. The last Phase 31 release receipt recorded `0031`. It does not establish today's running commit, volume, archive, CI source or live scheduler state. If production is already `0032`, require applicable verified encrypted predecessor recovery before writer interruption. The current backup tool accepts production schema through `0031`. The direct `0032` upgrade must still be proved in CI even if production serves `0031`. [VERIFIED: `31-08-SUMMARY.md`, `deploy/backup-snapshot.py`, `35-CONTEXT.md`]
2. A later fresh provider day and user-owned session are genuine execution observations. Retain timing and exact eligible reasons if a source carry or closure delays them. The 00:15 and 03:55 slots reflect Birja policy and the Phase 32 evidence records no fixed provider publication minute. [VERIFIED: `32-QUALIFICATION.md`, `backend/app/tasks/metal_scheduler.py`, `31-09-PLAN.md`]

## Sources and confidence

Primary sources are the checked-in implementation, CI workflow, locked versions, runbook, and Phase 31–34 qualification records named beside each finding. Provider terms references and their review dates are retained in Phase 32's qualification record. Historical operational readings describe their recorded date. Current host and provider health are open execution observations. No additional unverified stack or package is assumed.
