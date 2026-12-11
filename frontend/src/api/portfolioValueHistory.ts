import { guardedJsonRequest } from "./client";
import { isMetalSymbol, type MetalSymbol } from "./metals";
import {
  isMetalHoldingQuantity,
  isMetalValuationReason,
  type MetalValuationReason,
} from "./portfolio";
import { isPortfolioId } from "./portfolios";
import { stockExact, stockFixed, stockRecord, STOCK_SCALE } from "./stockTrades";
import { stockTimestamp } from "./stocks";

export const PORTFOLIO_VALUE_DAYS = 30;
export const UTC_DAY_MS = 86_400_000;

export type PortfolioDailyMetalHolding = Readonly<{
  symbol: MetalSymbol;
  quantity: string;
  cost_basis: string;
  current_value: string | null;
  unrealized_pl: string | null;
  unrealized_pl_percent: string | null;
  allocation_percent: string | null;
  unavailable_reason: MetalValuationReason | null;
}>;

export type PortfolioValuePoint = {
  utc_day: string;
  captured_at: string;
  total_value: string | null;
  valuation_complete: boolean;
  metal_holdings?: readonly PortfolioDailyMetalHolding[];
};

export type PortfolioValueHistory = {
  start_day: string;
  end_day: string;
  portfolios: readonly {
    portfolio_id: string;
    points: readonly PortfolioValuePoint[];
  }[];
};

function isUtcDay(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !value.startsWith("0000-") &&
    stockTimestamp(`${value}T00:00:00Z`)
  );
}

function isValue(total: unknown, complete: unknown): boolean {
  if (complete === false) return total === null;
  return (
    complete === true && typeof total === "string" && /^(?:0|[1-9]\d{0,45})\.\d{2}$/.test(total)
  );
}

function isCents(value: unknown, signed = false): boolean {
  const parsed = stockFixed(value, signed);
  return parsed !== null && parsed % (STOCK_SCALE / 100n) === 0n;
}

function isDailyMetal(value: unknown, complete: unknown): value is PortfolioDailyMetalHolding {
  if (
    !stockRecord(value) ||
    !stockExact(
      value,
      "symbol quantity cost_basis current_value unrealized_pl unrealized_pl_percent allocation_percent unavailable_reason",
    ) ||
    !isMetalSymbol(value.symbol) ||
    !isMetalHoldingQuantity(value.quantity) ||
    stockFixed(value.cost_basis) === null
  )
    return false;
  if (value.unavailable_reason !== null)
    return (
      complete === false &&
      isMetalValuationReason(value.unavailable_reason) &&
      value.current_value === null &&
      value.unrealized_pl === null &&
      value.unrealized_pl_percent === null &&
      value.allocation_percent === null
    );
  const allocation = stockFixed(value.allocation_percent);
  return (
    isCents(value.current_value) &&
    isCents(value.unrealized_pl, true) &&
    (stockFixed(value.cost_basis) === 0n
      ? value.unrealized_pl_percent === null
      : isCents(value.unrealized_pl_percent, true)) &&
    (complete === true
      ? allocation !== null && allocation <= 100n * STOCK_SCALE && isCents(value.allocation_percent)
      : value.allocation_percent === null)
  );
}

export function parsePortfolioValueHistory(
  value: unknown,
  expectedIds: readonly string[],
): PortfolioValueHistory {
  const invalid = (): never => {
    throw new Error("Unexpected portfolio value history");
  };
  if (
    !stockRecord(value) ||
    !stockExact(value, "start_day end_day portfolios") ||
    !isUtcDay(value.start_day) ||
    !isUtcDay(value.end_day) ||
    Date.parse(value.end_day) - Date.parse(value.start_day) !==
      (PORTFOLIO_VALUE_DAYS - 1) * UTC_DAY_MS ||
    !Array.isArray(value.portfolios) ||
    value.portfolios.length > 10 ||
    value.portfolios.length !== expectedIds.length
  )
    return invalid();
  const { start_day, end_day } = value;
  let previousId = 0n;
  const portfolios = value.portfolios.map((series: unknown, index) => {
    if (
      !stockRecord(series) ||
      !stockExact(series, "portfolio_id points") ||
      !isPortfolioId(series.portfolio_id) ||
      series.portfolio_id !== expectedIds[index] ||
      BigInt(series.portfolio_id) <= previousId ||
      !Array.isArray(series.points) ||
      series.points.length > PORTFOLIO_VALUE_DAYS
    )
      return invalid();
    previousId = BigInt(series.portfolio_id);
    let previousDay = "";
    const points = series.points.map((point: unknown): PortfolioValuePoint => {
      if (!stockRecord(point)) return invalid();
      const hasMetals = Object.hasOwn(point, "metal_holdings");
      if (
        !stockExact(
          point,
          "utc_day captured_at total_value valuation_complete" +
            (hasMetals ? " metal_holdings" : ""),
        ) ||
        !isUtcDay(point.utc_day) ||
        point.utc_day <= previousDay ||
        point.utc_day < start_day ||
        point.utc_day > end_day ||
        !stockTimestamp(point.captured_at) ||
        point.captured_at.slice(0, 10) !== point.utc_day ||
        !isValue(point.total_value, point.valuation_complete)
      )
        return invalid();
      previousDay = point.utc_day;
      if (hasMetals) {
        const details = point.metal_holdings;
        if (
          !Array.isArray(details) ||
          details.length === 0 ||
          details.length > 3 ||
          !details.every((holding) => isDailyMetal(holding, point.valuation_complete)) ||
          new Set(details.map((holding) => holding.symbol)).size !== details.length
        )
          return invalid();
        return Object.freeze({
          ...(point as PortfolioValuePoint),
          metal_holdings: Object.freeze(details.map((holding) => Object.freeze(holding))),
        });
      }
      return Object.freeze(point as PortfolioValuePoint);
    });
    return Object.freeze({ portfolio_id: series.portfolio_id, points: Object.freeze(points) });
  });
  return Object.freeze({ start_day, end_day, portfolios: Object.freeze(portfolios) });
}

export async function fetchPortfolioValueHistory(
  expectedIds: readonly string[],
  signal: AbortSignal,
  isCurrent: () => boolean,
): Promise<PortfolioValueHistory> {
  const response = await guardedJsonRequest(
    "/api/v2/portfolios/value-history",
    { signal, cache: "no-store", credentials: "same-origin" },
    isCurrent,
  );
  return parsePortfolioValueHistory(response, expectedIds);
}
