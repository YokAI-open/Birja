# Phase 35 Context

<domain>

Qualify, release and verify the metals capability delivered by phases 32–34. The approved scope is simulated XAU, XAG and XPT trading in existing USD portfolios, exact recovery and an observed production result. This context records existing milestone decisions and their application to rollout planning.

</domain>

<decisions>

- **D-01:** Required hosted release CI exercises all six metal buys and sells through the built application, exact cash, stale and repriced refusal, cross-asset contention, original receipt replay and a compatible collector restart. Existing required checks stay in force.
- **D-02:** Qualify a separate recovery profile bound to the exact candidate source and schema `0033`. Preserve the historical `0031` profile and its retained source. Exercise the populated `0031 → 0032 → 0033` and direct populated `0032 → 0033` paths. Reconcile one identified encrypted archive across the applicable restore stages, including daily records, cash, holdings, receipts and private History. Same-key replay must leave exactly one ledger effect.
- **D-03:** Run an automated preflight on the real production target against the launch candidate and its protected configuration. Reuse CI's admission, three-price, collector and window predicates. Check the target and stage the candidate while the predecessor serves. Complete the real-price check on the isolated final candidate before the serving switch. Bind the result to the release, configuration and observed data, and recheck mutable readiness before writers open. A failed, stale or mismatched preflight blocks rollout.
- **D-04:** Use the reviewed WorldSpotRate completed-day USD close covered by Phase 32. Follow source attribution, active admission, timestamp, 52-hour freshness and shared attempt limits. Keep the existing observation and collection policy, including its recognized retry window and record identity. Maintain one logical slot ledger across the predecessor, final candidate and retained attempt evidence. Real production evidence must come from real observations.
- **D-05:** Use the existing release, backup, isolated restore, volume routing and rollback procedure. Verify current state before changing it, exercise rollback across the applicable write boundary and preserve accepted production effects if writers have opened. External publication and deployment follow the project authorization rules, with related steps grouped where policy permits.
- **D-06:** Exercise six private, real-source virtual fills on the serving release through normal authentication and portfolio ownership. Use an authorized verification portfolio and reconcile cash, holdings, each receipt and private History on the approved UI. Check existing asset flows through the normal entry points.
- **D-07:** Observe a later successful collection for a distinct completed UTC day, reconcile the post-rollout state in an independent encrypted restore and report actual evidence for each requirement before closing the phase. Retain a resumable state if an observation or release gate is still pending.

</decisions>

<canonical_refs>

- `.planning/REQUIREMENTS.md` and `.planning/ROADMAP.md` — METAL-14 through METAL-17 and Phase 35 success criteria.
- `.planning/phases/32-qualify-precious-metal-sources-and-prices/` — source admission, terms evidence and collection policy.
- Phase 33 trade verification and Phase 34 candidate, verification and reviews — exact execution, schema `0033`, retained daily observations and private valuation and History.
- `.github/workflows/ci.yml`, `deploy/RUNBOOK.md`, `deploy/deploy.sh` and the retained release tooling — hosted checks and production recovery.
- `CLAUDE.md` and `AGENTS.md` — git flow, authorization and test rules.

</canonical_refs>

<scope_fence>

Keep the accepted interface and product rules. Use existing infrastructure and release checks. Fix a demonstrated release or recovery gap within the phase. Product expansion, paid sources, unrelated dependency changes and deferred work from prior milestones are outside this phase.

</scope_fence>
