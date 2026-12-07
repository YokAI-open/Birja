# Phase 30 bond payment candidate

## Candidate source and runtime

The compiled Chromium candidate runs Vite's production bundle against the
normal authenticated portfolio routes and a new loopback-only Compose
project. PostgreSQL and Redis use temporary storage. The test runner
checks the project identity and every bind and port before starting it.
Test users, positions, price inputs and contract dates are synthetic.

The full browser build ran at commit
`a2d3b34bdd3b4f2a873ca14546dd5817d6bb6385`, tree
`5b9682825f11109d8d01b35d6a501a24d9d10e23`. It recorded 108 passes and
one optional deployed-URL skip. Eight cases needed fixture corrections.
The affected compiled replay ran at
`fd3da1af005b9303b0b6de0cf9a117b0f722004d`, tree
`ab9b534dbba7d2796b38ee857b19b4d434bd2e9b`. All 11 selected cases passed,
including the eight corrections and both bond journeys. The combined
results account for 116 browser passes and the same optional skip.
Application code, Alembic migrations, UI source, Dockerfiles and
dependency locks are byte-identical across those two commits. The
final browser manifest's 425 source hashes match its Git tree.

| Running component | Final replay image SHA-256 |
| --- | --- |
| Backend | `dba5a19438a837d202202d7fddac98c624dd2c0dfcd424d1e7d09409fb3a9fdc` |
| Frontend | `8c1d39addc3adaaaa803725173e35433c7811d47546f57f8caab1577e41934e8` |
| Scheduler | `e2250bb2f9c7e48790cf73e9515441e54a153c9358694dd09e489d894c36e590` |
| PostgreSQL | `cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis | `0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

The first full selection checked the exact running backend image
`sha256:ddb632746a63d64baa3bbef7d2e6d69a487101e73a75a75e6dcee096c3ca7713`
via `--verify-bond-bootstrap`. The final replay's exact backend image
also passed the guarded fresh and upgraded dev bootstrap, the preserved
account and cash checks, and refusal of altered role and catalogue
authority. Both checks cleaned their owned resources. The isolated
browser application uses the
dev database identity. Fixture fills use the restricted `birja_app`
role, the publisher authenticates as `birja_migrator`, and the ordinary
scheduler connects as `birja_scheduler` on schema `0031`. The focused
suite exercises the separately authenticated app and scheduler identities
against the same catalogue and default grants.
[Role and schema proof](30-01-SUMMARY.md#current-0031-fingerprints-after-the-logical-restore-check)

The exact installed catalogue SHA-256 is
`fa810f30547da86f6c1aea81f058644cb47cd7c7310411cc5191b3bff9849b5c`.
The runtime ACL SHA-256 is
`780155d8a526785da4d9280f2fd6f0dd33ae1c2288c4a5f29d350c7d15ee5fb7`.
Both match the separately restored logical clone. The controlled trade
clock applies only to building the historical fixture fills and the
ordinary order-window tests. The database supplies the settlement clock.
[Logical restore and replay](30-04-SUMMARY.md)

## Financial reconciliation

The final browser candidate seeded the two reviewed test identities at
`2026-12-07T10:41:51Z`. The supported weekend move adjusted a Sunday
nominal date of November 22 to Monday, November 23. Both obligations
became payable at 05:00 UTC on November 23.

| Reviewed test issue | Exclusive face cutoff (UTC) | Recorded fill sequence | Evidence at settlement | Credits |
| --- | --- | --- | --- | --- |
| Fixture Treasury | Nov 17, 05:00 | Buy 100 on Oct 7, sell 100 on Nov 23 at 16:00 | Expired observation | Coupon $2.44 |
| Fixture corporate bond | Nov 7, 22:00 | Buy 2,000 on Oct 5 and hold through maturity | Matured terms with valid contractual review | Coupon $41.50 and principal $2,000.00 |

The Treasury coupon stayed visible after the seller reduced face to zero.
Before payment, the corporate holding showed $2,000.00 par and $2,028.65
cost, with the final coupon listed separately. Portfolio showed $7,969.53
cash and $10,013.47 total. Payment moved the three amounts to cash,
retired $2,000.00 face and $2,028.65 cost basis, and kept total value at
$10,013.47. The daily value on December 7 matched that total and the
December 6 point retained $10,000.00.

The same corporate coupon and principal timestamp produced two distinct
History receipts across a page boundary. An asset filter selected both
coupons, and the principal activity filter selected the independent
redemption. The untouched sibling kept $10,000.00. The closed strategy
kept its cash and produced zero receipts. Its private reads and order
preview refused access. Recreating the scheduler preserved the three
original receipts. The isolated logical clone replay in Plan 04 also
compared the exact retained receipt, cash, face and basis data.

The continued trade journey completed the Treasury buy and sell at
$100.14 each and the corporate buy and sell at $1,918.15 each in the
selected strategy. Repricing refused the former $100.67 preview. After
the actual buy committed and its response was lost, the browser recovered
the original receipt with its original key. A priced $100 face position
and its signed buy entry reconciled in Portfolio and History.

## Browser and branch verification

Keyboard activation and focus were exercised on the built application.
Portfolio and History kept visible focus and no horizontal overflow at
1280, 640 and 375 CSS pixels with reduced motion enabled. The 1280-to-640
measurement covers the available-width effect of 200% zoom. This run used
headless Chromium viewport resize, with native browser zoom unverified.

The final sandbox evidence is under
`/tmp/birja-phase09-browser-tpg7ku1d`. The browser runner verified
cleanup of its containers, network and volumes. The selected receipts
are bound by these digests.

| File | SHA-256 |
| --- | --- |
| `bond-candidate.json` | `f4edcb8aec9e383ca8eb2daf2a5f5d1bdaee288ace4405c28df70202afee0dba` |
| `bond-payment-evidence.json` | `8f18e7f708e73d7565e5e7e614e0e6dbb80a746583c2f1a07df24dd36b9e34e9` |
| `bond-browser-evidence.json` | `bc3481d09142d833bc22be9a1c44c78261eefa1d8be637c5a1dc75726eb0c9a2` |
| `browser-all.log` | `921d25a84854cfcbde4f1d2db1bcdea307b638b02667bca66f32fe3e08ef9a30` |
| `bond-portfolio-pending-375.png` | `443cedd26ed5b8f1acef653e17e14072fcbe20ebc30b31a7d768fda79725d5db` |
| `bond-settled-history-375.png` | `478572d17c86035e5e8efdf6305bd8e45e6271165adc90d40b3922e55f8bb11c` |

The independent final-image bootstrap receipt is
`/tmp/birja-phase30-bootstrap-final-4yt3VYYQ/bootstrap.log` with
SHA-256 `bc17d4dbad0e496f714b8be4e56069b832024ea2ad0cf98886a59b2e6dedb9e0`.

The 14 runner contracts and three targeted CI structure checks passed.
The checked-in coverage inventory retains all 67 existing paths and adds
the bond payment rules, publisher and payment cycle. Its aggregate
threshold stays 80%, with 100% branch coverage on the resulting 70 paths.
All 1,499 frontend tests passed across 70 files. TypeScript, ESLint, Vite,
Ruff and mypy passed. The full backend collection used six disjoint
subsets on guarded PostgreSQL and Redis pairs. The collector verified
that every one of the original 4,566 collection indexes appeared exactly
once. The first run passed 4,511 tests and found 55 cases requiring
fixture correction or recheck. The affected replays passed, including
the additional current-head dividend policy case. All 4,567 final cases
are accounted for across the original evidence and the replays.
The merged coverage measured 93% overall and 100% across 8,080
statements and 2,646 branches on the 70 required paths. The three
new modules reached 100% across their 399 statements and 112 branches.
The merged reports are in `/tmp/birja-phase30-combined-VZFDHgoJ`.
The strict report SHA-256 is
`d307c2a3d066bbc13957f6d693fb48805d12b38347436ba23f4a23b5a914ab9d`.

The historical `0029` snapshot, isolated restore and ordinary dividend
replay passed in the same milestone using its authenticated
`deploy-recovery-v10` archive. The current head's local `0031` logical
restore proof lives separately in [Plan 04](30-04-SUMMARY.md).

## Final source after code review

The dedicated compiled run passed both Chromium journeys in 50.9 seconds
at commit `6a4e08361261baa67af2105f5e605ef8dc41ac86`, tree
`9656f0d325b928afb4acbf186e03e0b255b18708`. The candidate manifest matched
all 425 source hashes to this Git tree. Its exact running backend image
passed guarded fresh and upgraded bootstrap. The browser runner removed
its owned resources after the run.

| Component | Final image SHA-256 |
| --- | --- |
| Backend | `b263675edbd9147a4832b7a14ea601841da59ef74e3faffc919ebd2b54c9f260` |
| Frontend | `f8f4113b065ece0ef432b144e1245149d9dbf5706a01053c7657e26e424e13a8` |
| Scheduler | `1706daecdcb3efc0d73d4b683054184023ddaf7fe176e92518955649e563baca` |
| PostgreSQL | `cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b` |
| Redis | `0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd` |

The restricted scheduler recorded the same three amounts. Cash rose from
$7,969.53 to $10,013.47, the corporate holding was retired, and total
value stayed $10,013.47. Separate principal and coupon receipts both used
effective date November 23, 2026 and recording time
`2026-12-07T11:07:37.125211Z`. The restarted scheduler kept the original
records. The compiled Portfolio and History each measured no horizontal
overflow at 1280, 640 and 375 CSS pixels. Manual inspection of the
375px pending Portfolio and 1280px settled History matched the existing
layout and keyboard focus. The run measured the 200%-width reflow with
headless Chromium. Native browser zoom remains unverified.

Local evidence is in `/tmp/birja-phase09-browser-38hpbd_i`.

| Evidence | SHA-256 |
| --- | --- |
| `bond-candidate.json` | `4f1dbd92a61c485f0a710a800f7b5caabfbbd330a9850f232d193828b0108065` |
| `bond-payment-evidence.json` | `30eb7ab479edf7f3f9e53598d742d28af9cad96a1a94f677afb4864b9b9a2db8` |
| `bond-browser-evidence.json` | `3397bca0118b77266bc64c428c414ceeb134bff15ed538bb182eda1c9790e140` |
| `browser-bonds.log` | `12c5d31de154d6a833b44ce479041f5ab95848c9f9bee0c27a907257859d21a6` |
| `bond-dev-bootstrap.log` | `557a6b3e4d1a4253267c855783d9abf7be47d8dfdbfcd24512df10206e944fac` |

The post-review run passed 139 targeted backend cases and 79 focused client
cases. All four modified critical modules reached 100% branch coverage
across 554 statements and 144 branches. The schema migration, ACL,
frontend runtime code, dependency locks and CI workflow are unchanged
from the broader evidence above. The 14 browser runner contracts passed
again. The broader runs and targeted rechecks keep their respective
source scopes. [Review fixes and independent recheck](30-REVIEW-FIX.md)

## Phase 31 handoff

Phase 31 owns the successor encrypted restore, required hosted CI and
rollout on the serving host with actual approved bond inputs. The retained
`0029` release preflight still matches `664a3952` and measures eight
changed source paths on the bond branch. The five known exact-source
assertions for retained closure image fixtures remain enforced. The
three targeted current coverage and browser checks apply separately.
[Phase 29 retained-source evidence](../29-trade-bonds-in-existing-portfolios/29-CANDIDATE.md#release-boundary)
