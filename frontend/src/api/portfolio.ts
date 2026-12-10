import { apiFetch } from "./client";
import { isBondIssueKey, validBondFace } from "./bonds";
import { isMetalSymbol, METAL_SOURCE } from "./metals";
import { isPortfolioId, isCanonicalPortfolioName } from "./portfolios";
import { stockTimestamp, stockInstant } from "./stocks";
import {
  isStockAuthority,
  stockExact,
  stockRecord,
  stockFixed,
  STOCK_REFUSALS,
  STOCK_SCALE,
  type AuthorityIdentity,
  type StockRefusal,
} from "./stockTrades";

export type StockMark = {
  mark_mode: "fresh" | "closed" | "halted" | "unavailable";
  valuation_reason: StockRefusal | "available";
  source: "alpaca" | null;
  feed: "iex" | null;
  event_at: string | null;
  collected_at: string | null;
  historical_admission_until: string | null;
  retained_until: string | null;
  valid_until: string | null;
  authority: AuthorityIdentity | null;
  units_safe: boolean;
};
export type PortfolioBondMark = {
  state: "modeled" | "principal_due" | "unavailable";
  reason: string | null;
  source_id: string | null;
  source_version: string | null;
  observed_on: string | null;
  valuation_date: string | null;
  clean_per_100: string | null;
  accrued_per_100: string | null;
  dirty_per_100: string | null;
};
const METAL_VALUATION_REASONS = ["price_missing", "price_expired", "review_unavailable"] as const;
export type MetalValuationReason = (typeof METAL_VALUATION_REASONS)[number];
export function isMetalValuationReason(value: unknown): value is MetalValuationReason {
  return METAL_VALUATION_REASONS.includes(value as MetalValuationReason);
}
export type PortfolioMetalMark =
  | {
      state: "valued";
      reason: null;
      price_date: string;
      basis: "utc_daily_composite_close";
      source: "worldspotrate";
      attribution: string;
      license_url: typeof METAL_SOURCE.license;
      valid_until: string;
      observation_id: string;
      review_revision: string;
    }
  | {
      state: "unavailable";
      reason: MetalValuationReason;
      price_date: null;
      basis: null;
      source: null;
      attribution: null;
      license_url: null;
      valid_until: null;
      observation_id: null;
      review_revision: string | null;
    };
export type PendingBondCash = {
  issue_key: string;
  name: string;
  kind: "coupon" | "principal";
  effective_on: string;
  amount: string;
  included_in_holding_value: boolean;
};
export type PortfolioHolding = {
  symbol: string;
  name: string;
  is_active: boolean;
  asset_class: "crypto" | "stock" | "bond" | "metal";
  coin_id: string;
  catalog_id?: string;
  listing_exchange?: "NYSE" | "NASDAQ";
  provider_asset_id: string | null;
  stock_mark: StockMark | null;
  issue_key?: string;
  bond_mark?: PortfolioBondMark;
  metal_mark?: PortfolioMetalMark;
  quantity: string;
  cost_basis: string;
  average_cost: string | null;
  mid: string | null;
  current_value: string | null;
  unrealized_pl: string | null;
  unrealized_pl_percent: string | null;
  allocation_percent: string | null;
  as_of: string | null;
  age_seconds: number | null;
  status: "fresh" | "aging" | "stale" | "unpriced";
};
export type Portfolio = {
  portfolio_id: string;
  name: string;
  cash: string;
  starting_cash: string;
  total_value: string | null;
  total_pl: string | null;
  total_pl_percent: string | null;
  cash_allocation_percent: string | null;
  valuation_complete: boolean;
  known_value: string | null;
  unvalued_holding_count: number;
  unvalued_bond_count?: number;
  class_values: {
    cash: string;
    stocks: string | null;
    crypto: string | null;
    bonds?: string | null;
    metals?: string | null;
  };
  class_allocation_percent: {
    cash: string | null;
    stocks: string | null;
    crypto: string | null;
    bonds?: string | null;
    metals?: string | null;
  };
  pending_bond_cash?: PendingBondCash[];
  valued_at: string;
  prices_as_of: string | null;
  fresh_seconds: number;
  stale_seconds: number;
  holdings: PortfolioHolding[];
};
const text = (v: unknown): v is string => typeof v === "string" && v.length > 0 && v.length <= 1000;
const unsigned = (v: unknown): v is string => stockFixed(v) !== null;
const decimal = (v: unknown): v is string => stockFixed(v, true) !== null;
const age = (v: unknown): v is number => typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
const nullable = (v: unknown, guard: (v: unknown) => boolean) => v === null || guard(v);
const allocation = (v: unknown) => {
  const n = stockFixed(v);
  return n !== null && n <= 100_000_000_000n;
};
const id = (v: unknown): v is string =>
  typeof v === "string" && /^[1-9]\d{0,18}$/.test(v) && BigInt(v) <= 9223372036854775807n;
const calendarDate = (v: unknown): v is string =>
  typeof v === "string" &&
  /^\d{4}-\d{2}-\d{2}$/.test(v) &&
  !v.startsWith("0000-") &&
  stockTimestamp(v + "T00:00:00Z");
export function isMetalHoldingQuantity(v: unknown): v is string {
  const quantity = stockFixed(v);
  return (
    typeof v === "string" &&
    /^(?:0|[1-9]\d{0,11})(?:\.\d{1,8})?$/.test(v) &&
    quantity !== null &&
    quantity > 0n &&
    quantity % (STOCK_SCALE / 1_000n) === 0n
  );
}

// Model quotes retain the server's full Decimal precision, unlike stock marks.
const QUOTE_PLACES = 128;
const QUOTE_SCALE = 10n ** BigInt(QUOTE_PLACES);
const STOCK_SUBCENTS = 10_000_000n;
const SUBCENTS = QUOTE_SCALE * STOCK_SUBCENTS;
function quoteFixed(v: unknown): bigint | null {
  if (typeof v !== "string" || !/^(?:0|[1-9]\d{0,37})(?:\.\d{1,128})?$/.test(v)) return null;
  const [whole, fraction = ""] = v.split(".");
  return BigInt(whole + fraction.padEnd(QUOTE_PLACES, "0"));
}

function isBondMark(v: unknown): v is PortfolioBondMark {
  if (
    !stockRecord(v) ||
    !stockExact(
      v,
      "state reason source_id source_version observed_on valuation_date clean_per_100 accrued_per_100 dirty_per_100",
    )
  )
    return false;
  const noPrice =
    v.clean_per_100 === null && v.accrued_per_100 === null && v.dirty_per_100 === null;
  if (v.state === "unavailable")
    return (
      text(v.reason) &&
      v.source_id === null &&
      v.source_version === null &&
      v.observed_on === null &&
      v.valuation_date === null &&
      noPrice
    );
  if (
    v.reason !== null ||
    !text(v.source_id) ||
    !text(v.source_version) ||
    !calendarDate(v.observed_on) ||
    !calendarDate(v.valuation_date) ||
    v.observed_on > v.valuation_date
  )
    return false;
  if (v.state === "principal_due") return noPrice;
  const clean = quoteFixed(v.clean_per_100);
  const dirty = quoteFixed(v.dirty_per_100);
  return (
    v.state === "modeled" &&
    (v.source_id === "treasury_cmt" || v.source_id === "treasury_hqm_eom") &&
    clean !== null &&
    clean > 0n &&
    dirty !== null &&
    dirty >= clean &&
    quoteFixed(v.accrued_per_100) !== null
  );
}

function isPendingBondCash(v: unknown): v is PendingBondCash {
  if (
    !stockRecord(v) ||
    !stockExact(v, "issue_key name kind effective_on amount included_in_holding_value") ||
    !isBondIssueKey(v.issue_key) ||
    !text(v.name) ||
    !calendarDate(v.effective_on)
  )
    return false;
  const amount = stockFixed(v.amount);
  return (
    amount !== null &&
    amount > 0n &&
    amount % STOCK_SUBCENTS === 0n &&
    ((v.kind === "coupon" && v.included_in_holding_value === false) ||
      (v.kind === "principal" && v.included_in_holding_value === true))
  );
}

function isMark(v: unknown, catalog: boolean): v is StockMark {
  if (
    !stockRecord(v) ||
    !stockExact(
      v,
      "mark_mode valuation_reason source feed event_at collected_at historical_admission_until retained_until valid_until authority units_safe",
    ) ||
    !["fresh", "closed", "halted", "unavailable"].includes(v.mark_mode as string) ||
    !(
      v.valuation_reason === "available" ||
      STOCK_REFUSALS.includes(v.valuation_reason as StockRefusal)
    ) ||
    typeof v.units_safe !== "boolean"
  )
    return false;
  const fields = [
    "event_at",
    "collected_at",
    "historical_admission_until",
    "retained_until",
    "valid_until",
  ] as const;
  if (v.mark_mode === "unavailable")
    return (
      v.valuation_reason !== "available" &&
      v.source === null &&
      v.feed === null &&
      v.authority === null &&
      fields.every((k) => v[k] === null)
    );
  const authority = isStockAuthority(v.authority) ? v.authority : null;
  if (
    !v.units_safe ||
    v.valuation_reason !== "available" ||
    v.source !== "alpaca" ||
    v.feed !== "iex" ||
    (catalog ? v.authority !== null : authority === null) ||
    !fields.every((k) => stockTimestamp(v[k]))
  )
    return false;
  const event = stockInstant(v.event_at as string),
    collected = stockInstant(v.collected_at as string),
    until = stockInstant(v.valid_until as string);
  return (
    event <= collected &&
    collected < until &&
    until <= stockInstant(v.historical_admission_until as string) &&
    until <= stockInstant(v.retained_until as string) &&
    (authority === null || authority.admissions.every((a) => until <= stockInstant(a.valid_until)))
  );
}

function isMetalMark(v: unknown): v is PortfolioMetalMark {
  if (
    !stockRecord(v) ||
    !stockExact(
      v,
      "state reason price_date basis source attribution license_url valid_until observation_id review_revision",
    )
  )
    return false;
  if (v.state === "unavailable")
    return (
      isMetalValuationReason(v.reason) &&
      nullable(v.review_revision, id) &&
      v.price_date === null &&
      v.basis === null &&
      v.source === null &&
      v.attribution === null &&
      v.license_url === null &&
      v.valid_until === null &&
      v.observation_id === null
    );
  return (
    v.state === "valued" &&
    v.reason === null &&
    calendarDate(v.price_date) &&
    v.basis === "utc_daily_composite_close" &&
    v.source === "worldspotrate" &&
    typeof v.attribution === "string" &&
    v.attribution.trim().length > 0 &&
    v.attribution.length <= 512 &&
    v.license_url === METAL_SOURCE.license &&
    stockTimestamp(v.valid_until) &&
    id(v.observation_id) &&
    id(v.review_revision)
  );
}

const HOLDING_KEYS =
  "symbol name is_active asset_class coin_id provider_asset_id stock_mark quantity cost_basis average_cost mid current_value unrealized_pl unrealized_pl_percent allocation_percent as_of age_seconds status";

function isHolding(
  v: unknown,
  bondAware: boolean,
  metalAware: boolean,
  valuedAt: string,
): v is PortfolioHolding {
  if (!stockRecord(v)) return false;
  const bond = bondAware && v.asset_class === "bond";
  const metal = bondAware && v.asset_class === "metal";
  const catalog = Object.hasOwn(v, "catalog_id");
  const exchange = Object.hasOwn(v, "listing_exchange");
  const quantity = stockFixed(v.quantity);
  const keys =
    HOLDING_KEYS +
    (bond ? " issue_key bond_mark" : "") +
    (metal && metalAware ? " metal_mark" : "") +
    (catalog ? " catalog_id" + (exchange ? " listing_exchange" : "") : "");
  if (
    !stockExact(v, keys) ||
    !text(v.symbol) ||
    !text(v.name) ||
    typeof v.is_active !== "boolean" ||
    !id(v.coin_id) ||
    (!bond && !metal && v.asset_class !== "stock" && v.asset_class !== "crypto") ||
    typeof v.quantity !== "string" ||
    quantity === null ||
    quantity === 0n ||
    !unsigned(v.cost_basis) ||
    !nullable(v.average_cost, unsigned) ||
    !nullable(v.mid, bond ? (mid) => quoteFixed(mid) !== null : unsigned) ||
    !nullable(v.current_value, unsigned) ||
    !nullable(v.unrealized_pl, decimal) ||
    !nullable(v.unrealized_pl_percent, decimal) ||
    !nullable(v.allocation_percent, allocation) ||
    !nullable(v.as_of, stockTimestamp) ||
    !nullable(v.age_seconds, age) ||
    !["fresh", "aging", "stale", "unpriced"].includes(v.status as string)
  )
    return false;
  const unpriced = v.mid === null;
  if (
    unpriced !== (v.current_value === null) ||
    unpriced !== (v.as_of === null) ||
    unpriced !== (v.age_seconds === null) ||
    unpriced !== (v.status === "unpriced") ||
    (unpriced &&
      (v.unrealized_pl !== null ||
        v.unrealized_pl_percent !== null ||
        v.allocation_percent !== null))
  )
    return false;
  if (bond) {
    if (
      catalog ||
      v.stock_mark !== null ||
      v.provider_asset_id !== null ||
      !isBondIssueKey(v.issue_key) ||
      !validBondFace(v.quantity) ||
      v.average_cost === null ||
      !isBondMark(v.bond_mark)
    )
      return false;
    const mark = v.bond_mark;
    if (mark.state === "unavailable") return unpriced && !v.is_active;
    if (unpriced) return false;
    if (mark.state === "principal_due") return !v.is_active && quoteFixed(v.mid) === QUOTE_SCALE;
    return quoteFixed(v.mid)! * 100n === quoteFixed(mark.dirty_per_100);
  }
  if (metal) {
    if (
      catalog ||
      !isMetalSymbol(v.symbol) ||
      !isMetalHoldingQuantity(v.quantity) ||
      v.provider_asset_id !== null ||
      v.stock_mark !== null ||
      v.average_cost === null
    )
      return false;
    if (!metalAware) return unpriced;
    if (!isMetalMark(v.metal_mark)) return false;
    const mark = v.metal_mark;
    if (mark.state === "unavailable") return unpriced;
    const price = quoteFixed(v.mid);
    const basis = stockFixed(v.cost_basis)!;
    return (
      !unpriced &&
      v.is_active === true &&
      price !== null &&
      price > 0n &&
      stockFixed(v.mid)! % 10n === 0n &&
      basis % STOCK_SUBCENTS === 0n &&
      v.status === "fresh" &&
      typeof v.as_of === "string" &&
      v.as_of.slice(0, 10) === mark.price_date &&
      stockInstant(valuedAt) < stockInstant(mark.valid_until) &&
      stockFixed(v.current_value) === stockFixed(roundedMoney(quantity * price)) &&
      stockFixed(v.unrealized_pl, true) ===
        stockFixed(roundedMoney(quantity * price - basis * QUOTE_SCALE), true) &&
      (basis === 0n) === (v.unrealized_pl_percent === null)
    );
  }
  if (v.asset_class === "crypto")
    return (
      !catalog && v.provider_asset_id === null && v.stock_mark === null && v.average_cost !== null
    );
  if (catalog) {
    if (
      !id(v.catalog_id) ||
      v.provider_asset_id !== null ||
      !/^[A-Z0-9][A-Z0-9.$^+/=-]{0,13}$/.test(v.symbol) ||
      (exchange
        ? v.listing_exchange !== "NYSE" && v.listing_exchange !== "NASDAQ"
        : v.is_active || v.symbol !== "STOCK" || v.name !== "Restricted stock" || !unpriced)
    )
      return false;
  } else if (!text(v.provider_asset_id)) {
    return false;
  }
  if (!/^\d{1,12}(?:\.0{1,9})?$/.test(v.quantity) || !isMark(v.stock_mark, catalog)) return false;
  const mark = v.stock_mark;
  if (
    unpriced !== (mark.mark_mode === "unavailable") ||
    (!mark.units_safe && v.average_cost !== null)
  )
    return false;
  return unpriced || (v.as_of === mark.event_at && v.average_cost !== null);
}

function roundedMoney(value: bigint): string {
  if (value < 0n) return "-" + roundedMoney(-value);
  let cents = value / SUBCENTS;
  const remainder = (value % SUBCENTS) * 2n;
  if (remainder > SUBCENTS || (remainder === SUBCENTS && cents % 2n !== 0n)) cents++;
  return (cents / 100n).toString() + "." + (cents % 100n).toString().padStart(2, "0");
}

/** Sum admitted position marks and detached cash before rounding at the response boundary. */
export function knownPortfolioAmounts(
  cash: string,
  holdings: readonly PortfolioHolding[],
  pending: readonly PendingBondCash[],
  startingCash = "0.00",
) {
  const values = { stock: 0n, crypto: 0n, bond: 0n, metal: 0n };
  for (const holding of holdings) {
    if (holding.mid === null) continue;
    values[holding.asset_class] += stockFixed(holding.quantity)! * quoteFixed(holding.mid)!;
  }
  for (const item of pending)
    if (!item.included_in_holding_value) values.bond += stockFixed(item.amount)! * QUOTE_SCALE;
  const raw =
    stockFixed(cash)! * QUOTE_SCALE + values.stock + values.crypto + values.bond + values.metal;
  return {
    known: roundedMoney(raw),
    totalPl: roundedMoney(raw - stockFixed(startingCash)! * QUOTE_SCALE),
    stocks: roundedMoney(values.stock),
    crypto: roundedMoney(values.crypto),
    bonds: roundedMoney(values.bond),
    metals: roundedMoney(values.metal),
  };
}

export function oldestPortfolioMark(holdings: readonly PortfolioHolding[]): string | null {
  let oldest: string | null = null;
  for (const { as_of } of holdings)
    if (as_of !== null && (oldest === null || stockInstant(as_of) < stockInstant(oldest)))
      oldest = as_of;
  return oldest;
}

function consistentBondFacts(
  p: Portfolio,
  bondCount: number,
  amounts: ReturnType<typeof knownPortfolioAmounts>,
): boolean {
  const holdings = p.holdings.filter((h) => h.asset_class === "bond");
  const pending = p.pending_bond_cash!;
  const byIssue = new Map(holdings.map((h) => [h.issue_key, h]));
  if (
    byIssue.size !== holdings.length ||
    holdings.filter((h) => h.mid === null).length > bondCount ||
    (p.class_values.bonds === null) !== bondCount > 0
  )
    return false;
  const seen = new Set<string>();
  const parIssues = new Set<string>();
  for (const item of pending) {
    const slot = item.issue_key + "/" + item.kind + "/" + item.effective_on;
    if (seen.has(slot)) return false;
    seen.add(slot);
    if (item.kind === "principal") {
      const holding = byIssue.get(item.issue_key);
      if (
        holding?.bond_mark?.state !== "principal_due" ||
        parIssues.has(item.issue_key) ||
        stockFixed(holding.quantity) !== stockFixed(item.amount) ||
        stockFixed(holding.current_value) !== stockFixed(item.amount)
      )
        return false;
      parIssues.add(item.issue_key);
    }
  }
  if (holdings.some((h) => h.bond_mark?.state === "principal_due" && !parIssues.has(h.issue_key!)))
    return false;
  return (
    stockFixed(p.known_value) === stockFixed(amounts.known) &&
    (bondCount > 0 || stockFixed(p.class_values.bonds) === stockFixed(amounts.bonds))
  );
}

export function isPortfolio(v: unknown): v is Portfolio {
  if (!stockRecord(v)) return false;
  const hasBondCount = Object.hasOwn(v, "unvalued_bond_count");
  const bondAware = Object.hasOwn(v, "pending_bond_cash");
  const metalAware = stockRecord(v.class_values) && Object.hasOwn(v.class_values, "metals");
  const classKeys =
    "cash stocks crypto" + (bondAware ? " bonds" : "") + (metalAware ? " metals" : "");
  if (
    !stockExact(
      v,
      "portfolio_id name cash starting_cash total_value total_pl total_pl_percent cash_allocation_percent valuation_complete known_value unvalued_holding_count class_values class_allocation_percent valued_at prices_as_of fresh_seconds stale_seconds holdings" +
        (hasBondCount ? " unvalued_bond_count" : "") +
        (bondAware ? " pending_bond_cash" : ""),
    ) ||
    !isPortfolioId(v.portfolio_id) ||
    !isCanonicalPortfolioName(v.name) ||
    !unsigned(v.cash) ||
    !unsigned(v.starting_cash) ||
    !unsigned(v.known_value) ||
    !nullable(v.total_value, unsigned) ||
    !nullable(v.total_pl, decimal) ||
    !nullable(v.total_pl_percent, decimal) ||
    !nullable(v.cash_allocation_percent, allocation) ||
    typeof v.valuation_complete !== "boolean" ||
    !age(v.unvalued_holding_count) ||
    (hasBondCount && !age(v.unvalued_bond_count)) ||
    !stockTimestamp(v.valued_at) ||
    !nullable(v.prices_as_of, stockTimestamp) ||
    !age(v.fresh_seconds) ||
    !age(v.stale_seconds) ||
    v.fresh_seconds > v.stale_seconds ||
    !Array.isArray(v.holdings) ||
    v.holdings.length > 1000 ||
    !v.holdings.every((h) => isHolding(h, bondAware, metalAware, v.valued_at as string)) ||
    (metalAware && !bondAware) ||
    (bondAware &&
      (!Array.isArray(v.pending_bond_cash) || !v.pending_bond_cash.every(isPendingBondCash))) ||
    !stockRecord(v.class_values) ||
    !stockExact(v.class_values, classKeys) ||
    !unsigned(v.class_values.cash) ||
    !nullable(v.class_values.stocks, unsigned) ||
    !nullable(v.class_values.crypto, unsigned) ||
    (bondAware && !nullable(v.class_values.bonds, unsigned)) ||
    (metalAware && !nullable(v.class_values.metals, unsigned)) ||
    !stockRecord(v.class_allocation_percent) ||
    !stockExact(v.class_allocation_percent, classKeys) ||
    !Object.values(v.class_allocation_percent).every((x) => nullable(x, allocation))
  )
    return false;
  const p = v as unknown as Portfolio;
  const bondCount = p.unvalued_bond_count ?? 0;
  const metalHoldings = metalAware ? p.holdings.filter((h) => h.asset_class === "metal") : [];
  const unvalued =
    p.holdings.filter((h) => h.mid === null && h.asset_class !== "bond").length + bondCount;
  if (
    new Set(p.holdings.map((h) => h.coin_id)).size !== p.holdings.length ||
    new Set(metalHoldings.map((h) => h.symbol)).size !== metalHoldings.length ||
    unvalued !== p.unvalued_holding_count ||
    p.valuation_complete !== (unvalued === 0) ||
    stockFixed(p.class_values.cash) !== stockFixed(p.cash)
  )
    return false;
  const amounts = knownPortfolioAmounts(
    p.cash,
    p.holdings,
    p.pending_bond_cash ?? [],
    p.starting_cash,
  );
  if (bondAware && !consistentBondFacts(p, bondCount, amounts)) return false;
  if (p.holdings.some((h) => h.as_of !== null && stockInstant(h.as_of) > stockInstant(p.valued_at)))
    return false;
  for (const [asset, key] of [
    ["stock", "stocks"],
    ["crypto", "crypto"],
    ["metal", "metals"],
  ] as const) {
    if (asset === "metal" && !metalAware) continue;
    if (
      (p.class_values[key] === null) !==
        p.holdings.some((h) => h.asset_class === asset && h.mid === null) ||
      (metalAware &&
        p.class_values[key] !== null &&
        stockFixed(p.class_values[key]) !== stockFixed(amounts[key]))
    )
      return false;
  }
  const allocations = [
    p.cash_allocation_percent,
    ...Object.values(p.class_allocation_percent),
    ...p.holdings.map((h) => h.allocation_percent),
  ];
  if (!p.valuation_complete)
    return (
      p.total_value === null &&
      p.total_pl === null &&
      p.total_pl_percent === null &&
      allocations.every((x) => x === null)
    );
  if (
    p.total_value === null ||
    p.total_pl === null ||
    stockFixed(p.total_value) !== stockFixed(p.known_value) ||
    stockFixed(p.total_pl, true) !==
      (metalAware
        ? stockFixed(amounts.totalPl, true)
        : stockFixed(p.total_value)! - stockFixed(p.starting_cash)!) ||
    (stockFixed(p.starting_cash) === 0n) !== (p.total_pl_percent === null)
  )
    return false;
  return stockFixed(p.total_value) === 0n &&
    !p.holdings.some((h) => h.mid !== null && quoteFixed(h.mid)! > 0n)
    ? allocations.every((x) => x === null)
    : allocations.every((x) => x !== null) &&
        stockFixed(p.cash_allocation_percent) === stockFixed(p.class_allocation_percent.cash);
}
export async function fetchPortfolio(
  portfolioId: string,
  signal?: AbortSignal,
): Promise<Portfolio> {
  signal?.throwIfAborted();
  if (!isPortfolioId(portfolioId)) throw new Error("Invalid portfolio target");
  const body = await apiFetch(`/api/v2/portfolios/${encodeURIComponent(portfolioId)}`, {
    signal,
    cache: "no-store",
  });
  if (!isPortfolio(body) || body.portfolio_id !== portfolioId)
    throw new Error("Unexpected portfolio response");
  signal?.throwIfAborted();
  return body;
}
