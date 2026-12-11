# Phase 31 Plan 08 production evidence

## Authorization and exact release

On December 8 the owner directed the assistant to start after the plan
31-08 approval request. The scope was the guarded rollout on DE189274,
`/srv/birja`, Compose project `birja-prod`, for GitHub release `v0.12.0` and
commit `13282395af9888544911f512c0e032499e08accc`. The approved operation
includes a fresh predecessor backup and isolated restore, copying into two
empty candidates, migration to `0031` under one lock, and verification of a
fresh successor backup and independent restore. [Exact hosted proof](31-RELEASE.md)

| Evidence | Value |
| --- | --- |
| Main CI | Run `48038011344`, artifact `16158678350` |
| Archive SHA-256 | `5561317b50fd3eb63c63f48302aaeb165ac842a7299d8dc8d4658fc75b7a6b8f` |
| Receipt SHA-256 | `d8d992dcc70765ab5d73227a54622257e122a372b766c34f81c4dced05eb77f6` |
| Exact serving predecessor | `c558d7d4deb2e13d005013033c6ae74d3ddffe4e`, schema `0029` |
| Retained v10 archive | `b68723c0b073774539032f514f6638158e147b359ab01bcf352f59f9f177f1e9` |
| Predecessor ops manifest | `3e87f439bde639b47ac0c182e418ba76e24a262a16e9fccad3885670dba0a062` |
| Original posture SHA-256 | `89874d85f9f27f02f7062f3418ea32411e2e8997c32723c6cb88d3aaf823b9a3` |
| Exact cutover request SHA-256 | `4c8ca5a55ad554b6211acb63929091123aaa611587a2d92c6ba393f5c534f012` |

## Host and source preflight

The nightly copy completed at 03:01:19 UTC. The expected sparse launcher
was verified, and the original PostgreSQL and Redis images matched the
exact CI identities. PostgreSQL and Redis source volumes measured
215,298,282 and 20,696,442 bytes respectively. Their separately created
local candidates `birja-prod-v0120-pgdata` and `birja-prod-v0120-redisdata`
were empty and unattached. The last observed B2 storage headroom after
reserves was 8,655,090,411 bytes. The cutover refreshes quota evidence
under the operation lock before copying. Stock dividend posting is active.
The real app, scheduler and migrator role probes passed verified TLS on
`0029` using the host-built target release.

The active v10 directory contained one unmanifested generated Python file,
`deploy/__pycache__/backup-quota.cpython-312.pyc`. Every inventoried file
matched its SHA-256. A disposable reproduction of the legacy `python -I`
import generated the same cache path. The import succeeded with the empty
cache directory temporarily immutable and no cache was generated. After
independent review, under the operation lock the single identified cache
was moved to private quarantine and its empty directory protected against
regeneration during the cutover. The unchanged exact v10 verifier passed.
The temporary guard is cleared only after verifying the final active route.

The protected checkout and `/etc/birja/bond-inputs/ci` verified the exact
main archive again. The checked authorized source campaign returned four
successful official responses. The dated Treasury CMT and Treasury HQM
November month-end observations matched their official inputs. Both issues'
contract schedules passed without a hold. The CMT and HQM trader inputs
and contract packets passed joint admission with a next opening at
14:30 UTC on December 8. The exclusive input expiry is December 9 at
23:00 UTC for Treasury and December 16 at 23:00 UTC for corporate.
[Treasury CMT feed](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) ·
[Treasury HQM publication](https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve/)

The actual host `--bond-preflight` passed at 13:45:57 UTC, including v10
integrity, verified current roles, the proposed volume pair, the reviewed
packets and the exact hosted release proof. The active database and
configuration remained on the original route through preflight. A temporary
identical GitHub download was removed after rechecking the protected copy,
leaving 1,851,277,312 free bytes before maintenance.

## Production migration and serving verification

The single-lock supervisor completed successfully on December 8. It fenced
production writers, confirmed the fresh encrypted `0029` snapshot and its
independent restore, verified both frozen volume copies, migrated through
`0030` to `0031`, and published both reviewed bond inputs before admitting
writers. The active v11 recovery archive matches main run `48038011344`.
The original PostgreSQL and Redis volumes and the exact v10 recovery
archive were retained. After the new restore passed, the temporary cache
flag was removed under the operation lock. Both archives passed exact
integrity verification again.

| Evidence | Verified result |
| --- | --- |
| Fresh predecessor snapshot, 13:48:16 UTC | `7ae0716c606344a7613963c9516b1acb95449b7c2a78a70e2272c612f28ea26c` |
| Original restored canonical state | `8baa4c3c3ae16c2039a99c6f2af44f532e27e1d029080b5426abb5c946c556b1` |
| Guarded maintenance receipt SHA-256 | `b40c97be768bb4663e9f228205fc3cc8d8911957bc182d002166b836986bed58` |
| Serving schema and runtime image | `0031`, `sha256:83379bd23effdcbe1f3184a625beae1d27d8bb6551688f25a38cde3a4106befd` |
| Running bond scheduler | Serving cycle completed at 13:52:52 UTC. Queue empty and daily portfolio capture enabled. |
| Stock dividends | Posting enabled and reported ready on `0031`, with the December 6 New York launch date preserved. |
| Bond admission at 13:53:46 UTC | Both issues admitted. The regular session had yet to open at 14:30 UTC. |
| Fresh successor snapshot, 13:54:53 UTC | `f9f483126059301dc2541cf0be3e7d0fb4801d5988627e39b2d265bbe399c877` |
| Independent successor restoration and recovery gate | Completed by 13:58 UTC. Canonical equality, ledger invariants, datastore identities and the exact release, revision and archive binding all passed. |

## Smoke results and follow-up

All nine public smoke checks passed. The retained origin script reported
38 of 41 checks passing. These three conditions were reviewed against the
actual running host and release.

- The backend TLS check uses scheduler-only configuration. Read-only
  PostgreSQL sessions using the correct settings for each service verified
  TLS, schema `0031`, restricted roles and no ownership of public relations.
- The origin rate-limit check calls the retired v1 verification route. One
  normal refused v2 verification request from the origin loopback for a
  confirmed unlisted example address returned `403 registration_closed` and
  registered a single expiring loopback count. The configured proxy address
  handling and running app's trusted proxy network matched the expected
  settings. The retained origin script still reports this case as failed.
- A separate Java service has listened on `25565` since 07:31:49 UTC, before
  the rollout. The host firewall has explicit IPv4 and IPv6 rules for
  Minecraft on that port. No Birja container publishes it, and the check
  confirmed Birja exposes only the intended loopback backend binding on
  the host.

The deployed runtime, production admission and original and successor
recovery are verified. Correcting the legacy origin smoke script is a
follow-up. The four signed-in virtual fills and their exact recovery
remain in Plan 31-09. The next observed timer slot for that plan is
December 9 at 03:08:41 UTC. The December 8 scheduled run occurred on the
predecessor. The first naturally due production coupon remains a separate
observation.
