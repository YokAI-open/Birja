import { useEffect, useId, useRef } from "react";
import { Link, useOutletContext, useParams } from "react-router";
import {
  formatMetalDate,
  formatMetalPrice,
  isMetalSymbol,
  METAL_NAMES,
  METAL_SOURCE,
  metalStateMessage,
  validMetalQuantity,
  type MetalMark,
  type MetalReceipt,
  type MetalSymbol,
} from "@/api/metals";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useMetalTrade } from "@/hooks/useMetalTrade";
import type { PortfolioTarget } from "@/hooks/usePortfolioTarget";
import { signedUsd } from "@/lib/financialDisplay";
import { formatUsd } from "@/lib/money";
import "./tradeWorkspace.css";

const quantityHint = "Enter a positive amount in increments of 0.001 troy ounce.";
const amountMessages = new Map(
  Object.entries({
    invalid_quantity: quantityHint,
    insufficient_cash: "Not enough cash. Enter a smaller quantity.",
    insufficient_quantity: "You don’t own that many troy ounces.",
    zero_cent: "This quantity is worth less than one cent. Enter a larger quantity.",
    numeric_range: "Enter a smaller quantity.",
  }),
);

function MetalPrice({ mark }: { mark: MetalMark }) {
  return (
    <div className="space-y-1">
      <p className="trade-workspace-price">{formatMetalPrice(mark.price)}</p>
      <p className="text-sm text-muted-foreground">
        per troy ounce · Daily reference ·{" "}
        <time dateTime={mark.price_date}>{formatMetalDate(mark.price_date)}</time>
      </p>
      <p className="metal-trade-credit text-sm text-muted-foreground">
        Daily composite close by <a href={METAL_SOURCE.data}>WorldSpotRate</a> ·{" "}
        <a href={METAL_SOURCE.license}>CC BY 4.0</a>
      </p>
    </div>
  );
}

function MetalFacts({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="metal-trade-facts">
      {rows.map(([label, amount]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{amount}</dd>
        </div>
      ))}
    </dl>
  );
}

function MetalResult({
  receipt,
  target,
  tradeAgain,
}: {
  receipt: MetalReceipt;
  target: PortfolioTarget;
  tradeAgain: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [receipt.trade_id]);
  return (
    <>
      <h2 ref={heading} tabIndex={-1} className="focus-visible:ring-2 focus-visible:ring-ring">
        {receipt.side === "buy" ? "Bought" : "Sold"}
      </h2>
      <MetalPrice mark={receipt.mark} />
      <MetalFacts
        rows={[
          ["Quantity", `${receipt.quantity} oz t`],
          ["Cash change", signedUsd(receipt.cash_delta)],
          ["Cash after trade", formatUsd(receipt.cash_after)],
          ["Quantity owned", `${receipt.quantity_after} oz t`],
        ]}
      />
      <div className="flex flex-wrap gap-3">
        <Button asChild className="min-h-11">
          <Link to={`/portfolios/${target.portfolioId}`}>Portfolio</Link>
        </Button>
        <Button variant="secondary" className="min-h-11" onClick={tradeAgain}>
          Trade again
        </Button>
      </div>
    </>
  );
}

function MetalTicket({ target, symbol }: { target: PortfolioTarget; symbol: MetalSymbol }) {
  const order = useMetalTrade(target, symbol);
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const previousPhase = useRef(order.phase);
  const refusedAmount = order.error ? amountMessages.get(order.error) : undefined;
  useEffect(() => {
    if (refusedAmount || (previousPhase.current === "filled" && order.phase === "draft"))
      input.current?.focus();
    else if (order.phase === "preview") reviewHeading.current?.focus();
    else if (order.phase === "submitting" || order.phase === "unknown")
      resultHeading.current?.focus();
    previousPhase.current = order.phase;
  }, [order.phase, refusedAmount]);
  if (!target.isCurrent()) return null;

  const { context, quote, receipt } = order;
  const pending = order.phase === "submitting";
  const unresolved = pending || order.phase === "unknown";
  const mark = quote?.mark ?? context?.metal.mark;
  const blocked = context && metalStateMessage(context.metal.state, order.marketOpen);
  const amountError =
    refusedAmount ?? (order.quantity && !validMetalQuantity(order.quantity) ? quantityHint : null);
  const receiptMissing = order.error === "receipt_not_found";
  const priorCashDelta = order.previousCashDelta;
  const changed = order.error === "preview_changed" || order.error === "preview_expired";
  const actionError = !unresolved && !blocked && !refusedAmount && order.error && !changed;

  return (
    <div className="trade-workspace">
      <header className="trade-workspace-heading">
        <h1>Trade {METAL_NAMES[symbol]}</h1>
      </header>
      <div className="trade-workspace-grid">
        {!context && !receipt && !unresolved && (
          <div>
            <p role="status">
              {order.contextLoading ? "Loading metal details…" : "Couldn’t load this metal."}
            </p>
            {!order.contextLoading && (
              <Button
                variant="secondary"
                className="mt-3 min-h-11"
                onClick={() => void order.refreshContext()}
              >
                Try again
              </Button>
            )}
          </div>
        )}
        {context && !receipt && (
          <Card role="region" aria-label="Trade ticket" className="trade-workspace-ticket">
            <CardContent className="trade-workspace-content">
              {(mark || blocked) && (
                <div className="trade-workspace-market">
                  {mark && <MetalPrice mark={mark} />}
                  {blocked && (
                    <p role="status" className="text-sm text-muted-foreground">
                      {blocked}
                    </p>
                  )}
                </div>
              )}
              <form
                className="flex min-w-0 flex-col gap-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (order.canPreview && !order.canConfirm) void order.preview();
                }}
              >
                <fieldset disabled={unresolved} className="trade-workspace-sides">
                  <legend className="sr-only">Order side</legend>
                  {(["buy", "sell"] as const).map((side) => (
                    <label key={side}>
                      <input
                        type="radio"
                        name={inputId + "side"}
                        checked={order.side === side}
                        onChange={() => order.setSide(side)}
                      />
                      {side === "buy" ? "Buy" : "Sell"}
                    </label>
                  ))}
                </fieldset>
                <p className="trade-workspace-balances">
                  {order.side === "buy"
                    ? `Cash available ${formatUsd(context.cash)}`
                    : `Quantity owned ${context.held_quantity} oz t`}
                </p>
                <div className="flex min-w-0 flex-col gap-2">
                  <label className="font-medium" htmlFor={inputId}>
                    Quantity <span className="sr-only">in troy ounces</span>
                  </label>
                  <div className="metal-trade-quantity">
                    <Input
                      id={inputId}
                      ref={input}
                      value={order.quantity}
                      disabled={unresolved}
                      inputMode="decimal"
                      autoComplete="off"
                      maxLength={21}
                      className="min-h-11"
                      aria-describedby={amountError ? `${inputId}-error` : undefined}
                      aria-invalid={amountError ? true : undefined}
                      onChange={(event) => order.setQuantity(event.target.value)}
                    />
                    <span className="text-sm text-muted-foreground" aria-hidden="true">
                      oz t
                    </span>
                  </div>
                  {amountError && (
                    <p
                      id={`${inputId}-error`}
                      role={refusedAmount ? "alert" : undefined}
                      className="text-sm text-loss-text"
                    >
                      {amountError}
                    </p>
                  )}
                </div>
                {changed && !blocked && <p role="status">Price changed. Review the new total.</p>}
                {actionError && (
                  <p role="status">
                    Couldn’t complete the order. Review the details and try again.
                  </p>
                )}
                {order.marketOpen && !order.canConfirm && !unresolved && (
                  <Button
                    type="submit"
                    className="min-h-11 self-start"
                    disabled={!order.canPreview}
                  >
                    {order.phase === "loading_preview" ? "Preparing preview…" : "Preview trade"}
                  </Button>
                )}
              </form>
            </CardContent>
          </Card>
        )}
        {(receipt || unresolved || quote) && (
          <Card
            role="region"
            aria-label={quote ? "Trade preview" : "Trade result"}
            className="trade-workspace-preview"
          >
            <CardContent className="trade-workspace-content">
              {receipt ? (
                <MetalResult receipt={receipt} target={target} tradeAgain={order.tradeAgain} />
              ) : unresolved ? (
                <>
                  <h2 tabIndex={-1} ref={resultHeading}>
                    Trade result
                  </h2>
                  <p role="status">
                    {pending
                      ? "Waiting for the trade result…"
                      : receiptMissing
                        ? "No receipt found. You can retry the original trade."
                        : "Check the original trade before placing another."}
                  </p>
                  {!pending && (
                    <Button
                      className="min-h-11"
                      onClick={() =>
                        void (receiptMissing ? order.retryOriginal() : order.checkResult())
                      }
                    >
                      {receiptMissing ? "Retry original trade" : "Check trade"}
                    </Button>
                  )}
                </>
              ) : (
                quote && (
                  <>
                    <h2 tabIndex={-1} ref={reviewHeading}>
                      Trade preview
                    </h2>
                    {priorCashDelta !== null && (
                      <p role="status">
                        Price changed. Review the new total.{" "}
                        {priorCashDelta !== quote.cash_delta &&
                          `${signedUsd(priorCashDelta)} to ${signedUsd(quote.cash_delta)}.`}
                      </p>
                    )}
                    <MetalFacts
                      rows={[
                        ["Quantity", `${quote.quantity} oz t`],
                        ["Cash change", signedUsd(quote.cash_delta)],
                      ]}
                    />
                    <Button
                      className="min-h-11"
                      disabled={!order.canConfirm}
                      onClick={() => void order.confirm()}
                    >
                      {quote.side === "buy" ? "Confirm buy" : "Confirm sell"}
                    </Button>
                  </>
                )
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

export default function MetalTradePage() {
  const target = useOutletContext<PortfolioTarget | null>();
  const { metalSymbol } = useParams();
  if (!target || !isMetalSymbol(metalSymbol)) {
    return (
      <div className="trade-workspace">
        <header className="trade-workspace-heading">
          <h1>Metal unavailable</h1>
        </header>
      </div>
    );
  }
  return (
    <MetalTicket
      key={`${target.portfolioId}:${metalSymbol}`}
      target={target}
      symbol={metalSymbol}
    />
  );
}
