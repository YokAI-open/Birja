# Phase 35 release evidence

## Feature integration

[PR #80](https://github.com/YokAI-open/Birja/pull/80) merged into `develop`
on December 11, 2026 after the owner approved the merge of
`de57c77ba70e87f8e0979719789e81857107866d`. The merge commit is
`5e90a02d740d4d202a7384cd6ae853b834da8203`. Its two parents are the
tested `develop` base `379a477dd1482ad2c8933a071713108e04f7ecf3` and the
approved feature head. Its tree `981f93e297cb46b4d3d10958a20ea960900c9441`
matches GitHub's tested merge `50e8fd60b826d401b990ff9c30c987867f3af8cc`.

All six checks passed on [run 48800119901](https://github.com/YokAI-open/Birja/actions/runs/48800119901).
The backend passed 4,893 tests with 93 percent overall and 100 percent critical
coverage. The browser job verified the built metals trades and scheduler
restarts. The operations job verified PostgreSQL recovery, restricted roles,
TLS and rollback.

## Local release preparation

The latest published version was `v0.12.0`. The release branch and tag for
`0.13.0` were available. Local `release-0.13.0` starts from the verified
`develop` merge and includes `main` at
`9b639056d3032c973d21a9592b39cda02eb75e8f`. The merge preserves the stock timing
hotfix and its retained bond source profile alongside the new metals recovery
profile in `deploy/backup-snapshot.py`.

Commit `2d870a87a111f232c6482454d1c580b3882e660d` sets the backend and frontend
version metadata and adds the [release notes](../../../docs/releases/0.13.0.md).
Its source tree is identical to the rehearsed preview at
`2c172fca006b85a5a76d8e9a2fd063b457fa8e75`.

The release rehearsal found two bond recovery tests that resolved their `0031`
source from the successor checkout. The tests now read the exact deployed stock
timing tree and validate its retained source profile. The source contract test
also exercises the current `0033` profile. The correction affects only the test
fixture. The 21 portfolio recovery contracts, 25 offline stock recovery
contracts, 19 image contracts, metals Compose contract and lockfile check passed
locally. Ten stock recovery SQL cases require the isolated PostgreSQL stack.

## Corrected main release

[PR #81](https://github.com/YokAI-open/Birja/pull/81) passed all six checks and
merged into `main` as `e69ccaf0a9da048d19b764e379ae27dafcb0267e`. All six
[main checks](https://github.com/YokAI-open/Birja/actions/runs/48973104171)
also passed. Host preflight stopped before the cutover because PostgreSQL
still mounted the HBA policy from an earlier retained release. The policy
was byte-identical to the current one. The serving database stayed on
`0031`.

The correction requires the exact pinned PostgreSQL and Redis images and
checks the retained HBA policy against its authenticated release manifest.
It passed 211 local checks, independent review, and read-only verification
against the running datastore containers.
[PR #82](https://github.com/YokAI-open/Birja/pull/82) passed all six
[checks](https://github.com/YokAI-open/Birja/actions/runs/48987959827) and
merged into `main` at `7c5cb226ef1c908bae4f48277cc4c75355a8cc66`.
The merge tree `0b1a0e2b423879ef9c3f61890cee4bff40d0055f` matches the
tested tree.

All six [corrected main checks](https://github.com/YokAI-open/Birja/actions/runs/48995805685)
passed. The protected verifier accepted GitHub artifact `16627411286` for
the exact main run. The v12 recovery tooling archive SHA-256 is
`95c5b942953fdf7123ddf3f1fe122735c93e68719a1cc7fb8f49716bf8252e3f`. The
hosted status receipt SHA-256 is
`6f12d0e91c5d260f66217cf961524f9602d031562801ed151d34d00a25021b8a`.
These identify the tooling and its verification record. The encrypted
fixture snapshot has its own identity.

Full production preflight passed. The owner authorized publication, and
[Birja 0.13.0](https://github.com/YokAI-open/Birja/releases/tag/v0.13.0) was
published on December 12, 2026 at 21:32 UTC. The annotated tag
`a34ddf144327a661a9e7ced91add6327bacd0c73` resolves to the corrected main
commit. The planned production cutover window opens December 13 at
00:15 UTC. The back-merge and Plans 35-08 and 35-09 remain pending.
