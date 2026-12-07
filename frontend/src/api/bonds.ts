import type { Side } from "./trades";
import { ApiError, apiFetch, guardedJsonRequest } from "./client";
import { isPortfolioId } from "./portfolios";

export type BondCategory = "treasury" | "corporate";
type BondSession = "open" | "market_closed" | "order_calendar_unavailable";
type BondSource = "treasury_cmt" | "treasury_hqm_eom";
type BondModel = "treasury_cmt_ytm_v1" | "corporate_hqm_spot_v1";

export type BondMark = Readonly<{
  price_kind: "modeled";
  model_version: BondModel;
  clean_per_100: string;
  source_id: BondSource;
  observed_on: string;
  valuation_date: string;
}>;

export type BondMarket = Readonly<{
  issue_key: string;
  issuer: string;
  category: BondCategory;
  coupon_percent: string | null;
  maturity_date: string | null;
  next_coupon_date: string | null;
  minimum_face: string | null;
  face_increment: string | null;
  price: BondMark | null;
  state: string;
  market_session: BondSession;
  next_open_at: string | null;
  as_of: string;
  valid_until: string | null;
}>;

export type BondTradeContext = Readonly<{
  portfolio_id: string;
  bond: BondMarket;
  cash: string;
  held_face: string;
  valid_until: string | null;
}>;

export type BondOrder = Readonly<{ side: Side; face: string }>;

export type BondAttempt = BondOrder &
  Readonly<{
    preview_token: string;
    idempotency_key: string;
  }>;

type BondExecution = BondOrder &
  Readonly<{
    portfolio_id: string;
    issue_key: string;
    issuer: string;
    clean_amount: string;
    accrued_interest: string;
    total: string;
    cash_before: string;
    cash_delta: string;
    cash_after: string;
    face_before: string;
    face_after: string;
    price: BondMark & Readonly<{ dirty_per_100: string; accrued_per_100: string }>;
  }>;

export type BondPreview = BondExecution &
  Readonly<{
    preview_token: string;
    valid_until: string;
  }>;

export type BondReceipt = BondExecution &
  Readonly<{
    trade_id: string;
    idempotency_key: string;
    executed_at: string;
  }>;

const unexpected = () => new Error("Unexpected bond response");

function record(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw unexpected();
  return value as Record<string, unknown>;
}

const identifier = /^[a-z0-9][a-z0-9-]{0,62}$/;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const token = /^[0-9]{1,16}\.[a-f0-9]{64}$/;
const stateCode = /^[a-z][a-z0-9_]{0,62}$/;
const unsigned = /^\d{1,32}(?:\.\d{1,128})?$/;
const cash = /^\d{1,12}(?:\.\d{1,2})?$/;
const cashDelta = /^-?\d{1,12}(?:\.\d{1,2})?$/;
const whole = /^\d{1,12}(?:\.0{1,8})?$/;

const matches = (value: unknown, pattern: RegExp): value is string =>
  typeof value === "string" && pattern.test(value);

export const isBondIssueKey = (value: unknown): value is string => matches(value, identifier);

export const validBondFace = (value: unknown): value is string =>
  matches(value, /^[1-9]\d{0,11}(?:\.0{1,8})?$/);

const label = (value: unknown): value is string =>
  typeof value === "string" && value.trim().length > 0 && value.length <= 160;

function calendarDate(value: unknown): value is string {
  if (!matches(value, /^\d{4}-\d{2}-\d{2}$/)) return false;
  const epoch = Date.parse(value);
  return Number.isFinite(epoch) && new Date(epoch).toISOString().slice(0, 10) === value;
}

function instant(value: unknown): value is string {
  return (
    matches(value, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/) &&
    calendarDate(value.slice(0, 10)) &&
    Number.isFinite(Date.parse(value))
  );
}

function parseMark(value: unknown, category?: BondCategory): BondMark {
  const mark = record(value);
  const treasury =
    mark.source_id === "treasury_cmt" && mark.model_version === "treasury_cmt_ytm_v1";
  const corporate =
    mark.source_id === "treasury_hqm_eom" && mark.model_version === "corporate_hqm_spot_v1";
  if (
    (!treasury && !corporate) ||
    (category !== undefined && (category === "treasury") !== treasury) ||
    mark.price_kind !== "modeled" ||
    !matches(mark.clean_per_100, unsigned) ||
    /^0+(?:\.0+)?$/.test(mark.clean_per_100) ||
    !calendarDate(mark.observed_on) ||
    !calendarDate(mark.valuation_date) ||
    mark.observed_on > mark.valuation_date
  )
    throw unexpected();
  return mark as BondMark;
}

function parseMarket(value: unknown, issueKey?: string): BondMarket {
  const market = record(value);
  const category = market.category;
  const cutoff = market.valid_until;
  if (
    !isBondIssueKey(market.issue_key) ||
    (issueKey !== undefined && market.issue_key !== issueKey) ||
    (category !== "treasury" && category !== "corporate") ||
    !label(market.issuer) ||
    !matches(market.state, stateCode) ||
    !["open", "market_closed", "order_calendar_unavailable"].includes(
      market.market_session as string,
    ) ||
    !instant(market.as_of) ||
    (cutoff !== null && (!instant(cutoff) || Date.parse(cutoff) < Date.parse(market.as_of))) ||
    (market.state === "open") !== (cutoff !== null) ||
    (market.next_open_at !== null && !instant(market.next_open_at)) ||
    (market.coupon_percent !== null && !matches(market.coupon_percent, unsigned)) ||
    (market.maturity_date !== null && !calendarDate(market.maturity_date)) ||
    (market.next_coupon_date !== null && !calendarDate(market.next_coupon_date)) ||
    (market.minimum_face !== null && !validBondFace(market.minimum_face)) ||
    (market.face_increment !== null && !validBondFace(market.face_increment)) ||
    (market.state === "open" &&
      (market.market_session !== "open" ||
        market.price === null ||
        market.maturity_date === null ||
        market.coupon_percent === null ||
        market.minimum_face === null ||
        market.face_increment === null))
  )
    throw unexpected();
  if (market.price !== null) parseMark(market.price, category);
  return market as BondMarket;
}

function orderDetails(value: unknown, portfolioId: string, issueKey: string): BondExecution {
  const fill = record(value);
  if (
    fill.portfolio_id !== portfolioId ||
    fill.issue_key !== issueKey ||
    !label(fill.issuer) ||
    (fill.side !== "buy" && fill.side !== "sell") ||
    !validBondFace(fill.face) ||
    !matches(fill.face_before, whole) ||
    !matches(fill.face_after, whole) ||
    !matches(fill.clean_amount, cash) ||
    !matches(fill.accrued_interest, cash) ||
    !matches(fill.total, cash) ||
    !matches(fill.cash_before, cash) ||
    !matches(fill.cash_after, cash) ||
    !matches(fill.cash_delta, cashDelta)
  )
    throw unexpected();
  const price = record(parseMark(fill.price));
  if (!matches(price.dirty_per_100, unsigned) || !matches(price.accrued_per_100, unsigned))
    throw unexpected();
  return fill as BondExecution;
}

function parseReceipt(
  value: unknown,
  portfolioId: string,
  issueKey: string,
  key: string,
): BondReceipt {
  const fill = orderDetails(value, portfolioId, issueKey);
  const metadata = record(value);
  if (
    !isPortfolioId(metadata.trade_id) ||
    metadata.idempotency_key !== key ||
    !instant(metadata.executed_at)
  )
    throw unexpected();
  return fill as BondReceipt;
}

const noStore = { cache: "no-store" } as const;
function tradePath(portfolioId: string, issueKey: string) {
  if (!isPortfolioId(portfolioId) || !isBondIssueKey(issueKey)) throw unexpected();
  return "/api/v2/portfolios/" + portfolioId + "/bonds/" + issueKey + "/trade";
}

export function bondTradeRoute(portfolioId: string, issueKey: string) {
  return (
    "/portfolios/" +
    encodeURIComponent(portfolioId) +
    "/trade/bonds/" +
    encodeURIComponent(issueKey)
  );
}

export async function fetchBonds(search: string, signal?: AbortSignal): Promise<BondMarket[]> {
  const query = search.trim();
  const params = query ? "?" + new URLSearchParams({ q: query }) : "";
  const result = record(await apiFetch("/api/v2/bonds" + params, { ...noStore, signal }));
  if (!Array.isArray(result.items) || result.items.length > 20) throw unexpected();
  const items = result.items.map((item: unknown) => parseMarket(item));
  if (new Set(items.map((item) => item.issue_key)).size !== items.length) throw unexpected();
  return items;
}

export async function fetchBondIssue(issueKey: string, signal?: AbortSignal): Promise<BondMarket> {
  if (!isBondIssueKey(issueKey)) throw unexpected();
  return parseMarket(await apiFetch("/api/v2/bonds/" + issueKey, { ...noStore, signal }), issueKey);
}

export async function fetchBondTradeContext(
  portfolioId: string,
  issueKey: string,
  signal?: AbortSignal,
): Promise<BondTradeContext> {
  const body = record(await apiFetch(tradePath(portfolioId, issueKey), { ...noStore, signal }));
  if (
    body.portfolio_id !== portfolioId ||
    !matches(body.cash, cash) ||
    !matches(body.held_face, whole) ||
    (body.valid_until !== null && !instant(body.valid_until))
  )
    throw unexpected();
  const market = parseMarket(body.bond, issueKey);
  if (market.valid_until !== body.valid_until) throw unexpected();
  return body as BondTradeContext;
}

const sameFace = (left: string, right: string) => left.split(".")[0] === right.split(".")[0];

function isNoFillDetail(status: number, detail: Record<string, unknown>) {
  return (
    (status === 404 || status === 409 || status === 422) &&
    Object.keys(detail).length === 2 &&
    matches(detail.code, stateCode) &&
    detail.outcome === "not_filled"
  );
}

export function bondConfirmationRefusal(error: unknown): string | null {
  if (error instanceof ApiError && error.detail && isNoFillDetail(error.status, error.detail)) {
    return error.code;
  }
  return null;
}

export async function previewBondOrder(
  portfolioId: string,
  issueKey: string,
  order: BondOrder,
  signal: AbortSignal,
  isCurrent: () => boolean,
): Promise<BondPreview> {
  const body = await guardedJsonRequest(
    tradePath(portfolioId, issueKey) + "/preview",
    { ...noStore, method: "POST", body: JSON.stringify(order), signal },
    isCurrent,
  );
  const quote = orderDetails(body, portfolioId, issueKey);
  const metadata = record(body);
  if (
    !matches(metadata.preview_token, token) ||
    !instant(metadata.valid_until) ||
    quote.side !== order.side ||
    !sameFace(quote.face, order.face)
  )
    throw unexpected();
  return quote as BondPreview;
}

export async function confirmBondOrder(
  portfolioId: string,
  issueKey: string,
  attempt: BondAttempt,
  isCurrent: () => boolean,
): Promise<BondReceipt> {
  const body = await guardedJsonRequest(
    tradePath(portfolioId, issueKey) + "/confirm",
    { ...noStore, method: "POST", body: JSON.stringify(attempt) },
    isCurrent,
    { successStatuses: [200, 201], validateErrorDetail: isNoFillDetail },
  );
  const received = parseReceipt(body, portfolioId, issueKey, attempt.idempotency_key);
  if (received.side !== attempt.side || !sameFace(received.face, attempt.face)) throw unexpected();
  return received;
}

export async function fetchBondReceipt(
  portfolioId: string,
  issueKey: string,
  key: string,
  isCurrent: () => boolean,
): Promise<BondReceipt> {
  if (!matches(key, uuid)) throw unexpected();
  const body = await guardedJsonRequest(
    tradePath(portfolioId, issueKey) + "/receipts/" + key,
    noStore,
    isCurrent,
  );
  return parseReceipt(body, portfolioId, issueKey, key);
}

export function formatBondDate(value: string, monthOnly = false) {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: "UTC",
    month: "short",
    year: "numeric",
    ...(monthOnly ? {} : { day: "numeric" }),
  }).format(new Date(value + "T00:00:00Z"));
}

const faceCurrency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
  minimumFractionDigits: 0,
});

export function formatBondFace(value: string) {
  return faceCurrency.format(value as `${number}`);
}

export function bondSourceLabel(price: BondMark) {
  const monthly = price.source_id === "treasury_hqm_eom";
  const source = monthly ? "Treasury HQM" : "Treasury CMT";
  return source + " · " + formatBondDate(price.observed_on, monthly);
}

export function bondStateMessage(state: string) {
  switch (state) {
    case "open":
      return null;
    case "market_closed":
      return "Market closed.";
    case "order_calendar_unavailable":
      return "Trading hours haven’t been verified.";
    case "observation_expired":
      return "The modeled price is out of date.";
    case "entitlement_window":
      return "Trading is paused until the coupon is paid.";
    case "terms_matured":
      return "This bond has matured.";
    case "terms_review_expired":
      return "The review of this bond’s terms is out of date.";
    case "source_use_expired":
      return "The price source review is out of date.";
    default:
      return "A current verified price or bond terms are needed to trade.";
  }
}
