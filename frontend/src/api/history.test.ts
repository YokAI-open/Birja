import { afterEach, expect, it, vi } from "vitest";
import { fetchHistory, isHistoryPage, isPortfolioHistoryCursor } from "./history";

export const item = {
  id: "9007199254740993",
  created_at: "2026-10-30T08:01:02.123456Z",
  symbol: "BTC",
  name: "Bitcoin",
  side: "buy",
  quantity: "0.00000001",
  exec_price: "123.45678901",
  fee: "0.25",
  total: "-100.00",
};
afterEach(() => vi.unstubAllGlobals());
it("preserves exact string fields and the opaque continuation with abort signal", async () => {
  const cursor = btoa(
    JSON.stringify({ v: 2, portfolio_id: "1", created_at: item.created_at, id: item.id }),
  )
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
  const body = { items: [item], next_cursor: cursor };
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))));
  vi.stubGlobal("fetch", mock);
  const signal = new AbortController().signal;
  expect(await fetchHistory("1", { cursor, limit: 1 }, signal)).toEqual(body);
  expect(mock.mock.calls[0]).toEqual([
    `/api/v2/portfolios/1/history?cursor=${cursor}&limit=1`,
    expect.objectContaining({ signal }),
  ]);
  expect(isHistoryPage({ items: [], next_cursor: null })).toBe(true);
});
it.each([
  { id: 1 },
  { id: "1e2" },
  { id: "0" },
  { id: "9223372036854775808" },
  { quantity: 1 },
  { quantity: "1e-8" },
  { fee: "-1" },
  { exec_price: "1E2" },
  { total: -100 },
  { total: "-1e2" },
  { side: "hold" },
  { created_at: "bad" },
  { created_at: "2026-02-30T08:01:02.123456Z" },
  { created_at: "2026-10-30T08:01:02" },
])("rejects malformed fill %o", (change) => {
  expect(isHistoryPage({ items: [{ ...item, ...change }], next_cursor: null })).toBe(false);
});
it.each([undefined, 1, "", "x".repeat(513), "bad=padding"])(
  "rejects invalid cursor %s",
  (next_cursor) => {
    expect(isHistoryPage({ items: [item], next_cursor })).toBe(false);
  },
);
it("rejects malformed responses from the network", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify({ items: null, next_cursor: null }))),
  );
  await expect(fetchHistory("1")).rejects.toThrow("Unexpected history response");
});

it("keeps trade v2 separate from the filtered event cursor shape", () => {
  const filters = { activity: "buy", asset: "crypto" } as const;
  const mixed = btoa(
    JSON.stringify({
      v: 4,
      portfolio_id: "1",
      recorded_at: item.created_at,
      kind_rank: 4,
      source_id: item.id,
      ...filters,
    }),
  ).replace(/=+$/, "");
  expect(isPortfolioHistoryCursor(mixed, "mixed", "1", filters)).toBe(true);
  expect(isPortfolioHistoryCursor(mixed, "trade", "1")).toBe(false);
  expect(isHistoryPage({ items: [item], next_cursor: mixed }, "1")).toBe(false);
});

it("binds v5 bond boundaries to the same strategy, version and compatible filters", () => {
  const token = (body: object) =>
    btoa(JSON.stringify(body)).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  const base = {
    v: 5,
    portfolio_id: "1",
    recorded_at: item.created_at,
    kind_rank: 7,
    source_id: item.id,
  };
  const filter = { activity: "principal", asset: "bond" } as const;
  const scoped = { ...base, ...filter };
  expect(isPortfolioHistoryCursor(token(base), "mixed", "1")).toBe(true);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "1", filter)).toBe(true);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "2", filter)).toBe(false);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "1")).toBe(false);
  expect(isPortfolioHistoryCursor(token(scoped), "trade", "1")).toBe(false);
  for (const changes of [{ v: 4 }, { kind_rank: 6 }, { asset: "stock" }]) {
    expect(isPortfolioHistoryCursor(token({ ...scoped, ...changes }), "mixed", "1", filter)).toBe(
      false,
    );
  }
  const incompatible = { ...filter, asset: "stock" } as const;
  expect(
    isPortfolioHistoryCursor(token({ ...base, ...incompatible }), "mixed", "1", incompatible),
  ).toBe(false);
  expect(
    isPortfolioHistoryCursor(token({ ...scoped, v: 4, kind_rank: 3 }), "mixed", "1", filter),
  ).toBe(false);
});

it("keeps canonical v6 metal boundaries scoped to their strategy and trade filters", () => {
  const token = (body: object) =>
    btoa(JSON.stringify(body)).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  const base = {
    v: 6,
    portfolio_id: "1",
    recorded_at: item.created_at,
    kind_rank: 8,
    source_id: item.id,
  };
  const filters = { activity: "sell", asset: "metal" } as const;
  const scoped = { ...base, ...filters };
  expect(isPortfolioHistoryCursor(token(base), "mixed", "1")).toBe(true);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "1", filters)).toBe(true);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "2", filters)).toBe(false);
  expect(isPortfolioHistoryCursor(token(scoped), "trade", "1")).toBe(false);
  expect(isPortfolioHistoryCursor(token(scoped), "mixed", "1")).toBe(false);
  expect(isPortfolioHistoryCursor(token({ ...filters, ...base }), "mixed", "1", filters)).toBe(
    false,
  );
  for (const change of [{ v: 5 }, { kind_rank: 4, v: 4 }, { source_id: "01" }]) {
    expect(isPortfolioHistoryCursor(token({ ...scoped, ...change }), "mixed", "1", filters)).toBe(
      false,
    );
  }
  for (const unsupported of [
    { activity: "sell", asset: "stock" },
    { activity: "coupon", asset: "metal" },
  ] as const) {
    expect(
      isPortfolioHistoryCursor(token({ ...base, ...unsupported }), "mixed", "1", unsupported),
    ).toBe(false);
  }
});
