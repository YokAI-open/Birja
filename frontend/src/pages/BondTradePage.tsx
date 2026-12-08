import { useEffect, useId, useRef } from "react";
import { Link, useOutletContext, useParams } from "react-router";
import {
  bondStateMessage,
  bondSourceLabel,
  formatBondFace,
  formatBondDate,
  isBondIssueKey,
  validBondFace,
  type BondReceipt,
} from "@/api/bonds";
import { MarketOpening } from "@/components/MarketOpening";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useBondTrade } from "@/hooks/useBondTrade";
import { useNow } from "@/hooks/useNow";
import type { PortfolioTarget } from "@/hooks/usePortfolioTarget";
import { signedUsd } from "@/lib/financialDisplay";
import { formatUnitPrice, formatUsd } from "@/lib/money";
import "./tradeWorkspace.css";

const amountMessages = new Map<string, string>(
  Object.entries({
    invalid_face: "Enter a face value that meets this bond’s minimum and increment.",
    invalid_remaining_face:
      "The remaining face value must be a valid lot. Enter another amount or sell the full holding.",
    insufficient_cash: "Not enough cash. Enter a smaller face value.",
    insufficient_face: "You don’t own that much face value.",
    numeric_range: "Enter a smaller face value.",
  }),
);

function BondFacts({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="bond-trade-facts">
      {rows.map(([label, amount]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{amount}</dd>
        </div>
      ))}
    </dl>
  );
}

function BondResult({
  receipt,
  target,
  tradeAgain,
}: {
  receipt: BondReceipt;
  target: PortfolioTarget;
  tradeAgain: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [receipt.trade_id]);
  return (
    <>
      <h2 ref={heading} tabIndex={-1} className="focus-visible:ring-2 focus-visible:ring-ring">
        {receipt.side === "buy" ? "Bought" : "Sold"}
      </h2>
      <p className="text-sm text-muted-foreground">
        {formatUnitPrice(receipt.price.clean_per_100)} per $100 face · Modeled ·{" "}
        {bondSourceLabel(receipt.price)}
      </p>
      <BondFacts
        rows={[
          ["Bond", receipt.issuer],
          ["Face value", formatBondFace(receipt.face)],
          ["Total cash change", signedUsd(receipt.cash_delta)],
          ["Cash after trade", formatUsd(receipt.cash_after)],
          ["Face owned", formatBondFace(receipt.face_after)],
        ]}
      />
      <div className="flex flex-wrap gap-3">
        <Button asChild className="min-h-11">
          <Link to={"/portfolios/" + target.portfolioId}>Portfolio</Link>
        </Button>
        <Button variant="secondary" className="min-h-11" onClick={tradeAgain}>
          Trade again
        </Button>
      </div>
    </>
  );
}

function BondTicket({ target, issueKey }: { target: PortfolioTarget; issueKey: string }) {
  const order = useBondTrade(target, issueKey);
  const now = useNow(1000);
  const faceId = useId();
  const faceInput = useRef<HTMLInputElement>(null);
  const priorPhase = useRef(order.phase);
  const refusedAmount = order.error ? amountMessages.get(order.error) : undefined;
  useEffect(() => {
    if (refusedAmount || (priorPhase.current === "filled" && order.phase === "draft"))
      faceInput.current?.focus({ preventScroll: true });
    priorPhase.current = order.phase;
  }, [order.phase, refusedAmount]);
  if (!target.isCurrent()) return null;

  const context = order.context;
  const bond = context?.bond;
  const quote = order.quote;
  const receipt = order.receipt;
  const pending = order.phase === "submitting";
  const unresolved = pending || order.phase === "unknown";
  const locked = unresolved || !!receipt;
  const price = quote?.price ?? bond?.price;
  const closed = bond?.market_session === "market_closed";
  const reason = bond && bondStateMessage(bond.state);
  const issueTerms =
    bond?.coupon_percent && bond.maturity_date
      ? bond.coupon_percent + "% · " + formatBondDate(bond.maturity_date)
      : null;
  const amountError =
    refusedAmount ??
    (order.face && !validBondFace(order.face)
      ? "Enter the face value as a whole number greater than 0."
      : undefined);
  const changed = order.error === "preview_changed" || order.error === "preview_expired";
  const priorCashDelta = order.previousCashDelta;
  const refreshed = quote && priorCashDelta !== null && priorCashDelta !== quote.cash_delta;
  const receiptMissing = order.error === "receipt_not_found";
  const recovery = unresolved ? (
    <>
      <h2>Trade result</h2>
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
          onClick={
            receiptMissing ? () => void order.retryOriginal() : () => void order.checkResult()
          }
        >
          {receiptMissing ? "Retry original trade" : "Check trade"}
        </Button>
      )}
    </>
  ) : null;
  const result = receipt ? (
    <BondResult receipt={receipt} target={target} tradeAgain={order.tradeAgain} />
  ) : (
    recovery
  );

  if (!context && !result) {
    return (
      <div className="trade-workspace">
        {order.contextLoading ? (
          <p role="status">Loading bond…</p>
        ) : (
          <>
            <header className="trade-workspace-heading">
              <h1>Bond unavailable</h1>
            </header>
            <Button
              className="min-h-11"
              variant="secondary"
              onClick={() => void order.refreshContext()}
            >
              Try again
            </Button>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="trade-workspace">
      <header className="trade-workspace-heading">
        <h1>{bond || receipt ? "Trade " + (bond?.issuer ?? receipt?.issuer) : "Bond trade"}</h1>
        {issueTerms && <p>{issueTerms}</p>}
      </header>
      <div className="trade-workspace-grid">
        {bond && context && !receipt && (
          <Card role="region" aria-label="Trade ticket" className="trade-workspace-ticket">
            <CardContent className="trade-workspace-content">
              {(price || closed || reason || !order.marketOpen) && (
                <div className="trade-workspace-market">
                  {price && (
                    <div>
                      <p className="trade-workspace-price">
                        {formatUnitPrice(price.clean_per_100)}
                      </p>
                      <p className="text-sm text-muted-foreground">
                        Modeled price per $100 face · {bondSourceLabel(price)}
                      </p>
                    </div>
                  )}
                  {closed ? (
                    <div role="status">
                      <p>Market closed.</p>
                      <MarketOpening nextOpen={bond.next_open_at} now={now} />
                      {bond.state !== "market_closed" && reason && <p>{reason}</p>}
                    </div>
                  ) : (
                    (reason || !order.marketOpen) && (
                      <p role="status">{reason ?? "Waiting for a current modeled price."}</p>
                    )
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
                <fieldset disabled={locked} className="trade-workspace-sides">
                  <legend className="sr-only">Order side</legend>
                  {(["buy", "sell"] as const).map((side) => (
                    <label key={side}>
                      <input
                        type="radio"
                        name={faceId + "side"}
                        value={side}
                        checked={order.side === side}
                        onChange={() => order.setSide(side)}
                      />
                      {side === "buy" ? "Buy" : "Sell"}
                    </label>
                  ))}
                </fieldset>
                <p className="trade-workspace-balances">
                  {order.side === "buy"
                    ? "Cash available " + formatUsd(context.cash)
                    : "Face owned " + formatBondFace(context.held_face)}
                </p>
                <div className="flex min-w-0 flex-col gap-2">
                  <label className="font-medium" htmlFor={faceId}>
                    Face value
                  </label>
                  <div className="bond-trade-face">
                    <Input
                      id={faceId}
                      ref={faceInput}
                      value={order.face}
                      disabled={locked}
                      inputMode="numeric"
                      autoComplete="off"
                      maxLength={14}
                      className="min-h-11"
                      aria-describedby={
                        (bond.minimum_face && bond.face_increment ? faceId + "lot " : "") +
                          (amountError ? faceId + "error" : "") || undefined
                      }
                      aria-invalid={amountError ? true : undefined}
                      onChange={(event) => order.setFace(event.target.value)}
                    />
                    <span className="text-sm text-muted-foreground" aria-hidden="true">
                      USD
                    </span>
                  </div>
                  {bond.minimum_face && bond.face_increment && (
                    <p id={faceId + "lot"} className="text-sm text-muted-foreground">
                      {formatBondFace(bond.minimum_face)} minimum ·{" "}
                      {formatBondFace(bond.face_increment)} increments
                    </p>
                  )}
                  {amountError && (
                    <p
                      id={faceId + "error"}
                      role={refusedAmount ? "alert" : undefined}
                      className="text-sm text-loss-text"
                    >
                      {amountError}
                    </p>
                  )}
                </div>
                {changed && <p role="status">Price changed. Review the new total.</p>}
                {!changed && !refusedAmount && order.error && !unresolved && (
                  <p role="status">
                    {order.error === "preview_failed"
                      ? "Couldn’t load the trade preview. Try again."
                      : bondStateMessage(order.error)}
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
        {(result || quote) && (
          <Card
            role="region"
            aria-label={result ? "Trade result" : "Trade preview"}
            className="trade-workspace-preview"
          >
            <CardContent className="trade-workspace-content">
              {result ??
                (quote && (
                  <>
                    <h2>Trade preview</h2>
                    {refreshed && (
                      <p role="status">
                        Cash change updated from {signedUsd(priorCashDelta)} to{" "}
                        {signedUsd(quote.cash_delta)}.
                      </p>
                    )}
                    <BondFacts
                      rows={[
                        ["Face value", formatBondFace(quote.face)],
                        ["Clean amount", formatUsd(quote.clean_amount)],
                        ["Accrued interest", formatUsd(quote.accrued_interest)],
                        ["Total cash change", signedUsd(quote.cash_delta)],
                      ]}
                    />
                    <Button
                      className="min-h-11"
                      disabled={!order.canConfirm}
                      onClick={() => void order.confirm()}
                    >
                      {order.side === "buy" ? "Confirm buy" : "Confirm sell"}
                    </Button>
                  </>
                ))}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

export default function BondTradePage() {
  const target = useOutletContext<PortfolioTarget | null>();
  const { issueId } = useParams();
  if (!target || !isBondIssueKey(issueId)) {
    return (
      <div className="trade-workspace">
        <header className="trade-workspace-heading">
          <h1>Bond unavailable</h1>
        </header>
      </div>
    );
  }
  return <BondTicket key={target.portfolioId + ":" + issueId} target={target} issueKey={issueId} />;
}
