import { ApiError, apiFetch, guardedJsonRequest } from "./client";
import { isPortfolioId } from "./portfolios";
import type { Side } from "./trades";

export const METAL_NAMES = { XAU: "Gold", XAG: "Silver", XPT: "Platinum" } as const;
export type MetalSymbol = keyof typeof METAL_NAMES;
const symbols: MetalSymbol[] = ["XAU", "XAG", "XPT"];
const marketStates = [
  "ready",
  "publication_pending",
  "price_expired",
  "review_unavailable",
  "price_missing",
] as const;
type MarketState = (typeof marketStates)[number];

export const METAL_SOURCE = {
  data: "https://worldspotrate.com/data/",
  license: "https://creativecommons.org/licenses/by/4.0/",
} as const;

export type MetalMark = Readonly<{
  quote_id: string;
  price: string;
  price_date: string;
  observed_at: string;
  published_at: string;
  source: "worldspotrate";
  mode: "daily_reference";
  basis: "utc_daily_composite_close";
}>;

export type MetalMarket = Readonly<{
  symbol: MetalSymbol;
  name: string;
  state: MarketState;
  as_of: string;
  valid_until: string | null;
  mark: MetalMark | null;
}>;

export type MetalTradeContext = Readonly<{
  portfolio_id: string;
  metal: MetalMarket;
  cash: string;
  held_quantity: string;
}>;

export type MetalOrder = Readonly<{ side: Side; quantity: string }>;
export type MetalAttempt = MetalOrder &
  Readonly<{ preview_token: string; idempotency_key: string }>;

type MetalExecution = MetalOrder &
  Readonly<{
    portfolio_id: string;
    symbol: MetalSymbol;
    name: string;
    cash_before: string;
    cash_delta: string;
    cash_after: string;
    quantity_before: string;
    quantity_after: string;
    mark: MetalMark;
  }>;

export type MetalPreview = MetalExecution &
  Readonly<{
    preview_token: string;
    as_of: string;
    valid_until: string;
  }>;

export type MetalReceipt = MetalExecution &
  Readonly<{
    trade_id: string;
    idempotency_key: string;
    executed_at: string;
  }>;

const unexpected = () => new Error("Unexpected metal response");
const noStore = { cache: "no-store" } as const;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const token = /^\d{1,16}\.[a-f0-9]{64}$/;
const cash = /^(?:0|[1-9]\d{0,11})\.\d{2}$/;
const signedCash = /^-?(?:0|[1-9]\d{0,11})\.\d{2}$/;
const ounces = /^(?:0|[1-9]\d{0,11})\.\d{3}$/;
const isMatch = (value: unknown, pattern: RegExp): value is string =>
  typeof value === "string" && pattern.test(value);
const units = (amount: string) => BigInt(amount.replace(".", ""));

function record(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw unexpected();
  return value as Record<string, unknown>;
}

export function isMetalSymbol(value: unknown): value is MetalSymbol {
  return value === "XAU" || value === "XAG" || value === "XPT";
}

export const metalDecimal = (value: string) =>
  value.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");

export function validMetalQuantity(value: unknown): value is string {
  return (
    isMatch(value, /^(?:0|[1-9]\d{0,11})(?:\.\d{1,8})?$/) &&
    isMatch(metalDecimal(value), /^(?:0|[1-9]\d{0,11})(?:\.\d{1,3})?$/) &&
    metalDecimal(value) !== "0"
  );
}

function calendarDate(value: unknown): value is string {
  if (!isMatch(value, /^\d{4}-\d{2}-\d{2}$/)) return false;
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === value;
}

function instant(value: unknown): value is string {
  return (
    isMatch(value, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/) &&
    calendarDate(value.slice(0, 10)) &&
    Number.isFinite(Date.parse(value))
  );
}

function parseMark(value: unknown): MetalMark {
  const mark = record(value);
  if (
    !isPortfolioId(mark.quote_id) ||
    !isMatch(mark.price, /^(?:0|[1-9]\d{0,11})(?:\.\d{1,64})?$/) ||
    !isMatch(metalDecimal(mark.price), /^(?:0|[1-9]\d{0,11})(?:\.\d{1,8})?$/) ||
    metalDecimal(mark.price) === "0" ||
    mark.source !== "worldspotrate" ||
    mark.mode !== "daily_reference" ||
    mark.basis !== "utc_daily_composite_close" ||
    !calendarDate(mark.price_date) ||
    !instant(mark.observed_at) ||
    !instant(mark.published_at) ||
    Date.parse(mark.observed_at) !== Date.parse(mark.price_date) ||
    Date.parse(mark.published_at) < Date.parse(mark.observed_at) + 86_400_000
  )
    throw unexpected();
  return mark as MetalMark;
}

function parseMarket(value: unknown, symbol: MetalSymbol): MetalMarket {
  const market = record(value);
  const deadline = market.valid_until;
  if (
    market.symbol !== symbol ||
    market.name !== METAL_NAMES[symbol] ||
    !marketStates.some((state) => state === market.state) ||
    !instant(market.as_of) ||
    (deadline !== null &&
      (!instant(deadline) || Date.parse(deadline) <= Date.parse(market.as_of))) ||
    (market.state === "ready" || market.state === "publication_pending") !== (deadline !== null)
  )
    throw unexpected();
  const mark = market.mark === null ? null : parseMark(market.mark);
  if (
    (deadline !== null && mark === null) ||
    (market.state === "price_expired" && mark === null) ||
    (market.state === "price_missing" && mark !== null) ||
    (mark !== null && Date.parse(mark.published_at) > Date.parse(market.as_of))
  )
    throw unexpected();
  return market as MetalMarket;
}

function parseExecution(value: unknown, portfolioId: string, symbol: MetalSymbol): MetalExecution {
  const fill = record(value);
  if (
    fill.portfolio_id !== portfolioId ||
    fill.symbol !== symbol ||
    fill.name !== METAL_NAMES[symbol] ||
    (fill.side !== "buy" && fill.side !== "sell") ||
    !isMatch(fill.quantity, ounces) ||
    !validMetalQuantity(fill.quantity) ||
    !isMatch(fill.cash_before, cash) ||
    !isMatch(fill.cash_after, cash) ||
    !isMatch(fill.cash_delta, signedCash) ||
    !isMatch(fill.quantity_before, ounces) ||
    !isMatch(fill.quantity_after, ounces)
  )
    throw unexpected();
  const cashDelta = units(fill.cash_delta);
  const quantity = units(fill.quantity);
  const buying = fill.side === "buy";
  if (
    (buying ? cashDelta >= 0n : cashDelta <= 0n) ||
    units(fill.cash_before) + cashDelta !== units(fill.cash_after) ||
    units(fill.quantity_before) + (buying ? quantity : -quantity) !== units(fill.quantity_after)
  )
    throw unexpected();
  parseMark(fill.mark);
  return fill as MetalExecution;
}

function parseReceipt(
  value: unknown,
  portfolioId: string,
  symbol: MetalSymbol,
  attempt: MetalAttempt,
): MetalReceipt {
  const fill = parseExecution(value, portfolioId, symbol);
  const metadata = record(value);
  if (
    !isPortfolioId(metadata.trade_id) ||
    metadata.idempotency_key !== attempt.idempotency_key ||
    !instant(metadata.executed_at) ||
    Date.parse(metadata.executed_at) < Date.parse(fill.mark.published_at) ||
    fill.side !== attempt.side ||
    metalDecimal(fill.quantity) !== metalDecimal(attempt.quantity)
  )
    throw unexpected();
  return fill as MetalReceipt;
}

function tradePath(portfolioId: string, symbol: MetalSymbol) {
  if (!isPortfolioId(portfolioId) || !isMetalSymbol(symbol)) throw unexpected();
  return `/api/v2/portfolios/${portfolioId}/metals/${symbol}/trade`;
}

export function metalTradeRoute(portfolioId: string, symbol: MetalSymbol) {
  return `/portfolios/${encodeURIComponent(portfolioId)}/trade/metals/${symbol}`;
}

export async function fetchMetals(signal?: AbortSignal): Promise<MetalMarket[]> {
  const result = record(await apiFetch("/api/v2/metals", { ...noStore, signal }));
  if (!Array.isArray(result.items) || result.items.length !== symbols.length) throw unexpected();
  const items = result.items;
  return symbols.map((symbol, index) => parseMarket(items[index], symbol));
}

export async function fetchMetalMarket(
  symbol: MetalSymbol,
  signal?: AbortSignal,
): Promise<MetalMarket> {
  if (!isMetalSymbol(symbol)) throw unexpected();
  return parseMarket(await apiFetch(`/api/v2/metals/${symbol}`, { ...noStore, signal }), symbol);
}

export async function fetchMetalTradeContext(
  portfolioId: string,
  symbol: MetalSymbol,
  signal?: AbortSignal,
): Promise<MetalTradeContext> {
  const body = record(await apiFetch(tradePath(portfolioId, symbol), { ...noStore, signal }));
  if (
    body.portfolio_id !== portfolioId ||
    !isMatch(body.cash, cash) ||
    !isMatch(body.held_quantity, ounces)
  )
    throw unexpected();
  parseMarket(body.metal, symbol);
  return body as MetalTradeContext;
}

function isNoFillDetail(status: number, detail: Record<string, unknown>) {
  return (
    [404, 409, 422].includes(status) &&
    Object.keys(detail).length === 2 &&
    isMatch(detail.code, /^[a-z][a-z0-9_]{0,62}$/) &&
    detail.outcome === "not_filled"
  );
}

export function metalConfirmationRefusal(error: unknown): string | null {
  return error instanceof ApiError && error.detail && isNoFillDetail(error.status, error.detail)
    ? error.code
    : null;
}

export async function previewMetalOrder(
  portfolioId: string,
  symbol: MetalSymbol,
  order: MetalOrder,
  signal: AbortSignal,
  isCurrent: () => boolean,
): Promise<MetalPreview> {
  const body = await guardedJsonRequest(
    tradePath(portfolioId, symbol) + "/preview",
    {
      ...noStore,
      method: "POST",
      body: JSON.stringify(order),
      signal,
    },
    isCurrent,
  );
  const fill = parseExecution(body, portfolioId, symbol);
  const metadata = record(body);
  if (
    !isMatch(metadata.preview_token, token) ||
    !instant(metadata.as_of) ||
    !instant(metadata.valid_until) ||
    Date.parse(metadata.as_of) >= Date.parse(metadata.valid_until) ||
    Date.parse(fill.mark.published_at) > Date.parse(metadata.as_of) ||
    fill.side !== order.side ||
    metalDecimal(fill.quantity) !== metalDecimal(order.quantity)
  )
    throw unexpected();
  return fill as MetalPreview;
}

export async function confirmMetalOrder(
  portfolioId: string,
  symbol: MetalSymbol,
  attempt: MetalAttempt,
  isCurrent: () => boolean,
): Promise<MetalReceipt> {
  const body = await guardedJsonRequest(
    tradePath(portfolioId, symbol) + "/confirm",
    {
      ...noStore,
      method: "POST",
      body: JSON.stringify(attempt),
    },
    isCurrent,
    { successStatuses: [200, 201], validateErrorDetail: isNoFillDetail },
  );
  return parseReceipt(body, portfolioId, symbol, attempt);
}

export async function fetchMetalReceipt(
  portfolioId: string,
  symbol: MetalSymbol,
  attempt: MetalAttempt,
  isCurrent: () => boolean,
): Promise<MetalReceipt> {
  if (!isMatch(attempt.idempotency_key, uuid)) throw unexpected();
  const body = await guardedJsonRequest(
    tradePath(portfolioId, symbol) + "/receipts/" + attempt.idempotency_key,
    noStore,
    isCurrent,
  );
  return parseReceipt(body, portfolioId, symbol, attempt);
}

const dateFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: "UTC",
  month: "short",
  day: "numeric",
  year: "numeric",
});
const priceFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 8,
});

export function formatMetalDate(date: string) {
  return `${dateFormat.format(new Date(date + "T00:00:00Z"))} (UTC)`;
}

export function formatMetalPrice(price: string) {
  return priceFormat.format(metalDecimal(price) as `${number}`);
}

export function metalDeadline(market: MetalMarket, started: number) {
  return market.valid_until
    ? started + Date.parse(market.valid_until) - Date.parse(market.as_of)
    : null;
}

export function metalStateMessage(state: MarketState, executable: boolean) {
  switch (state) {
    case "ready":
      return executable ? null : "Daily price expired.";
    case "publication_pending":
      return executable ? null : "Waiting for a new daily price.";
    case "price_expired":
      return "Daily price expired.";
    case "review_unavailable":
      return "Trading is paused while we verify the price source.";
    case "price_missing":
      return "Waiting for a new daily price.";
  }
}
