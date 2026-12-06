# Phase 28 — Qualify bond sources and prices

**Captured from:** Owner-approved v1.7 scope, requirements and roadmap on 2026-12-06

<domain>
Phase 28 establishes complete issue terms, free and permitted source inputs,
reproducible clean USD prices per $100 face, and observation freshness for an
initial Treasury and corporate issue. It produces a qualification receipt and
replayable evidence for the later trading and production preflight phases.
</domain>

<decisions>
- **D-01:** Qualify both an outstanding nominal USD Treasury note or bond and a
  reviewed outstanding U.S. corporate USD fixed-coupon issue. Each category
  needs at least one issue whose minimum buy fits a new $10,000 portfolio.
- **D-02:** Use free inputs with documented use scope, dated observations and
  source versions. A permitted issue quote or a clearly identified model price
  is acceptable. Keep the Treasury daily curve and monthly Treasury HQM curve
  as candidate inputs subject to qualification.
- **D-03:** Reproduce the accepted clean prices and establish separate freshness
  limits and grace intervals using observation dates, cadence and applicable
  calendars. Require examples of acceptable and expired inputs.
</decisions>

<canonical_refs>
- [.planning/REQUIREMENTS.md](../../REQUIREMENTS.md) — BOND-01 and BOND-02
- [.planning/ROADMAP.md](../../ROADMAP.md#phase-28-qualify-bond-sources-and-prices) — Phase 28 success criteria
- [.planning/research/v1.7/SUMMARY.md](../../research/v1.7/SUMMARY.md) — source and domain research
- [CLAUDE.md](../../../CLAUDE.md) — money precision and verification rules
</canonical_refs>

<deferred>
Phase 29 handles the trading interface, previews and fills. Phase 30 handles
payments, Portfolio and History. Phase 31 handles full release and recovery
verification and live production acceptance.
</deferred>
