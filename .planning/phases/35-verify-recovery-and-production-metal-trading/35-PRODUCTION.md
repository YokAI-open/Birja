# Phase 35 production qualification

## Prepared cutover

The owner approved deployment after release and host checks. The protected
preflight passed for `7c5cb226ef1c908bae4f48277cc4c75355a8cc66` on
[main CI run 48995805685](https://github.com/YokAI-open/Birja/actions/runs/48995805685).
The [release record](35-RELEASE.md) identifies the published tag and verified
v12 tooling archive.

The production service uses schema `0031` and the retained v11 recovery
profile. The approved targets are empty local volumes
`birja-prod-v0130-pgdata` and `birja-prod-v0130-redisdata`. Preflight
verified their capacity, the retained predecessor snapshot and restore,
TLS and restricted database roles, and the proposed scheduler configuration.
The active service continued to pass the public health check with its
original configuration.

The maintenance request SHA-256 is
`5fe6fc7e40b40cb3879705ed3153ae15dfc18f45c3bfd564a8962b6ae699f0ba`.
It binds the reviewed production source and recovery archive, both volume
pairs, and the maintenance window from 00:15 to 01:00 UTC on December 13,
2026. This is 01:15 to 02:00 in Amsterdam.

The controller verifies a frozen predecessor backup and isolated restore,
copies the verified data into the candidate volumes, and migrates the
candidate to `0033`. Serving traffic moves after gold, silver and platinum
all pass the current price and collector checks. The original configuration
is restored if the controller reopens the predecessor before the writer
boundary. The selected candidate becomes the recovery source once its
writers open.

## Pending evidence

- Completed protected cutover and public health checks for the serving source
- Fresh encrypted backup of `0033` and verification in the isolated restore clone
- Private simulated fills and receipt replay for all three metals
- A later completed UTC price day and final independent restore
