# Phase 31 local bond recovery candidate

## Reviewed release candidate

All seven local stages authenticated one v11 archive from the clean reviewed
checkout. Preflight passed 176 guarded tests. The independent receipt command
verified the archive, exact source, image bindings and bond evidence after
all stages completed. [Review findings and recheck](31-REVIEW-FIX.md)

| Item | Observed value |
| --- | --- |
| Tested Git commit | `2a6cf55b6ab5074cb59118a1de587a0744332d28` |
| Tested Git tree | `78c54affe57e11933212c695dbad0953253c87d4` |
| Backend application tree | `a232a5311aa5c5d20bb22e0ccc8d190070709eb8` |
| Sealed backend build context SHA-256 | `7834d4e29b73383cc6fdae549ab348e278126a2872c233a492d4a1c27e69c716` |
| Recovery format | `deploy-recovery-v11`, payload `10`, schema `0031` |
| `recovery.tar.gz` SHA-256 | `c5923f08c17656b73e25f033db0f2afd202fa2ba62ee245b8a5e1176d68e824a` |
| `status.json` SHA-256 | `6edbd6bf5c57d0185656acb061317ea994c11cb6e99ed93f5802a4be8a5a9d52` |
| `bond-evidence.json` SHA-256 | `170cfd931396868361a79415adf651bb54ecf7e8e53c38de8e0d49f0f0570c23` |
| Test runtime image | `sha256:92a154bba951a76ec65c7d2c7f620daca020c7c53b277341d51646a08b507f34` |
| PostgreSQL image | `sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis image | `sha256:0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

The 345,958,400-byte archive and its receipts are in
`/tmp/birja-backup-test-phase31-proof`. The private execution log is
`/tmp/birja-phase31-reviewed-qualification.QqQOmc3V.log`.

The locked rehearsal recovered the frozen `0029` ledger, copied the
original PostgreSQL and Redis files, and migrated the selected copy through
`0030` to `0031`. It admitted both categories before writer startup. Four
Treasury and corporate buy/sell fills and three settlement setup fills
exercised the normal order path. The scheduler posted three coupon and
principal entries totaling `$2,043.94`. A separate encrypted restore
replayed all seven fills and three payments without changing cash or saved
receipts. Both TLS paths and selected rollback passed, including original
writer restart before the boundary and same-candidate resume afterward.

Plan 07 requires the independently verified archive from the successful
hosted main run. The serving-host rollout and acceptance are tracked by
Plans 08 and 09.

## Prior local qualification

The complete serial qualification and independent receipt verification
passed on December 7, 2026. Preflight ran 176 guarded tests. The full
invocation, including preflight and receipt verification, took 59 minutes
44 seconds. Each of the seven stages authenticated the same v11 archive
from the tested checkout.

## Exact source and artifacts

| Item | Observed value |
| --- | --- |
| Tested Git commit | `be53100bba3c15446c5d8259a4ff7f08d8f48b7b` |
| Tested Git tree | `ca3d757207860883aeab476a6a11b3431d5fda72` |
| Backend application tree | `a232a5311aa5c5d20bb22e0ccc8d190070709eb8` |
| Sealed backend build context SHA-256 | `fb56ed8daab06d8f91e0406aab55ce27eb9dd1e5603a8423173c6aea1dfe62b0` |
| Recovery format | `deploy-recovery-v11`, payload `10`, schema `0031` |
| `recovery.tar.gz` SHA-256 | `1cfcb9a20e2dcb42cbeb1af0ba8d1c1c5c976d3d24cb16d25642fc5f3660c818` |
| `status.json` SHA-256 | `52c0ef7a5771a7d5d0ecfb10bde27f4b11a5d4e43c6cde10439ddf82f2689ba1` |
| `bond-evidence.json` SHA-256 | `c233e4eecacb6044f0b12af1981ca28dcec1b5c9fdc9688fdd9da792c76a9e75` |
| Current test runtime image | `sha256:e65a5b6687a997b6fd08e9c7fa96898b171dbfed1848476c4a1385f7f0daad48` |
| Retained `0029` source commit | `c558d7d4deb2e13d005013033c6ae74d3ddffe4e` |
| Retained test runtime image | `sha256:7116ffaf57f2921ad7b9c4f842e3535202c35729a4200056a2ee52d1a7a7da68` |
| Retained runtime binding SHA-256 | `45e6c0dd20f0d9c7d03725d24d791668a9f9a04e642950fe5bab0731b11128a2` |
| PostgreSQL image | `sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis image | `sha256:0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

The private proof directory is `/tmp/birja-backup-test-phase31-proof-be53100b`.
The 345,948,160-byte archive and receipt returned the two SHA-256 values
above through `--verify-successor-receipt`. The receipt also binds both
dependency locks, the datastore build inputs and the reviewed bond
fixtures. The retained and current runtime configuration and root filesystem
digests are in the image binding files. The execution log is
`/tmp/birja-phase31-qualified-run.qTkDFdDQ.log`.

## Measured stages

| Stage | Result |
| --- | --- |
| Image transition | Real collation drift, reindex before refresh, Redis AOF continuity, and logical restore with the originals preserved |
| Retained round trip | Exact encrypted recovery through `0014`, `0017` and `0020` cold recovery over restricted TLS, and exact catalogue `0025` |
| Current `0031` cold | Frozen `0029` recovery, physical copy, migration, admission, settlement, encrypted `0031` restore and immutable replay |
| Roles | Fresh and upgraded grant parity, exact sequences and role checks, and 63 refused operations |
| Upgraded TLS | Restricted app and scheduler identities on the populated upgrade through `0030` to `0031`, with the predecessor ledger and policy intact |
| Fresh TLS | Actual role-specific TLS, certificate/hostname/plaintext refusal, certificate renewal and exact current grants |
| Selected rollback | Real `0008` rollback and preserved originals, `0014` incompatible rollback refusal and recovery to the tested source, and same-candidate `0031` resume |

## Bond and predecessor continuity

The shared-lock supervisor fenced the predecessor, restored a fresh
encrypted `0029` snapshot with its v10 tooling and paid stock-dividend
ledger, and compared the populated original with the selected copy.
The byte checks covered 1,592 PostgreSQL files and four Redis files
before migration. Both Treasury and corporate input packets and the
restricted scheduler passed admission before the durable writer marker.
The staged pointer advanced after the selected runtime completed a
ready scheduler cycle. Stale copies, an unlocked descriptor and mismatched
activation inputs were refused. Restart loaded the saved transition
record and kept the same candidate volumes and receipt history.

The normal application routes executed four Treasury and corporate
buy/sell fills. Three further fills prepared the due and closed-strategy
cases. The ordinary scheduler credited three payments totaling
`$2,043.94` and recorded the daily observation. On an independently
started `0031` server the sealed v11 archive restored the ledger, and
all seven fills and three payments replayed without changing the saved
receipts or cash. Stock-dividend original/correction replay also passed
with the v11 tooling.

| Encrypted fixture record | Snapshot ID |
| --- | --- |
| Frozen `0029` with independently packaged v10 | `5824aae7bb0f5847300fc1800a0aada65afab4cdea3abb81f7ac153da84f025d` |
| Selected `0031` with the qualified v11 archive | `0615e43c916e642ca7d08831c0129186b96862006cfd1ea2b93ea9b4600adcdc` |

The cold clone and both TLS lanes reported identical catalogue, ACL and
default-grant SHA-256 values. The receipt contains their full values and
the snapshot manifest and dump checksums. The synthetic databases and
their credentials were owned by the fixtures. Cleanup removed the
temporary recovery and selected-cutover resources.

## Release handoff

The existing six-job CI gate requires the new operational contracts,
the complete archival proof and exact artifact verification. It retains
the aggregate 80% coverage and required 100% critical branch thresholds.
This receipt attests the local qualification. Plan 07 verifies the new
artifact produced by the exact hosted main run. The production preflight
and serving acceptance are tracked by Plans 08 and 09.
