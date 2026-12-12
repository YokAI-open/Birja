import { expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithClient } from "@/test/render";
import type {
  EventBondCoupon,
  EventBondTrade,
  EventDividend,
  EventDividendCorrection,
  EventMetalTrade,
} from "@/api/eventHistory";
import { HistoryEventCash, HistoryEventDetails, HistoryEventTitle } from "./HistoryEventDetails";
import type { PortfolioTarget } from "@/hooks/usePortfolioTarget";

const target: PortfolioTarget = Object.freeze({
  owner: "history@example.test",
  portfolioId: "1",
  name: "My portfolio",
  epoch: Object.freeze({ owner: "history@example.test", portfolioId: "1", session: 0 }),
  isCurrent: () => true,
});

const original: EventDividend = {
  kind: "dividend",
  id: "dividend:1",
  payment_reference: "dividend:1",
  recorded_at: "2026-11-12T15:00:00.000001Z",
  credited_at: "2026-11-12T15:00:00.000001Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "Apple",
  cash_delta: "1.00",
  credited_amount: "1.00",
  eligible_quantity: "100000000",
  rate: "0.00000001",
  cutoff: "2026-11-10T14:30:00Z",
  ex_date: null,
  record_date: "2026-11-11",
  payable_date: "2026-11-12",
};
const held: EventDividendCorrection = {
  kind: "dividend_correction",
  id: "dividend_correction:2",
  decision_reference: "dividend_correction:2",
  recorded_at: "2026-11-12T16:00:00Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "Apple",
  cash_delta: "0.00",
  payment_reference: original.id,
  outcome: "held_uncertain",
  reason: "terms_unverified",
  desired_total: null,
  cumulative_applied_before: "1.00",
  proposed_delta: null,
  applied_delta: "0.00",
  terms: null,
  original,
};

it("discloses the retained daily metal price, UTC date and original execution time", () => {
  const fill: EventMetalTrade = {
    kind: "metal_trade",
    asset_type: "metal",
    id: "metal_trade:3",
    recorded_at: "2026-12-10T00:16:00.000001Z",
    filled_at: "2026-12-10T00:16:00.000001Z",
    symbol: "XAG",
    name: "Silver",
    side: "sell",
    quantity: "0.125",
    cash_delta: "5.63",
    mark: {
      quote_id: "2",
      price: "45.0123456700000000",
      price_date: "2026-12-09",
      observed_at: "2026-12-09T00:00:00Z",
      published_at: "2026-12-10T00:15:00Z",
      source: "worldspotrate",
      mode: "daily_reference",
      basis: "utc_daily_composite_close",
    },
  };
  render(
    <>
      <HistoryEventTitle item={fill} />
      <HistoryEventCash item={fill} />
      <HistoryEventDetails item={fill} target={target} />
    </>,
  );
  expect(screen.getByText("Sold")).toBeVisible();
  expect(screen.getByText("+$5.63")).toBeVisible();
  expect(screen.getByText("Price per troy ounce")).toBeVisible();
  expect(screen.getByText("$45.01234567")).toBeVisible();
  expect(screen.getByText("Dec 9, 2026 (UTC)")).toHaveAttribute("datetime", fill.mark.price_date);
  expect(
    within(screen.getByText("Filled").parentElement!).getByLabelText(/UTC 2026-12-10T00:16:00/),
  ).toHaveAttribute("datetime", fill.filled_at);
  expect(screen.getByRole("link", { name: "WorldSpotRate" })).toHaveAttribute(
    "href",
    "https://worldspotrate.com/data/",
  );
  expect(screen.getByRole("link", { name: "CC BY 4.0" })).toHaveAttribute(
    "href",
    "https://creativecommons.org/licenses/by/4.0/",
  );
});

it("shows bond nominal and only the applicable settlement or locked price details", () => {
  const facts = {
    asset_type: "bond",
    issue_key: "corporate-us665859ay02",
    name: "Northern Trust",
    symbol: "US665859AY02",
    face: "2000",
    recorded_at: "2030-11-19T15:00:00.000000Z",
    effective_on: "2030-11-19",
  } as const;
  const coupon: EventBondCoupon = {
    ...facts,
    kind: "coupon",
    id: "coupon:2",
    cash_delta: "41.50",
    coupon_percent: "4.150",
  };
  const trade: EventBondTrade = {
    ...facts,
    kind: "bond_trade",
    id: "bond_trade:3",
    side: "sell",
    cash_delta: "1918.15",
    filled_at: facts.recorded_at,
    price: {
      price_kind: "modeled",
      model_version: "corporate_hqm_spot_v1",
      clean_per_100: "94.9075",
      accrued_per_100: "1",
      dirty_per_100: "95.9075",
      source_id: "treasury_hqm_eom",
      source_version: "curve-2030-10",
      observed_on: "2030-10-31",
    },
  };
  const { rerender } = render(<HistoryEventDetails item={coupon} target={target} />);
  expect(screen.getByText("$2,000.00")).toBeVisible();
  expect(screen.getByText("4.15%")).toBeVisible();
  expect(screen.queryByText("Model price per $100 face")).not.toBeInTheDocument();
  rerender(<HistoryEventDetails item={trade} target={target} />);
  expect(screen.getByText("$95.91")).toBeVisible();
  expect(screen.getByText("Model price per $100 face")).toBeVisible();
  expect(screen.getByText("$95.91")).toHaveAttribute("title", "95.9075 USD per $100 face");
  expect(screen.queryByText("4.15%")).not.toBeInTheDocument();
  rerender(<HistoryEventTitle item={trade} />);
  expect(screen.getByText("Sold")).toBeVisible();
  rerender(<HistoryEventTitle item={{ ...trade, side: "buy" }} />);
  expect(screen.getByText("Bought")).toBeVisible();
});

it("shows an uncertain correction without inventing a cash credit or revised terms", () => {
  renderWithClient(<HistoryEventDetails item={held} target={target} />);
  expect(
    screen.getByText("The corrected dividend terms need verification. No cash changed."),
  ).toBeVisible();
  expect(screen.getByText("Applied change: $0.00")).toBeVisible();
  expect(screen.queryByText(/USD .* per share/)).not.toBeInTheDocument();
});

it("opens the immutable offpage original, focuses its heading and returns to its initiating control", async () => {
  const user = userEvent.setup();
  const { rerender } = render(<HistoryEventDetails item={held} target={target} />);
  const view = screen.getByRole("button", { name: "View original dividend" });
  await user.click(view);
  const heading = screen.getByRole("heading", { name: "Original dividend · AAPL · Apple" });
  expect(heading).toHaveFocus();
  expect(screen.getByText("USD 0.00000001 per share")).toBeVisible();
  expect(screen.getByText("Not provided")).toBeVisible();
  expect(screen.getByText("2026-11-12")).toBeVisible();
  const back = screen.getByRole("button", { name: "Back to correction" });
  back.focus();
  // A same-root metadata refresh must not refocus over the current control.
  rerender(<HistoryEventDetails item={{ ...held }} target={{ ...target }} />);
  expect(back).toHaveFocus();
  await user.click(back);
  expect(view).toHaveFocus();
  expect(screen.queryByRole("heading")).not.toBeInTheDocument();
});

it("focuses an already loaded original using its stable identity without opening a duplicate", async () => {
  const { user } = renderWithClient(
    <>
      <div id={`history-1-0-${original.id}`} tabIndex={-1}>
        Loaded original
      </div>
      <HistoryEventDetails item={held} target={target} />
    </>,
  );
  await user.click(screen.getByRole("button", { name: "View original dividend" }));
  expect(screen.getByText("Loaded original")).toHaveFocus();
  expect(screen.queryByRole("button", { name: "Back to correction" })).not.toBeInTheDocument();
});

it("separates a held debit proposal from applied zero and never offers a financial retry", () => {
  const item: EventDividendCorrection = {
    ...held,
    outcome: "held_unaffordable",
    reason: "insufficient_cash",
    desired_total: "0.50",
    proposed_delta: "-0.50",
    terms: original,
  };
  renderWithClient(
    <>
      <HistoryEventTitle item={item} />
      <HistoryEventCash item={item} />
      <HistoryEventDetails item={item} target={target} />
    </>,
  );
  expect(screen.getByText("Dividend correction held")).toBeVisible();
  expect(screen.getByText("Held when recorded")).toBeVisible();
  expect(
    screen.getByText("Not enough available cash for this correction. No cash changed."),
  ).toBeVisible();
  expect(screen.getByText("−$0.50")).toBeVisible();
  expect(screen.getByText("Applied change: $0.00")).toBeVisible();
  expect(screen.getByText("No cash changed")).toBeVisible();
  expect(screen.queryByRole("button", { name: /pay|retry/i })).not.toBeInTheDocument();
});

it.each(["-0.50", "0.50", "0.00"])(
  "renders exact applied correction %s separately from the total owed",
  (delta) => {
    const item: EventDividendCorrection = {
      ...held,
      outcome: delta === "0.00" ? "verified_no_change" : "applied",
      reason: delta === "0.00" ? "target_unchanged" : "target_applied",
      cash_delta: delta,
      applied_delta: delta,
      proposed_delta: delta,
      desired_total: "1.00",
      terms: original,
    };
    renderWithClient(
      <>
        <HistoryEventTitle item={item} />
        <HistoryEventCash item={item} />
        <HistoryEventDetails item={item} target={target} />
      </>,
    );
    expect(
      screen.getByText(
        `Applied change: ${delta.startsWith("-") ? "−$0.50" : delta === "0.00" ? "$0.00" : "+$0.50"}`,
      ),
    ).toBeVisible();
    expect(screen.getByText("Verified total now owed")).toBeVisible();
    if (delta === "0.00")
      expect(screen.getByText("Dividend correction — no cash adjustment")).toBeVisible();
  },
);

it("preserves exact tiny rates, calendar dates, UTC instants and escaped names", () => {
  const item = { ...original, name: '<img src=x onerror="alert(1)">' };
  const { container } = renderWithClient(
    <>
      <span>{item.name}</span>
      <HistoryEventDetails item={item} target={target} />
    </>,
  );
  expect(screen.getByText(item.name)).toBeVisible();
  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByText("USD 0.00000001 per share")).toBeVisible();
  expect(container.querySelector(`time[datetime="${item.cutoff}"]`)).toHaveAttribute(
    "title",
    item.cutoff,
  );
});

it("renders saved split shares and conserved basis as a noncash event", () => {
  const item = {
    kind: "split",
    id: "split:1",
    recorded_at: original.recorded_at,
    asset_type: "stock",
    symbol: "AAPL",
    name: "Apple",
    cash_delta: "0.00",
    ratio_new: "3",
    ratio_old: "2",
    quantity_before: "2",
    quantity_after: "3",
    cost_basis_before: "999999999999.99",
    cost_basis_after: "999999999999.99",
    effective_at: original.cutoff,
  } as const;
  renderWithClient(
    <>
      <HistoryEventTitle item={item} />
      <HistoryEventDetails item={item} target={target} />
    </>,
  );
  expect(screen.getByText("Forward split")).toBeVisible();
  expect(screen.getByText("3:2")).toBeVisible();
  expect(screen.getByText("2 → 3")).toBeVisible();
  expect(screen.getByText("$999,999,999,999.99 → $999,999,999,999.99 (unchanged)")).toBeVisible();
});

it.each(["stock", "crypto"] as const)(
  "renders saved %s fill economics with appropriate source attribution",
  (asset_type) => {
    const item = {
      kind: "trade",
      id: "trade:1",
      recorded_at: original.recorded_at,
      asset_type,
      symbol: "AAPL",
      name: "Apple",
      cash_delta: "-100.00",
      side: "sell",
      quantity: "2",
      exec_price: "102.00123456",
      fee: "0.00",
      filled_at: original.recorded_at,
      source: asset_type === "stock" ? "alpaca" : null,
      feed: asset_type === "stock" ? "iex" : null,
      quote_at: asset_type === "stock" ? original.cutoff : null,
    } as const;
    renderWithClient(
      <>
        <HistoryEventTitle item={item} />
        <HistoryEventCash item={item} />
        <HistoryEventDetails item={item} target={target} />
      </>,
    );
    expect(screen.getByText("Sell")).toBeVisible();
    expect(screen.getByText("−$100.00")).toBeVisible();
    expect(screen.getByText(asset_type === "stock" ? "$102.00123456" : "$102.00")).toBeVisible();
    expect(screen.getByText(asset_type === "stock" ? "Commission" : "Fee")).toBeVisible();
    expect(screen.queryByText(/IEX prices/)).toBe(
      asset_type === "stock" ? screen.getByText(/IEX prices/) : null,
    );
  },
);
