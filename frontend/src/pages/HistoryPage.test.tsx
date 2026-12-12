import { afterEach, expect, it, vi } from "vitest";
import { act, screen, within } from "@testing-library/react";
import { renderWithClient as renderClient } from "@/test/render";
import type { ReactElement } from "react";
import { Link, Route, Routes } from "react-router";
import { PortfolioTargetBoundary } from "@/components/PortfolioTargetBoundary";
import type { PortfolioSummary } from "@/api/portfolios";
import HistoryPage from "./HistoryPage";
import type {
  EventBondCoupon,
  EventBondPrincipal,
  EventDividend,
  EventDividendCorrection,
  EventHistoryItem,
  EventMetalTrade,
  EventTrade,
} from "@/api/eventHistory";
import { useQueryClient } from "@tanstack/react-query";

const item: EventTrade = {
  kind: "trade",
  asset_type: "crypto",
  id: "trade:9007199254740993",
  recorded_at: "2026-10-30T08:01:02.123456Z",
  symbol: "BTC",
  name: "Bitcoin",
  side: "buy",
  quantity: "0.00000001",
  exec_price: "123.45678901",
  fee: "0.25",
  cash_delta: "-100.00",
  filled_at: "2026-10-30T08:01:02.123456Z",
  source: null,
  feed: null,
  quote_at: null,
};
const cursor = (id = item.id) =>
  btoa(
    JSON.stringify({
      v: 3,
      portfolio_id: "1",
      recorded_at: item.recorded_at,
      kind_rank: 4,
      source_id: id.split(":")[1],
    }),
  )
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
function historyFetch(
  fetch: typeof globalThis.fetch,
  metadata: PortfolioSummary[] = [{ id: "1", name: "My portfolio" }],
) {
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input) === "/api/v2/me")
      return Promise.resolve(new Response(JSON.stringify({ email: "history@example.test" })));
    if (String(input) === "/api/v2/portfolios")
      return Promise.resolve(new Response(JSON.stringify(metadata)));
    return fetch(input, init);
  });
}
function renderWithClient(ui: ReactElement, route = "/portfolios/1/history") {
  return renderClient(
    <>
      <Link to="/portfolios/2/history">Open sibling</Link>
      <Routes>
        <Route path="/portfolios/:portfolioId/history" element={<PortfolioTargetBoundary />}>
          <Route index element={ui} />
        </Route>
      </Routes>
    </>,
    { route },
  );
}
const ok = (items: EventHistoryItem[] = [item], next_cursor: string | null = null) =>
  Promise.resolve(
    new Response(
      JSON.stringify({
        items,
        next_cursor: next_cursor === null ? null : cursor(items.at(-1)!.id),
      }),
    ),
  );

it("reconciles exact metal settlements through the owned History controls and continuation", async () => {
  const fill: EventMetalTrade = {
    kind: "metal_trade",
    asset_type: "metal",
    id: "metal_trade:9007199254740993",
    recorded_at: "2026-12-10T00:16:00.000001Z",
    filled_at: "2026-12-10T00:16:00.000001Z",
    symbol: "XAU",
    name: "Gold",
    side: "buy",
    quantity: "0.001",
    cash_delta: "-3.83",
    mark: {
      quote_id: "1",
      price: "3829.9999900000000000",
      price_date: "2026-12-09",
      observed_at: "2026-12-09T00:00:00Z",
      published_at: "2026-12-10T00:15:00Z",
      source: "worldspotrate",
      mode: "daily_reference",
      basis: "utc_daily_composite_close",
    },
  };
  const sell: EventMetalTrade = {
    ...fill,
    id: "metal_trade:2",
    recorded_at: "2026-12-10T00:15:05.000000Z",
    filled_at: "2026-12-10T00:15:05.000000Z",
    side: "sell",
    quantity: "0.002",
    cash_delta: "7.66",
  };
  const continuation = btoa(
    JSON.stringify({
      v: 6,
      portfolio_id: "1",
      recorded_at: fill.recorded_at,
      kind_rank: 8,
      source_id: fill.id.split(":")[1],
      activity: "all",
      asset: "metal",
    }),
  )
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
  const base = "/api/v2/portfolios/1/event-history";
  const fetch = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url === base) return ok([fill, item]);
    if (url === `${base}?asset=metal`)
      return Promise.resolve(
        new Response(JSON.stringify({ items: [fill], next_cursor: continuation })),
      );
    if (
      url === `${base}?cursor=${continuation}&asset=metal` ||
      url === `${base}?activity=sell&asset=metal`
    )
      return ok([sell]);
    return ok([]);
  });
  historyFetch(fetch, [
    { id: "1", name: "My portfolio" },
    { id: "2", name: "Sibling" },
  ]);
  const { user } = renderWithClient(<HistoryPage />);
  const list = await screen.findByRole("list", { name: "Account activity" });
  expect(list).toHaveTextContent("Bitcoin");
  const summary = within(list).getAllByRole("listitem")[0].querySelector("summary")!;
  expect(summary).toHaveTextContent("Bought Gold");
  expect(within(summary).getByText("0.001 oz t")).toBeVisible();
  expect(within(summary).getByText("0.001 troy ounces")).toBeInTheDocument();
  expect(within(summary).getByText("−$3.83")).toBeVisible();
  expect(summary.querySelector("time")).toHaveAttribute("datetime", fill.filled_at);
  expect(summary.querySelector("time")).toHaveTextContent(
    new Intl.DateTimeFormat(undefined, { timeStyle: "short" }).format(new Date(fill.filled_at)),
  );
  const activity = screen.getByRole("combobox", { name: "Filter activity" });
  const assets = screen.getByRole("combobox", { name: "Filter assets" });
  activity.focus();
  await user.tab();
  expect(assets).toHaveFocus();
  await user.selectOptions(assets, "metal");
  const filtered = await screen.findByRole("list", { name: "Account activity" });
  expect(filtered).not.toHaveTextContent("Bitcoin");
  expect(assets).toHaveFocus();
  const filteredSummary = within(filtered).getByRole("listitem").querySelector("summary")!;
  await user.tab();
  expect(filteredSummary).toHaveFocus();
  await user.click(filteredSummary);
  expect(within(filtered).getByRole("link", { name: "WorldSpotRate" })).toBeVisible();
  expect(within(activity).getByRole("option", { name: "Buy" })).toBeEnabled();
  expect(within(activity).getByRole("option", { name: "Sell" })).toBeEnabled();
  expect(within(activity).getByRole("option", { name: "Dividend" })).toBeDisabled();
  const more = screen.getByRole("button", { name: "Load more" });
  more.focus();
  await user.keyboard("{Enter}");
  expect(await within(filtered).findByText("+$7.66")).toBeVisible();
  expect(filtered).toHaveTextContent("Sold Gold");
  await user.selectOptions(activity, "sell");
  const soldOnly = await screen.findByRole("list", { name: "Account activity" });
  expect(soldOnly).toHaveTextContent("Sold Gold");
  expect(soldOnly).not.toHaveTextContent("Bought Gold");
  await user.click(screen.getByRole("link", { name: "Open sibling" }));
  expect(await screen.findByText("No activity yet")).toBeVisible();
  expect(screen.queryByText("Gold")).not.toBeInTheDocument();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    base,
    `${base}?asset=metal`,
    `${base}?cursor=${continuation}&asset=metal`,
    `${base}?activity=sell&asset=metal`,
    "/api/v2/portfolios/2/event-history",
  ]);
});

it("keeps co-due bond payments separate and scopes compact filters to the open portfolio", async () => {
  const facts = {
    asset_type: "bond",
    issue_key: "corporate-us665859ay02",
    name: "Northern Trust 4.150% 2030",
    symbol: "US665859AY02",
    face: "2000",
    recorded_at: "2030-11-20T15:00:00.000000Z",
    effective_on: "2030-11-19",
  } as const;
  const coupon: EventBondCoupon = {
    ...facts,
    kind: "coupon",
    id: "coupon:1",
    cash_delta: "41.50",
    coupon_percent: "4.150",
  };
  const principal: EventBondPrincipal = {
    ...facts,
    kind: "principal",
    id: "principal:2",
    cash_delta: "2000.00",
    retired_cost_basis: "1918.15",
  };
  const base = "/api/v2/portfolios/1/event-history";
  const fetch = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url === base) return ok([principal, coupon, item]);
    if (url === `${base}?asset=bond`) return ok([principal, coupon]);
    if (url === `${base}?activity=coupon&asset=bond`) return ok([coupon]);
    if (url === `${base}?activity=principal&asset=bond`) return ok([principal]);
    return ok([]);
  });
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  const list = await screen.findByRole("list", { name: "Account activity" });
  const [principalRow, couponRow] = within(list).getAllByRole("listitem");
  expect(principalRow.querySelector("summary")).toHaveTextContent("Principal repayment");
  expect(principalRow.querySelector("summary")).toHaveTextContent("+$2,000.00");
  expect(couponRow.querySelector("summary")).toHaveTextContent("Coupon");
  expect(couponRow.querySelector("summary")).toHaveTextContent("+$41.50");
  for (const row of [principalRow, couponRow]) {
    expect(row.querySelector("summary")).toHaveTextContent(facts.name);
    expect(row.querySelector('summary time[datetime="2030-11-19"]')).toBeVisible();
  }
  const activity = screen.getByRole("combobox", { name: "Filter activity" });
  const asset = screen.getByRole("combobox", { name: "Filter assets" });
  activity.focus();
  await user.tab();
  expect(asset).toHaveFocus();
  await user.selectOptions(asset, "bond");
  await screen.findByText("+$41.50");
  expect(screen.queryByText("Bitcoin")).not.toBeInTheDocument();
  expect(within(activity).getByRole("option", { name: "Buy" })).toBeEnabled();
  expect(within(activity).getByRole("option", { name: "Sell" })).toBeEnabled();
  expect(within(activity).getByRole("option", { name: "Dividend" })).toBeDisabled();
  await user.selectOptions(activity, "coupon");
  expect(await screen.findByText("+$41.50")).toBeVisible();
  expect(screen.queryByText("+$2,000.00")).not.toBeInTheDocument();
  expect(activity).toHaveFocus();
  await user.selectOptions(activity, "principal");
  expect(await screen.findByText("+$2,000.00")).toBeVisible();
  expect(screen.queryByText("+$41.50")).not.toBeInTheDocument();
  await user.selectOptions(asset, "stock");
  expect(await screen.findByText("No matching activity")).toBeVisible();
  expect(activity).toHaveValue("all");
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    base,
    `${base}?asset=bond`,
    `${base}?activity=coupon&asset=bond`,
    `${base}?activity=principal&asset=bond`,
    `${base}?asset=stock`,
  ]);
});

it("keeps the History page heading for navigation", async () => {
  historyFetch(() => ok([]));
  renderWithClient(<HistoryPage />);
  expect(await screen.findByRole("heading", { name: "History" })).toBeVisible();
});
it("opens the original catalog issue in the owned portfolio from expanded History", async () => {
  const stock: EventTrade = {
    ...item,
    id: "trade:2",
    asset_type: "stock",
    catalog_id: "9007199254740993",
    symbol: "4Q.A+/=C",
    name: "Original shares",
    quantity: "1",
    exec_price: "100.00",
    fee: "0",
    source: "alpaca",
    feed: "iex",
    quote_at: item.recorded_at,
  };
  historyFetch(() => ok([item, stock]));
  const { user } = renderWithClient(<HistoryPage />);
  const label = await screen.findByText(stock.symbol);
  const summary = label.closest("summary")!;
  expect(within(summary).getByText(`${stock.name} ·`)).toBeVisible();
  await user.click(label);
  expect(
    screen.getByRole("link", { name: `View stock ticket for ${stock.symbol}` }),
  ).toHaveAttribute("href", "/portfolios/1/trade/catalog/9007199254740993");
  await user.click(screen.getByText(item.symbol));
  expect(screen.getAllByRole("link", { name: /^View stock ticket/ })).toHaveLength(1);
});
afterEach(() => vi.unstubAllGlobals());
it("reserves the initial loading region", async () => {
  historyFetch(() => new Promise(() => {}));
  renderWithClient(<HistoryPage />);
  expect(await screen.findByRole("status", { name: "Loading history" })).toHaveAttribute(
    "aria-busy",
    "true",
  );
});

it("cancels the first page when the view unmounts", async () => {
  let signal: AbortSignal | undefined;
  historyFetch((_url, init) => {
    signal = init?.signal as AbortSignal;
    return new Promise(() => {});
  });
  const { unmount } = renderWithClient(<HistoryPage />);
  await vi.waitFor(() => expect(signal?.aborted).toBe(false));
  unmount();
  expect(signal?.aborted).toBe(true);
});

it("keeps Refresh focusable and blocks repeated activation during an in-flight refresh", async () => {
  let resolve: (value: Response) => void = () => {};
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => ok())
    .mockImplementation(
      () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    );
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  await screen.findByRole("list");
  await user.click(screen.getByRole("button", { name: "Update history" }));
  const refresh = screen.getByRole("button", { name: "Updating history…" });
  expect(refresh).toBeEnabled();
  expect(refresh).toHaveAttribute("aria-disabled", "true");
  expect(refresh).toHaveFocus();
  await user.click(refresh);
  await user.keyboard("{Enter} ");
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("list")).toHaveTextContent("−$100.00");
  resolve(new Response(JSON.stringify({ items: [item], next_cursor: null })));
  await vi.waitFor(() =>
    expect(screen.getByRole("button", { name: "Update history" })).toBeEnabled(),
  );
  await vi.waitFor(() => expect(refresh).toHaveAttribute("aria-disabled", "false"));
  expect(refresh).toHaveFocus();
});
it.each([
  ["Try again", false],
  ["Retry refresh", false],
  ["Retry refresh", true],
] as const)(
  "preserves %s focus through retry and recovery (move focus: %s)",
  async (label, moveFocus) => {
    let finish!: (response: Response) => void;
    const fetch = vi.fn();
    if (label === "Retry refresh") fetch.mockImplementationOnce(() => ok());
    fetch.mockResolvedValueOnce(new Response("{}", { status: 500 })).mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    historyFetch(fetch);
    const { user } = renderWithClient(<HistoryPage />);
    if (label === "Retry refresh") {
      await screen.findByRole("list");
      await user.click(screen.getByRole("button", { name: "Update history" }));
    }
    const retry = await screen.findByRole("button", { name: label });
    await user.click(retry);
    const refresh = screen.getByRole("button", { name: "Updating history…" });
    expect(refresh).toHaveAttribute("aria-disabled", "true");
    const count = fetch.mock.calls.length;
    if (label === "Retry refresh") {
      expect(retry).toHaveFocus();
      expect(retry).toHaveAttribute("aria-disabled", "true");
      await user.click(retry);
      await user.keyboard("{Enter} ");
    } else {
      expect(refresh).toHaveFocus();
    }
    expect(fetch).toHaveBeenCalledTimes(count);
    if (moveFocus) await user.tab();
    const focused = document.activeElement;
    await act(async () => finish(await ok()));
    await vi.waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    if (moveFocus) expect(document.activeElement).toBe(focused);
    else expect(refresh).toHaveFocus();
  },
);

it("keeps entry details collapsed until opened without a false end message", async () => {
  const fetch = vi.fn(() =>
    ok(
      [
        item,
        { ...item, id: "trade:2", side: "sell", cash_delta: "99.50" },
        { ...item, id: "trade:1", side: "sell", cash_delta: "0.00" },
      ],
      cursor(),
    ),
  );
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  const cards = await screen.findByRole("list", { name: "Account activity" });
  const [first] = within(cards).getAllByRole("listitem");
  for (const text of ["Buy", "Sell", "−$100.00", "+$99.50", "$0.00"]) {
    expect(cards).toHaveTextContent(text);
  }
  const summary = first!.querySelector("summary")!;
  expect(within(summary).getByText("₿")).toHaveAttribute("aria-hidden", "true");
  expect(within(summary).getByText("Bitcoin ·")).toBeVisible();
  expect(first!.querySelector("details")).not.toHaveAttribute("open");
  expect(within(first!).getByText("Quantity")).not.toBeVisible();
  await user.click(summary);
  for (const text of ["Bitcoin", "0.00000001", "$123.46", "$0.25"]) {
    expect(within(first!).getByText(text)).toBeVisible();
  }
  expect(within(first!).getAllByRole("time")[0]).toHaveAttribute("title", item.recorded_at);
  expect(screen.queryByText("All events loaded.")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
});
it("shows only successful empty responses as empty", async () => {
  historyFetch(() => ok([]));
  renderWithClient(<HistoryPage />);
  expect(await screen.findByText("No activity yet")).toBeVisible();
  expect(screen.getByRole("link", { name: "Browse markets" })).toHaveAttribute("href", "/");
});
it("retries an initial error", async () => {
  historyFetch(
    vi
      .fn()
      .mockResolvedValueOnce(new Response("{}", { status: 500 }))
      .mockImplementation(() => ok()),
  );
  const { user } = renderWithClient(<HistoryPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Can't load your history right now. Try again.",
  );
  expect(screen.queryByText("No activity yet")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("list", { name: "Account activity" })).toHaveTextContent(
    "−$100.00",
  );
});
it("retains fills after failed refresh and can retry", async () => {
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => ok())
    .mockResolvedValueOnce(new Response("{}", { status: 500 }))
    .mockImplementation(() => ok());
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  await screen.findByRole("list");
  await user.click(screen.getByRole("button", { name: "Update history" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Couldn't refresh your history. Showing the last successful update.",
  );
  expect(screen.getByRole("list")).toHaveTextContent("−$100.00");
  await user.click(screen.getByRole("button", { name: "Retry refresh" }));
  await vi.waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("appends three ordered pages once, retries the same cursor and transfers final button focus", async () => {
  let finish: (value: Response) => void = () => {};
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => ok([item], cursor()))
    .mockImplementationOnce(
      () =>
        new Promise<Response>((done) => {
          finish = done;
        }),
    )
    .mockResolvedValueOnce(new Response("{}", { status: 500 }))
    .mockImplementationOnce(() =>
      ok(
        [{ ...item, id: "trade:9007199254740992", name: "Second" }],
        cursor("trade:9007199254740992"),
      ),
    )
    .mockImplementationOnce(() => ok([{ ...item, id: "trade:9007199254740991", name: "Third" }]));
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  const button = await screen.findByRole("button", { name: "Load more" });
  await user.dblClick(button);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("button", { name: "Loading more events…" })).toBeDisabled();
  finish(new Response("{}", { status: 500 }));
  await user.click(await screen.findByRole("button", { name: "Try loading more" }));
  expect(await screen.findByRole("button", { name: "Try loading more" })).toBeEnabled();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Couldn't load more events. Your loaded events are still here.",
  );
  expect(
    screen.queryByText("Couldn't refresh your history. Showing the last successful update."),
  ).toBeNull();
  expect(screen.getByRole("list")).toHaveTextContent("−$100.00");
  await user.click(screen.getByRole("button", { name: "Try loading more" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("1 more events loaded. 2 events shown."),
  );
  expect(button).toHaveFocus();
  expect(screen.queryByText("All events loaded.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Load more" }));
  const end = await screen.findByText("All events loaded.");
  expect(end).toHaveFocus();
  expect(end).toHaveAttribute("tabindex", "-1");
  expect(
    within(screen.getByRole("list"))
      .getAllByRole("listitem")
      .map((row) => row.textContent),
  ).toEqual([
    expect.stringContaining("Bitcoin"),
    expect.stringContaining("Second"),
    expect.stringContaining("Third"),
  ]);
  expect(fetch.mock.calls.map((args) => String(args[0]))).toEqual([
    "/api/v2/portfolios/1/event-history",
    `/api/v2/portfolios/1/event-history?cursor=${cursor()}`,
    `/api/v2/portfolios/1/event-history?cursor=${cursor()}`,
    `/api/v2/portfolios/1/event-history?cursor=${cursor()}`,
    `/api/v2/portfolios/1/event-history?cursor=${cursor("trade:9007199254740992")}`,
  ]);
});

it("disables append during background refresh and preserves focus elsewhere on exhaustion", async () => {
  let finish: (value: Response) => void = () => {};
  historyFetch(
    vi
      .fn()
      .mockImplementationOnce(() => ok([item], cursor()))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((done) => {
            finish = done;
          }),
      ),
  );
  const { user } = renderWithClient(<HistoryPage />);
  await screen.findByRole("button", { name: "Load more" });
  const refresh = screen.getByRole("button", { name: "Update history" });
  await user.click(refresh);
  expect(screen.getByRole("button", { name: "Load more" })).toBeDisabled();
  finish(new Response(JSON.stringify({ items: [item], next_cursor: null })));
  await screen.findByText("All events loaded.");
  expect(refresh).toHaveFocus();
});

it("preserves append focus intent when a native disabled control blurs before final publication", async () => {
  let finish: (value: Response) => void = () => {};
  historyFetch(
    vi
      .fn()
      .mockImplementationOnce(() => ok([item], cursor()))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((done) => {
            finish = done;
          }),
      ),
  );
  const { user } = renderWithClient(<HistoryPage />);
  const append = await screen.findByRole("button", { name: "Load more" });
  await user.click(append);
  expect(append).toBeDisabled();
  // JSDOM retains native disabled focus, unlike Chromium. Explicitly model
  // that browser blur while preserving the original keyboard activation.
  document.body.tabIndex = -1;
  document.body.focus();
  document.body.removeAttribute("tabindex");
  expect(document.body).toHaveFocus();
  finish(new Response(JSON.stringify({ items: [{ ...item, id: "trade:2" }], next_cursor: null })));
  expect(await screen.findByText("All events loaded.")).toHaveFocus();
});

it.each(["native blur", "retained focus", "moved focus"] as const)(
  "keeps failed append focus usable after %s",
  async (focus) => {
    let finish: (value: Response) => void = () => {};
    historyFetch(
      vi
        .fn()
        .mockImplementationOnce(() => ok([item], cursor()))
        .mockImplementationOnce(
          () =>
            new Promise<Response>((done) => {
              finish = done;
            }),
        ),
    );
    const { user } = renderWithClient(<HistoryPage />);
    const append = await screen.findByRole("button", { name: "Load more" });
    const scrollIntoView = vi.fn();
    append.scrollIntoView = scrollIntoView;
    vi.spyOn(append, "getBoundingClientRect").mockReturnValue(
      new DOMRect(0, window.innerHeight - 36.5, 144, 44),
    );
    const activity = screen.getByRole("combobox", { name: "Filter activity" });
    await user.click(append);
    if (focus === "native blur") {
      document.body.tabIndex = -1;
      document.body.focus();
      document.body.removeAttribute("tabindex");
    } else if (focus === "moved focus") {
      activity.focus();
    }
    finish(new Response("unavailable", { status: 503 }));
    const retry = await screen.findByRole("button", { name: "Try loading more" });
    expect(retry).not.toBeDisabled();
    await vi.waitFor(() => {
      if (focus === "moved focus") {
        expect(activity).toHaveFocus();
        expect(scrollIntoView).not.toHaveBeenCalled();
      } else {
        expect(retry).toHaveFocus();
        expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest", inline: "nearest" });
      }
    });
  },
);

it("keeps focus on another control when append finishes and refresh announces the current count", async () => {
  let finish: (value: Response) => void = () => {};
  historyFetch(
    vi
      .fn()
      .mockImplementationOnce(() => ok([item], cursor()))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((done) => {
            finish = done;
          }),
      )
      .mockImplementationOnce(() => ok([item])),
  );
  const { user } = renderWithClient(<HistoryPage />);
  await user.click(await screen.findByRole("button", { name: "Load more" }));
  const region = within(screen.getByRole("list", { name: "Account activity" })).getAllByRole(
    "listitem",
  )[0]!;
  region.focus();
  finish(new Response(JSON.stringify({ items: [{ ...item, id: "trade:2" }], next_cursor: null })));
  await screen.findByText("All events loaded.");
  expect(region).toHaveFocus();
  expect(screen.getByRole("status")).toHaveTextContent("1 more events loaded. 2 events shown.");
  await user.click(screen.getByRole("button", { name: "Update history" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent(/^1 events shown\.$/),
  );
});

async function viewOriginal(user: ReturnType<typeof renderWithClient>["user"], list: HTMLElement) {
  const correction = within(list)
    .getAllByRole("listitem")
    .find((item) => item.querySelector("summary")?.textContent?.includes("Dividend correction"));
  await user.click(correction!.querySelector("summary")!);
  await user.click(within(correction!).getByRole("button", { name: "View original dividend" }));
}

const dividend: EventDividend = {
  kind: "dividend",
  id: "dividend:1",
  payment_reference: "dividend:1",
  recorded_at: "2026-11-12T15:00:00.000001Z",
  credited_at: "2026-11-12T15:00:00.000001Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "A very long saved company name ".repeat(7),
  cash_delta: "1.00",
  credited_amount: "1.00",
  eligible_quantity: "100000000",
  rate: "0.00000001",
  cutoff: "2026-11-10T14:30:00Z",
  ex_date: "2026-11-10",
  record_date: null,
  payable_date: "2026-11-12",
};
const held: EventDividendCorrection = {
  kind: "dividend_correction",
  id: "dividend_correction:2",
  decision_reference: "dividend_correction:2",
  recorded_at: dividend.recorded_at,
  asset_type: "stock",
  symbol: "AAPL",
  name: dividend.name,
  cash_delta: "0.00",
  payment_reference: dividend.id,
  outcome: "held_uncertain",
  reason: "terms_unverified",
  desired_total: null,
  cumulative_applied_before: "1.00",
  proposed_delta: null,
  applied_delta: "0.00",
  terms: null,
  original: dividend,
};

it("starts a fresh filtered history while an append is pending", async () => {
  let finishAppend!: (response: Response) => void;
  const append = new Promise<Response>((resolve) => {
    finishAppend = resolve;
  });
  const base = "/api/v2/portfolios/1/event-history";
  const correction = { ...held, recorded_at: "2026-11-12T15:00:00.000002Z" };
  const filteredCursor = btoa(
    JSON.stringify({
      v: 4,
      portfolio_id: "1",
      recorded_at: correction.recorded_at,
      kind_rank: 1,
      source_id: "2",
      activity: "dividend",
      asset: "all",
    }),
  )
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
  const filteredAppend = `${base}?cursor=${filteredCursor}&activity=dividend`;
  const fetch = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url === filteredAppend) return ok([dividend]);
    if (url.startsWith(`${base}?cursor=`)) return append;
    if (url === `${base}?activity=dividend`)
      return Promise.resolve(
        new Response(JSON.stringify({ items: [correction], next_cursor: filteredCursor })),
      );
    return ok([item], "more");
  });
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  await user.click(await screen.findByRole("button", { name: "Load more" }));
  const activity = screen.getByRole("combobox", { name: "Filter activity" });
  activity.focus();
  await user.selectOptions(activity, "dividend");
  const rows = await screen.findByRole("list", { name: "Account activity" });
  expect(rows).not.toHaveTextContent("BTC");
  expect(activity).toHaveFocus();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    base,
    `${base}?cursor=${cursor()}`,
    `${base}?activity=dividend`,
  ]);

  await viewOriginal(user, rows);
  const original = screen.getByRole("heading", { name: /^Original dividend/ });
  expect(original).toHaveFocus();
  await act(async () => {
    finishAppend(
      new Response(JSON.stringify({ items: [{ ...item, id: "trade:2" }], next_cursor: null })),
    );
  });
  expect(original).toHaveFocus();
  expect(screen.getByRole("status")).not.toHaveTextContent("more events loaded");

  await user.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("All events loaded.")).toHaveFocus();
  expect(fetch.mock.calls.at(-1)?.[0]).toBe(filteredAppend);
  expect(within(rows).getAllByRole("listitem")).toHaveLength(2);

  await user.selectOptions(activity, "all");
  expect(await screen.findByText("BTC")).toBeVisible();
  expect(fetch.mock.calls.at(-1)?.[0]).toBe(base);
  expect(within(screen.getByRole("list")).getAllByRole("listitem")).toHaveLength(1);
  expect(screen.queryByRole("heading", { name: /^Original dividend/ })).not.toBeInTheDocument();
});

it("clears both filters from the no-match state and restores focus to activity", async () => {
  const base = "/api/v2/portfolios/1/event-history";
  const fetch = vi.fn<typeof globalThis.fetch>(() => ok([]));
  historyFetch(fetch);
  const { user } = renderWithClient(<HistoryPage />);
  expect(await screen.findByText("No activity yet")).toBeVisible();
  const activity = screen.getByRole("combobox", { name: "Filter activity" });
  const asset = screen.getByRole("combobox", { name: "Filter assets" });
  await user.selectOptions(activity, "sell");
  expect(await screen.findByText("No matching activity")).toBeVisible();
  await user.selectOptions(asset, "stock");
  expect(await screen.findByText("No matching activity")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(await screen.findByText("No activity yet")).toBeVisible();
  expect(activity).toHaveValue("all");
  expect(asset).toHaveValue("all");
  expect(activity).toHaveFocus();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    base,
    `${base}?activity=sell`,
    `${base}?activity=sell&asset=stock`,
    base,
  ]);
});

it("renders all mixed kinds in server order and opens a loaded original dividend", async () => {
  const crypto = { ...item, recorded_at: dividend.recorded_at, filled_at: dividend.recorded_at };
  const split = {
    kind: "split",
    id: "split:1",
    recorded_at: dividend.recorded_at,
    asset_type: "stock",
    symbol: "AAPL",
    name: "AAPL",
    cash_delta: "0.00",
    ratio_new: "3",
    ratio_old: "2",
    quantity_before: "2",
    quantity_after: "3",
    cost_basis_before: "100.00",
    cost_basis_after: "100.00",
    effective_at: dividend.cutoff,
  } as const;
  historyFetch(() => ok([crypto, dividend, split, held]));
  const { user } = renderWithClient(<HistoryPage />);
  const table = await screen.findByRole("list");
  expect(within(table).getAllByRole("heading", { level: 2 })).toHaveLength(1);
  const rows = within(table).getAllByRole("listitem");
  expect(rows.map((row) => row.id)).toEqual([
    expect.stringMatching(new RegExp(`^history-1-\\d+-${crypto.id}$`)),
    expect.stringMatching(new RegExp(`^history-1-\\d+-${dividend.id}$`)),
    expect.stringMatching(new RegExp(`^history-1-\\d+-${split.id}$`)),
    expect.stringMatching(new RegExp(`^history-1-\\d+-${held.id}$`)),
  ]);
  expect(table).toHaveTextContent("USD 0.00000001 per share");
  expect(table).toHaveTextContent("Held when recorded");
  expect(table).toHaveTextContent(
    "The corrected dividend terms need verification. No cash changed.",
  );
  expect(table).toHaveTextContent("Crypto");
  expect(table).toHaveTextContent("Stock");
  expect(rows[1]).toHaveTextContent(dividend.name.trim());
  await viewOriginal(user, table);
  expect(rows[1]).toHaveFocus();
  expect(rows[1]?.querySelector("details")).toHaveAttribute("open");
  expect(screen.queryByRole("button", { name: "Back to correction" })).not.toBeInTheDocument();
});

function SignOut() {
  const client = useQueryClient();
  return <button onClick={() => client.setQueryData(["me"], null)}>Test sign out</button>;
}

it("removes offpage original details immediately on logout", async () => {
  historyFetch(() => ok([held]));
  const { user } = renderWithClient(
    <>
      <HistoryPage />
      <SignOut />
    </>,
  );
  const table = await screen.findByRole("list");
  await viewOriginal(user, table);
  const heading = screen.getByRole("heading", { name: /^Original dividend/ });
  expect(heading).toHaveFocus();
  await user.click(screen.getByRole("button", { name: "Test sign out" }));
  expect(screen.queryByRole("list")).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: /^Original dividend/ })).not.toBeInTheDocument();
  expect(screen.queryByText(dividend.payment_reference)).not.toBeInTheDocument();
});

it("shows the full escaped portfolio context on History and original details", async () => {
  const name = ("<strong>Strategy</strong> " + "Long name ".repeat(4)).slice(0, 60).trim();
  historyFetch(() => ok([held]), [{ id: "1", name }]);
  const { user } = renderWithClient(<HistoryPage />);
  const table = await screen.findByRole("list");
  expect(screen.getByRole("combobox", { name: "History portfolio" })).toHaveDisplayValue(name);
  expect(document.querySelector("strong")).toBeNull();
  await viewOriginal(user, table);
  const region = screen.getByRole("region", { name: /^Original dividend/ });
  expect(within(region).getByText(name)).toHaveClass("min-w-0", "[overflow-wrap:anywhere]");
  expect(region.querySelector("strong")).toBeNull();
});

it("resets original detail state for a sibling sharing the same global event and reference IDs", async () => {
  const original = {
    ...dividend,
    eligible_quantity: "50000000",
    credited_amount: "0.50",
    cash_delta: "0.50",
  };
  const sibling = { ...held, cumulative_applied_before: "0.50", original };
  const fetch = vi.fn((input: RequestInfo | URL) =>
    String(input).includes("/2/") ? ok([sibling]) : ok([held]),
  );
  historyFetch(fetch, [
    { id: "1", name: "My portfolio" },
    { id: "2", name: "Sibling" },
  ]);
  const { user } = renderWithClient(<HistoryPage />);
  await viewOriginal(user, await screen.findByRole("list", { name: "Account activity" }));
  const oldHeading = screen.getByRole("heading", { name: /^Original dividend/ });
  expect(oldHeading).toHaveFocus();
  await user.click(screen.getByRole("link", { name: "Open sibling" }));
  const table = await screen.findByRole("list");
  expect(screen.queryByRole("heading", { name: /^Original dividend/ })).toBeNull();
  expect(oldHeading).not.toBeInTheDocument();
  expect(screen.getAllByText("Sibling")).toHaveLength(1);
  await viewOriginal(user, table);
  const originalRegion = screen.getByRole("region", { name: /^Original dividend/ });
  expect(originalRegion).toHaveTextContent("+$0.50");
  expect(originalRegion).not.toHaveTextContent("+$1.00");
  expect(within(originalRegion).getByText("Sibling")).toBeVisible();
  expect(fetch.mock.calls.map(([url]) => String(url))).toEqual([
    "/api/v2/portfolios/1/event-history",
    "/api/v2/portfolios/2/event-history",
  ]);
});

it("discards an old-root append and its focus/announcement after switching roots", async () => {
  let finish!: (response: Response) => void;
  historyFetch(
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/2/")) return ok([{ ...item, name: "Sibling fill", cash_delta: "-25.00" }]);
      if (url.includes("?cursor="))
        return new Promise<Response>((resolve) => {
          finish = resolve;
        });
      return ok([item], cursor());
    }),
    [
      { id: "1", name: "My portfolio" },
      { id: "2", name: "Sibling" },
    ],
  );
  const { user } = renderWithClient(<HistoryPage />);
  await user.click(await screen.findByRole("button", { name: "Load more" }));
  await user.click(screen.getByRole("link", { name: "Open sibling" }));
  expect(await screen.findByRole("list")).toHaveTextContent("Sibling fill");
  await act(async () => finish(await ok([{ ...item, id: "trade:2", name: "Old root append" }])));
  expect(screen.getByRole("list")).not.toHaveTextContent("Old root append");
  expect(screen.getByRole("status")).toHaveTextContent("1 events shown.");
  expect(screen.queryByText(/more events loaded/)).toBeNull();
  expect(screen.getByRole("link", { name: "Open sibling" })).toHaveFocus();
});

function RemoveRoot() {
  const client = useQueryClient();
  return (
    <button onClick={() => client.setQueryData(["portfolios", "history@example.test"], [])}>
      Test root unavailable
    </button>
  );
}
it("removes open originals and pending page data immediately when root authority is lost", async () => {
  let finish!: (response: Response) => void;
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => ok([held]))
    .mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
  historyFetch(fetch);
  const { user } = renderWithClient(
    <>
      <HistoryPage />
      <RemoveRoot />
    </>,
  );
  await viewOriginal(user, await screen.findByRole("list", { name: "Account activity" }));
  await user.click(screen.getByRole("button", { name: "Update history" }));
  await user.click(screen.getByRole("button", { name: "Test root unavailable" }));
  expect(await screen.findByRole("heading", { name: "Portfolio unavailable" })).toBeVisible();
  await act(async () => finish(await ok([held])));
  expect(screen.queryByRole("list")).toBeNull();
  expect(screen.queryByRole("heading", { name: /^Original dividend/ })).toBeNull();
  expect(screen.queryByText(dividend.payment_reference)).toBeNull();
});

it.each([2, 3])(
  "rejects a version%s crossed-root cursor without displaying its page",
  async (version) => {
    const crossed = btoa(
      JSON.stringify({
        v: version,
        portfolio_id: "2",
        recorded_at: item.recorded_at,
        kind_rank: 4,
        source_id: "1",
      }),
    )
      .replace(/=/g, "")
      .replace(/\+/g, "-")
      .replace(/\//g, "_");
    historyFetch(() =>
      Promise.resolve(new Response(JSON.stringify({ items: [item], next_cursor: crossed }))),
    );
    renderWithClient(<HistoryPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Can't load your history right now");
    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.queryByText("No activity yet")).toBeNull();
  },
);

it("never fetches another portfolio when the explicit target is unavailable", async () => {
  const fetch = vi.fn();
  historyFetch(fetch);
  renderWithClient(<HistoryPage />, "/portfolios/2/history");
  expect(await screen.findByRole("heading", { name: "Portfolio unavailable" })).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});
