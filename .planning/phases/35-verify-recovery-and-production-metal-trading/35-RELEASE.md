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

The release PR, exact main build and authenticated v12 recovery archive remain
pending. Production qualification and serving acceptance remain in Plans 35-08
and 35-09.
