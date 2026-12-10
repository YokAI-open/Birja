import { useState } from "react";
import { Link } from "react-router";
import { ArrowDown, ArrowUp, ChevronDown } from "lucide-react";
import { stockFixed } from "@/api/stockTrades";
import { bondTradeRoute, formatBondDate, formatBondFace } from "@/api/bonds";
import { formatMetalDate, isMetalSymbol, metalTradeRoute } from "@/api/metals";
import type { PendingBondCash, PortfolioBondMark, PortfolioHolding } from "@/api/portfolio";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatAge, freshnessStatus, statusLabel } from "@/lib/age";
import { fullLocalTimestamp, outcome, signedPercent, signedUsd } from "@/lib/financialDisplay";
import { formatQuantity, formatStockPrice, formatUnitPrice, formatUsd } from "@/lib/money";
import type { PortfolioTarget } from "@/hooks/usePortfolioTarget";

export function PortfolioOutcome({ value, dollars = false }: { value: string; dollars?: boolean }) {
  const state = outcome(value);
  const Icon = state === "loss" ? ArrowDown : ArrowUp;
  return (
    <span
      className={`inline-flex max-w-full flex-wrap items-center gap-1 rounded-control px-2 py-1 wrap-anywhere tabular-nums ${
        state === "zero"
          ? "bg-muted text-foreground"
          : state === "loss"
            ? "bg-loss-soft text-loss-text"
            : "bg-gain-soft text-gain-text"
      }`}
    >
      <span className="sr-only">
        {state === "zero" ? "No change" : state === "loss" ? "Loss" : "Gain"}:{" "}
      </span>
      {state !== "zero" && <Icon aria-hidden="true" className="size-4" />}
      {dollars ? signedUsd(value) : signedPercent(value)}
    </span>
  );
}

function PriceUpdated({
  holding,
  elapsed,
  freshSeconds,
  staleSeconds,
}: {
  holding: PortfolioHolding;
  elapsed: number;
  freshSeconds: number;
  staleSeconds: number;
}) {
  if (holding.as_of === null || holding.age_seconds === null) {
    return (
      <Badge
        variant="neutral"
        className="h-auto whitespace-normal text-[13px] leading-[18px] font-medium"
      >
        Price unavailable
      </Badge>
    );
  }
  const age = holding.age_seconds + elapsed;
  const status = freshnessStatus(age, freshSeconds, staleSeconds);
  const local = fullLocalTimestamp(holding.as_of);
  return (
    <time
      className={status === "fresh" ? "sr-only" : "text-sm text-warn-text"}
      dateTime={holding.as_of}
      title={local}
    >
      {statusLabel(status)} · {formatAge(age)}
    </time>
  );
}

function Return({ holding }: { holding: PortfolioHolding }) {
  const direction = holding.unrealized_pl === null ? "zero" : outcome(holding.unrealized_pl);
  return (
    <span
      className={
        direction === "gain"
          ? "text-gain-text"
          : direction === "loss"
            ? "text-loss-text"
            : "text-muted-foreground"
      }
    >
      {holding.unrealized_pl === null ? "Unavailable" : signedUsd(holding.unrealized_pl)}
      {holding.unrealized_pl_percent !== null &&
        ` · ${signedPercent(holding.unrealized_pl_percent)}`}
      {holding.unrealized_pl_percent === null &&
        holding.mid !== null &&
        outcome(holding.cost_basis) === "zero" && (
          <span className="sr-only">
            Percentage return not applicable because cost basis is zero.
          </span>
        )}
    </span>
  );
}

function Trade({ holding, target }: { holding: PortfolioHolding; target: PortfolioTarget }) {
  if (holding.asset_class === "metal") {
    if (
      !holding.is_active ||
      holding.metal_mark?.state !== "valued" ||
      !isMetalSymbol(holding.symbol)
    )
      return null;
    return (
      <Button asChild variant="secondary" className="min-h-11 min-w-11 px-4">
        <Link
          aria-label={`Trade ${holding.name}`}
          to={metalTradeRoute(target.portfolioId, holding.symbol)}
        >
          Trade
        </Link>
      </Button>
    );
  }
  if (holding.asset_class === "bond") {
    if (!holding.is_active || !holding.issue_key) return null;
    return (
      <Button asChild variant="secondary" className="min-h-11 min-w-11 px-4">
        <Link
          aria-label={`Trade ${holding.name}`}
          to={bondTradeRoute(target.portfolioId, holding.issue_key)}
        >
          Trade
        </Link>
      </Button>
    );
  }
  if (holding.catalog_id !== undefined) {
    if (!holding.listing_exchange) return <span>Trading unavailable</span>;
    return (
      <Button asChild variant="secondary" className="min-h-11 min-w-11 px-4">
        <Link
          aria-label={`View details ${holding.symbol} stock`}
          to={`/portfolios/${target.portfolioId}/trade/catalog/${holding.catalog_id}`}
        >
          View details
        </Link>
      </Button>
    );
  }
  return holding.is_active ? (
    <Button asChild variant="secondary" className="min-h-11 min-w-11 px-4">
      <Link
        aria-label={`Trade ${holding.symbol}`}
        to={
          holding.asset_class === "stock"
            ? `/portfolios/${target.portfolioId}/trade/stocks/${encodeURIComponent(holding.symbol)}`
            : `/portfolios/${target.portfolioId}/trade/${encodeURIComponent(holding.symbol)}`
        }
      >
        Trade
      </Link>
    </Button>
  ) : (
    <span>Inactive · trading unavailable</span>
  );
}
function HoldingStatus({
  holding,
  elapsed,
  freshSeconds,
  staleSeconds,
}: {
  holding: PortfolioHolding;
  elapsed: number;
  freshSeconds: number;
  staleSeconds: number;
}) {
  if (holding.asset_class === "metal") {
    const mark = holding.metal_mark;
    if (mark?.state === "valued")
      return (
        <p className="text-sm text-muted-foreground">
          Daily reference ·{" "}
          <time dateTime={mark.price_date}>{formatMetalDate(mark.price_date)}</time>
        </p>
      );
    const message = {
      price_missing: "Waiting for a new daily price.",
      price_expired: "Daily price expired.",
      review_unavailable: "Valuation is paused while we verify the price source.",
    };
    return (
      <p className="text-sm text-muted-foreground">
        {mark ? message[mark.reason] : "Valuation unavailable"}
      </p>
    );
  }
  if (holding.asset_class === "bond") {
    if (holding.bond_mark?.state !== "unavailable") return null;
    const reason = holding.bond_mark.reason;
    const message =
      reason === "observation_expired"
        ? "Bond price is out of date."
        : reason === "payment_under_review" || reason?.startsWith("contract_review_")
          ? "Bond payment under review."
          : "Bond price needs a verified update.";
    return <p className="text-sm text-warn-text">{message}</p>;
  }
  const mark = holding.stock_mark;
  if (mark?.mark_mode === "closed" || mark?.mark_mode === "halted") {
    return (
      <p className="text-sm text-warn-text">
        <span>{mark.mark_mode === "halted" ? "Halted" : "Market closed"}</span>
        {holding.as_of && (
          <>
            {" · Last verified midpoint"}
            {holding.mid !== null && ` ${formatUnitPrice(holding.mid)}`}
            {" · "}
            <time dateTime={holding.as_of} title={fullLocalTimestamp(holding.as_of)}>
              {fullLocalTimestamp(holding.as_of)}
            </time>
          </>
        )}
      </p>
    );
  }
  if (mark?.mark_mode === "unavailable") {
    return (
      <p className="text-sm text-warn-text">
        {mark.valuation_reason === "action_unavailable" || mark.valuation_reason === "units_changed"
          ? "Suspended for corporate-action review. Units and valuation are unavailable."
          : "Stock valuation unavailable. A verified permitted price is required."}
      </p>
    );
  }
  return (
    <PriceUpdated
      holding={holding}
      elapsed={elapsed}
      freshSeconds={freshSeconds}
      staleSeconds={staleSeconds}
    />
  );
}

function BondPriceDetails({ mark }: { mark: PortfolioBondMark | undefined }) {
  if (
    mark?.state !== "modeled" ||
    mark.clean_per_100 === null ||
    mark.accrued_per_100 === null ||
    mark.dirty_per_100 === null
  )
    return null;
  const monthly = mark.source_id === "treasury_hqm_eom";
  return (
    <>
      <div>
        <dt className="text-muted-foreground">Modeled price per $100</dt>
        <dd title={`$${mark.dirty_per_100}`}>{formatUsd(mark.dirty_per_100)}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Clean price per $100</dt>
        <dd title={`$${mark.clean_per_100}`}>{formatUsd(mark.clean_per_100)}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Accrued interest per $100</dt>
        <dd title={`$${mark.accrued_per_100}`}>{formatUsd(mark.accrued_per_100)}</dd>
      </div>
      {mark.observed_on && (
        <div>
          <dt className="text-muted-foreground">{monthly ? "Treasury HQM" : "Treasury CMT"}</dt>
          <dd>
            <time dateTime={mark.observed_on}>{formatBondDate(mark.observed_on, monthly)}</time>
          </dd>
        </div>
      )}
    </>
  );
}

function BondPayments({
  pending,
  issueName,
}: {
  pending: readonly PendingBondCash[];
  issueName?: string;
}) {
  return (
    <dl
      aria-label={issueName ? `Pending payments for ${issueName}` : undefined}
      className="flex flex-col gap-2 text-sm tabular-nums"
    >
      {pending.map((payment) => (
        <div
          key={`${payment.issue_key}/${payment.kind}/${payment.effective_on}`}
          className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-1"
        >
          <dt className="min-w-0 wrap-anywhere text-muted-foreground">
            {!issueName && (
              <span className="block font-medium text-foreground">{payment.name}</span>
            )}
            {payment.kind === "coupon" ? "Coupon due " : "Principal due "}
            <time dateTime={payment.effective_on}>{formatBondDate(payment.effective_on)}</time>
          </dt>
          <dd className="min-w-0 font-medium wrap-anywhere">{formatUsd(payment.amount)}</dd>
        </div>
      ))}
    </dl>
  );
}

function compareAmountDescending(first: string | null, second: string | null) {
  const a = stockFixed(first, true);
  const b = stockFixed(second, true);
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a > b ? -1 : 1;
}

export function PortfolioHoldings({
  target,
  holdings,
  pendingBondCash = [],
  elapsed,
  freshSeconds,
  staleSeconds,
}: {
  target: PortfolioTarget;
  holdings: PortfolioHolding[];
  pendingBondCash?: readonly PendingBondCash[];
  elapsed: number;
  freshSeconds: number;
  staleSeconds: number;
}) {
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState("value");
  const paymentsByIssue = new Map<string, PendingBondCash[]>();
  const detachedPayments: PendingBondCash[] = [];
  for (const holding of holdings) {
    if (holding.issue_key) paymentsByIssue.set(holding.issue_key, []);
  }
  for (const payment of pendingBondCash) {
    const payments = paymentsByIssue.get(payment.issue_key);
    if (payments) payments.push(payment);
    else detachedPayments.push(payment);
  }
  const results = holdings
    .filter((holding) => filter === "all" || holding.asset_class === filter)
    .sort((a, b) => {
      const byAmount =
        sort === "value"
          ? compareAmountDescending(a.current_value, b.current_value)
          : sort === "return"
            ? compareAmountDescending(a.unrealized_pl_percent, b.unrealized_pl_percent)
            : 0;
      if (byAmount) return byAmount;
      if (a.symbol !== b.symbol) return a.symbol < b.symbol ? -1 : 1;
      if (a.coin_id === b.coin_id) return 0;
      return BigInt(a.coin_id) < BigInt(b.coin_id) ? -1 : 1;
    });
  const filterClass =
    "min-h-11 min-w-0 max-w-full rounded-control border border-input bg-background px-3 text-sm";

  return (
    <section className="flex min-w-0 flex-col gap-3" aria-labelledby="holdings-heading">
      <div className="portfolio-holdings-heading flex flex-wrap items-center justify-between gap-3">
        <h2 id="holdings-heading" className="text-2xl font-semibold">
          Holdings
        </h2>
        {holdings.length > 0 && (
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <select
              aria-label="Filter holdings"
              className={filterClass}
              value={filter}
              onChange={(event) => setFilter(event.currentTarget.value)}
            >
              <option value="all">All assets</option>
              <option value="stock">Stocks</option>
              <option value="crypto">Crypto</option>
              {(paymentsByIssue.size > 0 || filter === "bond") && (
                <option value="bond">Bonds</option>
              )}
              {(holdings.some((h) => h.asset_class === "metal") || filter === "metal") && (
                <option value="metal">Metals</option>
              )}
            </select>
            <select
              aria-label="Sort holdings"
              className={filterClass}
              value={sort}
              onChange={(event) => setSort(event.currentTarget.value)}
            >
              <option value="value">Highest value</option>
              <option value="symbol">Ticker A–Z</option>
              <option value="return">Highest return</option>
            </select>
          </div>
        )}
      </div>
      {holdings.length === 0 ? (
        <div className="flex flex-col items-start gap-3">
          <h3 className="font-medium">No holdings yet</h3>
          <Button asChild className="min-h-11">
            <Link to="/">Explore Markets</Link>
          </Button>
        </div>
      ) : results.length === 0 ? (
        <p role="status" className="text-muted-foreground">
          No holdings match this filter.
        </p>
      ) : (
        <ul aria-label="Holdings" className="portfolio-holding-grid">
          {results.map((h) => {
            const isBond = h.asset_class === "bond";
            const isMetal = h.asset_class === "metal";
            const showValue = !isMetal || h.metal_mark?.state === "valued";
            const name = isBond || isMetal ? h.name : h.symbol;
            const payments = h.issue_key ? paymentsByIssue.get(h.issue_key) : undefined;
            return (
              <li
                key={h.coin_id}
                className="flex min-w-0 flex-col gap-3 rounded-card border border-border bg-card p-4"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="grid size-10 shrink-0 place-items-center rounded-control bg-muted font-semibold"
                  >
                    {h.asset_class === "crypto" && h.symbol === "BTC" ? "₿" : h.symbol[0]}
                  </span>
                  <div className="min-w-0">
                    <h3 className="font-semibold wrap-anywhere">{name}</h3>
                    <p className="text-sm wrap-anywhere text-muted-foreground">
                      {!isBond && h.symbol !== h.name && (
                        <>
                          <span>{isMetal ? h.symbol : h.name}</span>
                          {" · "}
                        </>
                      )}
                      {isBond
                        ? "Bond"
                        : isMetal
                          ? "Metal"
                          : h.asset_class === "stock"
                            ? "Stock"
                            : "Crypto"}
                    </p>
                  </div>
                </div>
                {showValue && (
                  <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <p className="text-2xl leading-tight font-semibold tracking-tight wrap-anywhere tabular-nums">
                      <span className="sr-only">Current value: </span>
                      <span>
                        {h.current_value === null ? "Unavailable" : formatUsd(h.current_value)}
                      </span>
                    </p>
                    {(!isBond || h.unrealized_pl !== null) && (
                      <p className="text-sm wrap-anywhere tabular-nums">
                        <span className="sr-only">Gain/loss: </span>
                        <Return holding={h} />
                      </p>
                    )}
                  </div>
                )}
                <HoldingStatus
                  holding={h}
                  elapsed={elapsed}
                  freshSeconds={freshSeconds}
                  staleSeconds={staleSeconds}
                />
                <div className="mt-auto flex flex-wrap items-end justify-between gap-3 border-t border-border pt-3">
                  <p className="min-w-0 text-sm wrap-anywhere text-muted-foreground tabular-nums">
                    {isBond ? (
                      `${formatBondFace(h.quantity)} face · Cost ${formatUsd(h.cost_basis)}`
                    ) : isMetal ? (
                      <>
                        <span className="sr-only">
                          Quantity: {formatQuantity(h.quantity)} troy ounces
                        </span>
                        <span aria-hidden="true">{formatQuantity(h.quantity)} troy oz</span>
                        {" · Cost " + formatUsd(h.cost_basis)}
                      </>
                    ) : (
                      <>
                        <span className="sr-only">Quantity: </span>
                        {h.stock_mark && !h.stock_mark.units_safe
                          ? "Quantity unavailable"
                          : `${h.asset_class === "stock" ? h.quantity.split(".")[0] : formatQuantity(h.quantity)} ${h.symbol}`}
                      </>
                    )}
                  </p>
                  <Trade holding={h} target={target} />
                </div>
                {!!payments?.length && <BondPayments pending={payments} issueName={h.name} />}
                {showValue && (!isBond || h.bond_mark?.state === "modeled") && (
                  <details className="group">
                    <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 text-sm text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                      <ChevronDown aria-hidden="true" className="size-4 group-open:rotate-180" />
                      Cost and price<span className="sr-only"> for {name}</span>
                    </summary>
                    <dl className="grid grid-cols-2 gap-3 pt-2 text-sm wrap-anywhere tabular-nums">
                      {isBond ? (
                        <BondPriceDetails mark={h.bond_mark} />
                      ) : (
                        <>
                          <div>
                            <dt className="text-muted-foreground">Average cost</dt>
                            <dd>
                              {h.average_cost === null
                                ? "Unavailable"
                                : formatUnitPrice(h.average_cost)}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-muted-foreground">Cost basis</dt>
                            <dd>{formatUsd(h.cost_basis)}</dd>
                          </div>
                          <div>
                            <dt className="text-muted-foreground">
                              {isMetal ? "Price per troy ounce" : "Price used"}
                            </dt>
                            <dd>
                              {h.mid === null
                                ? "Unavailable"
                                : isMetal
                                  ? formatStockPrice(h.mid)
                                  : formatUnitPrice(h.mid)}
                            </dd>
                            {!isMetal &&
                              h.mid !== null &&
                              h.as_of &&
                              h.stock_mark?.mark_mode !== "closed" &&
                              h.stock_mark?.mark_mode !== "halted" && (
                                <dd className="text-muted-foreground">
                                  <time dateTime={h.as_of}>{fullLocalTimestamp(h.as_of)}</time>
                                </dd>
                              )}
                          </div>
                        </>
                      )}
                      <div>
                        <dt className="text-muted-foreground">Allocation</dt>
                        <dd>
                          {h.allocation_percent === null
                            ? "Unavailable"
                            : `${h.allocation_percent}%`}
                        </dd>
                      </div>
                    </dl>
                  </details>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {detachedPayments.length > 0 && (
        <section
          aria-label="Pending bond cash"
          className="flex min-w-0 flex-col gap-2 rounded-card border border-border bg-card p-4"
        >
          <h3 className="font-medium">Pending bond cash</h3>
          <BondPayments pending={detachedPayments} />
        </section>
      )}
    </section>
  );
}
