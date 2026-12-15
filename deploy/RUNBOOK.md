# Birja production runbook

## Dividend launch schema 0029

Select the `deploy-recovery-v10` archive with payload 9 from the successful
CI run for the exact release. Verify the archive and seven-stage receipt with
`run-portfolio-validation.py --phase 27 --suite recovery-successor
--verify-successor-receipt TESTED_SHA` in the matching checkout. Keep the
released 0028 source, its v9/payload 8 archive and its retained rollback tools
available. Preserve the observed original volume identities. Take and
independently restore the fresh recovery point required by the existing
selected-datastore procedure.

Current 0029 delivery uses the patched v10 variant with
`postgres_profile: postgres-18.7-openssl-4.0.4-r0`. The archive's
`registry_reference`, `registry_index_digest` and
`images/platform-manifest.json` identify the upstream PostgreSQL base.
Its `platform_manifest_digest` and `image_id` identify the PostgreSQL
image built from the reviewed datastore recipe. Authenticate both inputs
with the sealed archive verifier. Historical v10 receipts retain their
original image profile and can be verified with the matching checkout.

Prepare the patched PostgreSQL 18.7 and Redis 8.10.3 images using Docker's
containerd image store. The retained build checks the exact Linux amd64
manifest IDs before any writer stops. For the released 0028 predecessor,
the preflight checks the live image IDs and the HBA policy from its
previous sealed bundle. The post-start check requires the selected new
images and the current sealed HBA policy.

Stage the 0029 deployment with `STOCK_DIVIDEND_POSTING_ENABLED=false` in the
protected scheduler configuration at `/etc/birja/prod.env`. Keep the old 0028
scheduler fenced while the retained deploy migrates the selected candidate.
The deploy guard checks the rendered scheduler flag before preparing the
release. On 0029 it uses the built scheduler image and the scheduler's
verified-TLS login to check the protected policy before any writer starts.
A non-staged flag, mismatched bound date or failed readback refuses startup.
Confirm `/usr/local/sbin/birja-deploy --dividend-status` reports revision
`0029`, status `disabled` and `posting_enabled: false` on the running
candidate. An unbound date is normal for initial staging.

After staging, complete the reviewed live recovery before activation. In the
0.11.0 single-owner rollout, the owner approved the independent live input
campaign after release and activation. Individual payments still require
current reviewed source and eligibility proof. For other rollouts, complete
live input qualification for both stock cohorts before enabling posting.
Run activation under the existing host operation lock and bind the selected
source, runtime, routing and restored recovery points in the rollout receipt.

- Confirm the actual New York civil day with
  `TZ=America/New_York date +%F`. Use that value for the first binding.
  If a binding already exists, resume on its recorded date. The authenticated
  migrator verifies the first date against the database clock and refuses
  replacement of an existing date.
- With the same retained base Compose, role/TLS overlay, selected-volume
  overlay and private environment as the guarded deployment, run the
  migration service with
  `--profile migrate run --rm --no-deps -T --entrypoint python migrate
  -m app.tasks.stock_dividend_activation --bind --launch-date YYYY-MM-DD`.
  Verify the result is `bound` with both dates equal to the selected date.
  Keep the root-owned environment file private. Never pass a database
  credential on the command line.
- Prepare an atomic edit to that environment with the identical
  `STOCK_DIVIDEND_LAUNCH_DATE` and `STOCK_DIVIDEND_POSTING_ENABLED=true`.
  Using the same retained Compose routing and sealed image, check a
  scheduler one-off with
  `run --rm --no-deps -T --entrypoint python scheduler
  -m app.tasks.stock_dividend_activation --check`. It must report `ready`
  with matching dates before recreating only the scheduler through the
  same selected definition. Recheck `--dividend-status` on the running
  scheduler and verify fresh recovery. Record the first eligible due item
  from read-only ledger and History evidence as specified by Phase 27.
- If activation stops after successful binding, leave or return posting off
  until verification resumes. Use the same stored date on retry. To pause
  later, set the flag false and recreate the scheduler with the same bound
  date, routing and tested source. Verify the running status is `disabled`.

Before the first 0029 writer starts, separately verified and approved original
0028 routing and its own sealed source/tools remain the recovery path. After
the first writer starts, retain the actual 0029 volumes, launch binding and
ledger and recover with tested 0029 source, posting off, and a fresh verified
restore. 0028 scheduler source is incompatible with 0029. The 0029 deployment
guard does not undo migrations, switch to original volumes or erase a bound
launch date. Resume verified activation after recovering the candidate.

## Daily portfolio value schema 0028 recovery

Select the `deploy-recovery-v9` archive with payload 8 from the successful
CI run for the exact 0028 candidate. Its receipt binds the tested commit,
tree, current and retained runtime checks, and seven completed stages to
one archive. Keep the released v0.8.1 source
`0c26810fb0bcb15323705a38aae63b531d69b992`, the existing v8 archive
with payload 7, and their verified 0027 tooling available.

The guarded rehearsal starts at that exact v0.8.1 release. Its
`--phase 24 --suite recovery-successor` profile uses the 0027 original
and a separate candidate with its own routing. For a production rollout,
verify the original volume binding and its final restored recovery point
while writers are fenced. Migrate the selected candidate from authenticated
0027. The deployment guard checks that the candidate has reached 0028
before starting the application and scheduler.

Before the first candidate writer starts, the verified original routing,
0027 data and matching retained application/tooling remain available for
recovery. After the first writer starts, retain the 0028 candidate volumes
and recover with tested 0028-compatible source and a verified recovery
point. Preserve all daily observations, including null totals and the
observations retained after portfolio closure. The 0027 runtime refuses the
candidate schema and a populated daily ledger refuses downgrade.

The encrypted restore replays the exact daily rows, identity sequence and
restricted grants on fresh PostgreSQL. The application reads restored
active owner histories through verified TLS. Retain the CI receipt and
archive together. Production still requires the release-specific operational
decision and verified host and datastore inputs.

## Catalog finance and NYSE source schema 0027 recovery

Use the `deploy-recovery-v8` bundle with payload 7 from the successful CI run
for the exact released commit. The verification receipt binds the commit,
tree, backend image and seven completed stages to the same archive SHA-256.
Keep the production predecessor receipt and its exact retained tooling
available. Keep the released `deploy-recovery-v7` bundle with payload 6 for
0026 snapshots. Phase 21 starts its isolated rehearsal at `07d3aa5` on 0023
to exercise the full financial migration. Verify the actual running revision
and bindings before selecting the predecessor for a live rollout.

Before the approved cutover holds any writers, identify the original and
candidate volumes and verify independent recovery capacity. While holding the
operation lock, fence writers and verify the final original fingerprints and
restored backup before copying or routing. Migrate only the selected candidate
to 0027. The pre-write recovery path selects the verified original
volumes, retained release and its matching tooling. Confirm that the original
data and bindings are the ones measured before restarting predecessor writers.

Treat the first candidate writer startup as the write boundary. After it,
keep the 0027 candidate volumes. For a stock-only incident, the compatible
route uses the tested 0027 source with stocks disabled and verifies crypto,
historical receipts and exact current recovery. Recovery from a broader
failure requires a separately tested 0027-compatible release and a verified
current recovery point. The deployment guard requires 0027-compatible code
on the candidate volumes. PostgreSQL refuses a downgrade to 0026 once an
OpenFIGI NYSE listing is present. A pre-change restore would discard later fills
and is outside the after-write recovery path.

The same-bundle qualification runs via
`python3 deploy/tests/run-portfolio-validation.py --phase 21 --suite recovery-successor`.
The isolated tests compare the frozen original book with the migrated copy,
recover 0027 through the installed consumer on fresh PostgreSQL, and replay
receipts as restricted verified-TLS users. Production still requires the
recorded identity, the approved maintained recovery tools and the exact
release-specific operational decision.

## Stock execution schema 0024 recovery contract

Phase 18 adds payload version 4, schema 0024 and recovery profile
`deploy-recovery-v5`. The physical tables and identity sequences match 0023.
The new catalogue fingerprint covers the source-specific status constraints
and final stock authority check. A restore must preserve each report's expiry
and the exact saved stock receipts. Retain each pre-0024 archive with its own
source and recovery profile.

Authenticate the 0023 source before migrating to 0024. After 0024 admits writes,
keep the candidate data on 0024 and use a verified 0024-compatible source for
recovery or rollback. The deployment preflight refuses a 0023 application on
0024. Downgrade also refuses when reported-halt evidence is retained. Restoring
a pre-upgrade snapshot would omit subsequent fills and is inappropriate for
preserving the current portfolio books.

The Phase 18 local check restores encrypted 0023 and 0024 snapshots in
isolated databases, verifies the roles over TLS, and replays the exact saved
receipts. Production activation follows the release-specific rehearsal and
runtime admission checks. [Stock data admission](STOCK-DATA-ADMISSION.md)

## Retained portfolio closure schema 0023 recovery contract

The retained 0023 closure family is payload version 3 and recovery profile
`deploy-recovery-v4`. Keep V1/0017 and V2/0020 as distinct retained families, using
their complete authenticated source archives; never overlay current services on
an older retained database. A retained 0023 bundle also binds the fixed complete0020
source9527e35, complete0017source4b4320b and older released source lanes.

Before import, the consumer authenticates the approved archive checksum, exact
members, image provenance, reviewed current source pins and retained archive
identities. Missing lifecycle/intent members or coherently rewritten metadata
must refuse. The 0023 contract includes 31 tables, 24 identity tails and the
explicit0023 catalogue/object/effective-default privilege fingerprints.

Restore uses `--no-owner --no-acl` into an isolated private clone. Authenticate
the finite no-ACL state and compare the source manifest's complete financial,
lifecycle, stock and identity evidence **before** any runtime regrant. Only the
built-in PUBLIC function default from a no-ACL restore may be removed; unexpected
table/column grants, principals or explicit unsafe future defaults refuse.
After fixed private-default normalization, authenticate quarantine again, then
apply the exact source-owned0023 grants and require final runtime authority.
Quarantine never satisfies ordinary runtime admission. Do not repair or invent
closed records, confirmation names, timestamps, intents, payments or balances.

The supported authenticated forward path from0020 proceeds through migration-only
0021/22 to complete0023. Normal runtime refuses the intermediate revisions.
Selected 0023 source must match the retained tested commit and exact reviewed
closure authority assets. Old application rollback on0023 refuses before checkout,
service start, routing or state changes; schema downgrade cannot discard lifecycle
evidence. A pending rollback to the same tested0023-compatible source can preserve
the candidate's current data. No rollback transfers, liquidates or resurrects books.

Local diagnostics are `python3 deploy/tests/test-portfolio-management-recovery.py
--postgres` (owned Plan06 synthetic stack only),
`bash deploy/tests/test-deploy-compatibility.sh` and
`bash deploy/tests/test-rollback-db-security.sh --self-test-retained-install`.
The first is a source-database-destroyed **logical** restore/oracle proof; it is
not an encrypted, independent-server or verified-TLS campaign. Full same-archive
security/recovery qualification remains required before release. These tooling
contracts and diagnostics authorize no production restore, migration, rollout,
credential change, provider operation or retained-tool installation.

Production runs at https://birja.nist.one on one host. This file covers deploy, rollback, manual certificate renewal, manual Cloudflare IP refresh and how to undo each host change.

## Overview

Request path: Cloudflare (SSL mode Full strict, D-03) -> host nginx -> 127.0.0.1:18000 -> compose project `birja-prod` (postgres, redis, backend).

Where state lives:

- `/srv/birja`: the prod git checkout (never the dev tree)
- `/etc/birja/prod.env`: prod secrets, root-only, mode 600
- `/var/www/birja`: built frontend releases, served by nginx
- `/var/lib/birja`: deploy history (`deploys.log`)
- `/etc/nginx/certs/nist.one`: the origin certificate
- Docker volumes `birja-prod_pgdata` and `birja-prod_redisdata`

The dev stack (project `birja`) is separate. Never run `-f docker-compose.prod.yml` from the dev tree.

## First-time setup (order matters)

1. Certificate, manual DNS two-step (D-08, no API token):
   `deploy/renew-cert.sh start` prints the `_acme-challenge` TXT record(s). The owner adds them in Cloudflare (DNS only). Then `deploy/renew-cert.sh check --wait`, then `deploy/renew-cert.sh finish`.
2. `deploy/install-nginx.sh` installs the nginx site and a catch-all 443 server (`conf.d/birja-default-tls.conf`, `ssl_reject_handshake on`): a TLS handshake with an unknown or missing SNI fails, so no foreign domain pointed at this origin gets the Birja app. Port 80 keeps the stock `default` site as its `default_server` (it already holds it; a second one would fail `nginx -t`), which serves only the local placeholder page.
3. `deploy/init-prod-env.sh` creates `/etc/birja/prod.env`. Then the owner adds `RESEND_API_KEY`.
4. `git clone https://github.com/YokAI-open/Birja.git /srv/birja`
5. `/srv/birja/deploy/deploy.sh`
6. `/srv/birja/deploy/smoke-prod.sh`
7. The owner adds the DNS record in Cloudflare: Type A, Name `birja`, IPv4 151.243.171.52, Proxy status Proxied (D-08).
8. `/srv/birja/deploy/smoke-prod.sh --public`

## Manage stock access by email

Anyone can register and sign in with a one-time email code. Production stock
search, quotes and order execution require membership in
`/etc/birja/access/allowed-emails.txt`. Existing quote, session and corporate
action rules still apply. Keep one UTF-8 email per line, up to 16 KiB, and
protect the directory as `root:1001` mode `0750` and the file as `root:1001`
mode `0640`. Keep these settings in the root-only `/etc/birja/prod.env`:

```dotenv
BIRJA_ACCESS_DIR=/etc/birja/access
AUTH_ALLOWED_EMAILS_FILE=/run/birja/access/allowed-emails.txt
```

The `AUTH_ALLOWED_EMAILS_FILE` name is retained for existing deployments.
Existing `STOCK_DATA_OWNER_ID` and `STOCK_DATA_OWNER_EMAIL` values may remain
for the retained single-account qualification tooling. The live API grants
access to each listed email. Stock data collection requires at least one
valid address in the production list.

Use `sudoedit` or atomically replace the file in the same directory,
preserving its ownership and mode. The server reads it on each stock access
check and the interface refreshes permissions about every 30 seconds in the
active tab. An unset, missing, unreadable, malformed or empty production list
denies stock access. Revoked users keep their account, other markets and their
private ledger. Portfolio totals that rely on stock marks become incomplete,
and combined daily value charts for affected strategies are hidden until
access returns. Existing eligible cash events and holdings remain recorded.

## Deploy (one command)

```bash
/srv/birja/deploy/deploy.sh                       # deploys main (D-02, D-05)
DEPLOY_REF=v0.1.0 /srv/birja/deploy/deploy.sh     # a tag, branch or SHA
```

Run as root. The script fetches and checks out the ref, then prepares everything before changing anything live: it builds the backend image, builds the frontend into a new release directory (not yet served) and tests the repo's nginx config offline (`check-nginx-config.sh`). Only when all of that passes does it go live: start postgres and redis, run migrations, start the new backend, switch the `current` link, install the nginx config and run the health check. Finally it records the deploy in `/var/lib/birja/deploys.log`.

The frontend is built from a clean `git archive` copy in a root-only temp
directory. The verified Node toolchain runs as UID 1000 and installs from
the frozen pnpm lockfile with `pnpm install --frozen-lockfile --ignore-scripts`.
Root copies only regular files from `dist/` into the release directory.

Preparation checks the frontend build, selected images and nginx config
before it reaches the live services. If preparation fails, the current
services keep running. Use `--rollback` or rerun deploy with a fixed ref
to restore the checkout.

If the checked-out ref changes `deploy/deploy.sh`, the script logs `deploy.sh changed in <ref>; re-running the new version` and re-runs the new version once for the same commit (still holding the deploy lock), so a release is always deployed with its own deploy logic; tested offline by `deploy/tests/test-reexec.sh`.

If it fails, it prints the failing step and the last redacted backend log lines. Fix the cause and re-run, or roll back.

Releases reach `main` only through `release-*` or `hotfix-*` PRs (git-flow in CLAUDE.md).

## Rollback

```bash
/srv/birja/deploy/deploy.sh --rollback
```

This returns to the release that was live before the current one. It prints the target SHA and release before acting. Migrations are not undone. Phase 6 adds the separately installed recovery tooling described below; actual provider recovery and timer acceptance remain gated until recorded.

How the target is chosen (`/var/lib/birja/deploys.log`, one line per successful deploy or rollback, `time sha release ref`, ref `rollback` for rollbacks):

- The log is replayed as a stack of live releases. A deploy pushes its line. A rollback line pops lines until its own SHA is on top, so a release that was rolled back away from is never picked again; a second rollback goes one further back instead of re-deploying the bad release.
- Normally the target is the newest stack entry below the top with a different SHA, so repeated deploys of the same SHA are skipped (no silent no-op).
- A failed deploy is never logged. While a deploy runs, `/var/lib/birja/deploy.pending` exists; it is removed only when the deploy is recorded. If it is still there (or the checkout's HEAD differs from the top SHA), the last deploy failed, and the target is the top entry itself: the last good release.
- If there is no earlier release with a different SHA, it refuses ("nothing to roll back to").

The selection logic is tested offline by `deploy/tests/test-rollback-target.sh`.

What it does: checks out the target SHA, rebuilds the backend image, reuses the target's frontend release (or rebuilds it if pruned), tests that release's nginx config offline, restarts the backend, switches `current`, and reinstalls the nginx config from the rolled-back release with its own `install-nginx.sh` (so its CSP and limits match its frontend; birja-* files that release does not know, such as `birja-default-tls.conf`, stay installed). The health check passes only if the API is healthy and nginx serves exactly that release's `index.html` (it names the hashed assets), for deploys and rollbacks alike.

## Certificate renewal (manual, D-07, D-08)

There is no API token. The cert stays in acme.sh's list in manual DNS mode, and renewal is a two-step run by hand. The existing acme.sh cron line is unchanged (D-06); in manual mode it cannot renew this cert and only logs a failure (its output goes to /dev/null).

Next certificate expiry: 2027-01-25
Renew by (30 days before): 2026-12-26

The CA is Let's Encrypt (ECC, `*.nist.one` + `nist.one`, 90 days). On 2026-10-27 ZeroSSL's ACME endpoint returned 502, so the CA was switched to Let's Encrypt and the cert was issued by hand in manual DNS mode; `renew-cert.sh` uses the same commands with `--server letsencrypt`. The first Let's Encrypt cert was installed directly with `acme.sh --install-cert` (no pending file existed).

Procedure:

1. `cd /srv/birja && deploy/renew-cert.sh start` (run once; it prints the TXT name and value(s)).
   If it says "no challenge needed" (Let's Encrypt reused valid authorizations and issued at once), skip steps 2, 3 and 6 and run `finish` directly: without a pending file it only installs the issued cert and prints the dates.
2. In the Cloudflare dashboard (nist.one, DNS, Records) add each `_acme-challenge` TXT record, Proxy status DNS only, TTL Auto. With two values there are two records with the same name.
3. `deploy/renew-cert.sh check --wait`
4. `deploy/renew-cert.sh finish`
5. `deploy/smoke-prod.sh`
6. Delete the TXT records in the dashboard.
7. Update the two date lines above through a normal feature branch.

Cloudflare error cheat sheet:

- 521: origin refused the connection (nginx down or ufw blocking)
- 525: TLS handshake with the origin failed
- 526: origin certificate invalid or expired

Fallback if Let's Encrypt refuses to issue: a Cloudflare Origin CA certificate (see RESEARCH alternatives). That needs a decision from the owner.

## Cloudflare IP ranges (manual, D-06)

```bash
/srv/birja/deploy/cloudflare-ips.sh
```

This regenerates the nginx real-IP snippet and reloads nginx. There is no cron. The script warns if ufw lacks a Cloudflare range. Changing ufw is the owner's manual decision; ufw is never automated.

## Logs and checks

```bash
docker compose -f /srv/birja/docker-compose.prod.yml --env-file /etc/birja/prod.env logs --tail 100 backend
/srv/birja/deploy/smoke-prod.sh            # on the host
/srv/birja/deploy/smoke-prod.sh --public   # through Cloudflare
```

Never run `compose config` without `-q`, never read container env with `docker inspect`, and never paste logs that contain addresses into public places.

## Prices scheduler

One container (`scheduler`) polls Kraken every 60 s and writes the latest mid
price per active coin. If it stops, prices age and the UI shows them as Stale
(after 300 s). Never scale it; `deploy.sh` starts exactly one, after migrations.

```bash
docker compose -p birja-prod logs --tail 100 scheduler
docker compose -p birja-prod ps scheduler
```

All prices stale together:

- Kraken rejects the batch (look for "Unknown asset pair"): one delisted pair
  freezes the whole batch. Fix with a new migration that sets `is_active = false`
  for that coin, never a manual DB edit.
- No egress to Kraken. Check (the image has no curl; prints 200 when it works):
  `docker compose -p birja-prod exec scheduler python -c "import urllib.request; print(urllib.request.urlopen('https://api.kraken.com/0/public/Time', timeout=10).status)"`

`smoke-prod.sh` checks: exactly one healthy scheduler with ENV=prod and
PRICE_SOURCE=kraken, every active coin priced within 300 s, no codes/keys in its
logs, and `/api/v1/prices` returns 401 when signed out.

Rollback to v0.1.x removes the scheduler (that release has no prices page).

## Phase 6 retained operations and authority

These are setup/recovery instructions for the later explicitly approved host
operation. Local synthetic rehearsals do not establish live backups, enable
timers, authorize a deployment, or satisfy DEPL-01/02. Do not run a destructive
restore against production. The accepted recovery target is at most 26 hours
of data loss and a measured restore within 4 hours; the owner checks daily.

The deployment installer is `deploy/deploy-entrypoint.sh --install
--approved-operation install-retained-deploy --tested-source <exact-tested-SHA>`.
It needs a clean, reviewed exact source and separate live approval. It retains
helpers under `/var/lib/birja/ops/current/deploy/` and installs
`/usr/local/sbin/birja-deploy`. `/srv/birja/deploy/deploy.sh` becomes the sole
managed launcher exception: its exact validated bytes may differ from Git's
tracked file across old/new release checkouts. Managed sparse checkout excludes
the remaining deploy tree. Never broaden the dirty-check exception or overwrite
this launcher from an old checkout. Use retained helpers, including smoke,
instead of `/srv/birja/deploy/` paths after installation. The independent
recovery artifact lives under `/var/lib/birja/recovery/current/`; installing a
deployment bundle does not replace or refresh it.

After a successful deploy/rollback, synchronize backup JSON `release` to the
actual deployed full commit before the next backup. Recreate completed backup
and exact full-restore evidence after source/config/security/custody changes.
The strict prechange gate binds the prior source, configuration, tools and
recovery bundle; never edit evidence to make a candidate deployment pass.

## B2 free policy and preflight setup

Destination is exactly `s3:https://s3.eu-central-003.backblazeb2.com/Birja-backup/prod`.
Keep the bucket private, Object Lock off, with one whole-bucket lifecycle rule:
`fileNamePrefix=""`, `daysFromHidingToDeleting=1`, uploading-to-hiding and
unfinished-cancellation unset/null. This preserves current referenced restic
objects. Hidden versions still consume space during cleanup lag. Keep this
dedicated repository free of foreign snapshots. No payment/paid usage is
authorized. Console caps are not a universal zero-bill guarantee: changes can
take 10 minutes, and Class D transactions cannot be capped. The owner verifies
all available spend caps at $0 in the console, checks account usage/caps daily,
and stops the timer if the controls or available free allowances change.

`/etc/birja/backup.env` is mode 0600 root-owned **JSON**, never shell input or
systemd EnvironmentFile. Use the exact validated CONFIG_KEYS in
`backup-snapshot.py`; set freshness to 93600, timeout at most 3600, resource
ceilings measured in the later real-data rehearsal, and approved host identity.
Password and bucket-scoped S3 key values live only in referenced root-only
files. The automatic preflight updates its `quota` atomically under the same
operation lock immediately before backup; never hand-edit measurements to
bypass rejection. It counts actual visible/hidden versions, unfinished upload
parts and other account storage, includes old/new/repack/wire overhead reserves,
and refuses unknown, excessive, stale or insufficient inventory before upload
or deletion. Inventory errors publish a failed latest attempt and preserve the
last completed recovery point. The native HTTPS API has no redirects/proxies,
128-call/120-second inventory ceilings, 2 MB responses and bounded pagination.

Create `/etc/birja/backup-controls.json` as root mode 0600 after verifying setup.
It has exactly these fields (supply actual measured/setup values privately):

- `format`: 1; `verified_at`: actual console verification epoch, at least 600
  seconds old before execution, renewed within 31 days.
- `console_zero_caps`, `daily_owner_checks`, `exclusive_account_writes`: true
  only after owner confirmation. Other account writers must not run during
  backup; all-account inventory is measured but cannot prevent concurrent use.
- `inventory_key_id_file`, `inventory_key_file`: root-only paths under
  `/etc/birja` for an account-wide **read-only** inventory application key,
  with `listBuckets`, `listFiles`, `readBucketRetentions`, no bucket/prefix
  restrictions and no file/bucket/key write/delete capabilities.
  The standard console Read Only preset also includes `shareFiles`, which
  delegates downloads. This one named capability is accepted, but the inventory
  client's fixed API allowlist never permits issuing download authorizations.
  Account/storage mutations and other non-read/list capabilities still fail.
- `local_request_budget`: 1..10000 actual native inventory HTTP requests per
  operation (also capped at 128); `local_download_budget_bytes`: at least
  max_stage_bytes and at most 4 GB. Size these conservatively with the owner's
  current free-egress knowledge before setup/restore; they are local work
  budgets, **not** automatically measured provider remaining allowances.

Native `b2_list_parts` requires `writeFiles`. Only when unfinished Birja
`prod/` uploads exist does preflight reuse the existing Birja bucket-scoped
writer for this read operation; its auth response must match the same account,
endpoint, bucket and allowed prefix. It never calls a provider mutation API.
Unfinished uploads elsewhere fail closed because the read-only inventory key
cannot fully measure their parts. Owner resolves those separately; never grant
account-wide writes to make this check pass. Keys cannot configure billing
caps. Include controls and required credential/password/CA configuration among
the explicit minimal encrypted `recovery_files`; retain independent custody.

The preflight stores historical compatibility fields `request_remaining` and
`download_remaining_bytes` as these local budgets. Their names do not mean
remaining B2 account allowance. The request budget counts native HTTP requests
at the actual opener boundary, cumulatively across inventory pagination and
refreshes in an operation. It does not cover restic's unobservable HTTP count.
Restic is limited separately to 20 tool calls, two connections, two S3 retries,
30-second stuck-request timeout and one shared whole-job deadline. Downloads
use a derived rate capped at 1 MiB/s: admission reserves native response bytes
plus protocol allowance, 64 KiB per possible process, and twice rate times
(whole-job seconds + 20 one-second process bursts). A budget too small for
1 KiB/s fails before restic work; each command shares the allowance and deadline.
This is conservative bounded work, not an exact wire-byte or billing meter.
Exact restic HTTP totals are not measured by subprocess counts or payload size.
Restore and the exact remote recovery gate automatically run a refresh-only
inventory preflight under the validated shared operation lock. This updates
quota observations only: it never backs up, forgets or prunes, and does not
rewrite backup/restore identities or completed evidence. An inventory failure
blocks remote work and preserves existing recovery points. Freshness is
checked at admission; a restore longer than five minutes keeps its shared
deadline and transfer budget, then the later rollout gate refreshes separately.
The 26-hour recovery window uses the conservative backup start (`data_epoch`
and matching UTC in both private manifest and success), independently of job
completion. Historical records missing data time fail closed and require a
new completed backup/restore before rollout.
The conservative storage reserve includes twice the rate-times-timeout plus
staging/repack reserve without assumed dedup savings. If headroom is inadequate,
reduce measured work, wait for provider version cleanup or stop; never delete
the only completed backup first or silently authorize paid capacity.

Official interfaces checked 2026-11-06:
[authorization](https://www.backblaze.com/apidocs/b2-authorize-account),
[buckets](https://www.backblaze.com/apidocs/b2-list-buckets),
[versions](https://www.backblaze.com/apidocs/b2-list-file-versions),
[unfinished uploads](https://www.backblaze.com/apidocs/b2-list-unfinished-large-files),
[parts](https://www.backblaze.com/apidocs/b2-list-parts),
[lifecycle](https://www.backblaze.com/docs/cloud-storage-lifecycle-rules),
[caps](https://www.backblaze.com/docs/cloud-storage-data-caps-and-alerts).

## Install and operate the nightly schedule (later approved setup)

Build with `bash deploy/recovery-bundle.sh package --output
/tmp/birja-backup-test-<private-directory>/recovery.tar --include-units`.
Carry its independently recorded SHA256 and reviewed verifier off-server.
The exact mandatory inventory includes quota helper, both units, signed restic
provenance, image identity and SHA256SUMS. Verify with `bundle verify --archive
<archive> --sha <SHA256> --require-profile deploy-recovery-v2` before install;
then `bundle install` with the same exact arguments after host approval.
Do not execute archive scripts to verify themselves. Review the trusted
verifier against the recorded source before use.

The installer creates `/usr/local/sbin/birja-backup`, `birja-backup-status`,
`birja-restore-check`. The backup launcher invokes retained quota preflight
then locked backup; it works while the application checkout is v0.3.1 or
absent. It never depends on the deployment bundle. Prepare private state
`/var/lib/birja/backup`, protected JSON/credential files and local tool paths
before enabling. Install the verified unit files mode 0644 in
`/etc/systemd/system/`, run `systemd-analyze verify` against them, then
`systemctl daemon-reload` and `systemctl enable --now birja-backup.timer`.
These are later host actions, not actions performed by local tests.

Schedule: 03:00 UTC daily, up to 15 minutes randomized delay, persistent missed
trigger catch-up. `Type=oneshot` has no RemainAfterExit. Filesystem write access
is limited to backup config/state/lock; Docker socket and network access are
required. Docker still represents host authority; unit hardening is not an
isolation boundary against Docker. MemoryMax=768M/CPUQuota=200%, job timeout
65 minutes, private umask, low I/O priority; validate suitability on the host.

For verification use `systemctl list-timers --all birja-backup.timer` and
`systemctl show birja-backup.timer -p LastTriggerUSec -p NextElapseUSecRealtime`;
then `systemctl show birja-backup.service -p Result -p ExecMainStatus
-p ExecMainStartTimestamp` and `/usr/local/sbin/birja-backup-status`.
Preserve original failed Result/ExecMainStatus before any manual retry.
`systemctl start birja-backup.service` tests a manual run; it cannot count as
actual scheduled-trigger evidence. Match timer LastTrigger, service invocation
and remote completed snapshot for acceptance. Exit failure/missing/stale
status is an escalation to the owner the same day; do not reset failure or
claim an older success satisfies a failed latest attempt. Disable future
runs with `systemctl disable --now birja-backup.timer`; this does not cancel
an already-running service. Diagnose before deciding whether to stop that job.
No notification service or messages to others are configured.

Latest-only rotation is already owner-selected: upload a new exact snapshot,
verify its files/private manifest/structural integrity, then forget only
enumerated prior Birja IDs and prune with zero data repacking, under the shared
lock. Failures preserve the old point until new verification. Routine structural
checks are not full restore proof. For separately approved manual maintenance,
first inspect `restic forget --dry-run <exact-prior-IDs>` with the same protected
credential environment and exact repository; never wildcard or use an unscoped
retention rule. Only after exact-new verification, scope review and authority
run `forget <exact-prior-IDs>`, `prune --max-repack-size 0` and `check`, under
the operation lock. Do not run these maintenance commands in parallel with
backup/deploy/restore, and do not run them merely to make space for replacement.

## Independent recovery and secure rollback

Retrieve the encrypted exact snapshot ID with independent storage access and
the backup password from the owner's off-server password manager. Recover the
tested recovery artifact/verifier and its separately recorded SHA first, verify
the complete immutable inventory/provenance, install on an approved recovery
host, and recreate protected JSON/credentials from independent custody.
Do not paste configuration, rows, tokens, private manifests or content hashes
into chat/logs. The recovery password must not exist only on the failed VDS.

Run `/usr/local/sbin/birja-restore-check --snapshot <exact-64-hex-ID>
--approved-clone` for the fixed isolated `birja-restore-check` target. Consult
the actual guarded CLI if it rejects an option; do not add an arbitrary DB URL
or use `latest`. It downloads that exact snapshot, checks archive SHA and full
private canonical manifest, restores into isolated PostgreSQL 18 tmpfs with no
host ports, verifies all rows/money/schema/FKs/indexes/sequences privately, and
tears down the clone before publishing completed evidence. Historical auth
sessions stay inside the clone and are never served to users. Record only
sanitized counts/booleans/snapshot ID/timing; private evidence stays root-only.
The real-data clone must be explicitly approved; synthetic tests cannot grant
that authority. Re-provision DB app/migrator passwords, CA/server key material
and required grants/mounts using the reviewed retained role/TLS procedures;
an application DB dump alone does not recreate cluster roles or independent
credential custody. Never use a bootstrap superuser for app/scheduler runtime.

For current/old release rollback use `/usr/local/sbin/birja-deploy --rollback`
with exact fresh prechange recovery evidence. The retained orchestrator keeps
the role/TLS overlay and separate migrator even for actual v0.3.1. Never switch
back to the old release's unchecked deployment script or downgrade 0008.
If concurrent index migration 0008 stops with an invalid index, stop rollout,
preserve failure and completed backup, inspect the exact invalid concurrent
index through approved maintenance, and follow its reviewed recovery procedure
before retry. Do not automatically downgrade or drop arbitrary objects; a
schema-changing repair needs a reviewed migration and scoped approval.

### Protected selected volumes and initial secure startup (local correction)

The retained deployment now requires root-owned mode0600
`/etc/birja/datastore-bindings.json`, with trusted root-owned parents and no
symlinks. Its exact schema is `format: 1`, `project: "birja-prod"`, and
`volumes` containing exactly `pgdata` and `redisdata`. Each has `original` and
`candidate` records with exactly `name`, `created_at`, `driver`, `scope` from
approved measured Docker volume metadata. All four names must be distinct;
driver/scope are local, without driver options. Do not guess names, copy
documentation defaults into this file or replace/delete a measured volume.

The immutable retained `datastore-bindings.py` accepts only `--check-volumes`,
`--write-overlay` and `--check-running`, under the inherited held operation lock.
It creates no volumes and performs no copy/chown/reindex. Its fixed protected
`/var/lib/birja/ops/datastore-volumes.json` maps only those logical volumes to
existing external candidates. Every retained create/recreate/rollback uses
that overlay. Missing candidates fail instead of silently creating empty
databases. Existing overlay forgery or a changed binding stops for review.
Data probes bind-mount the inspected existing local volume directory read-only;
they do not use an implicitly creating named-volume mount or `-v`.

The new `/usr/local/sbin/birja-deploy --start-selected-datastores` mode is for
separately approved first-start maintenance, not normal app deploy. It checks
real candidate data and provisioned TLS/HBA BEFORE starting only PG/Redis,
then verifies the exact sole service/mounted identities and actual revision.
It starts no app/scheduler and runs no role/migration SQL. Provision TLS with
the reviewed retained provisioner's existing custody/lock gates before use;
never introduce a plaintext bootstrap or bypass collation maintenance.

Required order under one continuously held operation lock: stop all app writers
but retain old datastores; prepare reviewed ops source, final protected prod /
role / TLS / binding material and recovery_files; verify old source service /
original mounts read-only; use the SAME installed backup and exact isolated
restore AFTER those preparations. Keep backup release bound to the actual old
live deploy-log SHA, not the new checkout. Only then stop datastores, copy and
convert approved candidates, and start them without changing bound material.
The backup's fixed project/service exec does not create or select a volume.
Production accepts no source_compose override; that option is synthetic only.
Use existing recovery_files for the canonical root0400 retained MANIFEST,
private binding and approved private custody/configuration files. Live server
key0640 and CA certificate0644 cannot be listed directly as private_file and
are not intrinsically hash-bound; the existing TLS check validates the actual
pair/CA/hostname before startup. Confirm custody/coverage during preflight.

The first-start admission uses the protected completed restore's revision for
the exact snapshot/source as input to the unchanged strict recovery gate. That
gate still authenticates remote/profile/source/config/tool binding and data
freshness, including latest failed/missing attempts. After startup the actual
candidate revision MUST equal the admitted revision before further operations.
Normal deploy/rollback still uses the actual running revision. This limited
stopped-source admission is not a waiver or a full application deployment gate.

Then perform approved collation/index maintenance before guarded role apply,
regenerate any now-invalidated recovery proof, and use the normal retained
deploy with its separate migrator. After successful deployment only, synchronize
backup release to the actual deployed SHA and prove fresh recovery again with
the unchanged independent archive. A material change after proof fails closed.
These interfaces passed independent source review and a real isolated retained
cutover/recreate/old-app rollback proof with the same recovery archive. See
06-12-LOCAL-FIX-EVIDENCE for exact source and test limits. Production identities,
capacity, custody and maintenance approval still require separate preflight.

### PostgreSQL and Redis clone compatibility

The current source pins PostgreSQL18.7 with glibc2.44 and postgres UID/GID70;
the deployed/recovery release may retain its separately approved18.6 pin.
Changing this source pin does not upgrade a running service or installed archive.
The backup guard permits only reviewed18.6/18.7 dump clients so a protected
pre-upgrade backup can run before the old source is stopped; restore stays pinned18.7;
the old Debian image used glibc2.41 and UID/GID999. PGDATA is explicitly
`/var/lib/postgresql/18/docker`, with the volume still mounted at
`/var/lib/postgresql`. A matching major version does not establish physical
data compatibility. Server TLS keys remain root-owned mode0640 with group70;
the server directory is mode0750, and applications receive only the CA.

The guarded role helper and retained deployment preflight fail closed on
unknown/mismatching database or used explicit collation versions, query
failure, and invalid public indexes. They only read catalogs. They never
change ownership, rebuild indexes, or refresh version records automatically.
All reviewed PostgreSQL consumers set `user: "70:70"`, so the image's root
entrypoint cannot silently convert a UID999 volume before the preflight.
An unconverted old data directory must fail closed.
Old application releases retain the reviewed current Python/Node build
instructions and secure PostgreSQL/Redis orchestration; their archived
application dependency files remain unchanged. Application rollback keeps
the new database engine and must not reattach rewritten data to old libc.

Production maintenance needs a separately approved outage and procedure:

1. Verify a fresh encrypted recovery point and independent password/key
   custody. Stop all writers. Preserve an untouched original volume and its
   old pinned engine; work only on an explicitly selected clone, or restore
   a logical dump into a fresh candidate cluster.
2. On that clone only, verify the fixed PG18 path and convert its data owner
   to70. Check required extensions, client tools, locales and recorded versus
   actual collation versions. Never recursively chown the production volume.
3. Rebuild every affected index with reviewed `REINDEX` maintenance **before**
   `ALTER COLLATION ... REFRESH VERSION` or `ALTER DATABASE ... REFRESH
   COLLATION VERSION`. Refreshing a catalog version alone leaves stale indexes.
   These catalog operations do not replace an Alembic schema migration.
4. Verify indexed locale-sensitive lookups against sequential results, all
   index validity flags, exact row/session/money invariants, constraints and
   generated identities; rerun the guarded role/TLS/deploy preflights. Resume
   writers only after the approved verification passes.
5. To abort the engine change, restore/use the untouched original with its
   original Debian image, UID and collation state, then verify the same data.
   Never claim that old libc can safely reuse the converted/reindexed clone.

`test-db-operations.sh --image-transition` rehearses this on the fixed internal
`birja-image-transition-test` project with synthetic named original/clone
volumes, no published ports, and finally cleanup. It is local evidence only,
not production ownership/reindex or rollout authority.

Redis also changes from the Debian UID999 image to UID65532. Preserve
password authentication, `noeviction`, AOF and the internal-only network.
An existing persisted AOF volume requires a separately approved stopped-writer
clone/ownership transition to65532, verified AOF reload, TTLs and authenticated
client checks before reuse. Do not automatically chown a live volume or discard
OTP/rate-limit state as a cache workaround. The same synthetic transition
runner verifies old AOF bytes remain untouched, cloned AOF reloads as65532,
unauthenticated requests fail, a restart preserves the TTL-bearing test key,
and the untouched original remains usable by its original Debian engine.

For this specific interrupted 0008, have the approved migrator inspect
`pg_index.indisvalid`, `pg_index.indisready`, `pg_get_indexdef(indexrelid)` and
the current `alembic_version` for
`to_regclass('public.ix_trades_user_created_id')`. The expected index is
nonunique on `public.trades (user_id, created_at, id)` and the source revision
is 0007 until 0008 completes. If and only if that exact invalid partial index
is confirmed, retain the private inspection and request scoped maintenance
authority for standalone `DROP INDEX CONCURRENTLY public.ix_trades_user_created_id`.
Run it outside a transaction with the migrator, then retry the unchanged
reviewed `alembic upgrade head` through the retained migration path. Verify
revision 0008 and both index flags true before starting candidate services.
A valid index, different definition/revision, missing ownership, or unrelated
object stops this recipe for review; never use CASCADE, automatic downgrade,
an app superuser, or a wildcard drop.

Certificate dates above are recorded history, not fresh expiry evidence.
Owner checks actual origin/DB certificate expiry daily alongside backup status,
renews before the recorded deadline, and repeats trusted TLS verification.
Origin renewal stays the manual DNS procedure above (no Cloudflare token).
DB renewal uses the retained provision helper and documented least-privilege
mount/restart sequence only after approval; replace CA/recovery custody and
perform new recovery evidence when identities/configuration change.

## Trading (release 0.3)

What changes in prod:

- Two migrations run on backend start through the normal deploy: 0006 (tables `holdings` and `trades`) and 0007 (`ck_accounts_cash_cents`, a CHECK that cash has at most two decimals; it refuses to apply if any account already has sub-cent cash).
- No new services, ports or env vars. Trade settings use the code defaults (spread 0.25%, fee 0.25%, minimum fee $0.01, minimum order $1.00; D-01/D-04/D-06) and can be overridden only through prod.env if ever needed.

Before deploying, run the read-only compliance count. It must print 0:

```bash
docker exec "$(docker ps -q --filter label=com.docker.compose.project=birja-prod --filter label=com.docker.compose.service=postgres)" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c "select count(*) from accounts where cash <> round(cash, 2)"'
```

Rollback: `deploy.sh --rollback` to 0.2.x leaves the new tables and the CHECK in place (migrations are not undone, see Rollback). 0.2.x code never writes cash, so it runs unchanged. Trades made on 0.3 stay in the database.

Checks: `smoke-prod.sh` (both modes) now asserts the trade endpoints refuse signed-out callers: `GET /api/v1/holdings/BTC` is 401 and `POST /api/v1/trades/quote` is 401 or 403. A 404 there means the release is not deployed. To see activity without PII, count only (same `docker exec` as above):

```bash
psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c "select count(*), max(created_at) from trades"
```

Never print emails or balances per user.

## History index (migration 0008)

0008 adds only `public.ix_trades_user_created_id`, a non-unique B-tree on
`trades (user_id, created_at, id)`, for the existing user-scoped history seek.
Upgrade and downgrade use `CONCURRENTLY` outside transactions; Alembic uses
one transaction per migration online and offline. Earlier revisions can
therefore remain committed if a later revision fails. No data is rewritten.
Normal application rollback leaves the index in place; an explicitly approved
schema downgrade to 0007 removes only this index and preserves fills.

A failed concurrent build can leave an invalid named index even while the
Alembic revision remains 0007. Before retrying, inspect revision state and
only the named index, using the deployment's approved database connection:

```sql
SELECT version_num FROM alembic_version;
SELECT i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid)
FROM pg_index i
WHERE i.indexrelid = to_regclass('public.ix_trades_user_created_id');
```

The successful definition must be exactly a non-unique B-tree on
`public.trades (user_id, created_at, id)`, with both flags true. If the named
index exists but is invalid, first establish that no build is still running
(inspect `pg_stat_progress_create_index`), review the failure and definition,
and obtain approval for recovery. Only the failed new index may be removed:

```sql
DROP INDEX CONCURRENTLY public.ix_trades_user_created_id;
```

Run that statement outside a transaction, then rerun the normal Alembic
upgrade to head and inspect both validity flags and the definition again.
If the index is valid but revision state is behind, or its definition differs,
stop for review before modifying it. Never silently stamp head, use
`IF NOT EXISTS` to hide an invalid/mismatched index, drop another index, or
rewrite trades to recover. These instructions authorize no production action.

## Undo (every host change in phase 02.1)

- DNS record: delete the birja record in the Cloudflare dashboard (DNS, Records).
- nginx site: `rm /etc/nginx/sites-enabled/birja.nist.one /etc/nginx/sites-available/birja.nist.one /etc/nginx/snippets/birja-*.conf /etc/nginx/conf.d/birja-zones.conf /etc/nginx/conf.d/birja-default-tls.conf && nginx -t && systemctl reload nginx`. `systemctl disable --now nginx` also stops serving nist.one, which was brought online by this phase.
- Certificate: `rm -r /etc/nginx/certs/nist.one`.
- Prod env: `rm -r /etc/birja` (only while the stack is down; the Postgres volume keeps the old password).
- Checkout, releases and history: `rm -rf /srv/birja /var/www/birja /var/lib/birja`.
- Prod stack: `docker compose -p birja-prod down` keeps the data; `down -v` destroys it.
- TXT challenge records: delete the `_acme-challenge` records in the dashboard after issuance.

## Stock discovery successor (local Phase7; not deployed)

Stock execution remains disabled through Phase8. `STOCK_DATA_ENABLED=false`
is the default. Crypto remains independently available. Selecting Alpaca IEX,
having an API key, or passing synthetic tests establishes no provider permission.
Keep stock collection/display disabled until product-specific access, audience,
account/server/feed scope, collection/display/derived/retention rights, attribution,
quota and expiry evidence have been reviewed and explicitly admitted. Never use
the scheduler or app role to import evidence. Follow the protected migrator-only
packet in `deploy/STOCK-DATA-ADMISSION.md`;
review its actual path and procedure before any separately approved operation.

Revocation/expiry must fail closed immediately on the next current decision;
old cached values cannot renew rights. Import/revoke evidence only through the
migrator under a separately approved maintenance procedure, increment generation,
and verify current API/browser refusal after the change. Do not log evidence,
credentials, terms documents or raw provider payloads. Collection remains bounded
by the verified quota; no retry or UI action can bypass denied permission.

Calendar authority belongs only to `stock_data_admissions`: current official
XNYS/XNAS sources/version, bounded45-day-past/90-day-future coverage, dated review
with at most24-hour validity, and verified closure/shortened-session overrides.
Renew review from official evidence before expiry and replace generation when
authority changes. Scheduler-written `stock_sessions` contain derived bounds and
the matching generation only; refreshing them never renews review. Missing,
expired, mismatched or unsupported evidence means session unavailable. A market
being open does not establish halt/action clearance or enable a stock fill.

Successor schema0009/0010 preserves physical coin IDs and original financial rows.
The reviewed successor recovery tools dispatch manifest/schema SQL by actual
revision; legacy0007/0008 retained archives remain byte-compatible but cannot
validate or restore the successor schema. Preserve those immutable archives.
Package/review/install a separately approved successor archive and prove exact
encrypted restore, identity advancement and restricted verified-TLS role parity
before any approved successor production migration. Never repair admission during
restore or silently run bootstrap grants after an upgrade. Local synthetic
`test-db-operations.sh --roles` and `--all` exercise both populated0008 migration
without grant repair and fresh bootstrap, including real persisted calendar
evaluation through restricted TLS roles. They authorize no live operation.

Production tooling installation, custody refresh, data activation and application
rollout each require the corresponding reviewed scope and approval. Phase7 local
proofs and provider acceptance do not deploy a release, modify a timer or touch
production data. See `07-LOCAL-PROOF.md` for exact local source/lock/image evidence
and `07-ACTIVATION.md` for remaining rights/access and owner UI gates.

## Multiple strategy portfolios: local recovery qualification (Phase15)

This section records the locally tested successor contract, not a production
rollout or provider activation. Current schema0023 retains active and frozen
portfolio identities, original funding baselines, financial lineage and retry
identities. Restoring it does not create a deleted-portfolio trash/restore UI.
Closed strategies remain unavailable and receive no later financial effects.

The supported runner has finite `--phase {14,15}` selection (default14):

| Selection | Output and meaning |
|---|---|
| `--suite recovery` | Complete seven-stage graph; only a successful complete graph can emit `same_archive_final_ci=true`. Required CI remains a merge gate. |
| `--phase 15 --suite recovery-current` | `/tmp/birja-phase15-proof/recovery.tar.gz`; current0023 cold restore and original-request retries only. Always `whole7=false`/`same_archive_final_ci=false`. |
| `--status` / `--resume` with the original receipt directory | Inspect that recorded run read-only. Never launch, retry, repackage or rewrite old receipts. |

Inspect the completed Phase15 proof safely:

```bash
python3 deploy/tests/run-portfolio-validation.py --phase 15 --suite recovery-current --dry-run
python3 deploy/tests/run-portfolio-campaign.py --status --receipt-dir /tmp/birja-phase15-campaign-recovery-current-r5
```

A new authorized attempt uses the same launcher with `--phase 15 --suite
recovery-current --receipt-dir /tmp/birja-phase15-campaign-<new-id>`. Both its
exclusive receipt and canonical output must be absent before launch. Use a
fresh isolated CI/test host for an unchanged repeat; never remove a completed
proof to make preflight pass. Full-graph CI uses the default full `recovery`
selection on an isolated host, not the current-only result as a substitute.
Only one owned database-bearing lane may run at a time. Use synthetic test
configuration, never the production `.env`, database, backup repository or keys.

### Tested source/schema support matrix

| Family | Tested scope / evidence |
|---|---|
| Current0023 | Phase15 source `6d7ee7f`: authenticated installed consumer, encrypted cold restore after source destruction, independent31-table/24-tail oracle, original creation/fill/paid-dividend replay and three closed-target refusals; R5 exit0 in135.998s. |
| Qualified0020 | Genuine complete source `9527e35`, not a current-source overlay; Phase14 fixed0020 cold result `00.log`, SHA256 `8227628067c8bcafc7b5e7b1f8a2f63e2435159259d60c9c85949b63e9cf5ad8`. |
| Qualified0017 | Genuine complete source `4b4320b`; retained cold/TLS evidence in Phase14's preserved retained-roundtrip receipt and recovery proof. |
| Retained0007–0014 | Existing revision-specific retained round trips, exact financial data/sequence and refusal evidence; Phase14 retained-roundtrip history and earlier qualified archives remain preserved. No current source is substituted. |
| Actual0014/0020→0023 upgrade | Inherited real TLS upgrade/parity checks, including original cash123.45 and baseline8765 preservation, in Phase14 component `03.log` SHA256 `65b6e4a33f7e6fd2aa4824a3e74be062ce8d98b606ffb27f1c3a0b663edc887c`. |
| Fresh/current restricted authority | Actual current cold authority matches inherited cold/upgraded/fresh/rollback catalogue/object/default ACL triples. Phase15 replay uses an owned test login attenuated with `SET ROLE`; it is not a new direct runtime-login TLS test. |
| Supported selected rollback/refusal | Phase14 component `05.log`, SHA256 `a4c07f175c55ee7433e5321a1f7144ac6f3c46f3e9fee67b8221783ff836f6bf`: selected target, compatible retained tool/source and refusal of lost/incompatible evidence. No unrestricted downgrade contract. |

The component logs above are under
`/tmp/birja-phase14-campaign-recovery-components-plan18-r1/`; scope and unchanged
input comparisons are in `.planning/phases/15-verify-exact-portfolio-recovery-and-acceptance/15-EVIDENCE-REUSE.md`.
An incompatible old application/schema, wrong source package, missing lifecycle
evidence, changed archive, or authority mismatch must refuse before use. Never
merge strategies, reassign funds, discard financial rows, repair grants during
restore, or repin historical source to get past that refusal. Preserve the
failed receipt, verify owned cleanup, diagnose the specific mismatch, and use a
new exclusive attempt only after an authorized correction invalidates the old
inputs. Status/resume is not a retry mechanism.

### Proof identity, custody and operational boundary

The current synthetic archive SHA256 is
`bbbec1af156b594f5093ecef8badf918f8b0a7e039dfdb3e486fb8b58823f47a`,
bound to source `6d7ee7f` and runtime image
`sha256:dacbd2c31e69610d179638999281bd91b5d3d1d0ad897473371ab1eda0f961b7`.
All five exact image scans pass HIGH0/CRITICAL0. Phase15 R1–R4 failures remain
failed; their archives/receipts and prior Phase12/13/14 proofs remain intact.
Final owned processes, containers, networks and volumes are empty. Exact
bindings, hashes, assertion results and limitations are in `15-RECOVERY-PROOF.md`
and the private `/tmp/birja-phase15-plan03/final-integrity.json` record.

For separately approved real recovery, retain the exact authenticated tooling
archive/source/image bindings plus encryption password, storage credentials,
production configuration, database-role credentials and CA/certificate recovery
material in the already agreed off-server custody. Verify access before an
approved operation; do not put secrets in this runbook or repository. Existing
nightly B2 quota, capacity/headroom, retention, custody and checking policies
above are unchanged. This phase performs no real backup upload or restore.

Local successor qualification does not establish a direct production0008→0023
rollout, a fresh whole-security/browser/seven-stage run, or hosted CI success.
Production installation/custody/migration/rollout and publishing/merging still
need their separate scope and approvals; full required CI must pass before merge.
Phase7's deferred live-data obligations and stock activation gates remain separate.

## Out of scope here

Backups (Phase 6), CI auto-deploy (deferred in D-02) and monitoring.
# Bond release cutover (0031)

Use the protected initial `0031` lane once the exact main source has passed
the hosted successor recovery job. Use a separate root-owned mode `0700`
full checkout at the exact released commit, with its matching `origin/main`
and clean working tree. The approved production request, reviewed inputs and
CI receipt directory are described in [Bond inputs](BOND-INPUTS.md#first-production-admission).
The serving checkout at `/srv/birja` stays sparse.

Run the free preflight from the protected checkout before scheduling downtime.
It checks the predecessor v10 package and `0029` authority, running datastores
and TLS roles, the selected empty targets and both reviewed packets on the
host-built runtime. Production configuration and financial rows stay private.

```bash
python3 deploy/bond-release-stage.py --bond-preflight --tested-source "$BIRJA_RELEASE_SHA"
```

With production rollout authorization, run the single maintenance command
from that same checkout. The command keeps one operation lock through every
handoff. The timer, release wrappers and inventory are prepared through the
existing recovery procedure.

```bash
bash deploy/deploy-entrypoint.sh --bond-cutover \
  --approved-operation bond-0031-cutover --tested-source "$BIRJA_RELEASE_SHA"
```

The supervisor stages exact retained deploy tooling and the v11 recovery
package alongside v10. It checks the original routes, host-built runtime
images, private stock/dividend and daily-capture configuration and hashed
frontend build. It fences both writers, takes a fresh encrypted `0029`
backup with the active v10 tools and verifies that snapshot in the approved
isolated restore clone. It checks the original canonical state and sequence
positions against the verified snapshot before stopping PostgreSQL and Redis.
The cold copy reads the measured originals through read-only mounts, uses
existing empty local targets and compares content and ownership for both data
directories. The candidate starts with the same PostgreSQL state and Redis
persistence. Role, TLS and collation checks precede candidate-only migration
to `0030` and `0031`.

The candidate admits both reviewed packets using the restricted migrator.
The app and scheduler independently check schema, inputs, current eligibility
and permissions before the supervisor writes the private durable
`writes_may_have_started` marker and starts either writer. The supervisor
checks the selected live volumes, same runtime image and real scheduler
cycle, updates the backup source and replaces the superseded retained
`MANIFEST.json` reference. It then activates v11 using the same operation lock.

If the run fails before that marker, inspect `/var/lib/birja/ops/bond-cutover/maintenance.json`
privately. The persisted fence intent lets the supervisor reopen the old `0029`
writers after a partial stop or failed backup when the original datastores are
intact. Once routing or copying has started, it reconciles the actual mounts
and rechecks the verified original state before reopening. A new copy
requires a fresh handoff and approved empty candidates.
Once the verified original is serving again, retain the stopped attempt's
private receipt with the recovery evidence. Prepare the new request and empty
pair before starting a fresh attempt with no active maintenance receipt.
After the marker, re-run the exact protected command with the same checkout,
request and retained artifacts to finish the selected `0031` activation.
The source handoff records its intent before removing the sparse checkout's
managed launcher. A retry verifies the checkout and restores that launcher
when the interrupted handoff left it absent.
This restart can finish and activate v11 after bond inputs expire. The
maintenance verifier reports runtime readiness, the matched rollout admission,
and current trading readiness separately. For the rollout proof it matches
the qualified issue, quote, contract, and expiry while keeping each reading's
own session state and checked time. It exits unsuccessfully if the rollout
admission could not be verified or either issue is currently held.
`--bond-status` reports current admission for both issues after normal input
renewal and exits unsuccessfully while either issue is held. Use the independent
restore clone for backup verification.

```bash
python3 /var/lib/birja/ops/current/deploy/bond-release-stage.py \
  --verify-maintenance-receipt /var/lib/birja/ops/bond-cutover/maintenance.json
bash /var/lib/birja/ops/current/deploy/smoke-prod.sh
bash /var/lib/birja/ops/current/deploy/smoke-prod.sh --public
/usr/local/sbin/birja-deploy --bond-status
/usr/local/sbin/birja-backup
/usr/local/sbin/birja-backup-status
/usr/local/sbin/birja-restore-check --snapshot "$BIRJA_POSTROLLOUT_SNAPSHOT_ID" --approved-clone
```

## Application updates on a serving `0031` database

Use the protected runtime-update lane when the initial cutover is complete
and the selected release keeps schema `0031` and the existing datastore
identities. Prepare the exact clean main checkout and its authenticated v11
archive and hosted CI evidence in `/etc/birja/bond-inputs/runtime-ci`. The
protected request binds the current release and the approved next release
to that evidence. Record the current backup configuration digest in
`previous_backup_config_sha256` and the matching verified restore snapshot
ID in `preflight_snapshot_id`. The recovery gate checks both against the
serving release before fencing its writers. Use the same production
operation lock and confirmed clone scope for the encrypted before-and-after
recovery checks.

PostgreSQL and Redis keep their running containers. The guard checks
PostgreSQL's read-only policy mount against the retained initial cutover
release and verifies the selected datastore identities again after updating
the application and scheduler.

```bash
bash deploy/deploy-entrypoint.sh --bond-runtime-update \
  --approved-operation bond-0031-runtime-update --tested-source "$BIRJA_RELEASE_SHA"
```

The operator verifies the active application, retained tooling, PostgreSQL
schema and existing volume bindings before it stages the successor. The
initial cutover record is retained as historical evidence. The latest
completed runtime-update receipt becomes the serving status binding once
the successor's encrypted restore passes. For an interrupted step, inspect
the protected runtime-update receipt and resume the same approved operation
with the same checkout and artifacts.

## Bond source review and live acceptance

At the existing daily backup review, observe the actual `birja-backup.timer`
trigger after 03:00 UTC and check the matching service invocation and backup
status. Use the owner as the recipient in the operator review record. On New
York trading days finish the review by 08:30 local time. Record the observed
trigger, check time, service invocation, exact serving source, owner and
result, next eligible opening and earliest exclusive source, agreement or
calendar deadline. Set the response deadline to the earlier of that opening
and that expiry. Use the bounded official-source collection, independent
packet review and restricted publisher in [Bond inputs](BOND-INPUTS.md). Review
daily CMT at its reviewed publication slot and monthly HQM at its reviewed
month-end publication slot. If suitable evidence is unavailable at the
deadline, record the affected issue's held or unavailable result and the next
eligible review. The ordinary running status reports the exact observed
reason. An empty legitimate payment queue still permits scheduler readiness.

The live evidence file is root-owned mode `0600` in `/etc/birja/bond-inputs`.
It contains `format: 1`, `scope: production-bond-0031`, `hostname`, `source`,
`archive_sha256`, `portfolio_id`, `user_id`, `fills`, `replay`, `recovery` and
`daily_review`. See `validate_live_pass` in the retained helper for the exact
receipt fields. Save four normal confirmation receipts in execution order,
one buy and one matching sell for each issue, with the original accepted
preview times, exact Decimal cash, face and basis data, linked signed-in
History and input-version evidence. Record the matching original IDs and
equal before/after hashes for the replay. Use the fresh post-action `0031`
snapshot and independently verified isolated restore when setting `recovery`.
Verify the receipt while its associated timer and recovery evidence is
current. The verifier checks the actual ledger and prints only scope, source,
count and receipt digest.

```bash
python3 /var/lib/birja/ops/current/deploy/bond-release-stage.py \
  --verify-live-receipt /etc/birja/bond-inputs/live-receipt.json
```

## Selected metals release

Use the protected full checkout of the tested main commit for this operation.
Keep the sparse serving checkout separate. Put the authenticated Phase 35
workflow output and v12 tooling archive under `/etc/birja/metal-inputs/ci`.
Use the same archive digest for preflight, staging and activation. Keep the
v11 release and encrypted `0031` predecessor restore evidence available.

The operator creates a root-owned mode `0600` `cutover.json` in
`/etc/birja/metal-inputs`. Use `format` 1 and these measured fields.

- `approved_host`, `release`, `hosted_run_id`, `archive_sha256` and
  `receipt_sha256` identify the target and the authenticated GitHub main run.
- `previous_release`, `previous_revision`, `previous_collection_enabled`,
  `previous_ops_sha256` and `previous_archive_sha256` bind the live
  predecessor. The retained v12 transition supports a v11 `0031` predecessor
  with collection disabled. The `0032` upgrade fixture does not authorize a
  production transition without a compatible predecessor recovery profile.
- `prod_env_sha256` binds protected Compose input. Set the approved scheduler
  flag `METAL_COLLECTION_ENABLED=true` in that input and retain the other
  application and scheduler settings. Verify its digest privately.
- `review_sha256`, `review_revision` and `review_digest` bind mode `0600`
  `review.json` in the same directory. The first digest binds its bytes. The
  second binds the normalized database review produced by the candidate
  `MetalReviewInput` and `_review_values` authority. Match the exact reviewed
  WorldSpotRate product, all three symbols and an unexpired reviewed interval.
- `maintenance_start` and `maintenance_end` are UTC times. Use a single
  00:15–04:00 collection interval for the scheduled-slot path, or a manual
  initial launch window from 04:00 through the end of that UTC day. Account
  for the approved backup, restore, copy, migration and cutover time.
  The manual launch requires an empty metal ledger and no existing host
  claim for that UTC day. It spends one host claim before requesting data.
- `volumes` names `pgdata` and `redisdata` pairs. Each pair has `original`
  and `candidate` objects containing `name`, `created_at`, `driver` and
  `scope`. Use four distinct inspected local volumes. The candidate pair
  must be empty and have room for the original data.

Run the preparation check while the predecessor still serves. It checks
release provenance, available capacity, restricted TLS roles, recovery and
the proposed Compose configuration. Provider requests occur only after
fencing writers and verifying the frozen predecessor snapshot.

```bash
python3 deploy/metal-release-stage.py --metal-preflight --tested-source "$release_sha"
bash deploy/deploy-entrypoint.sh --metal-cutover \
  --approved-operation metal-0033-cutover --tested-source "$release_sha"
```

Start the second command only for the approved maintenance scope. It runs the
usual predecessor backup and isolated restore, copies the canonical frozen
volumes, then migrates the copy in the separate `birja-prod-metal-candidate`
project. It persists one source/day/slot claim under
`/var/lib/birja/ops/metal-cutover/collection.json` before the scoped collector
requests a price. The manual initial launch fetches and commits all three
marks for the immediately preceding UTC day in one transaction. Its receipt
uses the recorded host claim and the real observation timestamps. Scheduled
collection uses its usual database slots beginning the next day. All three
executable marks must match the admitted review before serving routes and
writers move. Read the report again on the selected volumes before opening
the writers.

The private maintenance receipt is
`/var/lib/birja/ops/metal-cutover/<request-sha256>/maintenance.json`.
The controller reserves the final four minutes of the maintenance window
for pre-marker recovery of the verified predecessor. Both paths use the
same approved end time. Keep stopped candidate volumes and spent request records
intact. A subsequent operation needs a newly measured copy and authorized
window. Resume an interrupted pre-marker recovery on the same request. After
the window closes this continuation only reopens the verified predecessor
under a four-minute recovery deadline and reports an incomplete cutover.
After the writer boundary
use the exact receipt and candidate ledger for checked resumption. A stale
quote holds further execution under the ordinary app rule. Switch the backup
inventory to the current v12 package once the selected runtime is verified.

Use `/usr/local/sbin/birja-deploy --metal-status` for the serving source,
collector and quote readiness, and the retained stage to verify the private
maintenance receipt. To verify the serving trades, provide a root-owned mode
`0600` evidence file under the protected input directory. Populate `format` 1,
`release`, `archive_sha256`, `maintenance_sha256`, `hosted_run_id` and
`hosted_receipt_sha256` from the exact rollout. `user_id` and `portfolio_id`
are the approved original positive IDs as strings. Each `before` and `after`
state contains exact `cash`, `quantities` keyed by XAU, XAG and XPT, and
`trade_count`. `fills` contains six ordered entries. Each entry contains the
original `receipt`, the normally recovered `replay` receipt and the matching
signed-in `history` item. Do not retain tokens or credentials in the evidence.

At the `fills` stage set `later_collection` and `snapshot_id` to null. The
`complete` stage includes the actual later successful collector event with
`utc_day`, `slot`, `review_revision`, `finished_at` and each symbol's
`results` from the serving status. Record an encrypted `0033` `snapshot_id`
taken after that event and the six fills, then run `birja-restore-check` on
that exact snapshot using the approved isolated clone. The verifier compares
the serving ledger and private receipts against the retained recovery proof.

```bash
python3 /var/lib/birja/ops/current/deploy/metal-release-stage.py \
  --verify-maintenance-receipt "$maintenance_file"
python3 /var/lib/birja/ops/current/deploy/metal-release-stage.py \
  --verify-serving-receipt "$evidence_file" --stage complete
```
