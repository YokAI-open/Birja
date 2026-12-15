import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, within, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import userEvent from "@testing-library/user-event";
import { contextFixture, fillFixture, quoteFixture } from "@/test/stockTradeFixtures";
import { cashPortfolio } from "@/test/portfolioFixtures";
import StockTradePage from "./StockTradePage";
import App from "@/App";
import { PortfolioTargetBoundary } from "@/components/PortfolioTargetBoundary";
import { stocks } from "../../e2e/stock-fixtures";
const clients: QueryClient[] = [];
function setup(
  options: {
    context?: () => Response;
    catalogue?: () => Response;
    quote?: () => Response | Promise<Response>;
    trade?: (body: Record<string, unknown>) => Response | Promise<Response>;
    route?: string;
    app?: boolean;
    name?: string;
    metadata?: () => unknown;
  } = {},
) {
  document.cookie = "bj_csrf=test; path=/";
  const scoped = async (response: Response) => {
    const payload = await response.json();
    if (response.ok) {
      payload.portfolio_id ??= "1";
    } else if (payload.detail?.quote) payload.detail.quote.portfolio_id ??= "1";
    return new Response(JSON.stringify(payload), { status: response.status });
  };
  const calls: { path: string; body: Record<string, unknown> | null }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input),
        body = init?.body ? JSON.parse(String(init.body)) : null;
      calls.push({ path, body });
      if (path === "/api/v1/stocks")
        return options.catalogue?.() ?? new Response("{}", { status: 404 });
      if (path.endsWith("/context"))
        return scoped(options.context?.() ?? new Response(JSON.stringify(contextFixture())));
      if (path.endsWith("/quote"))
        return scoped(await (options.quote?.() ?? Response.json(quoteFixture())));
      if (path === "/api/v2/portfolios/1/stock-trades")
        return scoped(
          await (options.trade?.(body!) ?? new Response(JSON.stringify(fillFixture()))),
        );
      if (path === "/api/v2/portfolios")
        return new Response(
          JSON.stringify(
            options.metadata?.() ?? [
              { id: "1", name: options.name ?? "Strategy one" },
              { id: "2", name: "Strategy two" },
            ],
          ),
        );
      if (path === "/api/v2/portfolios/1") return Response.json(cashPortfolio());
      if (path === "/api/v2/portfolios/2")
        return Response.json({
          ...cashPortfolio(),
          portfolio_id: "2",
          name: "Strategy two",
          cash: "2500.00",
          starting_cash: "2500.00",
          total_value: "2500.00",
          known_value: "2500.00",
          class_values: { cash: "2500.00", stocks: "0.00", crypto: "0.00" },
        });
      if (path === "/api/v2/stock-access") return Response.json({ allowed: true });
      if (path.endsWith("/me"))
        return new Response(JSON.stringify({ email: "first@example.test" }));
      return new Response("{}", { status: 404 });
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  clients.push(client);
  client.setQueryData(["me"], { email: "first@example.test" });
  const user = userEvent.setup();
  const rendered = render(
    <QueryClientProvider client={client}>
      <MemoryRouter
        initialEntries={[
          options.route
            ? options.route.startsWith("/trade/")
              ? "/portfolios/1" + options.route
              : options.route
            : "/portfolios/1/trade/stocks/AAPL",
        ]}
      >
        {options.app ? (
          <App />
        ) : (
          <Routes>
            <Route path="/portfolios/:portfolioId" element={<PortfolioTargetBoundary />}>
              <Route
                path="trade/stocks/:symbol"
                element={
                  <>
                    <Link to="/portfolios/2/trade/stocks/AAPL">Other strategy</Link>
                    <StockTradePage />
                  </>
                }
              />
            </Route>
          </Routes>
        )}
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...rendered, user, client, calls };
}
afterEach(() => {
  cleanup();
  clients.forEach((c) => c.clear());
  clients.length = 0;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.cookie = "bj_csrf=; Max-Age=0; path=/";
});
it("requires preview and explicit confirmation, then focuses the immutable historical receipt", async () => {
  const { user, calls } = setup();
  const input = await screen.findByLabelText("Whole-share quantity");
  expect(await screen.findByText("IEX ask")).toBeVisible();
  expect(screen.queryByText("Stock", { exact: true })).toBeNull();
  expect(screen.queryByText(/^(Session:|Status:|Corporate actions:|Regular session)/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry stock" })).toBeNull();
  await user.type(input, "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = await screen.findByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  expect(calls.filter((x) => x.path === "/api/v2/portfolios/1/stock-trades")).toHaveLength(0);
  expect(screen.getByText("Commission")).toBeVisible();
  expect(screen.getByText("Added spread")).toBeVisible();
  expect(screen.queryByText(/Quotes come from IEX/)).toBeNull();
  expect(screen.queryByText(/Stock commission and added spread/)).toBeNull();
  await user.click(confirm);
  const heading = await screen.findByRole("heading", { name: "Order filled" });
  expect(heading).toHaveFocus();
  const receipt = screen.getByRole("region", { name: "Order filled" });
  expect(receipt).toHaveTextContent("Cash after this trade$9,796.00");
  expect(receipt).toHaveTextContent("Shares after this trade2");
  expect(within(receipt).getByRole("link", { name: "Portfolio" })).toHaveAttribute(
    "href",
    "/portfolios/1",
  );
  await user.click(screen.getByRole("button", { name: "Trade again" }));
  expect(screen.getByLabelText("Whole-share quantity")).toHaveValue("");
});
it("shows the chosen portfolio's actual cash and shares for buys and sells", async () => {
  const context = { ...contextFixture(), held_quantity: "9", cash: "2500", buy_max_quantity: "24" };
  const { user } = setup({ context: () => Response.json(context) });
  const ticket = within(await screen.findByRole("region", { name: "Trade ticket" }));
  expect(await ticket.findByText("Cash available $2,500.00")).toBeVisible();
  expect(ticket.getByText("Shares owned 9")).toBeVisible();

  await user.click(ticket.getByRole("radio", { name: "Sell" }));
  expect(ticket.getByText("Cash available $2,500.00")).toBeVisible();
  expect(ticket.getByText("Shares owned 9")).toBeVisible();
  await user.click(ticket.getByRole("button", { name: "Sell all" }));
  expect(ticket.getByRole("textbox", { name: "Whole-share quantity" })).toHaveValue("9");
});

it("explains a reported halt and leaves new preview and confirmation disabled", async () => {
  const context = {
    ...contextFixture(),
    execution_enabled: false,
    execution_reason: "halted",
    buy_max_quantity: "0",
    valid_until: null,
    quote: null,
  };
  const { user, calls } = setup({ context: () => Response.json(context) });
  expect(await screen.findByText("Trading halted. New orders are unavailable.")).toBeVisible();
  await user.type(screen.getByRole("textbox", { name: "Whole-share quantity" }), "3{Enter}");
  expect(screen.getByRole("button", { name: "Preview trade" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Confirm buy" })).toBeDisabled();
  expect(calls.some((call) => call.path.endsWith("/stock-trades/quote"))).toBe(false);
});

it("discloses the coverage of a current exchange halt report", async () => {
  const c = contextFixture();
  c.status = {
    ...c.status,
    source: "nasdaq-rss",
    event_at: "2026-11-10T14:59:55Z",
    valid_until: "2026-11-10T15:01:50Z",
    bootstrap_verified: false,
    continuity_current: false,
  };
  setup({ context: () => Response.json(c) });
  expect(await screen.findByText("Halt reports can be delayed or incomplete.")).toBeVisible();
  expect(screen.getByText("IEX ask")).toBeVisible();
});
it("closed stocks allow only a draft, with no queue or unsafe executable prices", async () => {
  const c = contextFixture();
  Object.assign(c, {
    execution_enabled: false,
    execution_reason: "market_closed",
    buy_max_quantity: "0",
    valid_until: null,
  });
  c.session.state = "closed";
  const { user, calls } = setup({ context: () => new Response(JSON.stringify(c)) });
  const input = await screen.findByLabelText("Whole-share quantity");
  await user.type(input, "3{Enter}");
  expect(input).toHaveValue("3");
  expect(screen.queryByRole("button", { name: "Preview trade" })).toBeNull();
  expect(screen.queryByText("Your quantity is a draft. No order will be queued.")).toBeNull();
  expect(screen.queryByText("Enter a quantity to preview this trade.")).toBeNull();
  expect(screen.getByText("Market closed.")).toBeVisible();
  expect(screen.queryByText("Unavailable", { exact: true })).toBeNull();
  expect(screen.getByRole("button", { name: "Confirm buy" })).toBeDisabled();
  expect(calls.some((x) => x.path.endsWith("/stock-trades/quote"))).toBe(false);
  expect(calls.some((x) => x.path === "/api/v2/portfolios/1/stock-trades")).toBe(false);
});
it.each([true, false])(
  "uses the catalogue for a closed ticket with retained quote %s if trade context cannot load",
  async (retainedQuote) => {
    const now = Date.now();
    const nextOpen = new Date(now + 119.75 * 60_000);
    const catalogue = stocks({
      state: retainedQuote ? "approved" : "unavailable",
      now: new Date(now).toISOString(),
      open: new Date(now - 60_000).toISOString(),
      close: new Date(now + 3_600_000).toISOString(),
    });
    const stock = catalogue.items[0]!;
    Object.assign(stock, { session_reason: "closed" });
    Object.assign(stock.session, {
      state: "closed",
      opens_at: null,
      closes_at: null,
      next_open_at: nextOpen.toISOString(),
    });
    if (retainedQuote) {
      stock.quote!.event_at = new Date(now - 300_000).toISOString();
      stock.quote!.age_seconds = 300;
      stock.quote_reason = "stale";
    }
    setup({
      catalogue: () => Response.json(catalogue),
      context: () => Response.json({ detail: { code: "permission_unavailable" } }, { status: 409 }),
    });
    expect(await screen.findByText("Market closed.")).toBeVisible();
    expect(screen.getByText("Opens in 2 hr")).toHaveAttribute("dateTime", nextOpen.toISOString());
    expect(screen.queryByText("Couldn't load this stock.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Retry stock" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Preview trade" })).toBeNull();
    expect(screen.queryByText("Your quantity is a draft. No order will be queued.")).toBeNull();
    expect(await screen.findByText("Cash available $10,000.00")).toBeVisible();
    if (retainedQuote) {
      expect(screen.getByText("$101.00", { exact: true })).toBeVisible();
      expect(screen.getByText(/Last verified IEX midpoint/)).toBeVisible();
      expect(screen.getByText(catalogue.attribution.required_text)).toBeVisible();
    } else {
      expect(screen.queryByText("$101.00", { exact: true })).toBeNull();
      expect(screen.queryByText(catalogue.attribution.required_text)).toBeNull();
    }
    expect(screen.getByRole("button", { name: "Confirm buy" })).toBeDisabled();
  },
);
it("shows a single message when the stock and its schedule cannot load", async () => {
  setup({ context: () => Response.json({}, { status: 503 }) });
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this stock.");
  expect(screen.getAllByText("Couldn't load this stock.")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Retry stock" })).toBeNull();
});
it("keeps an unresolvable saved receipt as an uncertain attempt instead of allowing a new order", async () => {
  const { user, calls } = setup({
    trade: () =>
      new Response(JSON.stringify({ detail: { code: "receipt_unavailable" } }), { status: 409 }),
  });
  const input = await screen.findByLabelText("Whole-share quantity");
  await user.type(input, "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = screen.getByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await user.click(confirm);
  expect(await screen.findByRole("button", { name: "Check order result" })).toBeEnabled();
  expect(input).toBeDisabled();
  const original = calls.find((c) => c.path === "/api/v2/portfolios/1/stock-trades")!.body;
  await user.click(screen.getByRole("button", { name: "Check order result" }));
  expect(
    calls.filter((c) => c.path === "/api/v2/portfolios/1/stock-trades").map((c) => c.body),
  ).toEqual([original, original]);
});
it.each(["0", "1.5", "1e2", "-2", "1000000000000"])(
  "rejects invalid whole-share quantity %s without requesting a preview",
  async (quantity) => {
    const { user, calls } = setup();
    const input = await screen.findByLabelText("Whole-share quantity");
    await user.type(input, quantity);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Preview trade" })).toBeDisabled();
    expect(calls.some((c) => c.path.endsWith("/quote"))).toBe(false);
  },
);
it("Buy max edits the draft only and side selection highlights ask/bid with keyboard radios", async () => {
  const { user, calls } = setup();
  const input = await screen.findByLabelText("Whole-share quantity");
  await waitFor(() => expect(screen.getByRole("button", { name: "Buy max" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Buy max" }));
  expect(input).toHaveValue("98");
  expect(
    calls.some((c) => c.path.endsWith("/quote") || c.path === "/api/v2/portfolios/1/stock-trades"),
  ).toBe(false);
  expect(screen.getByText("Buy price")).toBeVisible();
  const sell = screen.getByRole("radio", { name: "Sell" });
  await user.click(sell);
  expect(sell).toBeChecked();
  expect(screen.getByText("Sell price")).toBeVisible();
  expect(screen.getByRole("button", { name: "Sell all" })).toBeDisabled();
});
it("announces preview progress and keeps a failed quantity available to retry", async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  let requests = 0;
  const { user, calls } = setup({
    quote: () => (++requests === 1 ? pending : Response.json(quoteFixture())),
  });
  const input = await screen.findByLabelText("Whole-share quantity");
  const status = screen.getByRole("status");
  expect(status).toHaveClass("sr-only");
  await user.type(input, "2");
  const previewButton = screen.getByRole("button", { name: "Preview trade" });
  await user.click(previewButton);
  expect(status).toHaveTextContent("Preparing the trade preview.");
  await act(async () => finish(Response.json({}, { status: 503 })));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Couldn’t prepare this preview. Try again.",
  );
  expect(screen.queryByText("Enter a quantity to preview this trade.")).toBeNull();
  expect(screen.queryByRole("button", { name: "Check order result" })).toBeNull();
  expect(input).toHaveValue("2");
  expect(previewButton).toBeEnabled();
  await user.click(previewButton);
  await waitFor(() => expect(status).toHaveTextContent("Preview ready. Review before confirming."));
  expect(requests).toBe(2);
  expect(calls.some((call) => call.path === "/api/v2/portfolios/1/stock-trades")).toBe(false);
});

it.each(["legacy status", "renewed halt report"])(
  "price changes with %s show old/new values and require reconfirmation",
  async (statusMode) => {
    const economics = {
      ask: "102.00123456",
      exact_mid: "101.00061728",
      exec_price: "102.00123456",
    };
    const q = { ...quoteFixture(), ...economics };
    const changed = {
      code: "price_changed",
      previous_exec_price: "102",
      previous_cash_delta: "-204",
      exec_price_change: "0.00123456",
      cash_delta_change: "0",
      quote: q,
    };
    const displayedContext = contextFixture();
    const initialQuote = quoteFixture();
    if (statusMode === "renewed halt report") {
      displayedContext.status = {
        ...displayedContext.status,
        source: "nasdaq-rss",
        event_at: "2026-11-10T14:59:55Z",
        bootstrap_verified: false,
        continuity_current: false,
      };
      displayedContext.authority!.status_sequence = 0;
      initialQuote.authority.status_sequence = 0;
      q.authority.status_sequence = 0;
      q.authority.continuity_generation++;
    }
    let count = 0;
    const { user, calls } = setup({
      context: () => Response.json(displayedContext),
      quote: () => Response.json(initialQuote),
      trade: () => {
        count++;
        if (count === 1) return new Response(JSON.stringify({ detail: changed }), { status: 409 });
        return Response.json({ ...fillFixture(), ...economics });
      },
    });
    await user.type(await screen.findByLabelText("Whole-share quantity"), "2");
    const status = screen.getByRole("status");
    await user.click(screen.getByRole("button", { name: "Preview trade" }));
    const confirm = screen.getByRole("button", { name: "Confirm buy" });
    await waitFor(() => expect(confirm).toBeEnabled());
    expect(status).toHaveTextContent("Preview ready. Review before confirming.");
    await user.click(confirm);
    const changes = await screen.findByRole("region", { name: "Price changes" });
    expect(changes).toHaveTextContent("Previous execution price$102.00");
    expect(changes).toHaveTextContent("New execution price$102.00123456");
    expect(changes).toHaveTextContent("New cash change−$204.00");
    expect(status).toHaveTextContent(
      "Price changed. Review the updated preview and confirm again.",
    );
    expect(screen.getAllByRole("status")).toEqual([status]);
    expect(count).toBe(1);
    expect(screen.queryByRole("heading", { name: "Order filled" })).toBeNull();
    await user.click(confirm);
    expect(await screen.findByRole("heading", { name: "Order filled" })).toHaveFocus();
    expect(screen.getByRole("region", { name: "Order filled" })).toHaveTextContent(
      "Execution price$102.00123456",
    );
    expect(count).toBe(2);
    const bodies = calls
      .filter((c) => c.path === "/api/v2/portfolios/1/stock-trades")
      .map((c) => c.body!);
    expect(bodies[0].idempotency_key).not.toBe(bodies[1].idempotency_key);
    expect(bodies[1].expected_exec_price).toBe("102.00123456");
  },
);
it("unknown response keeps fields frozen and checks the same original body after closure", async () => {
  let count = 0;
  const { user, calls, client } = setup({
    trade: () => {
      if (++count === 1) throw new Error("lost");
      return new Response(JSON.stringify(fillFixture()));
    },
  });
  const input = await screen.findByLabelText("Whole-share quantity");
  await user.type(input, "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = screen.getByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await user.click(confirm);
  const check = await screen.findByRole("button", { name: "Check order result" });
  expect(input).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Trade again" })).toBeNull();
  const key = client
    .getQueryCache()
    .findAll({ queryKey: ["stockContext", "first@example.test", "1"] })[0]!.queryKey;
  const c = client.getQueryData<Record<string, unknown>>(key)!;
  act(() =>
    client.setQueryData(key, { ...c, execution_enabled: false, execution_reason: "market_closed" }),
  );
  await user.click(check);
  await screen.findByRole("heading", { name: "Order filled" });
  const bodies = calls
    .filter((c) => c.path === "/api/v2/portfolios/1/stock-trades")
    .map((c) => c.body);
  expect(bodies[1]).toEqual(bodies[0]);
});
it("invalid route symbols show an error without stock requests or duplicate navigation", async () => {
  const { calls } = setup({ route: "/trade/stocks/invalid!" });
  expect(await screen.findByRole("heading", { name: "Unknown stock" })).toBeVisible();
  expect(screen.queryByRole("link", { name: "Back to Markets" })).toBeNull();
  expect(calls.some((c) => c.path.includes("/stock-trades"))).toBe(false);
});

it("the authenticated App mounts the distinct stock route", async () => {
  setup({ app: true });
  expect(await screen.findByRole("heading", { name: "Trade AAPL", level: 1 })).toBeVisible();
  expect(await screen.findByLabelText("Whole-share quantity")).toBeVisible();
  expect(screen.getByRole("link", { name: "Markets" })).toHaveAttribute("href", "/");
  const option = await screen.findByRole("option", { name: "Strategy one" });
  expect(screen.getAllByText("Strategy one")).toEqual([option]);
  expect(screen.queryByLabelText("Amount (USD)")).toBeNull();
});

it("omits portfolio names from the stock preview and receipt while retaining the scoped link", async () => {
  const { user, calls } = setup();
  await user.type(await screen.findByLabelText("Whole-share quantity"), "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = await screen.findByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  expect(screen.queryByText("Strategy one")).toBeNull();
  await user.click(confirm);
  const receipt = within(await screen.findByRole("region", { name: "Order filled" }));
  expect(receipt.queryByText("Strategy one")).toBeNull();
  expect(receipt.getByRole("link", { name: "Portfolio" })).toHaveAttribute("href", "/portfolios/1");
  await user.click(receipt.getByRole("button", { name: "Trade again" }));
  expect(screen.getByLabelText("Whole-share quantity")).toHaveValue("");
  expect(calls.filter((c) => c.path === "/api/v2/portfolios/1/stock-trades")).toHaveLength(1);
});
it("omits even a long portfolio name from the stock ticket", async () => {
  const name = "<script>" + "a".repeat(43) + "</script>";
  setup({ name });
  await screen.findByLabelText("Whole-share quantity");
  expect(screen.queryByText(name)).toBeNull();
  expect(document.querySelector("script")).toBeNull();
});
it("suppresses every financial field and receipt when the original portfolio is lost during confirmation", async () => {
  let closed = false,
    resolve!: (v: Response) => void;
  const { user, calls } = setup({
    metadata: () =>
      closed ? [{ id: "2", name: "Strategy two" }] : [{ id: "1", name: "Strategy one" }],
    trade: () =>
      new Promise<Response>((done) => {
        resolve = done;
      }),
  });
  await user.type(await screen.findByLabelText("Whole-share quantity"), "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = screen.getByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await user.click(confirm);
  closed = true;
  await act(async () => {
    resolve(
      new Response(JSON.stringify({ detail: { code: "portfolio_unavailable" } }), { status: 404 }),
    );
  });
  await screen.findByRole("heading", { name: "Portfolio unavailable" });
  expect(await screen.findByText(/An earlier order's result is unconfirmed/)).toBeVisible();
  expect(screen.queryByLabelText("Whole-share quantity")).toBeNull();
  expect(screen.queryByText(/^Cash available/)).toBeNull();
  expect(screen.queryByRole("heading", { name: "Order filled" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Check order result" })).toBeNull();
  expect(calls.some((c) => c.path === "/api/v2/portfolios/2/stock-trades")).toBe(false);
});
it("does not display or relabel a late original stock receipt in a sibling ticket", async () => {
  let resolve!: (v: Response) => void;
  const { user, calls } = setup({
    trade: () =>
      new Promise<Response>((done) => {
        resolve = done;
      }),
  });
  await user.type(await screen.findByLabelText("Whole-share quantity"), "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = screen.getByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await user.click(confirm);
  await user.click(screen.getByRole("link", { name: "Other strategy" }));
  await waitFor(() => expect(screen.getByLabelText("Whole-share quantity")).toHaveValue(""));
  expect(await screen.findByText("Cash available $2,500.00")).toBeVisible();
  expect(screen.queryByText("Cash available $10,000.00")).toBeNull();
  expect(screen.queryByText("Strategy two")).toBeNull();
  await act(async () => {
    resolve(new Response(JSON.stringify(fillFixture())));
  });
  expect(screen.queryByRole("heading", { name: "Order filled" })).toBeNull();
  expect(screen.queryByText("Strategy one")).toBeNull();
  expect(calls.some((c) => c.path === "/api/v2/portfolios/2/stock-trades")).toBe(false);
});

it("explains a conflicting original reference without identifying another portfolio", async () => {
  const { user, calls } = setup({
    trade: () =>
      new Response(JSON.stringify({ detail: { code: "idempotency_conflict" } }), { status: 409 }),
  });
  await user.type(await screen.findByLabelText("Whole-share quantity"), "2");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  const confirm = screen.getByRole("button", { name: "Confirm buy" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await user.click(confirm);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This order reference belongs to a different portfolio or request. Return to the original portfolio to check it.",
  );
  expect(screen.queryByText("Strategy two")).toBeNull();
  expect(calls.filter((c) => c.path === "/api/v2/portfolios/1/stock-trades")).toHaveLength(1);
});
