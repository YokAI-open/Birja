# Phase 27 local release candidate

The exact 0029 candidate passed all seven recovery stages on owned
synthetic resources. The verification command independently
authenticated the same archive, tested source, installation proof and
image bindings.

## Authenticated identities

| Item | Identity |
|---|---|
| Tested commit | `12ad69cb9ef1a33c5ae6e1c784f5367b77470054` |
| Tested tree | `21bd4dc570d677b17e4e58074ce35e2fbd241504` |
| Backend application tree | `40945d8611bda2ca3fb2a1097e21cd4b14d8e456` |
| Backend build context SHA-256 | `84824d7f6628f9a80586c0fb395e8359b3b2e14ab49e894a5b5ac22f4eb8573a` |
| Recovery profile | `deploy-recovery-v10`, payload `9`, schema `0029` |
| Recovery archive SHA-256 | `6255e83f7354e5fd9e61348f80d72a6ab6b092d49fc8852958e745ceefbe88c4` |
| Archive inventory SHA-256 | `8c2e3b0bcf9607feb26c6c87d8fc7f1f1de3503a9daa57c4c55303dd70a58080` |
| Receipt SHA-256 | `c95372d9a541ab1f0605b7730dc6e557a8d80af4943607e9759cfe6b519fd741` |
| Selected 0029 application image | `sha256:3d6a4a81f945ee430272fafb72118bfb35eed1ae88afe36e9ef025d276722fec` |
| Retained 0028 source | `ad67c345da074258e3907082331c44721bece68a` |
| Retained 0028 image | `sha256:6c8c1803f10fc35aa2fe5f9c8076731e8f4f92e3c6af14cc7474807c8e850881` |
| Retained 0028 image binding SHA-256 | `de840ee1ab5f331def66ab99d7ad381c0b0c439456f554bbc2b5cc69c601637f` |

## Recovery outcomes

| Stage | Verified result |
|---|---|
| Image transition | Restored the populated logical clone, reindexed before refreshing collation, proved Redis AOF restart and preserved the original volumes. |
| Retained round trip | Restored the historical schemas with exact rows, schema and sequences. An isolated retained 0017 and 0020 runtime used the authenticated v10 consumer. The retained 0025 lane passed. |
| Current 0029 cold | Migrated the populated 0028 predecessor, restored encrypted contents to a separate server, checked staged TLS startup and matched the daily ledger and prior financial receipts. The launched worker accepted the restored event and direct restricted replay returned the existing payment and decision without additional cash or rows. |
| Roles | Preserved role bootstrap and refusal checks and measured the selected 0029 catalogue via restricted TLS. |
| TLS upgraded | Verified the populated predecessor and matching restricted-role authority after 0029 migration. |
| TLS fresh | Verified the identical 0029 catalogue, ACL and defaults on a fresh isolated database. |
| Selected rollback | Reopened the original data before writers started. After writes it preserved the chosen candidate and its exact receipts and refused the retained 0028 runtime on 0029. |

## Local verification

| Check | Result |
|---|---|
| Staged deploy, selected volume and retained installer contracts | Passed. The readiness check binds completed source, selected datastores and the actual scheduler image. |
| CI operations, qualification runner and recovery contracts | 116, 47 and 19 tests passed. |
| Restricted scheduler and activation | 34 tests passed on owned PostgreSQL and Redis. Unresolved paid corrections are held once, settled corrections preserve the existing decision, and all three paths preserve cash and the original payment. |
| Browser | Eight stock catalogue and six dividends Chromium tests passed on schema 0029. |
| Ordinary developer bootstrap | The locked test image passed both fresh and 0025 upgrade lanes. The retained partial fixtures were refused as expected. |
| Backend lint, format and typing | Ruff passed. All 333 files were formatted. Mypy passed on 154 source files. The focused activation module achieved 100% branch coverage across 63 tests. |
| Independent code review | [Review](27-REVIEW.md) recorded the correction and readiness findings and their resolution. Focused re-reviews of the fixture and v10 compatibility changes were clean. |
| Exact preflight | The qualified Phase 27 preflight ran its 175-case isolated database/configuration suite successfully. |

## Release boundary

This is local synthetic qualification. Hosted release CI, selected
host configuration and backup checks, live activation and the first
naturally due private credit remain Plan 27-06 work.

[Plan 27-06 delivery status](27-LIVE-DELIVERY.md)
