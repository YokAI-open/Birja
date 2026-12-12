import { useCallback, useEffect, useMemo, useReducer, useSyncExternalStore } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import {
  fetchPortfolio,
  knownPortfolioAmounts,
  oldestPortfolioMark,
  type MetalValuationReason,
  type Portfolio,
  type PortfolioHolding,
} from "@/api/portfolio";
import { stockInstant, type TimedStocks } from "@/api/stocks";
import { stockFixed, type AuthorityIdentity, type TimedStockContext } from "@/api/stockTrades";
import type { PortfolioTarget } from "./usePortfolioTarget";
import { financialScope, revokePortfolioTarget } from "./useQuote";
import { eventHistorySession } from "./useEventHistory";

export type TimedPortfolio = Portfolio & {
  transport: { received_at: number; round_trip_ms: number };
  authority_offset_ms?: number;
};
type HoldingGuard = {
  versions: Map<string, number>;
  hashes: Map<string, string>;
  provider: string | null;
  restrictionAt: bigint | null;
  continuity: number;
  sequence: number;
};
type MetalAuthority = {
  revision: bigint;
  at: bigint;
  proof: string | null;
  reason: MetalValuationReason | null;
};
type Guard = {
  email: string | null;
  portfolioId: string | null;
  session: number;
  lifecycle: number;
  serial: number;
  // Proof knowledge and conservative time are shared by all views of this root.
  holdings: Map<string, HoldingGuard>;
  metals: Map<string, MetalAuthority>;
  // Financial statements keep the response's own cash, holdings and valued_at.
  latest: Record<"detail" | "overview", TimedPortfolio | null>;
  clock: { upper: bigint; at: number } | null;
};
const guards = new WeakMap<QueryClient, Map<string, Guard>>();
const who = (c: QueryClient) => c.getQueryData<{ email: string } | null>(["me"])?.email ?? null;
export function portfolioGuardFor(
  client: QueryClient,
  email: string | null,
  portfolioId: string | null,
  session: number,
) {
  let roots = guards.get(client);
  if (!roots) {
    roots = new Map();
    guards.set(client, roots);
    const current = roots;
    let owner = who(client);
    client.getQueryCache().subscribe(() => {
      const next = who(client);
      if (next === owner) return;
      const old = owner;
      owner = next;
      for (const guard of current.values()) {
        guard.lifecycle++;
        guard.serial++;
        guard.holdings.clear();
        guard.metals.clear();
        guard.latest = { detail: null, overview: null };
        guard.clock = null;
      }
      current.clear();
      if (old !== null) client.removeQueries({ queryKey: ["portfolio", old] });
    });
  }
  const key = JSON.stringify([email, portfolioId, session]);
  const existing = roots.get(key);
  if (existing) return existing;
  const g: Guard = {
    email,
    portfolioId,
    session,
    lifecycle: 0,
    serial: 0,
    holdings: new Map(),
    metals: new Map(),
    latest: { detail: null, overview: null },
    clock: null,
  };
  roots.set(key, g);
  return g;
}
function versions(a: AuthorityIdentity): [string, number][] {
  return [
    ...a.admissions.map((x) => [x.product, x.generation] as [string, number]),
    ["safety", a.safety_epoch],
    ["unit", a.unit_epoch],
    ["calendar", a.calendar_generation],
    ["status", a.status_admission_generation],
    ["continuity", a.continuity_generation],
  ];
}
function holdingGuard(g: Guard, h: PortfolioHolding): HoldingGuard {
  let saved = g.holdings.get(h.coin_id);
  if (!saved) {
    saved = {
      versions: new Map(),
      hashes: new Map(),
      provider: h.provider_asset_id,
      restrictionAt: null,
      continuity: 0,
      sequence: 0,
    };
    g.holdings.set(h.coin_id, saved);
  }
  return saved;
}
const NS_PER_MS = 1_000_000n;
const elapsedNs = (millis: number) => BigInt(Math.ceil(millis * Number(NS_PER_MS)));
const upperAt = (p: TimedPortfolio, now: number) =>
  stockInstant(p.valued_at) +
  elapsedNs(
    p.transport.round_trip_ms +
      (p.authority_offset_ms ?? 0) +
      Math.max(0, now - p.transport.received_at),
  );
const advanceClock = (clock: NonNullable<Guard["clock"]>, now: number) =>
  clock.upper + elapsedNs(Math.max(0, now - clock.at));

export function portfolioDeadlineDelay(g: Guard, holdings: readonly PortfolioHolding[]) {
  if (g.clock === null) return undefined;
  const upper = advanceClock(g.clock, performance.now());
  let nearest: bigint | null = null;
  for (const holding of holdings) {
    const stock = holding.stock_mark;
    const deadlines = [
      holding.metal_mark?.valid_until,
      stock?.valid_until,
      stock?.historical_admission_until,
      stock?.retained_until,
      ...(stock?.authority?.admissions.map((a) => a.valid_until) ?? []),
    ];
    for (const deadline of deadlines) {
      if (!deadline) continue;
      const remaining = stockInstant(deadline) - upper;
      if (nearest === null || remaining < nearest) nearest = remaining;
    }
  }
  if (nearest === null) return undefined;
  return Math.max(1, Math.min(Number((nearest + NS_PER_MS - 1n) / NS_PER_MS), 2_147_483_647));
}

function metalProof(holding: PortfolioHolding) {
  const mark = holding.metal_mark!;
  if (mark.state === "unavailable") return JSON.stringify([mark.review_revision, mark.reason]);
  return JSON.stringify([
    mark.review_revision,
    mark.observation_id,
    mark.price_date,
    mark.attribution,
    stockInstant(mark.valid_until).toString(),
    stockFixed(holding.mid)?.toString(),
  ]);
}

/** Only authenticated network statements establish authority, never a cache projection. */
function rememberMetals(g: Guard, p: TimedPortfolio) {
  const at = stockInstant(p.valued_at);
  for (const h of p.holdings) {
    if (!h.metal_mark) continue;
    const saved = g.metals.get(h.coin_id);
    if (saved && at < saved.at) continue;
    const revision = BigInt(h.metal_mark.review_revision ?? 0);
    const proof = metalProof(h);
    if (saved && at === saved.at && proof !== saved.proof) {
      // The same server instant cannot establish two different facts.
      g.metals.set(h.coin_id, {
        revision: revision > saved.revision ? revision : saved.revision,
        at,
        proof: null,
        reason: "review_unavailable",
      });
    } else if (!saved || revision >= saved.revision || revision === 0n) {
      // A newer withdrawal without a revision still fences previous proof.
      g.metals.set(h.coin_id, {
        revision: saved && saved.revision > revision ? saved.revision : revision,
        at,
        proof,
        reason: h.metal_mark.reason,
      });
    }
  }
}

function projectMetal(g: Guard, h: PortfolioHolding, upper: bigint): PortfolioHolding {
  const mark = h.metal_mark;
  if (mark?.state !== "valued") return h;
  const saved = g.metals.get(h.coin_id);
  const reason =
    saved && saved.proof !== metalProof(h)
      ? (saved.reason ?? "review_unavailable")
      : upper >= stockInstant(mark.valid_until)
        ? "price_expired"
        : null;
  if (reason === null) return h;
  return {
    ...h,
    mid: null,
    current_value: null,
    unrealized_pl: null,
    unrealized_pl_percent: null,
    allocation_percent: null,
    as_of: null,
    age_seconds: null,
    status: "unpriced",
    metal_mark: {
      state: "unavailable",
      reason,
      price_date: null,
      basis: null,
      source: null,
      attribution: null,
      license_url: null,
      valid_until: null,
      observation_id: null,
      review_revision: mark.review_revision,
    },
  };
}
function hide(h: PortfolioHolding): PortfolioHolding {
  if (
    h.stock_mark?.mark_mode === "unavailable" &&
    !h.stock_mark.units_safe &&
    h.average_cost === null
  )
    return h;
  return {
    ...h,
    average_cost: null,
    mid: null,
    current_value: null,
    unrealized_pl: null,
    unrealized_pl_percent: null,
    allocation_percent: null,
    as_of: null,
    age_seconds: null,
    status: "unpriced",
    stock_mark: {
      mark_mode: "unavailable",
      valuation_reason: "quote_unavailable",
      source: null,
      feed: null,
      event_at: null,
      collected_at: null,
      historical_admission_until: null,
      retained_until: null,
      valid_until: null,
      authority: null,
      units_safe: false,
    },
  };
}
function externalRestriction(client: QueryClient, g: Guard, h: PortfolioHolding): boolean {
  // Catalog valuation has its own admitted issue and mark deadline. The
  // curated symbol cache cannot assess its provider scope or unit history.
  if (h.catalog_id !== undefined) return false;
  const a = h.stock_mark?.authority;
  const context = client.getQueryData<TimedStockContext>([
    "stockContext",
    g.email,
    g.portfolioId,
    g.session,
    h.symbol,
  ]);
  if (
    context &&
    (context.coin_id !== h.coin_id ||
      context.provider_asset_id !== h.provider_asset_id ||
      context.action.state !== "current" ||
      (context.status.state === "halted" && h.stock_mark?.mark_mode !== "halted") ||
      (a &&
        context.authority &&
        (context.authority.unit_epoch !== a.unit_epoch ||
          context.authority.safety_epoch > a.safety_epoch)) ||
      ["permission_unavailable", "units_changed", "frozen", "status_unavailable"].includes(
        context.execution_reason,
      ))
  )
    return true;
  const stocks = client.getQueryData<TimedStocks>(["stocks", g.email]);
  if (stocks?.admission.state === "unavailable") return true;
  const item = stocks?.items.find((x) => String(x.id) === h.coin_id);
  return (
    item !== undefined &&
    (item.action.state !== "current" ||
      (item.status.state === "halted" && h.stock_mark?.mark_mode !== "halted") ||
      (a !== null && a !== undefined && item.action.epoch > a.safety_epoch))
  );
}
/** Suppress unsupported marks while keeping the known portion of this view's own statement. */
export function projectPortfolio(
  client: QueryClient,
  g: Guard,
  incoming: TimedPortfolio,
  view: "detail" | "overview" = "detail",
  authenticated = false,
): TimedPortfolio {
  const now = performance.now();
  let p = incoming;
  const ownUpper = upperAt(p, now);
  const sharedUpper = g.clock === null ? ownUpper : advanceClock(g.clock, now);
  const upper = ownUpper > sharedUpper ? ownUpper : sharedUpper;
  if (authenticated) rememberMetals(g, p);
  const latest = g.latest[view];
  const staleSnapshot =
    latest !== null && stockInstant(p.valued_at) < stockInstant(latest.valued_at);
  const lateRestrictions = new Set(
    staleSnapshot
      ? p.holdings.filter((h) => h.stock_mark?.mark_mode === "unavailable").map((h) => h.coin_id)
      : [],
  );
  if (staleSnapshot) p = latest!;
  let stockChanged = false;
  let metalChanged = false;
  const at = stockInstant(p.valued_at);
  const holdings = p.holdings.map((h) => {
    if (h.asset_class === "metal") {
      const safe = projectMetal(g, h, upper);
      metalChanged ||= safe !== h;
      return safe;
    }
    if (h.asset_class !== "stock") return h;
    const saved = holdingGuard(g, h),
      mark = h.stock_mark!,
      a = mark.authority;
    const backwards =
      a !== null &&
      (versions(a).some(([k, v]) => v < (saved.versions.get(k) ?? 0)) ||
        (a.continuity_generation === saved.continuity && a.status_sequence < saved.sequence));
    const hashChanged =
      a !== null &&
      a.admissions.some(
        (x) =>
          saved.versions.get(x.product) === x.generation &&
          saved.hashes.has(x.product) &&
          saved.hashes.get(x.product) !== x.row_hash,
      );
    const identityChanged = saved.provider !== h.provider_asset_id;
    const expired = mark.valid_until !== null && upper >= stockInstant(mark.valid_until);
    const boundExpired = [
      mark.historical_admission_until,
      mark.retained_until,
      ...(a?.admissions.map((x) => x.valid_until) ?? []),
    ].some((x) => x !== null && upper >= stockInstant(x));
    const restricted =
      lateRestrictions.has(h.coin_id) ||
      backwards ||
      hashChanged ||
      identityChanged ||
      expired ||
      boundExpired ||
      externalRestriction(client, g, h) ||
      (saved.restrictionAt !== null &&
        at <= saved.restrictionAt &&
        mark.mark_mode !== "unavailable");
    if (a !== null) {
      for (const [k, v] of versions(a))
        saved.versions.set(k, Math.max(saved.versions.get(k) ?? 0, v));
      for (const admission of a.admissions)
        if (!backwards && !hashChanged) saved.hashes.set(admission.product, admission.row_hash);
      if (a.continuity_generation > saved.continuity) {
        saved.continuity = a.continuity_generation;
        saved.sequence = a.status_sequence;
      } else saved.sequence = Math.max(saved.sequence, a.status_sequence);
    }
    if (restricted || mark.mark_mode === "unavailable") {
      saved.restrictionAt =
        saved.restrictionAt !== null && saved.restrictionAt > at ? saved.restrictionAt : at;
      if (restricted) {
        const redacted = hide(h);
        stockChanged ||= redacted !== h;
        return redacted;
      }
    }
    return h;
  });
  if (stockChanged || metalChanged) {
    if (stockChanged) g.serial++;
    const pending = p.pending_bond_cash;
    const metals = p.class_values.metals;
    p = {
      ...p,
      holdings: holdings.map((h) =>
        h.allocation_percent === null ? h : { ...h, allocation_percent: null },
      ),
      valuation_complete: false,
      known_value:
        pending === undefined ? null : knownPortfolioAmounts(p.cash, holdings, pending).known,
      total_value: null,
      total_pl: null,
      total_pl_percent: null,
      cash_allocation_percent: null,
      unvalued_holding_count:
        holdings.filter((h) => h.asset_class !== "bond" && h.mid === null).length +
        (p.unvalued_bond_count ?? 0),
      class_values: {
        ...p.class_values,
        cash: p.cash,
        ...(stockChanged ? { stocks: null } : {}),
        ...(metalChanged ? { metals: null } : {}),
      },
      class_allocation_percent: {
        cash: null,
        stocks: null,
        crypto: null,
        ...(pending === undefined ? {} : { bonds: null }),
        ...(metals === undefined ? {} : { metals: null }),
      },
      prices_as_of: pending === undefined ? p.prices_as_of : oldestPortfolioMark(holdings),
    };
  }
  g.clock = { upper, at: now };
  g.latest[view] = p;
  return p;
}
export function usePortfolio(target: PortfolioTarget | null) {
  const client = useQueryClient();
  const subscribe = useCallback(
    (notify: () => void) => client.getQueryCache().subscribe(notify),
    [client],
  );
  useSyncExternalStore(subscribe, () => eventHistorySession(client).epoch);
  const scope = useMemo(() => financialScope(client, target), [client, target]);
  const email = scope.owner,
    portfolioId = scope.portfolioId,
    epoch = scope.epoch;
  const g = portfolioGuardFor(client, email, portfolioId, epoch);
  const key = useMemo(
    () => ["portfolio", email, portfolioId, epoch] as const,
    [email, portfolioId, epoch],
  );
  const [, tick] = useReducer((x: number) => x + 1, 0);
  const query = useQuery({
    queryKey: key,
    enabled: scope.current(),
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }) => {
      if (target === null || !scope.current()) throw new Error("Portfolio target changed");
      const lifecycle = g.lifecycle,
        serial = g.serial;
      const owner = client.getQueryCache().find({ queryKey: key, exact: true });
      const started = performance.now();
      try {
        const body = await fetchPortfolio(target.portfolioId, signal);
        signal.throwIfAborted();
        if (
          !scope.current() ||
          lifecycle !== g.lifecycle ||
          serial !== g.serial ||
          client.getQueryCache().find({ queryKey: key, exact: true }) !== owner
        )
          throw new Error("Portfolio session changed");
        const received_at = performance.now();
        return projectPortfolio(
          client,
          g,
          {
            ...body,
            transport: { received_at, round_trip_ms: Math.max(0, received_at - started) },
          },
          "detail",
          true,
        );
      } catch (error) {
        if (
          scope.current() &&
          error instanceof ApiError &&
          error.code === "portfolio_unavailable"
        ) {
          g.latest.detail = null;
          revokePortfolioTarget(client, target);
        }
        if (
          scope.current() &&
          lifecycle === g.lifecycle &&
          error instanceof ApiError &&
          error.status === 401
        )
          client.setQueryData(["me"], null);
        throw error;
      }
    },
    refetchInterval: 30_000,
    staleTime: 10_000,
    refetchOnWindowFocus: true,
  });
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined,
      writing = false;
    const update = () => {
      if (writing) return;
      clearTimeout(timer);
      if (!scope.current()) return;
      const cached = client.getQueryData<TimedPortfolio>(key);
      if (cached?.portfolio_id === portfolioId) {
        const safe = projectPortfolio(client, g, cached);
        if (safe !== cached) {
          writing = true;
          client.getQueryCache().find({ queryKey: key, exact: true })?.setState({ data: safe });
          writing = false;
        }
        const delay = portfolioDeadlineDelay(g, safe.holdings);
        if (delay !== undefined) timer = setTimeout(update, delay);
      }
      tick();
    };
    const unsubscribe = client.getQueryCache().subscribe((event) => {
      const [prefix, owner, root, session] = event.query.queryKey;
      if (
        (event.type === "updated" || event.type === "removed") &&
        owner === email &&
        (prefix === "stocks" ||
          (prefix === "portfolioOverview"
            ? root === epoch
            : root === portfolioId && session === epoch)) &&
        ["portfolio", "portfolioOverview", "stockContext", "stocks"].includes(String(prefix))
      )
        update();
    });
    const display = setInterval(update, 1000);
    window.addEventListener("focus", update);
    window.addEventListener("visibilitychange", update);
    update();
    return () => {
      clearTimeout(timer);
      clearInterval(display);
      unsubscribe();
      window.removeEventListener("focus", update);
      window.removeEventListener("visibilitychange", update);
    };
  }, [client, email, portfolioId, epoch, key, g, scope]);
  const cached = client.getQueryData<TimedPortfolio>(key);
  // Cache notifications/timers commit reductions; render never restores an older observer snapshot.
  return {
    ...query,
    data:
      scope.current() && !query.isError && cached?.portfolio_id === portfolioId
        ? cached
        : undefined,
  };
}
