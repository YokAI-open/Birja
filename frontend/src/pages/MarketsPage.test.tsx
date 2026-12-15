import { useEffect, useState, type ReactNode } from "react";
import { focusManager, useQueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CatalogQuoteView, StockCatalogItem } from "@/api/stockCatalog";
import type { StockItem } from "@/api/stocks";
import { renderWithClient } from "@/test/render";
import { fullLocalTimestamp } from "@/lib/financialDisplay";
import MarketsPage from "./MarketsPage";

const stockFixtures = vi.hoisted(() => ({ useStocks: vi.fn() }));
vi.mock("@/hooks/useStocks", () => stockFixtures);
beforeEach(() => {
  stockFixtures.useStocks.mockReturnValue({
    data: undefined,
    isPending: true,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  focusManager.setFocused(undefined);
});

const COINS: [string, string, string][] = [
  ["BTC", "Bitcoin", "81042.35000000"],
  ["ETH", "Ethereum", "3200.10000000"],
  ["SOL", "Solana", "150.00000000"],
  ["XRP", "XRP", "0.52000000"],
  ["DOGE", "Dogecoin", "0.07998070"],
  ["ADA", "Cardano", "0.33080000"],
  ["AVAX", "Avalanche", "35.40000000"],
  ["DOT", "Polkadot", "6.01000000"],
  ["LINK", "Chainlink", "14.20000000"],
  ["LTC", "Litecoin", "70.00000000"],
  ["BCH", "Bitcoin Cash", "400.00000000"],
  ["ATOM", "Cosmos", "1.00800000"],
  ["XLM", "Stellar", "0.20663000"],
  ["TRX", "TRON", "0.12000000"],
  ["UNI", "Uniswap", "8.00000000"],
];

const payload = (items = COINS) => ({
  server_time: "2026-10-28T10:00:00Z",
  fresh_seconds: 90,
  stale_seconds: 300,
  items: items.map(([symbol, name, price]) => ({
    symbol,
    name,
    price,
    as_of: "2026-10-28T09:59:50Z",
    age_seconds: 10,
    status: "fresh",
  })),
});

const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body)));

function renderCryptoMarkets(portfolioId?: string) {
  const rendered = renderWithClient(<MarketsPage portfolioId={portfolioId} />);
  fireEvent.click(screen.getByRole("button", { name: "Crypto" }));
  return rendered;
}

describe("MarketsPage", () => {
  it("shows the curated coins in source order with formatted prices", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload())),
    );
    renderCryptoMarkets();
    expect(screen.getByRole("heading", { level: 1, name: "Markets" })).toBeVisible();
    const assets = await screen.findByRole("list", { name: "Crypto" });
    const rows = within(assets).getAllByRole("button");
    expect(rows).toHaveLength(15);
    expect(rows[0]).toHaveAccessibleName(/Bitcoin BTC.*81,042.35/);
    expect(rows[4]).toHaveAccessibleName(/Dogecoin DOGE.*0.07998/);
    expect(rows[11]).toHaveAccessibleName(/Cosmos ATOM.*1.01/);
    expect(rows[14]).toHaveAccessibleName(/Uniswap UNI/);
  });

  it("searches by name or symbol and only offers the selected asset action", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload())),
    );
    const { user } = renderCryptoMarkets("1");
    const search = screen.getByRole("searchbox", { name: "Search by name or symbol" });
    const trade = await screen.findByRole("link", { name: "Trade BTC" });
    expect(trade).toHaveAttribute("href", "/portfolios/1/trade/BTC");
    await user.type(search, "ethERE");
    const assets = screen.getByRole("list", { name: "Crypto" });
    expect(within(assets).getAllByRole("button")[0]).toHaveAccessibleName(/Ethereum ETH/);
    await user.click(within(assets).getByRole("button", { name: /Ethereum ETH/ }));
    expect(screen.getByRole("link", { name: "Trade ETH" })).toHaveAttribute(
      "href",
      "/portfolios/1/trade/ETH",
    );
    expect(screen.queryByRole("link", { name: "Trade BTC" })).toBeNull();
    await user.clear(search);
    await user.type(search, "DOGE");
    expect(within(assets).getByRole("button", { name: /Dogecoin DOGE/ })).toBeVisible();
    await user.type(search, "missing");
    expect(screen.getByText("No assets match your search.")).toBeVisible();
  });

  it("discovers supported Kraken listings outside the priced list by name and ticker", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload())),
    );
    renderCryptoMarkets("1");
    const search = screen.getByRole("searchbox", { name: "Search by name or symbol" });
    const assets = await screen.findByRole("list", { name: "Crypto" });
    expect(within(assets).queryByRole("button", { name: /Bittensor/ })).toBeNull();

    for (const term of [" BiTtEnSoR ", "tao"]) {
      fireEvent.change(search, { target: { value: term } });
      const row = within(assets).getAllByRole("button")[0];
      expect(row).toHaveAccessibleName(/Bittensor TAO/);
      fireEvent.click(row);
      expect(screen.getByRole("heading", { name: "Bittensor" })).toBeVisible();
      expect(screen.getByText("Trading is unavailable for this coin in Birja.")).toBeVisible();
      expect(screen.queryByRole("link", { name: /(?:Trade|Check price) TAO/ })).toBeNull();
    }

    fireEvent.change(search, { target: { value: "a" } });
    expect(within(assets).getAllByRole("button")).toHaveLength(20);
    expect(screen.getByText("More than 20 coins match. Refine your search.")).toBeVisible();

    fireEvent.change(search, { target: { value: "" } });
    expect(within(assets).getAllByRole("button")).toHaveLength(15);
    expect(screen.getByRole("link", { name: "Trade BTC" })).toHaveAttribute(
      "href",
      "/portfolios/1/trade/BTC",
    );
  });

  it("keeps asset intent in the unscoped trade route", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload())),
    );
    renderCryptoMarkets();
    expect(await screen.findByRole("link", { name: "Trade BTC" })).toHaveAttribute(
      "href",
      "/trade/BTC",
    );
  });

  it("shows a loading state while pending", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {})),
    );
    renderCryptoMarkets();
    expect(screen.getByText("Loading prices…")).toBeVisible();
  });

  it("shows the empty message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload([]))),
    );
    renderCryptoMarkets();
    expect(
      await screen.findByText("Prices are loading. They appear within a minute."),
    ).toBeVisible();
  });

  it("shows an error and retries", async () => {
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        calls += 1;
        return calls === 1 ? Promise.resolve(new Response("{}", { status: 500 })) : ok(payload());
      }),
    );
    const { user } = renderCryptoMarkets();
    expect(await screen.findByText("Couldn’t load this market.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("list", { name: "Crypto" })).toBeVisible();
  });

  it("keeps the last prices with a warning when a background refetch fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        calls += 1;
        return calls === 2 ? Promise.resolve(new Response("{}", { status: 502 })) : ok(payload());
      }),
    );
    renderCryptoMarkets();
    await screen.findByRole("list", { name: "Crypto" });
    expect(screen.queryByText(/Couldn’t refresh/)).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(calls).toBe(2);
    expect(
      await screen.findByText("Couldn’t refresh. Showing the last available update."),
    ).toBeVisible();
    const table = screen.getByRole("list", { name: "Crypto" });
    expect(within(table).getAllByRole("button")).toHaveLength(15);
    expect(within(table).getByText("$81,042.35")).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(calls).toBe(3);
    await vi.waitFor(() => {
      expect(screen.queryByText(/Couldn’t refresh/)).toBeNull();
    });
    expect(screen.getByRole("list", { name: "Crypto" })).toBeVisible();
  });

  it("shows only the full error, no refresh warning, when nothing ever loaded", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response("{}", { status: 500 }))),
    );
    renderCryptoMarkets();
    expect(await screen.findByText("Couldn’t load this market.")).toBeVisible();
    expect(screen.queryByText(/Couldn’t refresh/)).toBeNull();
    expect(screen.queryByRole("list", { name: "Crypto" })).toBeNull();
  });

  it("refetches every 30 seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetchMock = vi.fn(() => ok(payload()));
    vi.stubGlobal("fetch", fetchMock);
    renderCryptoMarkets();
    await screen.findByRole("list", { name: "Crypto" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  describe("freshness", () => {
    const aged = (ages: [string, number, string][]) => ({
      server_time: "2026-10-28T10:00:00Z",
      fresh_seconds: 120,
      stale_seconds: 300,
      items: ages.map(([symbol, age, status]) => ({
        symbol,
        name: symbol,
        price: "1.00000000",
        as_of: "2026-10-28T09:59:50Z",
        age_seconds: age,
        status,
      })),
    });
    const tick = (ms: number) =>
      act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });

    it("flags delayed and stale prices and shows selected freshness", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      vi.stubGlobal(
        "fetch",
        vi.fn(() =>
          ok(
            aged([
              ["BTC", 42, "fresh"],
              ["DOGE", 150, "aging"],
              ["ATOM", 420, "stale"],
            ]),
          ),
        ),
      );
      renderCryptoMarkets();
      expect(await screen.findByText("Updated 42s ago")).toBeVisible();
      expect(screen.getByText("Delayed")).toBeVisible();
      expect(screen.getByText("Stale")).toBeVisible();
      expect(screen.getByRole("link", { name: "Trade BTC" })).toBeVisible();
    });

    it("ticks ages and recomputes status from API thresholds", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      vi.stubGlobal(
        "fetch",
        vi.fn(() =>
          ok(
            aged([
              ["BTC", 42, "fresh"],
              ["ETH", 115, "fresh"],
            ]),
          ),
        ),
      );
      renderCryptoMarkets();
      await screen.findByText("Updated 42s ago");
      await tick(10_000);
      expect(screen.getByText("Updated 52s ago")).toBeVisible();
      expect(screen.getByText("Delayed")).toBeVisible();
    });

    it("resets after a refetch", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      let calls = 0;
      vi.stubGlobal(
        "fetch",
        vi.fn(() => {
          calls += 1;
          return ok(aged([["BTC", calls === 1 ? 42 : 3, "fresh"]]));
        }),
      );
      renderCryptoMarkets();
      await screen.findByText("Updated 42s ago");
      await tick(30_000);
      expect(await screen.findByText(/^Updated [0-9]s ago$/)).toBeVisible();
    });
  });
});

function SignedIn({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  useEffect(() => {
    client.setQueryDefaults(["me"], { gcTime: Infinity });
    client.setQueryData(["me"], { email: "stocks@example.invalid" });
  }, [client]);
  return children;
}

const listing = (catalog_id = "9007199254740993", ticker = "FQA"): StockCatalogItem => ({
  catalog_id,
  ticker,
  listing_version: "17",
  company_name: "Fixture Company",
  listing_exchange: "NASDAQ",
  share_class: "A",
  state: "active",
  reason: "corroborated_share_class",
});

const catalog = (items: StockCatalogItem[], has_more = false) => ({
  state: "ready",
  generation_id: "11",
  published_at: "2026-11-24T00:00:00Z",
  has_more,
  items,
});

const iso = (value: number) => new Date(value).toISOString();

function displayed(item: StockCatalogItem, now: number, closed = false): CatalogQuoteView {
  const event = now - (closed ? 150_000 : 30_000);
  return {
    listing: item,
    reason: closed ? "market_closed" : "ready",
    read_only: true,
    execution_reason: closed ? "market_closed" : "read_only",
    session: {
      state: closed ? "closed" : "open",
      opens_at: iso(now - 600_000),
      closes_at: iso(closed ? now - 10_000 : now + 60_000),
      next_open_at: iso(now + 3_590_000),
    },
    quote: {
      bid: "10.1",
      ask: "10.3",
      mid: "10.20000000",
      event_at: iso(event),
      collected_at: iso(event + 1000),
      valid_until: iso(now + 3_000),
      source: "alpaca",
      feed: "iex",
      currency: "USD",
    },
  };
}

function catalogOk(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const catalogDetails = () => within(screen.getByRole("region", { name: "Fixture Company" }));

function stockFetch(
  search: (term: string, init: RequestInit) => Response | Promise<Response>,
  quote: (path: string, init: RequestInit) => Response | Promise<Response> = () => {
    throw new Error("Unexpected automatic catalog price");
  },
) {
  return vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/v1/auth/csrf") {
      document.cookie = "bj_csrf=fixture-token";
      return new Response(null, { status: 204 });
    }
    if (url.startsWith("/api/v1/stock-catalog/search"))
      return search(new URL(url, "https://fixture.invalid").searchParams.get("q") ?? "", init);
    if (url.startsWith("/api/v2/stock-catalog/")) return quote(url, init);
    return ok(payload());
  });
}

async function openCatalog(portfolioId?: string) {
  const rendered = renderWithClient(
    <SignedIn>
      <MarketsPage portfolioId={portfolioId} />
    </SignedIn>,
  );
  await rendered.user.click(screen.getByRole("button", { name: "US stocks" }));
  return { ...rendered, search: screen.getByRole("searchbox", { name: "Search stocks" }) };
}

describe("MarketsPage stock catalog", () => {
  it("prices only a keyboard-selected result and keeps its bigint identity in the owned route", async () => {
    const stock = listing();
    const request = vi.fn(() => catalogOk(displayed(stock, Date.now())));
    const search = vi.fn(() => catalogOk(catalog([stock])));
    const fetchMock = stockFetch(search, request);
    vi.stubGlobal("fetch", fetchMock);
    function SelectedPortfolio() {
      const [portfolioId, setPortfolioId] = useState("50");
      return (
        <>
          <button onClick={() => setPortfolioId("51")}>Select second portfolio</button>
          <MarketsPage portfolioId={portfolioId} />
        </>
      );
    }
    const page = renderWithClient(
      <SignedIn>
        <SelectedPortfolio />
      </SignedIn>,
    );
    const input = screen.getByRole("searchbox", { name: "Search stocks" });
    expect(search).not.toHaveBeenCalled();
    await page.user.type(input, "F");
    const row = await screen.findByRole("button", {
      name: /Fixture Company FQA · NASDAQ · Class A/,
    });
    expect(search).toHaveBeenCalledTimes(1);
    expect(search).toHaveBeenCalledWith("F", expect.anything());
    expect(request).not.toHaveBeenCalled();
    row.focus();
    await page.user.keyboard("{Enter}");
    expect(await catalogDetails().findByText("$10.20")).toBeVisible();
    expect(within(row).getByText("$10.20")).toBeVisible();
    expect(screen.getByText(/IEX midpoint/)).toBeVisible();
    expect(screen.getByRole("link", { name: "View details FQA" })).toHaveAttribute(
      "href",
      "/portfolios/50/trade/catalog/9007199254740993",
    );
    const [, init] = fetchMock.mock.calls.find(([url]) => url.endsWith("/quote"))!;
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ listing_version: "17" }));
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("fixture-token");

    await page.user.click(screen.getByRole("button", { name: "Select second portfolio" }));
    expect(input).toHaveValue("F");
    expect(catalogDetails().getByText("$10.20")).toBeVisible();
    expect(screen.getByRole("link", { name: "View details FQA" })).toHaveAttribute(
      "href",
      "/portfolios/51/trade/catalog/9007199254740993",
    );
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("waits for IME composition, limits the result list and shows settled empty feedback", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const rows = Array.from({ length: 20 }, (_, i) => listing(String(i + 1), `FQ${i}`));
    const search = vi.fn((term: string) =>
      catalogOk(catalog(term === "株" ? rows : [], term === "株")),
    );
    vi.stubGlobal("fetch", stockFetch(search));
    renderWithClient(
      <SignedIn>
        <MarketsPage />
      </SignedIn>,
    );
    fireEvent.click(screen.getByRole("button", { name: "US stocks" }));
    const input = screen.getByRole("searchbox", { name: "Search stocks" });
    fireEvent.compositionStart(input);
    fireEvent.change(input, { target: { value: "株" } });
    await act(async () => vi.advanceTimersByTimeAsync(300));
    expect(search).not.toHaveBeenCalled();
    fireEvent.compositionEnd(input);
    await act(async () => vi.advanceTimersByTimeAsync(300));
    const results = await screen.findByRole("list", { name: "US stocks" });
    expect(within(results).getAllByRole("button")).toHaveLength(20);
    expect(screen.getByText("More than 20 stocks match. Refine your search.")).toBeVisible();
    expect(search).toHaveBeenCalledTimes(1);
    fireEvent.change(input, { target: { value: "missing" } });
    await act(async () => vi.advanceTimersByTimeAsync(300));
    expect(
      await screen.findByText("No matching stocks. Try another name or ticker."),
    ).toBeVisible();
  });

  it("offers Trade for the eligible listing only while its quote remains current", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const stock = listing();
    const request = vi.fn(() =>
      catalogOk({
        ...displayed(stock, Date.now()),
        read_only: false,
        execution_reason: "available",
      }),
    );
    vi.stubGlobal(
      "fetch",
      stockFetch(() => catalogOk(catalog([stock])), request),
    );
    renderWithClient(
      <SignedIn>
        <MarketsPage portfolioId="51" />
      </SignedIn>,
    );
    fireEvent.click(screen.getByRole("button", { name: "US stocks" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search stocks" }), {
      target: { value: "FQA" },
    });
    await act(async () => vi.advanceTimersByTimeAsync(300));
    fireEvent.click(await screen.findByRole("button", { name: /FQA/ }));
    const href = "/portfolios/51/trade/catalog/9007199254740993";
    expect(await screen.findByRole("link", { name: "Trade FQA" })).toHaveAttribute("href", href);
    await act(async () => vi.advanceTimersByTimeAsync(4_000));
    expect(screen.queryByRole("link", { name: "Trade FQA" })).toBeNull();
    expect(screen.getByRole("link", { name: "View details FQA" })).toHaveAttribute("href", href);
  });

  it("cancels a previous quote and keeps the selected listing through provider failure", async () => {
    const first = listing("71", "FQA");
    const second = { ...listing("72", "FQB"), share_class: "B" };
    let completeFirst!: (value: Response) => void;
    let firstSignal: AbortSignal | null | undefined;
    const request = vi.fn((path: string, init: RequestInit) => {
      if (path.endsWith("/71/quote")) {
        firstSignal = init.signal;
        return new Promise<Response>((done) => {
          completeFirst = done;
        });
      }
      const view = displayed(second, Date.now());
      return catalogOk({ ...view, quote: null, reason: "source_error" });
    });
    vi.stubGlobal(
      "fetch",
      stockFetch(() => catalogOk(catalog([first, second])), request),
    );
    const page = await openCatalog();
    await page.user.type(page.search, "Fixture");
    await page.user.click(await screen.findByRole("button", { name: /FQA/ }));
    await vi.waitFor(() => expect(firstSignal).toBeDefined());
    expect(screen.queryByRole("link", { name: "View details FQA" })).toBeNull();
    await page.user.click(screen.getByRole("button", { name: /FQB/ }));
    expect(await screen.findByText("Couldn’t load this stock price.")).toBeVisible();
    expect(firstSignal?.aborted).toBe(true);
    await act(async () => completeFirst(catalogOk(displayed(first, Date.now()))));
    expect(screen.queryByText("$10.20")).toBeNull();
    expect(screen.getByRole("link", { name: "View details FQB" })).toHaveAttribute(
      "href",
      "/trade/catalog/72",
    );
    await page.user.click(screen.getByRole("button", { name: "Retry price" }));
    await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(3));
    await page.user.click(screen.getByRole("button", { name: "Crypto" }));
    expect(await screen.findByRole("link", { name: "Trade BTC" })).toHaveAttribute(
      "href",
      "/trade/BTC",
    );
  });

  it("keeps a permitted cached mark while closed, clears it at the deadline and restores focus", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const matchMedia = vi.fn(() => ({ matches: true }));
    vi.stubGlobal("matchMedia", matchMedia);
    const stock = listing();
    const request = vi.fn(() => catalogOk(displayed(stock, Date.now(), true)));
    vi.stubGlobal(
      "fetch",
      stockFetch(() => catalogOk(catalog([stock])), request),
    );
    renderWithClient(
      <SignedIn>
        <MarketsPage />
      </SignedIn>,
    );
    fireEvent.click(screen.getByRole("button", { name: "US stocks" }));
    const input = screen.getByRole("searchbox", { name: "Search stocks" });
    fireEvent.change(input, { target: { value: "FQA" } });
    await act(async () => vi.advanceTimersByTimeAsync(300));
    const row = await screen.findByRole("button", { name: /FQA/ });
    fireEvent.click(row);
    expect(matchMedia).toHaveBeenCalledWith("(width < 48rem)");
    expect(await screen.findByText("Market closed")).toBeVisible();
    const opening = screen.getByText("Opens in 1 hr");
    const openingAt = opening.getAttribute("datetime")!;
    expect(opening).toBeVisible();
    expect(opening).toHaveAttribute("title", fullLocalTimestamp(openingAt));
    expect(screen.getByText(/Local opening time/)).toHaveTextContent(fullLocalTimestamp(openingAt));
    const price = catalogDetails().getByText("$10.20");
    expect(price).toBeVisible();
    expect(price.querySelector("time.sr-only")).toHaveAttribute("datetime", expect.any(String));
    expect(screen.queryByText(/IEX midpoint/)).toBeNull();
    await act(async () => vi.advanceTimersByTimeAsync(4_000));
    expect(screen.queryByText("$10.20")).toBeNull();
    expect(screen.getByText("Market closed")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Fixture Company" })).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Back to results" }));
    await act(async () => vi.advanceTimersByTimeAsync(32));
    expect(row).toHaveFocus();
    expect(input).toHaveValue("FQA");
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("checks the selected listing once at its verified closing and once at reopening", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const item = listing();
    const request = vi.fn<() => Response | Promise<Response>>();
    let completeReopening!: (value: Response) => void;
    let openingAt = "";
    request.mockImplementationOnce(() => {
      const initial = displayed(item, Date.now());
      initial.session.closes_at = iso(Date.now() + 10_000);
      openingAt = iso(Date.now() + 20_000);
      initial.session.next_open_at = openingAt;
      initial.read_only = false;
      initial.execution_reason = "available";
      return catalogOk(initial);
    });
    request.mockImplementationOnce(() => {
      const updated = displayed(item, Date.now(), true);
      updated.session.next_open_at = openingAt;
      return catalogOk(updated);
    });
    request.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          completeReopening = resolve;
        }),
    );
    vi.stubGlobal(
      "fetch",
      stockFetch(() => catalogOk(catalog([item])), request),
    );
    renderWithClient(
      <SignedIn>
        <MarketsPage />
      </SignedIn>,
    );
    fireEvent.click(screen.getByRole("button", { name: "US stocks" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search stocks" }), {
      target: { value: "FQA" },
    });
    await act(async () => vi.advanceTimersByTimeAsync(300));
    fireEvent.click(await screen.findByRole("button", { name: /FQA/ }));
    expect(await catalogDetails().findByText("$10.20")).toBeVisible();
    expect(screen.getByRole("link", { name: "Trade FQA" })).toBeVisible();
    await act(async () => vi.advanceTimersByTimeAsync(5_000));
    expect(request).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("$10.20")).toBeNull();
    await act(async () => vi.advanceTimersByTimeAsync(6_000));
    expect(await screen.findByText("Market closed")).toBeVisible();
    expect(request).toHaveBeenCalledTimes(2);
    await act(async () => vi.advanceTimersByTimeAsync(10_000));
    expect(request).toHaveBeenCalledTimes(3);
    expect(screen.queryByText(/^Opens in /)).toBeNull();
    expect(screen.queryByText("$10.20")).toBeNull();
    expect(screen.queryByRole("link", { name: "Trade FQA" })).toBeNull();
    await act(async () =>
      completeReopening(
        catalogOk({
          ...displayed(item, Date.now()),
          read_only: false,
          execution_reason: "available",
        }),
      ),
    );
    expect(await catalogDetails().findByText("$10.20")).toBeVisible();
    expect(screen.queryByText("Market closed")).toBeNull();
    expect(screen.getByRole("link", { name: "Trade FQA" })).toBeVisible();
  });

  it.each(["unchanged", "failed"])(
    "retries a %s boundary response only once",
    async (firstRefresh) => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const item = listing();
      const initial = displayed(item, Date.now());
      initial.session.closes_at = iso(Date.now() + 10_000);
      const request = vi.fn(() => catalogOk(initial));
      request
        .mockImplementationOnce(() => catalogOk(initial))
        .mockImplementationOnce(() =>
          firstRefresh === "failed" ? catalogOk({}, 503) : catalogOk(initial),
        );
      vi.stubGlobal(
        "fetch",
        stockFetch(() => catalogOk(catalog([item])), request),
      );
      renderWithClient(
        <SignedIn>
          <MarketsPage />
        </SignedIn>,
      );
      fireEvent.click(screen.getByRole("button", { name: "US stocks" }));
      fireEvent.change(screen.getByRole("searchbox", { name: "Search stocks" }), {
        target: { value: "FQA" },
      });
      await act(async () => vi.advanceTimersByTimeAsync(300));
      fireEvent.click(await screen.findByRole("button", { name: /FQA/ }));
      expect(await catalogDetails().findByText("$10.20")).toBeVisible();
      expect(request).toHaveBeenCalledTimes(1);
      await act(async () => vi.advanceTimersByTimeAsync(10_500));
      expect(request).toHaveBeenCalledTimes(2);
      await act(async () => vi.advanceTimersByTimeAsync(9_000));
      expect(request).toHaveBeenCalledTimes(3);
    },
  );
});

it("derives the selected row change only from comparable history and leaves its current trade usable", async () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  const sent: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit) => {
      if (url === "/api/v1/auth/csrf") {
        document.cookie = "bj_csrf=fixture-token";
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      if (url !== "/api/v2/market-history/query") return ok(payload());
      const request = JSON.parse(String(init.body));
      sent.push(request);
      if (request.range !== "1W")
        return Promise.resolve(catalogOk({ ...request, state: "unavailable", series: null }));
      return Promise.resolve(
        catalogOk({
          ...request,
          state: "ready",
          series: {
            source: "kraken",
            currency: "USD",
            time_basis: "utc",
            adjustment: "raw",
            interval_minutes: 60,
            start_at: "2026-11-26T09:00:00Z",
            end_at: "2026-11-26T11:00:00Z",
            as_of: "2026-11-26T11:00:00Z",
            expected_through_at: "2026-11-26T11:00:00Z",
            timeliness: "on_time",
            coverage: "complete",
            day_change_pct: "2.26",
            period_change_pct: "3.15",
            points: [
              {
                starts_at: "2026-11-26T09:00:00Z",
                ends_at: "2026-11-26T10:00:00Z",
                close: "78000.50",
                gap_before: null,
              },
              {
                starts_at: "2026-11-26T10:00:00Z",
                ends_at: "2026-11-26T11:00:00Z",
                close: "80000.25",
                gap_before: null,
              },
            ],
          },
        }),
      );
    }),
  );
  const app = renderWithClient(
    <SignedIn>
      <MarketsPage portfolioId="50" />
    </SignedIn>,
  );
  await app.user.click(screen.getByRole("button", { name: "Crypto" }));
  const list = within(await screen.findByRole("list", { name: "Crypto" }));
  const details = within(screen.getByRole("region", { name: "Bitcoin" }));
  expect(await details.findByText("+2.26%")).toBeVisible();
  expect(
    within(list.getByRole("button", { name: /Bitcoin BTC/ })).getByText("+2.26%"),
  ).toBeVisible();
  expect(
    within(list.getByRole("button", { name: /Ethereum ETH/ })).queryByText("+2.26%"),
  ).toBeNull();
  expect(sent).toEqual([{ instrument: { kind: "crypto", symbol: "BTC" }, range: "1W" }]);
  await app.user.click(details.getByRole("button", { name: "1M" }));
  expect(await details.findByText("Couldn’t load price history")).toBeVisible();
  expect(details.queryByText("+2.26%")).toBeNull();
  expect(details.getByText("$81,042.35")).toBeVisible();
  expect(details.getByRole("link", { name: "Trade BTC" })).toHaveAttribute(
    "href",
    "/portfolios/50/trade/BTC",
  );
});

const closedCuratedStock: StockItem = {
  id: 1,
  symbol: "AAPL",
  company_name: "Apple",
  currency: "USD",
  listing_exchange: "NASDAQ",
  quote: null,
  session: {
    state: "closed",
    opens_at: null,
    closes_at: null,
    next_open_at: null,
    valid_until: null,
    timezone: "America/New_York",
  },
  status: { state: "unknown", observed_at: null, valid_until: null },
  action: { state: "current", reason: "none", epoch: 1, checked_at: null, valid_until: null },
  valuation_reason: "quote_unavailable",
  execution_reason: "market_closed",
  execution_enabled: false,
  quote_reason: "session_unavailable",
  session_reason: "closed",
  status_reason: "unknown",
};

it.each([
  {
    name: "weekend",
    now: "2026-11-28T16:00:00Z",
    closeMark: "2026-11-27T17:59:00Z",
    nextOpen: "2026-11-30T14:30:00Z",
    duration: "46 hr 30 min",
  },
  {
    name: "early close",
    now: "2026-11-27T18:00:00Z",
    closeMark: "2026-11-27T17:59:00Z",
    nextOpen: "2026-11-30T14:30:00Z",
    duration: "68 hr 30 min",
  },
  {
    name: "holiday",
    now: "2026-11-26T16:00:00Z",
    closeMark: "2026-11-25T20:59:00Z",
    nextOpen: "2026-11-27T14:30:00Z",
    duration: "22 hr 30 min",
  },
])(
  "displays the verified curated mark and next opening after $name",
  ({ now, closeMark, nextOpen, duration }) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(Date.parse(now));
    vi.stubGlobal(
      "fetch",
      vi.fn(() => ok(payload())),
    );
    const closed: StockItem = {
      ...closedCuratedStock,
      valuation_reason: "available",
      quote: {
        bid: "249.90",
        ask: "250.10",
        mid: "250.00",
        event_at: closeMark,
        collected_at: iso(Date.parse(closeMark) + 1000),
        age_seconds: (Date.parse(now) - Date.parse(closeMark)) / 1000,
        source: "alpaca",
        feed: "iex",
      },
      session: { ...closedCuratedStock.session, next_open_at: nextOpen },
    };
    stockFixtures.useStocks.mockReturnValue({
      data: {
        items: [closed],
        admission: { state: "approved" },
        attribution: { required_text: "" },
      },
      isPending: false,
      isError: false,
      isFetching: false,
      refetch: vi.fn(),
    });
    renderWithClient(<MarketsPage portfolioId="50" />);
    const details = within(screen.getByRole("region", { name: "Apple" }));
    expect(details.getByText("Market closed")).toBeVisible();
    const price = details.getByText("$250.00");
    expect(price).toBeVisible();
    expect(price.querySelector("time")).toHaveAttribute("datetime", closeMark);
    const opening = details.getByText(`Opens in ${duration}`);
    expect(opening).toHaveAttribute("datetime", nextOpen);
    expect(opening).toHaveAttribute("title", fullLocalTimestamp(nextOpen));
    expect(details.getByRole("link", { name: "View details AAPL" })).toHaveAttribute(
      "href",
      "/portfolios/50/trade/stocks/AAPL",
    );
    expect(details.queryByRole("link", { name: "Trade AAPL" })).toBeNull();
  },
);

it("opens the featured ticket and quote for an exact catalog search match", async () => {
  const now = Date.now();
  const microsoft: StockItem = {
    ...closedCuratedStock,
    symbol: "MSFT",
    company_name: "Microsoft",
    quote: {
      bid: "455.90",
      ask: "456.10",
      mid: "456.00",
      event_at: iso(now - 1000),
      collected_at: iso(now),
      age_seconds: 1,
      source: "alpaca",
      feed: "iex",
    },
    session: {
      ...closedCuratedStock.session,
      state: "open",
      opens_at: iso(now - 60_000),
      closes_at: iso(now + 600_000),
    },
    session_reason: "open",
    quote_reason: "recent",
    valuation_reason: "available",
    execution_reason: "available",
    execution_enabled: true,
  };
  stockFixtures.useStocks.mockReturnValue({
    data: {
      items: [microsoft],
      admission: { state: "approved" },
      attribution: { required_text: "" },
    },
    isPending: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  });
  const match: StockCatalogItem = {
    ...listing("401", "MSFT"),
    company_name: "Microsoft Corporation",
    share_class: null,
  };
  const request = vi.fn(() => catalogOk(displayed(match, now)));
  vi.stubGlobal(
    "fetch",
    stockFetch(() => catalogOk(catalog([match])), request),
  );
  const app = await openCatalog("50");
  await app.user.type(app.search, "Microsoft");
  const result = await screen.findByRole("button", { name: /Microsoft Corporation MSFT/ });
  result.focus();
  await app.user.keyboard("{Enter}");
  const details = within(screen.getByRole("region", { name: "Microsoft Corporation" }));
  expect(details.getByText("$456.00")).toBeVisible();
  expect(details.getByRole("link", { name: "Trade MSFT" })).toHaveAttribute(
    "href",
    "/portfolios/50/trade/stocks/MSFT",
  );
  expect(request).not.toHaveBeenCalled();
});

it("keeps curated stock search and its own ticket when the catalog is unavailable", async () => {
  const closed = closedCuratedStock;
  const curated = [
    closed,
    ...Array.from({ length: 19 }, (_, i) => ({
      ...closed,
      id: i + 2,
      symbol: `ORIGINAL${i}`,
      company_name: `Original fixture ${i}`,
    })),
  ];
  stockFixtures.useStocks.mockReturnValue({
    data: { items: curated, admission: { state: "approved" } },
    isPending: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  });
  const discovered: StockCatalogItem = { ...listing("400", "AAPL"), listing_exchange: "NYSE" };
  const quote = vi.fn(() =>
    catalogOk({
      ...displayed(discovered, Date.now()),
      quote: null,
      reason: "mapping_review",
    }),
  );
  let admitted = false;
  const search = vi.fn(() =>
    catalogOk(
      admitted
        ? catalog([discovered])
        : {
            state: "unavailable",
            generation_id: null,
            published_at: null,
            items: [],
            has_more: false,
          },
    ),
  );
  vi.stubGlobal("fetch", stockFetch(search, quote));
  const page = await openCatalog();
  expect(screen.getByRole("button", { name: "US stocks" })).toHaveAttribute("aria-pressed", "true");
  const curatedList = screen.getByRole("list", { name: "US stocks" });
  expect(within(curatedList).getAllByRole("button")).toHaveLength(20);
  const original = screen.getByRole("link", { name: "View details AAPL" });
  expect(original).toHaveAttribute("href", "/trade/stocks/AAPL");
  expect(screen.getByText("Market closed")).toBeVisible();
  expect(screen.queryByText(/^Opens in /)).toBeNull();
  expect(screen.queryByText(/\$\d/)).toBeNull();
  expect(search).not.toHaveBeenCalled();
  await page.user.type(page.search, "Apple");
  expect(await screen.findByText(/Catalog search is unavailable/)).toBeVisible();
  expect(screen.getByRole("button", { name: /Apple AAPL/ })).toBeVisible();
  expect(screen.getByRole("link", { name: "View details AAPL" })).toHaveAttribute(
    "href",
    "/trade/stocks/AAPL",
  );
  expect(quote).not.toHaveBeenCalled();

  admitted = true;
  await page.user.click(screen.getByRole("button", { name: "Try stock search again" }));
  await page.user.click(await screen.findByRole("button", { name: /Fixture Company AAPL/ }));
  expect(await screen.findByText(/reference data is under review/)).toBeVisible();
  expect(screen.getByRole("link", { name: "View details AAPL" })).toHaveAttribute(
    "href",
    "/trade/catalog/400",
  );
  const detail = screen.getByRole("heading", { name: "Fixture Company" });
  detail.focus();
  expect(detail).toHaveFocus();
  admitted = false;
  await act(async () => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
  expect(await screen.findByText(/Catalog search is unavailable/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "View details AAPL" })).toBeNull();
  await vi.waitFor(() => expect(page.search).toHaveFocus());
  await page.user.click(screen.getByRole("button", { name: /Apple AAPL/ }));
  expect(screen.getByRole("link", { name: "View details AAPL" })).toHaveAttribute(
    "href",
    "/trade/stocks/AAPL",
  );
  await page.user.clear(page.search);
  expect(within(curatedList).getAllByRole("button")).toHaveLength(20);
});

describe("Markets bonds", () => {
  const treasury = {
    issue_key: "treasury-note",
    issuer: "U.S. Treasury",
    category: "treasury",
    coupon_percent: "4.875",
    maturity_date: "2029-10-15",
    next_coupon_date: "2027-04-15",
    minimum_face: "100",
    face_increment: "100",
    price: {
      price_kind: "modeled",
      model_version: "treasury_cmt_ytm_v1",
      source_id: "treasury_cmt",
      observed_on: "2026-12-03",
      valuation_date: "2026-12-07",
      clean_per_100: "99.95979370",
    },
    state: "open",
    market_session: "open",
    next_open_at: null,
    as_of: "2026-12-07T16:00:00Z",
    valid_until: "2026-12-07T21:00:00Z",
  };
  const corporate = {
    ...treasury,
    issue_key: "northern-trust-note",
    issuer: "Northern Trust Corporation",
    category: "corporate",
    coupon_percent: "4.150",
    maturity_date: "2030-11-19",
    next_coupon_date: "2027-05-19",
    minimum_face: "2000",
    face_increment: "1000",
    price: {
      ...treasury.price,
      model_version: "corporate_hqm_spot_v1",
      source_id: "treasury_hqm_eom",
      observed_on: "2026-11-30",
      clean_per_100: "95.69712148",
    },
  };

  it("finds two issues with server search and preserves selection and its owned trade target", async () => {
    const fetchMock = vi.fn((path: string) => {
      if (path === "/api/v2/bonds") return ok({ items: [treasury, corporate] });
      if (path === "/api/v2/bonds/treasury-note") return ok(treasury);
      if (path === "/api/v2/bonds/northern-trust-note") return ok(corporate);
      if (path === "/api/v2/bonds?q=northern-trust-note") return ok({ items: [corporate] });
      return ok(payload());
    });
    vi.stubGlobal("fetch", fetchMock);
    const { user } = renderWithClient(
      <SignedIn>
        <MarketsPage portfolioId="2" />
      </SignedIn>,
    );
    await user.click(screen.getByRole("button", { name: "Bonds" }));
    const rows = await screen.findByRole("list", { name: "Bonds" });
    expect(within(rows).getAllByRole("button")).toHaveLength(2);
    expect(await screen.findByText(/Treasury CMT/)).toBeVisible();
    await user.click(within(rows).getByRole("button", { name: /Northern Trust Corporation/ }));
    await user.click(await screen.findByRole("button", { name: "Crypto" }));
    await user.click(screen.getByRole("button", { name: "Bonds" }));
    expect(
      await screen.findByRole("heading", { name: "Northern Trust Corporation" }),
    ).toBeVisible();
    expect(await screen.findByText(/Treasury HQM/)).toBeVisible();
    expect(screen.getByText("Next coupon")).toBeVisible();
    expect(screen.getByText(/Minimum \$2,000 face/)).toBeVisible();
    expect(
      await screen.findByRole("link", { name: "Trade Northern Trust Corporation" }),
    ).toHaveAttribute("href", "/portfolios/2/trade/bonds/northern-trust-note");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search bonds" }), {
      target: { value: "northern-trust-note" },
    });
    expect(await screen.findByRole("list", { name: "Bonds" })).toBeVisible();
    expect(
      fetchMock.mock.calls.some(([path]) => path === "/api/v2/bonds?q=northern-trust-note"),
    ).toBe(true);
    expect(within(screen.getByRole("list", { name: "Bonds" })).getAllByRole("button")).toHaveLength(
      1,
    );
    expect(screen.queryByText("Day", { exact: true })).not.toBeInTheDocument();
  });

  it("shows a verified closing mark and countdown without an order action", async () => {
    const closed = {
      ...corporate,
      state: "market_closed",
      market_session: "market_closed",
      next_open_at: new Date(Date.now() + 90 * 60_000).toISOString(),
      valid_until: null,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path === "/api/v2/bonds") return ok({ items: [closed] });
        if (path === "/api/v2/bonds/northern-trust-note") return ok(closed);
        return ok(payload());
      }),
    );
    const { user } = renderWithClient(
      <SignedIn>
        <MarketsPage portfolioId="2" />
      </SignedIn>,
    );
    await user.click(screen.getByRole("button", { name: "Bonds" }));
    expect(await screen.findByText("Market closed.")).toBeVisible();
    expect(screen.getByText("Opens in 1 hr 30 min")).toBeVisible();
    expect(screen.getByText(/Treasury HQM/)).toBeVisible();
    expect(screen.queryByRole("link", { name: /^Trade / })).not.toBeInTheDocument();
  });

  it("withdraws Trade at the server cutoff and refreshes the verified closing mark", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2031-02-01T04:00:00Z"));
    const open = { ...treasury, valid_until: "2026-12-07T16:00:06Z" };
    const closed = {
      ...open,
      state: "market_closed",
      market_session: "market_closed",
      as_of: open.valid_until,
      valid_until: null,
    };
    let finishRefresh!: (response: Response) => void;
    const detail = vi
      .fn<() => Promise<Response>>()
      .mockImplementationOnce(() => ok(open))
      .mockImplementationOnce(() => new Promise((resolve) => (finishRefresh = resolve)));
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path === "/api/v2/bonds") return ok({ items: [open] });
        if (path === "/api/v2/bonds/treasury-note") return detail();
        return ok(payload());
      }),
    );
    renderWithClient(
      <SignedIn>
        <MarketsPage portfolioId="2" />
      </SignedIn>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Bonds" }));
    expect(await screen.findByRole("link", { name: "Trade U.S. Treasury" })).toBeVisible();
    expect(detail).toHaveBeenCalledTimes(1);

    await act(async () => vi.advanceTimersByTimeAsync(6_050));
    expect(screen.queryByRole("link", { name: "Trade U.S. Treasury" })).not.toBeInTheDocument();
    expect(screen.getByText("Checking trading availability…")).toBeVisible();
    expect(detail).toHaveBeenCalledTimes(2);

    await act(async () => finishRefresh(await ok(closed)));
    expect(await screen.findByText("Market closed.")).toBeVisible();
    expect(screen.getByText(/Treasury CMT/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Trade U.S. Treasury" })).not.toBeInTheDocument();
    expect(detail).toHaveBeenCalledTimes(2);
  });
});

const gold = {
  symbol: "XAU",
  name: "Gold",
  state: "publication_pending",
  as_of: "2026-12-11T00:10:00Z",
  valid_until: "2026-12-11T04:00:00Z",
  mark: {
    quote_id: "1",
    price: "3832.465",
    price_date: "2026-12-09",
    observed_at: "2026-12-09T00:00:00Z",
    published_at: "2026-12-10T00:15:00Z",
    source: "worldspotrate",
    mode: "daily_reference",
    basis: "utc_daily_composite_close",
  },
};
const silver = {
  ...gold,
  symbol: "XAG",
  name: "Silver",
  state: "price_expired",
  valid_until: null,
  mark: { ...gold.mark, quote_id: "2", price: "46.9825" },
};
const platinum = {
  ...gold,
  symbol: "XPT",
  name: "Platinum",
  state: "price_missing",
  valid_until: null,
  mark: null,
};

it("shows the three metals and keeps a permitted prior price visible without a trade action after expiry", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path === "/api/v2/metals") return ok({ items: [gold, silver, platinum] });
      if (path === "/api/v2/metals/XAU") return ok(gold);
      if (path === "/api/v2/metals/XAG") return ok(silver);
      if (path === "/api/v2/metals/XPT") return ok(platinum);
      return ok(payload());
    }),
  );
  const { user } = renderWithClient(
    <SignedIn>
      <MarketsPage portfolioId="2" />
    </SignedIn>,
  );
  await user.click(screen.getByRole("button", { name: "Metals" }));
  const rows = within(await screen.findByRole("list", { name: "Metals" })).getAllByRole("button");
  expect(rows).toHaveLength(3);
  expect(rows[0]).toHaveAccessibleName(/Gold XAU/);
  expect(rows[1]).toHaveAccessibleName(/Silver XAG/);
  expect(rows[2]).toHaveAccessibleName(/Platinum XPT/);
  expect(await screen.findByRole("link", { name: "Trade Gold" })).toHaveAttribute(
    "href",
    "/portfolios/2/trade/metals/XAU",
  );
  expect(screen.getByText(/Dec 9, 2026 \(UTC\)/)).toBeVisible();
  expect(screen.getByRole("link", { name: "WorldSpotRate" })).toHaveAttribute(
    "href",
    "https://worldspotrate.com/data/",
  );
  expect(screen.getByRole("link", { name: "CC BY 4.0" })).toBeVisible();
  await user.click(rows[1]!);
  const detail = await screen.findByRole("region", { name: "Silver" });
  expect(await within(detail).findByText("Daily price expired.")).toBeVisible();
  expect(within(detail).getByText("$46.9825")).toBeVisible();
  expect(within(detail).queryByRole("link", { name: "Trade Silver" })).toBeNull();
});

it.each(["2026-12-11T00:10:01Z", gold.as_of])(
  "keeps a withdrawn list mark hidden when detail refresh arrives late at %s",
  async (asOf) => {
    const withdrawn = {
      ...gold,
      as_of: asOf,
      state: "review_unavailable",
      mark: null,
      valid_until: null,
    };
    const list = vi
      .fn()
      .mockImplementationOnce(() => ok({ items: [gold, silver, platinum] }))
      .mockImplementation(() => ok({ items: [withdrawn, silver, platinum] }));
    let finishDetail!: (value: Response) => void;
    const detail = vi
      .fn<() => Promise<Response>>()
      .mockImplementationOnce(() => ok(gold))
      .mockImplementation(() => new Promise((resolve) => (finishDetail = resolve)));
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path === "/api/v2/metals") return list();
        if (path === "/api/v2/metals/XAU") return detail();
        return ok(payload());
      }),
    );
    const { user } = renderWithClient(
      <SignedIn>
        <MarketsPage portfolioId="2" />
      </SignedIn>,
    );
    await user.click(screen.getByRole("button", { name: "Metals" }));
    expect(await screen.findByRole("link", { name: "Trade Gold" })).toBeVisible();
    await vi.waitFor(() => expect(detail).toHaveBeenCalledTimes(1));

    await act(async () => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
    });
    expect(
      await screen.findByText("Trading is paused while we verify the price source."),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Gold XAU" })).toBeVisible();
    expect(screen.queryByText("$3,832.465")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Trade Gold" })).not.toBeInTheDocument();
    await act(async () => finishDetail(await ok(gold)));
    expect(screen.getByRole("button", { name: "Gold XAU" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Trade Gold" })).not.toBeInTheDocument();
  },
);

it("retains newer detail permission when the affected metal is no longer selected", async () => {
  const withdrawn = {
    ...gold,
    as_of: "2026-12-11T00:10:01Z",
    state: "review_unavailable",
    mark: null,
    valid_until: null,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path === "/api/v2/metals") return ok({ items: [gold, silver, platinum] });
      if (path === "/api/v2/metals/XAU") return ok(withdrawn);
      if (path === "/api/v2/metals/XAG") return ok(silver);
      return ok(payload());
    }),
  );
  const { user } = renderWithClient(
    <SignedIn>
      <MarketsPage portfolioId="2" />
    </SignedIn>,
  );
  await user.click(screen.getByRole("button", { name: "Metals" }));
  expect(
    await screen.findByText("Trading is paused while we verify the price source."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Gold XAU" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: /Silver XAG/ }));
  expect(await screen.findByText("Daily price expired.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Gold XAU" })).toBeVisible();
  expect(screen.queryByText("$3,832.465")).not.toBeInTheDocument();
});
