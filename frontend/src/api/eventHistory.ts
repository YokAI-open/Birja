import { apiFetch } from "./client";
import { isBondIssueKey, type BondMark } from "./bonds";
import {
  isMetalSymbol,
  METAL_NAMES,
  metalDecimal,
  type MetalMark,
  type MetalSymbol,
} from "./metals";
import { isPortfolioId } from "./portfolios";
import {
  DEFAULT_EVENT_HISTORY_FILTERS,
  historyActivities,
  historyAssets,
  isPortfolioHistoryCursor,
  type EventHistoryFilters,
} from "./history";

type EventBase<K extends string, A extends Exclude<EventHistoryFilters["asset"], "all">> = {
  kind: K;
  /** Stable public identity, kind + ':' + canonical source bigint. */
  id: string;
  recorded_at: string;
  asset_type: A;
  symbol: string;
  name: string;
  cash_delta: string;
  catalog_id?: string;
};
export type EventTrade = EventBase<"trade", "crypto" | "stock"> & {
  side: "buy" | "sell";
  quantity: string;
  exec_price: string;
  fee: string;
  filled_at: string;
  source: "alpaca" | null;
  feed: "iex" | null;
  quote_at: string | null;
};
export type DividendTerms = {
  eligible_quantity: string;
  rate: string;
  cutoff: string;
  ex_date: string | null;
  record_date: string | null;
  payable_date: string;
};
export type EventDividend = EventBase<"dividend", "stock"> &
  DividendTerms & {
    payment_reference: string;
    credited_amount: string;
    credited_at: string;
  };
export type EventSplit = EventBase<"split", "stock"> & {
  ratio_new: string;
  ratio_old: string;
  quantity_before: string;
  quantity_after: string;
  cost_basis_before: string;
  cost_basis_after: string;
  effective_at: string;
};
export type EventDividendCorrection = EventBase<"dividend_correction", "stock"> & {
  payment_reference: string;
  decision_reference: string;
  outcome: "applied" | "held_uncertain" | "held_unaffordable" | "verified_no_change";
  reason: "target_applied" | "terms_unverified" | "insufficient_cash" | "target_unchanged";
  desired_total: string | null;
  cumulative_applied_before: string;
  proposed_delta: string | null;
  applied_delta: string;
  /** Null means no current verified terms; never a fabricated zero entitlement. */
  terms: DividendTerms | null;
  /** Bounded, owner-filtered immutable original, including when outside this page. */
  original: EventDividend;
};
type BondEvent<K extends "bond_trade" | "coupon" | "principal"> = Omit<
  EventBase<K, "bond">,
  "catalog_id"
> & {
  issue_key: string;
  effective_on: string;
  /** Whole USD face, distinct from cash and price per $100. */
  face: string;
};
type BondFillPrice = {
  price_kind: "modeled";
  model_version: BondMark["model_version"];
  clean_per_100: string;
  accrued_per_100: string;
  dirty_per_100: string;
  source_id: string;
  source_version: string;
  observed_on: string;
};
export type EventBondTrade = BondEvent<"bond_trade"> & {
  side: "buy" | "sell";
  filled_at: string;
  price: BondFillPrice;
};
export type EventBondCoupon = BondEvent<"coupon"> & { coupon_percent: string };
export type EventBondPrincipal = BondEvent<"principal"> & { retired_cost_basis: string };
export type EventMetalTrade = Omit<EventBase<"metal_trade", "metal">, "catalog_id" | "symbol"> & {
  symbol: MetalSymbol;
  side: "buy" | "sell";
  quantity: string;
  filled_at: string;
  mark: MetalMark;
};
export type EventHistoryItem =
  | EventTrade
  | EventDividend
  | EventSplit
  | EventDividendCorrection
  | EventBondTrade
  | EventBondCoupon
  | EventBondPrincipal
  | EventMetalTrade;
export type EventHistoryPage = { items: EventHistoryItem[]; next_cursor: string | null };

const record = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const exact = (v: Record<string, unknown>, keys: string) =>
  Object.keys(v).length === keys.split(" ").length &&
  keys.split(" ").every((k) => Object.hasOwn(v, k));
const text = (v: unknown, max: number): v is string =>
  typeof v === "string" &&
  v.trim().length > 0 &&
  v.length <= max &&
  [...v].every((c) => c.charCodeAt(0) >= 32 && c.charCodeAt(0) !== 127);
const id = (v: unknown): v is string =>
  typeof v === "string" && /^[1-9][0-9]{0,18}$/.test(v) && BigInt(v) <= 9223372036854775807n;
const publicId = (v: unknown, kind: string): v is string =>
  typeof v === "string" && v.startsWith(kind + ":") && id(v.slice(kind.length + 1));
function timestamp(v: unknown): v is string {
  if (
    typeof v !== "string" ||
    !/^[1-9][0-9]{3}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/.test(v)
  )
    return false;
  const d = new Date(v);
  return Number.isFinite(d.getTime()) && d.toISOString().slice(0, 19) === v.slice(0, 19);
}
const instant = (v: string) => {
  const [base, fraction = ""] = v.slice(0, -1).split(".");
  return BigInt(new Date(base + "Z").getTime()) * 1000n + BigInt(fraction.padEnd(6, "0"));
};
const dateOnly = (v: unknown): v is string =>
  typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && timestamp(v + "T00:00:00Z");
const SCALE = 100000000n,
  CENT = 1000000n,
  MAX = 99999999999999999999n;
/** Bounded NUMERIC(20,8) decoding for wire integrity only, never a client credit. */
function fixed(v: unknown, signed = false): bigint | null {
  if (
    typeof v !== "string" ||
    !/^-?(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?$/.test(v) ||
    (!signed && v.startsWith("-"))
  )
    return null;
  const negative = v.startsWith("-");
  const [whole, fraction = ""] = (negative ? v.slice(1) : v).split(".");
  const n = BigInt(whole + fraction.padEnd(8, "0"));
  if (n > MAX || (negative && n === 0n)) return null;
  return negative ? -n : n;
}
function cents(v: unknown, signed = false): bigint | null {
  const n = fixed(v, signed);
  return n !== null && n % CENT === 0n ? n : null;
}
function shares(v: unknown): bigint | null {
  const n = fixed(v);
  return n !== null && n % SCALE === 0n ? n / SCALE : null;
}
function roundedHalfEven(value: bigint, divisor: bigint): bigint {
  const q = value / divisor;
  const r = (value % divisor) * 2n;
  return q + (r > divisor || (r === divisor && q % 2n !== 0n) ? 1n : 0n);
}
const baseKeys = "kind id recorded_at asset_type symbol name cash_delta";
const termKeys = "eligible_quantity rate cutoff ex_date record_date payable_date";
const eventKeys = (v: Record<string, unknown>, fields: string) =>
  exact(v, baseKeys + (Object.hasOwn(v, "catalog_id") ? " catalog_id " : " ") + fields);
function terms(v: Record<string, unknown>): boolean {
  return (
    shares(v.eligible_quantity) !== null &&
    fixed(v.rate) !== null &&
    timestamp(v.cutoff) &&
    (v.ex_date === null || dateOnly(v.ex_date)) &&
    (v.record_date === null || dateOnly(v.record_date)) &&
    dateOnly(v.payable_date)
  );
}
function roundedTarget(v: Record<string, unknown>): bigint {
  return roundedHalfEven(shares(v.eligible_quantity)! * fixed(v.rate)!, CENT) * CENT;
}
function base(v: Record<string, unknown>): boolean {
  const catalog = Object.hasOwn(v, "catalog_id");
  return (
    typeof v.kind === "string" &&
    publicId(v.id, v.kind) &&
    timestamp(v.recorded_at) &&
    (v.asset_type === "crypto" ||
      v.asset_type === "stock" ||
      v.asset_type === "bond" ||
      v.asset_type === "metal") &&
    typeof v.symbol === "string" &&
    (catalog
      ? v.asset_type === "stock" &&
        id(v.catalog_id) &&
        /^[A-Z0-9][A-Z0-9.$^+/=-]{0,13}$/.test(v.symbol)
      : /^[A-Z][A-Z0-9.-]{0,19}$/.test(v.symbol)) &&
    text(v.name, 256) &&
    cents(v.cash_delta, true) !== null
  );
}

const UTC_DAY_MICROSECONDS = 86_400_000_000n;
function metalMarkInstant(value: unknown): bigint | null {
  const utc = typeof value === "string" ? value.replace(/\+00:00$/, "Z") : value;
  return timestamp(utc) ? instant(utc) : null;
}

function metalItem(v: Record<string, unknown>): boolean {
  const { mark } = v;
  if (
    v.kind !== "metal_trade" ||
    !exact(v, baseKeys + " side quantity filled_at mark") ||
    !isMetalSymbol(v.symbol) ||
    v.name !== METAL_NAMES[v.symbol] ||
    (v.side !== "buy" && v.side !== "sell") ||
    !timestamp(v.filled_at) ||
    !/\.\d{6}Z$/.test(v.filled_at) ||
    v.filled_at !== v.recorded_at ||
    typeof v.quantity !== "string" ||
    !/\.\d{3}$/.test(v.quantity) ||
    typeof v.cash_delta !== "string" ||
    !/\.\d{2}$/.test(v.cash_delta) ||
    !record(mark) ||
    !exact(mark, "quote_id price price_date observed_at published_at source mode basis") ||
    !id(mark.quote_id) ||
    typeof mark.price !== "string" ||
    !/^(?:0|[1-9]\d{0,11})(?:\.\d{1,64})?$/.test(mark.price) ||
    !dateOnly(mark.price_date) ||
    mark.source !== "worldspotrate" ||
    mark.mode !== "daily_reference" ||
    mark.basis !== "utc_daily_composite_close"
  )
    return false;

  const price = fixed(metalDecimal(mark.price));
  const quantity = fixed(v.quantity);
  if (price === null || price <= 0n || quantity === null || quantity <= 0n) return false;
  const observed = instant(mark.price_date + "T00:00:00Z");
  const published = metalMarkInstant(mark.published_at);
  if (
    metalMarkInstant(mark.observed_at) !== observed ||
    published === null ||
    published < observed + UTC_DAY_MICROSECONDS ||
    published >= observed + 2n * UTC_DAY_MICROSECONDS ||
    published > instant(v.filled_at)
  )
    return false;

  const total = roundedHalfEven(quantity * price, SCALE * CENT) * CENT;
  return total > 0n && cents(v.cash_delta, true) === (v.side === "buy" ? -total : total);
}

const BOND_PRICE_DIGITS = 100;
const BOND_PRICE_SCALE = 10n ** BigInt(BOND_PRICE_DIGITS);
// The server permits model components to differ at sub-48-digit precision.
const BOND_PRICE_TOLERANCE = BOND_PRICE_SCALE / 10n ** 48n;
function bondPriceFixed(v: unknown): bigint | null {
  if (typeof v !== "string" || !/^(?:0|[1-9][0-9]{0,13})(?:\.[0-9]{1,100})?$/.test(v)) return null;
  const [whole, fraction = ""] = v.split(".");
  return BigInt(whole + fraction.padEnd(BOND_PRICE_DIGITS, "0"));
}
const bondTimestamp = (v: unknown): v is string => timestamp(v) && /\.\d{6}Z$/.test(v);
const newYorkCalendar = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
function newYorkDate(v: string): string {
  const parts = newYorkCalendar.formatToParts(new Date(v));
  const value = (type: "year" | "month" | "day") => parts.find((p) => p.type === type)?.value;
  return `${value("year")}-${value("month")}-${value("day")}`;
}
function lockedDirtyPrice(price: unknown, effectiveOn: string): bigint | null {
  if (
    !record(price) ||
    !exact(
      price,
      "price_kind model_version clean_per_100 accrued_per_100 dirty_per_100 source_id source_version observed_on",
    ) ||
    price.price_kind !== "modeled" ||
    (price.model_version !== "treasury_cmt_ytm_v1" &&
      price.model_version !== "corporate_hqm_spot_v1") ||
    !text(price.source_id, 512) ||
    !text(price.source_version, 512) ||
    !dateOnly(price.observed_on) ||
    price.observed_on > effectiveOn
  )
    return null;
  const clean = bondPriceFixed(price.clean_per_100);
  const accrued = bondPriceFixed(price.accrued_per_100);
  const dirty = bondPriceFixed(price.dirty_per_100);
  if (clean === null || clean <= 0n || accrued === null || dirty === null || dirty <= 0n)
    return null;
  const difference = dirty - clean - accrued;
  return difference > -BOND_PRICE_TOLERANCE && difference < BOND_PRICE_TOLERANCE ? dirty : null;
}
function bondItem(v: Record<string, unknown>): boolean {
  const face = shares(v.face);
  if (
    !isBondIssueKey(v.issue_key) ||
    !dateOnly(v.effective_on) ||
    !bondTimestamp(v.recorded_at) ||
    v.effective_on > newYorkDate(v.recorded_at) ||
    face === null ||
    face <= 0n
  )
    return false;
  const keys = baseKeys + " issue_key effective_on face";
  const cash = cents(v.cash_delta, true)!;
  if (v.kind === "principal")
    return (
      exact(v, keys + " retired_cost_basis") &&
      cents(v.retired_cost_basis) !== null &&
      cash === face * SCALE
    );
  if (v.kind === "coupon") {
    const rate = bondPriceFixed(v.coupon_percent);
    return (
      exact(v, keys + " coupon_percent") &&
      rate !== null &&
      rate > 0n &&
      rate < 100n * BOND_PRICE_SCALE &&
      cash > 0n &&
      cash === roundedHalfEven(rate * face, 2n * BOND_PRICE_SCALE) * CENT
    );
  }
  if (
    v.kind !== "bond_trade" ||
    !exact(v, keys + " side filled_at price") ||
    (v.side !== "buy" && v.side !== "sell") ||
    !bondTimestamp(v.filled_at) ||
    v.filled_at > v.recorded_at ||
    v.effective_on !== newYorkDate(v.filled_at)
  )
    return false;
  const dirty = lockedDirtyPrice(v.price, v.effective_on);
  if (dirty === null) return false;
  const total = roundedHalfEven(face * dirty, BOND_PRICE_SCALE) * CENT;
  return total > 0n && cash === (v.side === "buy" ? -total : total);
}
function dividend(v: unknown): v is EventDividend {
  if (
    !record(v) ||
    !base(v) ||
    !eventKeys(v, termKeys + " payment_reference credited_amount credited_at") ||
    v.kind !== "dividend" ||
    v.asset_type !== "stock" ||
    !terms(v) ||
    v.payment_reference !== v.id ||
    cents(v.credited_amount) === null ||
    !timestamp(v.credited_at)
  )
    return false;
  return (
    cents(v.cash_delta, true) === cents(v.credited_amount) &&
    roundedTarget(v) === cents(v.credited_amount) &&
    instant(v.cutoff as string) <= instant(v.credited_at) &&
    instant(v.credited_at) <= instant(v.recorded_at as string)
  );
}
function item(v: unknown): v is EventHistoryItem {
  if (!record(v) || !base(v)) return false;
  if (v.asset_type === "bond") return bondItem(v);
  if (v.asset_type === "metal") return metalItem(v);
  if (v.kind === "dividend") return dividend(v);
  if (v.kind === "trade") {
    if (
      !eventKeys(v, "side quantity exec_price fee filled_at source feed quote_at") ||
      (v.side !== "buy" && v.side !== "sell") ||
      fixed(v.quantity) === null ||
      fixed(v.quantity)! <= 0n ||
      fixed(v.exec_price) === null ||
      fixed(v.exec_price)! <= 0n ||
      cents(v.fee) === null ||
      !timestamp(v.filled_at)
    )
      return false;
    return (
      instant(v.filled_at) <= instant(v.recorded_at as string) &&
      (v.side === "buy" ? cents(v.cash_delta, true)! < 0n : cents(v.cash_delta, true)! >= 0n) &&
      (v.asset_type === "stock"
        ? shares(v.quantity) !== null &&
          cents(v.fee) === 0n &&
          v.source === "alpaca" &&
          v.feed === "iex" &&
          timestamp(v.quote_at) &&
          instant(v.quote_at) <= instant(v.filled_at)
        : v.source === null && v.feed === null && v.quote_at === null)
    );
  }
  if (v.kind === "split") {
    if (
      !eventKeys(
        v,
        "ratio_new ratio_old quantity_before quantity_after cost_basis_before cost_basis_after effective_at",
      ) ||
      v.asset_type !== "stock" ||
      cents(v.cash_delta, true) !== 0n ||
      shares(v.ratio_new) === null ||
      shares(v.ratio_old) === null ||
      shares(v.ratio_old)! <= 0n ||
      shares(v.ratio_new)! <= shares(v.ratio_old)! ||
      shares(v.quantity_before) === null ||
      shares(v.quantity_before)! <= 0n ||
      shares(v.quantity_after) === null ||
      fixed(v.cost_basis_before) === null ||
      fixed(v.cost_basis_after) !== fixed(v.cost_basis_before) ||
      !timestamp(v.effective_at)
    )
      return false;
    return (
      shares(v.quantity_before)! * shares(v.ratio_new)! ===
        shares(v.quantity_after)! * shares(v.ratio_old)! &&
      instant(v.effective_at) <= instant(v.recorded_at as string)
    );
  }
  if (
    v.kind !== "dividend_correction" ||
    v.asset_type !== "stock" ||
    !eventKeys(
      v,
      "payment_reference decision_reference outcome reason desired_total cumulative_applied_before proposed_delta applied_delta terms original",
    ) ||
    !dividend(v.original) ||
    v.catalog_id !== v.original.catalog_id ||
    v.payment_reference !== v.original.id ||
    v.decision_reference !== v.id ||
    instant(v.original.recorded_at) > instant(v.recorded_at as string) ||
    cents(v.cumulative_applied_before) === null ||
    cents(v.applied_delta, true) === null ||
    cents(v.cash_delta, true) !== cents(v.applied_delta, true)
  )
    return false;
  if (v.outcome === "held_uncertain")
    return (
      v.reason === "terms_unverified" &&
      v.terms === null &&
      v.desired_total === null &&
      v.proposed_delta === null &&
      cents(v.applied_delta, true) === 0n
    );
  if (
    !record(v.terms) ||
    !exact(v.terms, termKeys) ||
    !terms(v.terms) ||
    cents(v.desired_total) === null ||
    cents(v.proposed_delta, true) === null ||
    roundedTarget(v.terms) !== cents(v.desired_total) ||
    cents(v.desired_total)! - cents(v.cumulative_applied_before)! !== cents(v.proposed_delta, true)
  )
    return false;
  if (v.outcome === "applied")
    return (
      v.reason === "target_applied" &&
      cents(v.applied_delta, true) !== 0n &&
      cents(v.applied_delta, true) === cents(v.proposed_delta, true)
    );
  if (v.outcome === "verified_no_change")
    return (
      v.reason === "target_unchanged" &&
      cents(v.proposed_delta, true) === 0n &&
      cents(v.applied_delta, true) === 0n
    );
  return (
    v.outcome === "held_unaffordable" &&
    v.reason === "insufficient_cash" &&
    cents(v.proposed_delta, true)! < 0n &&
    cents(v.applied_delta, true) === 0n
  );
}
export function isEventHistoryPage(
  value: unknown,
  portfolioId?: string,
  filters: EventHistoryFilters = DEFAULT_EVENT_HISTORY_FILTERS,
): value is EventHistoryPage {
  return (
    record(value) &&
    exact(value, "items next_cursor") &&
    Array.isArray(value.items) &&
    value.items.length <= 100 &&
    value.items.every(
      (event) =>
        item(event) &&
        (filters.asset === "all" || event.asset_type === filters.asset) &&
        (filters.activity === "all" ||
          (event.kind === "trade" || event.kind === "bond_trade" || event.kind === "metal_trade"
            ? event.side === filters.activity
            : event.kind === filters.activity ||
              (filters.activity === "dividend" && event.kind === "dividend_correction"))),
    ) &&
    new Set(value.items.map((v) => v.id)).size === value.items.length &&
    (value.next_cursor === null ||
      isPortfolioHistoryCursor(value.next_cursor, "mixed", portfolioId, filters))
  );
}

export async function fetchEventHistory(
  portfolioId: string,
  {
    cursor,
    limit,
    activity = "all",
    asset = "all",
  }: Partial<EventHistoryFilters> & { cursor?: string; limit?: number } = {},
  signal?: AbortSignal,
): Promise<EventHistoryPage> {
  signal?.throwIfAborted();
  if (!isPortfolioId(portfolioId)) throw new Error("Invalid portfolio target");
  const filters = { activity, asset };
  if (
    !historyActivities.includes(activity) ||
    !historyAssets.includes(asset) ||
    (cursor !== undefined && !isPortfolioHistoryCursor(cursor, "mixed", portfolioId, filters)) ||
    (limit !== undefined && (!Number.isSafeInteger(limit) || limit < 1 || limit > 100))
  )
    throw new Error("Invalid event history request");
  const params = new URLSearchParams();
  if (cursor !== undefined) params.set("cursor", cursor);
  if (limit !== undefined) params.set("limit", String(limit));
  if (activity !== "all") params.set("activity", activity);
  if (asset !== "all") params.set("asset", asset);
  const query = params.toString();
  const body = await apiFetch(
    `/api/v2/portfolios/${encodeURIComponent(portfolioId)}/event-history${query ? `?${query}` : ""}`,
    {
      signal,
      cache: "no-store",
    },
  );
  if (!isEventHistoryPage(body, portfolioId, filters) || body.items.length > (limit ?? 25))
    throw new Error("Unexpected event history response");
  signal?.throwIfAborted();
  return body;
}
