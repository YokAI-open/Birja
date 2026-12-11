import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cashPortfolio, mixedBondPortfolio, mixedPortfolio } from "@/test/portfolioFixtures";
import { contextFixture } from "@/test/stockTradeFixtures";
import { usePortfolioOverview } from "./usePortfolioOverview";
import { usePortfolio } from "./usePortfolio";
import { usePortfolioTarget } from "./usePortfolioTarget";
import { broadcastMetadataChange } from "@/lib/portfolioMetadataEvents";
import { usePortfolioDeletion } from "./usePortfolioDeletion";
import type { Portfolio, PortfolioHolding } from "@/api/portfolio";

const alice = "alice@example.test",
  bob = "bob@example.test";
const clients: QueryClient[] = [];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function row(id = "1", stock = false) {
  const { portfolio_id: _id, ...body } = stock ? mixedPortfolio() : cashPortfolio();
  void _id;
  return { ...body, id, name: "Strategy " + id, description: "Book " + id };
}
function metalBook(portfolio_id = "1"): Portfolio {
  const portfolio = cashPortfolio();
  const holding: PortfolioHolding = {
    symbol: "XAG",
    name: "Silver",
    coin_id: "99",
    is_active: true,
    asset_class: "metal",
    quantity: "0.00100000",
    cost_basis: "0.05",
    average_cost: "50.00000000",
    mid: "50.00000000",
    current_value: "0.05",
    unrealized_pl: "0.00",
    unrealized_pl_percent: "0.00",
    allocation_percent: "0.00",
    age_seconds: 54010,
    as_of: "2026-11-10T00:00:00Z",
    status: "fresh",
    provider_asset_id: null,
    stock_mark: null,
    metal_mark: {
      state: "valued",
      reason: null,
      price_date: "2026-11-10",
      basis: "utc_daily_composite_close",
      source: "worldspotrate",
      attribution: "WorldSpotRate",
      license_url: "https://creativecommons.org/licenses/by/4.0/",
      valid_until: "2026-11-10T15:00:12Z",
      observation_id: "9007199254740993",
      review_revision: "9007199254740992",
    },
  };
  return {
    ...portfolio,
    portfolio_id,
    name: "Strategy " + portfolio_id,
    known_value: "10000.05",
    total_value: "10000.05",
    total_pl: "0.05",
    class_values: { ...portfolio.class_values, bonds: "0.00", metals: "0.05" },
    class_allocation_percent: {
      ...portfolio.class_allocation_percent,
      bonds: "0.00",
      metals: "0.00",
    },
    pending_bond_cash: [],
    prices_as_of: holding.as_of,
    holdings: [holding],
  };
}
function overviewRow({ portfolio_id, ...portfolio }: Portfolio) {
  return { ...portfolio, id: portfolio_id, description: "" };
}
function withdrawnMetal(p: Portfolio): Portfolio {
  const holding = p.holdings[0];
  return {
    ...p,
    valuation_complete: false,
    known_value: p.cash,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    unvalued_holding_count: 1,
    prices_as_of: null,
    class_values: { ...p.class_values, metals: null },
    class_allocation_percent: { cash: null, stocks: null, crypto: null, bonds: null, metals: null },
    holdings: [
      {
        ...holding,
        mid: null,
        current_value: null,
        unrealized_pl: null,
        unrealized_pl_percent: null,
        allocation_percent: null,
        age_seconds: null,
        as_of: null,
        status: "unpriced",
        metal_mark: {
          state: "unavailable",
          reason: "review_unavailable",
          price_date: null,
          basis: null,
          source: null,
          attribution: null,
          license_url: null,
          valid_until: null,
          observation_id: null,
          review_revision: "9007199254740993",
        },
      },
    ],
  };
}
function deferred() {
  let resolve!: (value: Response) => void;
  const promise = new Promise<Response>((done) => {
    resolve = done;
  });
  return { resolve, promise };
}
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  clients.push(client);
  client.setQueryData(["me"], { email: alice });
  vi.spyOn(performance, "now").mockReturnValue(0);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrapper };
}
afterEach(() => {
  cleanup();
  clients.splice(0).forEach((client) => client.clear());
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  sessionStorage.clear();
});

it("expires a cached overview metal at its exclusive deadline without another poll", async () => {
  const { wrapper } = setup();
  let now = 0;
  vi.mocked(performance.now).mockImplementation(() => now);
  const p = metalBook();
  const mark = p.holdings[0].metal_mark!;
  if (mark.state === "valued") mark.valid_until = "2026-11-10T15:00:10.125Z";
  const pending = deferred();
  const fetch = vi.fn(() => pending.promise);
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(usePortfolioOverview, { wrapper });
  // Let owner and deletion-storage discovery settle before intercepting the deadline timer.
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  await act(async () => {
    pending.resolve(json([overviewRow(p)]));
    for (let i = 0; i < 10; i++) await vi.advanceTimersByTimeAsync(0);
  });
  expect(hook.result.current.data?.[0].total_value).toBe("10000.05");
  now = 124;
  await act(async () => vi.advanceTimersByTimeAsync(124));
  expect(hook.result.current.data?.[0].total_value).toBe("10000.05");
  now = 125;
  await act(async () => vi.advanceTimersByTimeAsync(1));
  expect(hook.result.current.data?.[0]).toMatchObject({
    known_value: "10000.00",
    total_value: null,
    prices_as_of: null,
    holdings: [
      { quantity: "0.00100000", cost_basis: "0.05", metal_mark: { reason: "price_expired" } },
    ],
  });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each(["detail", "overview"] as const)(
  "shares %s metal withdrawal with the other view and fences its outstanding response",
  async (source) => {
    const { wrapper } = setup();
    const p = metalBook();
    const sibling = metalBook("2");
    const withdrawalTime = "2026-11-10T15:00:10.000002Z";
    const olderTime = "2026-11-10T15:00:10.000001Z";
    const originalOverview = {
      ...p,
      cash: "10001.00",
      known_value: "10001.05",
      total_value: "10001.05",
      total_pl: "1.05",
      class_values: { ...p.class_values, cash: "10001.00" },
    };
    let detail = p;
    let overview = [overviewRow(originalOverview), overviewRow(sibling)];
    const late = deferred();
    const other = source === "detail" ? "overview" : "detail";
    let wait = false;
    let waiting = false;
    const fetch = vi.fn((input: RequestInfo | URL) => {
      const path = String(input);
      if (path.endsWith("/portfolios"))
        return Promise.resolve(
          json([
            { id: "1", name: p.name },
            { id: "2", name: sibling.name },
          ]),
        );
      const view = path.endsWith("/overview") ? "overview" : "detail";
      if (wait && view === other) {
        waiting = true;
        return late.promise;
      }
      return Promise.resolve(json(view === "detail" ? detail : overview));
    });
    vi.stubGlobal("fetch", fetch);
    const hook = renderHook(
      () => {
        const target = usePortfolioTarget("1");
        return { detail: usePortfolio(target.target), overview: usePortfolioOverview() };
      },
      { wrapper },
    );
    await waitFor(() => {
      expect(hook.result.current.detail.data?.total_value).toBe("10000.05");
      expect(hook.result.current.overview.data?.[0].total_value).toBe("10001.05");
    });
    wait = true;
    act(() => {
      void hook.result.current[other].refetch();
    });
    await waitFor(() => expect(waiting).toBe(true));
    if (source === "detail") detail = withdrawnMetal({ ...p, valued_at: withdrawalTime });
    else
      overview = [
        overviewRow(withdrawnMetal({ ...originalOverview, valued_at: withdrawalTime })),
        overviewRow({ ...sibling, valued_at: withdrawalTime }),
      ];
    await act(async () => {
      await hook.result.current[source].refetch();
    });
    expect(hook.result.current.detail.data).toMatchObject({
      cash: "10000.00",
      total_value: null,
      holdings: [{ current_value: null }],
    });
    expect(hook.result.current.overview.data?.[0]).toMatchObject({
      cash: "10001.00",
      total_value: null,
      holdings: [{ current_value: null }],
    });
    expect(hook.result.current.overview.data?.[1].total_value).toBe("10000.05");
    await act(async () =>
      late.resolve(
        json(
          other === "detail"
            ? { ...p, valued_at: olderTime }
            : [
                overviewRow({ ...originalOverview, valued_at: olderTime }),
                overviewRow({ ...sibling, valued_at: olderTime }),
              ],
        ),
      ),
    );
    await waitFor(() => expect(hook.result.current[other].isFetching).toBe(false));
    expect(hook.result.current.detail.data?.known_value).toBe("10000.00");
    expect(hook.result.current.overview.data?.[0].known_value).toBe("10001.00");
    expect(hook.result.current.overview.data?.[1].known_value).toBe("10000.05");

    // A conflicting valued response at the withdrawal instant stays fenced.
    wait = false;
    detail = { ...p, valued_at: withdrawalTime };
    const conflictingMark = detail.holdings[0].metal_mark!;
    if (conflictingMark.state === "valued") conflictingMark.review_revision = "9007199254740993";
    await act(async () => {
      await hook.result.current.detail.refetch();
    });
    expect(hook.result.current.detail.data?.holdings[0].current_value).toBeNull();
    expect(hook.result.current.overview.data?.[0].holdings[0].current_value).toBeNull();
  },
);
it("omits only the original unknown deletion despite repeated active server rows and failed refresh", async () => {
  document.cookie = "bj_csrf=test; path=/";
  const { client, wrapper } = setup();
  const rows = [row("1"), row("2")];
  const fetch = vi.fn((_url: string, init?: RequestInit) =>
    init?.method === "DELETE"
      ? Promise.reject(new TypeError("lost closure response"))
      : Promise.resolve(json(rows)),
  );
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(
    () => ({ overview: usePortfolioOverview(), deletion: usePortfolioDeletion("1") }),
    { wrapper },
  );
  await waitFor(() => expect(hook.result.current.overview.data).toHaveLength(2));
  await waitFor(() => expect(hook.result.current.deletion.ready).toBe(true));
  const metadata = { id: "1", name: rows[0].name, description: rows[0].description };
  act(() => {
    client.setQueryData(["portfolioMetadata", alice, "1", 0], metadata);
    expect(hook.result.current.deletion.reviewDeletion(metadata)).toBe(true);
  });
  await act(async () => hook.result.current.deletion.confirmDeletion());
  expect(hook.result.current.overview.data?.map((r) => r.id)).toEqual(["2"]);
  await act(async () => {
    await hook.result.current.overview.refetch();
  });
  expect(hook.result.current.overview.data?.map((r) => r.id)).toEqual(["2"]);
  fetch.mockImplementationOnce(() => Promise.resolve(json({}, 503)));
  await act(async () => {
    await hook.result.current.overview.refetch();
  });
  expect(hook.result.current.overview.isError).toBe(true);
  expect(hook.result.current.overview.data?.map((r) => r.id)).toEqual(["2"]);
  expect(hook.result.current.deletion.deletion.phase).toBe("unknown");
});
it("masks a hinted row until fresh owned proof, then restores an active row without tombstoning", async () => {
  const { wrapper } = setup();
  const next = deferred();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(json([row("1"), row("2")]))
    .mockReturnValueOnce(next.promise);
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data).toHaveLength(2));
  act(() => broadcastMetadataChange("1", "lifecycle"));
  expect(hook.result.current.data?.map((r) => r.id)).toEqual(["2"]);
  await act(async () => next.resolve(json([row("1"), row("2")])));
  await waitFor(() => expect(hook.result.current.data?.map((r) => r.id)).toEqual(["1", "2"]));
});
it("never turns masking the final hinted row and a failed refresh into known zero", async () => {
  const { wrapper } = setup();
  const next = deferred();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(json([row("1")]))
      .mockReturnValueOnce(next.promise),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data).toHaveLength(1));
  act(() => broadcastMetadataChange("1", "lifecycle"));
  expect(hook.result.current.data).toBeUndefined();
  expect(hook.result.current.membershipUncertain).toBe(true);
  await act(async () => next.resolve(json({}, 503)));
  await waitFor(() => expect(hook.result.current.isError).toBe(true));
  expect(hook.result.current.data).toBeUndefined();
  expect(hook.result.current.membershipUncertain).toBe(true);
});
it("surfaces failed recovery initialization as an error with an explicit safe retry", async () => {
  const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("private storage detail");
  });
  const { wrapper } = setup();
  const fetch = vi.fn(() => Promise.resolve(json([row("1")])));
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.isError).toBe(true));
  expect(hook.result.current.isPending).toBe(false);
  expect(hook.result.current.data).toBeUndefined();
  expect(fetch).not.toHaveBeenCalled();
  get.mockRestore();
  await act(async () => {
    await hook.result.current.refetch();
  });
  await waitFor(() => expect(hook.result.current.data).toHaveLength(1));
  expect(hook.result.current.isError).toBe(false);
});
it.each([0, 1, 10])(
  "publishes %s exact independent books in server order through one query",
  async (count) => {
    const { client, wrapper } = setup();
    const rows = Array.from({ length: count }, (_, index) => row(String(index + 1)));
    const fetch = vi.fn(() => Promise.resolve(json(rows)));
    vi.stubGlobal("fetch", fetch);
    const hook = renderHook(() => usePortfolioOverview(), { wrapper });
    await waitFor(() => expect(hook.result.current.data).toHaveLength(count));
    expect(hook.result.current.data?.map((r) => r.id)).toEqual(rows.map((r) => r.id));
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(client.getQueryData(["portfolioOverview", alice, 0])).toBeDefined();
  },
);
it("does not fetch private rows while signed out", async () => {
  const { client, wrapper } = setup();
  client.setQueryData(["me"], null);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await act(async () => {
    await expect(hook.result.current.refetch()).rejects.toThrow("Overview session changed");
  });
  expect(hook.result.current.data).toBeUndefined();
  expect(fetch).not.toHaveBeenCalled();
});
it.each([null, bob, alice])(
  "masks warm rows synchronously across logout/return to %s and rejects captured refresh",
  async (next) => {
    const { client, wrapper } = setup();
    const late = deferred();
    let refresh = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => (refresh ? late.promise : Promise.resolve(json([row("1")])))),
    );
    const hook = renderHook(() => usePortfolioOverview(), { wrapper });
    await waitFor(() => expect(hook.result.current.data?.[0].id).toBe("1"));
    const oldRefresh = hook.result.current.refetch;
    refresh = true;
    act(() => {
      client.setQueryData(["me"], null);
      if (next) client.setQueryData(["me"], { email: next });
    });
    expect(hook.result.current.data).toBeUndefined();
    expect(client.getQueryData(["portfolioOverview", alice, 0])).toBeUndefined();
    await act(async () => {
      await expect(oldRefresh()).rejects.toThrow("Overview session changed");
      late.resolve(json([row("2")]));
    });
  },
);
it("discards old-owner replies including late401 while the new owner is active", async () => {
  const { client, wrapper } = setup();
  const late = deferred();
  let owner = alice;
  document.cookie = "bj_csrf=; max-age=0; path=/";
  vi.stubGlobal(
    "fetch",
    vi.fn(() => (owner === alice ? late.promise : Promise.resolve(json([row("2")])))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  owner = bob;
  act(() => client.setQueryData(["me"], { email: bob }));
  await waitFor(() => expect(hook.result.current.data?.[0].id).toBe("2"));
  await act(async () => {
    late.resolve(json({}, 401));
  });
  expect(client.getQueryData(["me"])).toEqual({ email: bob });
  expect(hook.result.current.data?.[0].id).toBe("2");
});
it("retains only safe permitted rows after failed refresh and expires stock proof per book", async () => {
  const { wrapper } = setup();
  let failed = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(failed ? json({}, 503) : json([row("1", true), row("2")]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data?.[0].total_value).toBe("9998.00"));
  failed = true;
  await act(async () => {
    await hook.result.current.refetch();
  });
  expect(hook.result.current.isError).toBe(true);
  expect(hook.result.current.data?.[0].total_value).toBe("9998.00");
  vi.mocked(performance.now).mockReturnValue(50_000);
  act(() => window.dispatchEvent(new Event("focus")));
  expect(hook.result.current.data?.[0]).toMatchObject({
    cash: "9796.00",
    total_value: null,
    total_pl_percent: null,
    known_value: null,
    valuation_complete: false,
  });
  expect(hook.result.current.data?.[0].holdings[0].mid).toBeNull();
  expect(hook.result.current.data?.[1].total_value).toBe("10000.00");
});
it("shares root stock restrictions with detail caches without contaminating siblings", async () => {
  const { client, wrapper } = setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([row("1", true), row("2", true)]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data?.[0].total_value).toBe("9998.00"));
  const context = contextFixture();
  context.action.state = "reconciling";
  act(() => client.setQueryData(["stockContext", alice, "1", 0, "AAPL"], context));
  expect(hook.result.current.data?.[0].total_value).toBeNull();
  expect(hook.result.current.data?.[1].total_value).toBe("9998.00");
  act(() => client.removeQueries({ queryKey: ["stockContext", alice, "1"] }));
  await act(async () => {
    await hook.result.current.refetch();
  });
  expect(hook.result.current.data?.[0].total_value).toBeNull();
});
it("keeps a bond-aware book's known value after stock authority expires", async () => {
  const { wrapper } = setup();
  const { portfolio_id: id, ...book } = mixedBondPortfolio();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([{ ...book, id, description: "" }, row("2")]))),
  );
  const { result } = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(result.current.data?.[0].total_value).toBe("10066.49"));
  vi.mocked(performance.now).mockReturnValue(50_000);
  act(() => window.dispatchEvent(new Event("focus")));
  expect(result.current.data?.[0]).toMatchObject({
    known_value: "9864.49",
    total_value: null,
    valuation_complete: false,
    class_values: { stocks: null, bonds: "2043.94" },
    pending_bond_cash: book.pending_bond_cash,
  });
  expect(result.current.data?.[1]).toMatchObject(row("2"));
  expect(result.current.data?.[1].pending_bond_cash).toBeUndefined();
});

it("does not renew source proof when receiving the same expired statement again", async () => {
  const { wrapper } = setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([row("1", true)]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data?.[0].total_value).toBe("9998.00"));
  vi.mocked(performance.now).mockReturnValue(60_000);
  await act(async () => {
    await hook.result.current.refetch();
  });
  expect(hook.result.current.data?.[0].total_value).toBeNull();
  expect(hook.result.current.data?.[0].valued_at).toBe("2026-11-10T15:00:10Z");
});
it("keeps malformed first responses as errors and never invents an empty success", async () => {
  const { wrapper } = setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([{ ...row(), cash: 10000 }]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.isError).toBe(true));
  expect(hook.result.current.data).toBeUndefined();
});
it("keeps initial loading distinct and ignores a reply after query replacement", async () => {
  const { client, wrapper } = setup();
  const late = deferred();
  const replacement = deferred();
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => late.promise)
    .mockImplementation(() => replacement.promise);
  vi.stubGlobal("fetch", fetch);
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  expect(hook.result.current.isPending).toBe(true);
  expect(hook.result.current.data).toBeUndefined();
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  const original = client.getQueryCache().find({ queryKey: ["portfolioOverview", alice, 0] });
  expect(original).toBeDefined();
  act(() => client.removeQueries({ queryKey: ["portfolioOverview", alice, 0] }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  expect(client.getQueryCache().find({ queryKey: ["portfolioOverview", alice, 0] })).not.toBe(
    original,
  );
  await act(async () => {
    late.resolve(json([row()]));
  });
  expect(hook.result.current.data).toBeUndefined();
});
it("preserves original baselines, shared valuation time and incomplete values independently", async () => {
  const { wrapper } = setup();
  const complete = {
    ...row("1"),
    starting_cash: "7654.00",
    total_pl: "2346.00",
    total_pl_percent: "30.65",
  };
  const incomplete = row("2", true);
  Object.assign(incomplete, {
    valuation_complete: false,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    known_value: "9796.00",
    unvalued_holding_count: 1,
    class_values: { cash: "9796.00", stocks: null, crypto: "0.00" },
    class_allocation_percent: { cash: null, stocks: null, crypto: null },
  });
  Object.assign(incomplete.holdings[0], {
    mid: null,
    current_value: null,
    unrealized_pl: null,
    unrealized_pl_percent: null,
    allocation_percent: null,
    as_of: null,
    age_seconds: null,
    status: "unpriced",
    average_cost: null,
  });
  Object.assign(incomplete.holdings[0].stock_mark!, {
    mark_mode: "unavailable",
    valuation_reason: "quote_unavailable",
    source: null,
    feed: null,
    event_at: null,
    collected_at: null,
    historical_admission_until: null,
    retained_until: null,
    valid_until: null,
    authority: null,
    units_safe: false,
  });
  incomplete.prices_as_of = null;
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([complete, incomplete]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data).toHaveLength(2));
  expect(hook.result.current.data?.[0]).toMatchObject({
    starting_cash: "7654.00",
    total_pl: "2346.00",
    total_pl_percent: "30.65",
  });
  expect(hook.result.current.data?.[1]).toMatchObject({
    known_value: "9796.00",
    total_value: null,
    total_pl_percent: null,
  });
  expect(hook.result.current.data?.[0].valued_at).toBe(hook.result.current.data?.[1].valued_at);
});
it("uses real target authority and the same per-book stock restrictions as detail", async () => {
  const { client, wrapper } = setup();
  const statement = mixedPortfolio();
  statement.name = "Strategy 1";
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(
        json(
          String(input).endsWith("/overview")
            ? [row("1", true), row("2", true)]
            : String(input).endsWith("/portfolios")
              ? [
                  { id: "1", name: "Strategy 1" },
                  { id: "2", name: "Strategy 2" },
                ]
              : statement,
        ),
      ),
    ),
  );
  const hook = renderHook(
    () => {
      const target = usePortfolioTarget("1");
      return { target, detail: usePortfolio(target.target), overview: usePortfolioOverview() };
    },
    { wrapper },
  );
  await waitFor(() => expect(hook.result.current.detail.data?.total_value).toBe("9998.00"));
  await waitFor(() => expect(hook.result.current.overview.data).toHaveLength(2));
  const context = contextFixture();
  context.authority!.unit_epoch++;
  act(() => client.setQueryData(["stockContext", alice, "1", 0, "AAPL"], context));
  expect(hook.result.current.detail.data?.total_value).toBeNull();
  expect(hook.result.current.overview.data?.[0].total_value).toBeNull();
  expect(hook.result.current.overview.data?.[1].total_value).toBe("9998.00");
});
it("refreshes authoritative owner discovery and overview for identity-only metadata events", async () => {
  const { client, wrapper } = setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json([row()]))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data).toHaveLength(1));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  act(() => broadcastMetadataChange("1"));
  await waitFor(() =>
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: ["portfolioOverview", alice, 0],
      exact: true,
    }),
  );
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["portfolios", alice], exact: true });
  hook.unmount();
  invalidate.mockClear();
  act(() => broadcastMetadataChange("1"));
  expect(invalidate).not.toHaveBeenCalled();
});
it("clears current identity on unrecoverable authentication loss", async () => {
  const { client, wrapper } = setup();
  document.cookie = "bj_csrf=; max-age=0; path=/";
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json({}, 401))),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(client.getQueryData(["me"])).toBeNull());
  expect(hook.result.current.data).toBeUndefined();
});
it("does not substitute a newer detail snapshot into the overview's shared valuation time", async () => {
  const { wrapper } = setup();
  const detail = { ...mixedPortfolio(), valued_at: "2026-11-10T15:00:20Z", name: "Strategy 1" };
  let requested = false;
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = String(input);
      if (path.endsWith("/portfolios"))
        return Promise.resolve(json([{ id: "1", name: "Strategy 1" }]));
      if (path.endsWith("/overview")) {
        requested = true;
        return Promise.resolve(json([row("1", true), row("2", true)]));
      }
      return Promise.resolve(json(detail));
    }),
  );
  const first = renderHook(
    () => {
      const target = usePortfolioTarget("1");
      return usePortfolio(target.target);
    },
    { wrapper },
  );
  await waitFor(() => expect(first.result.current.data?.valued_at).toBe(detail.valued_at));
  const overview = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(requested).toBe(true));
  await waitFor(() => expect(overview.result.current.data).toHaveLength(2));
  expect(overview.result.current.data?.map((value) => value.valued_at)).toEqual([
    "2026-11-10T15:00:10Z",
    "2026-11-10T15:00:10Z",
  ]);
});
it("refuses a backwards overview snapshot as a whole rather than mixing accepted times", async () => {
  const { wrapper } = setup();
  let old = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        json(
          old
            ? [row("1", true), row("2", true)]
            : [{ ...row("1", true), valued_at: "2026-11-10T15:00:20Z" }],
        ),
      ),
    ),
  );
  const hook = renderHook(() => usePortfolioOverview(), { wrapper });
  await waitFor(() => expect(hook.result.current.data?.[0].valued_at).toBe("2026-11-10T15:00:20Z"));
  old = true;
  await act(async () => {
    await hook.result.current.refetch();
  });
  expect(hook.result.current.isError).toBe(true);
  expect(hook.result.current.data).toHaveLength(1);
  expect(hook.result.current.data?.[0].valued_at).toBe("2026-11-10T15:00:20Z");
});

it.each(["detail", "overview"] as const)(
  "propagates actual %s unsafe responses across views without copying financial snapshots",
  async (source) => {
    const { client, wrapper } = setup();
    let detail = { ...mixedPortfolio(), name: "Strategy 1" };
    let overview = [row("1", true), row("2", true)];
    const fetch = vi.fn((input: RequestInfo | URL) => {
      const path = String(input);
      return Promise.resolve(
        json(
          path.endsWith("/overview")
            ? overview
            : path.endsWith("/portfolios")
              ? [
                  { id: "1", name: "Strategy 1" },
                  { id: "2", name: "Strategy 2" },
                ]
              : detail,
        ),
      );
    });
    vi.stubGlobal("fetch", fetch);
    const hook = renderHook(
      () => {
        const target = usePortfolioTarget("1");
        return { detail: usePortfolio(target.target), overview: usePortfolioOverview() };
      },
      { wrapper },
    );
    await waitFor(() => expect(hook.result.current.detail.data?.total_value).toBe("9998.00"));
    await waitFor(() => expect(hook.result.current.overview.data?.[0].total_value).toBe("9998.00"));
    const unsafe = row("1", true);
    unsafe.valued_at = "2026-11-10T15:00:20Z";
    Object.assign(unsafe, {
      valuation_complete: false,
      known_value: "9796.00",
      total_value: null,
      total_pl: null,
      total_pl_percent: null,
      cash_allocation_percent: null,
      unvalued_holding_count: 1,
      prices_as_of: null,
      class_values: { cash: "9796.00", stocks: null, crypto: "0.00" },
      class_allocation_percent: { cash: null, stocks: null, crypto: null },
    });
    Object.assign(unsafe.holdings[0], {
      average_cost: null,
      mid: null,
      current_value: null,
      unrealized_pl: null,
      unrealized_pl_percent: null,
      allocation_percent: null,
      as_of: null,
      age_seconds: null,
      status: "unpriced",
    });
    Object.assign(unsafe.holdings[0].stock_mark!, {
      mark_mode: "unavailable",
      valuation_reason: "quote_unavailable",
      source: null,
      feed: null,
      event_at: null,
      collected_at: null,
      historical_admission_until: null,
      retained_until: null,
      valid_until: null,
      authority: null,
      units_safe: false,
    });
    const { id: _id, description: _description, ...statement } = unsafe;
    void _id;
    void _description;
    if (source === "detail") detail = { ...statement, portfolio_id: "1" };
    else overview = [unsafe, { ...row("2", true), valued_at: unsafe.valued_at }];
    await act(async () => {
      await hook.result.current[source].refetch();
    });
    expect(hook.result.current.detail.data?.holdings[0]).toMatchObject({
      average_cost: null,
      mid: null,
      current_value: null,
      stock_mark: { units_safe: false },
    });
    expect(hook.result.current.overview.data?.[0].holdings[0]).toMatchObject({
      average_cost: null,
      mid: null,
      current_value: null,
      stock_mark: { units_safe: false },
    });
    expect(hook.result.current.detail.data?.total_value).toBeNull();
    expect(hook.result.current.overview.data?.[0].total_value).toBeNull();
    expect(hook.result.current.overview.data?.[1].total_value).toBe("9998.00");
    const expectedTime = source === "detail" ? "2026-11-10T15:00:10Z" : unsafe.valued_at;
    expect(hook.result.current.overview.data?.map((book) => book.valued_at)).toEqual([
      expectedTime,
      expectedTime,
    ]);
    expect(hook.result.current.detail.data?.valued_at).toBe(
      source === "detail" ? unsafe.valued_at : "2026-11-10T15:00:10Z",
    );
    for (const valued_at of ["2026-11-10T15:00:10Z", unsafe.valued_at]) {
      detail = { ...mixedPortfolio(), name: "Strategy 1", valued_at };
      overview = [
        { ...row("1", true), valued_at },
        { ...row("2", true), valued_at },
      ];
      await act(async () => {
        await hook.result.current.detail.refetch();
        await hook.result.current.overview.refetch();
      });
      expect(hook.result.current.detail.data?.holdings[0].mid).toBeNull();
      expect(hook.result.current.overview.data?.[0].holdings[0].mid).toBeNull();
      expect(hook.result.current.overview.data?.[1].total_value).toBe("9998.00");
    }
    expect(client.getQueryData(["stockContext", alice, "1", 0, "AAPL"])).toBeUndefined();
    expect(client.getQueryData(["stocks", alice])).toBeUndefined();
    expect(fetch.mock.calls.filter(([path]) => String(path).endsWith("/overview"))).toHaveLength(
      source === "overview" ? 4 : 3,
    );
  },
);

it.each([
  ["detail", "unit"],
  ["overview", "unit"],
  ["detail", "safety"],
  ["overview", "safety"],
  ["detail", "hash"],
  ["overview", "hash"],
  ["detail", "sequence"],
  ["overview", "sequence"],
  ["detail", "clock"],
  ["overview", "clock"],
] as const)(
  "shares actual %s %s proof knowledge while keeping financial snapshot lanes separate",
  async (source, proof) => {
    const { wrapper } = setup();
    let detail = { ...mixedPortfolio(), name: "Strategy 1" };
    let overview = [row("1", true), row("2")];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          json(
            String(input).endsWith("/overview")
              ? overview
              : String(input).endsWith("/portfolios")
                ? [
                    { id: "1", name: "Strategy 1" },
                    { id: "2", name: "Strategy 2" },
                  ]
                : detail,
          ),
        ),
      ),
    );
    const hook = renderHook(
      () => {
        const target = usePortfolioTarget("1");
        return { detail: usePortfolio(target.target), overview: usePortfolioOverview() };
      },
      { wrapper },
    );
    await waitFor(() => expect(hook.result.current.detail.data?.total_value).toBe("9998.00"));
    await waitFor(() => expect(hook.result.current.overview.data?.[0].total_value).toBe("9998.00"));
    const updated = row("1", true);
    updated.valued_at = proof === "clock" ? "2026-11-10T15:01:01Z" : "2026-11-10T15:00:20Z";
    const authority = updated.holdings[0].stock_mark!.authority!;
    if (proof === "unit") authority.unit_epoch++;
    if (proof === "safety") authority.safety_epoch++;
    if (proof === "hash") authority.admissions[0].row_hash = "b".repeat(64);
    if (proof === "sequence") authority.status_sequence++;
    if (proof === "clock") updated.holdings[0].stock_mark!.valid_until = "2026-11-10T15:02:00Z";
    const { id: _id, description: _description, ...statement } = updated;
    void _id;
    void _description;
    if (source === "detail") detail = { ...statement, portfolio_id: "1" };
    else overview = [updated, { ...row("2"), valued_at: updated.valued_at }];
    await act(async () => {
      await hook.result.current[source].refetch();
    });
    const peer =
      source === "detail"
        ? hook.result.current.overview.data?.[0]
        : hook.result.current.detail.data;
    expect(peer?.holdings[0]).toMatchObject({
      average_cost: null,
      mid: null,
      stock_mark: { units_safe: false },
    });
    expect(peer?.valued_at).toBe("2026-11-10T15:00:10Z");
    expect(hook.result.current.overview.data?.[1].total_value).toBe("10000.00");
    expect(hook.result.current.overview.data?.map((book) => book.valued_at)).toEqual(
      source === "overview"
        ? [updated.valued_at, updated.valued_at]
        : ["2026-11-10T15:00:10Z", "2026-11-10T15:00:10Z"],
    );
  },
);
