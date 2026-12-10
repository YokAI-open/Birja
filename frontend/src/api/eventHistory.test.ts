import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "./client";
import { fetchEventHistory, isEventHistoryPage } from "./eventHistory";
import { fillFixture } from "@/test/stockTradeFixtures";

export const dividend = {
  kind: "dividend",
  id: "dividend:9007199254740993",
  recorded_at: "2026-11-12T15:00:00.000001Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "Apple",
  cash_delta: "1.00",
  payment_reference: "dividend:9007199254740993",
  eligible_quantity: "100000000",
  rate: "0.00000001",
  credited_amount: "1.00",
  cutoff: "2026-11-10T14:30:00Z",
  ex_date: "2026-11-10",
  record_date: "2026-11-11",
  payable_date: "2026-11-12",
  credited_at: "2026-11-12T15:00:00.000001Z",
};
export const correction = {
  kind: "dividend_correction",
  id: "dividend_correction:12",
  recorded_at: "2026-11-12T16:00:00Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "Apple",
  cash_delta: "-0.50",
  payment_reference: dividend.id,
  decision_reference: "dividend_correction:12",
  outcome: "applied",
  reason: "target_applied",
  desired_total: "0.50",
  cumulative_applied_before: "1.00",
  proposed_delta: "-0.50",
  applied_delta: "-0.50",
  terms: {
    eligible_quantity: "50000000",
    rate: "0.00000001",
    cutoff: dividend.cutoff,
    ex_date: dividend.ex_date,
    record_date: dividend.record_date,
    payable_date: dividend.payable_date,
  },
  original: dividend,
};
export const trade = {
  kind: "trade",
  id: "trade:1",
  recorded_at: "2026-11-12T17:00:00Z",
  asset_type: "crypto",
  symbol: "BTC",
  name: "Bitcoin",
  cash_delta: "-1.00",
  side: "buy",
  quantity: "0.00000001",
  exec_price: "999999.99999999",
  fee: "0.01",
  filled_at: "2026-11-12T17:00:00Z",
  source: null,
  feed: null,
  quote_at: null,
};
export const split = {
  kind: "split",
  id: "split:1",
  recorded_at: "2026-11-12T14:00:00Z",
  asset_type: "stock",
  symbol: "AAPL",
  name: "Apple",
  cash_delta: "0.00",
  ratio_new: "4",
  ratio_old: "1",
  quantity_before: "2",
  quantity_after: "8",
  cost_basis_before: "100.00",
  cost_basis_after: "100.00",
  effective_at: "2026-11-12T13:00:00Z",
};
const page = (items: unknown[] = [dividend]) => ({ items, next_cursor: null });
afterEach(() => vi.unstubAllGlobals());

it("refuses a response exceeding the requested page bound", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify(page([trade, dividend])))),
  );
  await expect(fetchEventHistory("1", { limit: 1 })).rejects.toThrow(
    "Unexpected event history response",
  );
});
const token = (raw: string) => btoa(raw).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
const cursorBody = {
  v: 3,
  portfolio_id: "1",
  recorded_at: "2026-11-12T15:00:00.000001Z",
  kind_rank: 3,
  source_id: "9007199254740993",
};
it("retains a canonical bounded cursor and sends it without financial ID coercion", async () => {
  const cursor = token(JSON.stringify(cursorBody));
  const body = { items: [dividend], next_cursor: cursor };
  expect(isEventHistoryPage(body)).toBe(true);
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))));
  vi.stubGlobal("fetch", mock);
  expect(await fetchEventHistory("1", { cursor, activity: "all", asset: "all" })).toEqual(body);
  expect(mock).toHaveBeenCalledWith(
    `/api/v2/portfolios/1/event-history?cursor=${cursor}`,
    expect.any(Object),
  );
});

it("requests the filtered server page and retains its v4 continuation and original dividend", async () => {
  const filters = { activity: "dividend", asset: "stock" } as const;
  const cursor = token(JSON.stringify({ ...cursorBody, v: 4, ...filters }));
  const body = { items: [correction, dividend], next_cursor: cursor };
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))));
  vi.stubGlobal("fetch", mock);

  expect(await fetchEventHistory("1", { cursor, limit: 2, ...filters })).toEqual(body);
  expect(mock).toHaveBeenCalledWith(
    `/api/v2/portfolios/1/event-history?cursor=${cursor}&limit=2&activity=dividend&asset=stock`,
    expect.objectContaining({ cache: "no-store" }),
  );
  expect(isEventHistoryPage(body, "1", filters)).toBe(true);
  expect(isEventHistoryPage(body, "2", filters)).toBe(false);
  expect(isEventHistoryPage(body, "1", { activity: "dividend", asset: "all" })).toBe(false);
  expect(isEventHistoryPage(body, "1")).toBe(false);
  expect(
    isEventHistoryPage({ ...body, next_cursor: token(JSON.stringify(cursorBody)) }, "1", filters),
  ).toBe(false);
  expect(isEventHistoryPage(page([trade]), "1", filters)).toBe(false);
  expect(isEventHistoryPage(page([split]), "1", filters)).toBe(false);

  mock.mockClear();
  await expect(fetchEventHistory("1", { cursor, activity: "dividend" })).rejects.toThrow(
    "Invalid event history request",
  );
  expect(mock).not.toHaveBeenCalled();
});

it("accepts a successful empty result for a single selected filter", async () => {
  const body = page([]);
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))));
  vi.stubGlobal("fetch", mock);
  expect(await fetchEventHistory("1", { asset: "crypto" })).toEqual(body);
  expect(mock).toHaveBeenCalledWith(
    "/api/v2/portfolios/1/event-history?asset=crypto",
    expect.any(Object),
  );
});

const bondFacts = {
  asset_type: "bond",
  issue_key: "corporate-us665859ay02",
  symbol: "US665859AY02",
  name: "Northern Trust 4.150% 2030",
  face: "2000",
  effective_on: "2030-11-19",
  recorded_at: "2030-11-20T01:03:00.000000Z",
};
const bondCoupon = {
  ...bondFacts,
  kind: "coupon",
  id: "coupon:3",
  cash_delta: "41.50",
  coupon_percent: "4.150",
};
const bondPrincipal = {
  ...bondFacts,
  kind: "principal",
  id: "principal:4",
  cash_delta: "2000.00",
  retired_cost_basis: "1918.15",
};
const bondBuy = {
  ...bondFacts,
  kind: "bond_trade",
  id: "bond_trade:9007199254740993",
  side: "buy",
  effective_on: "2026-11-10",
  recorded_at: "2026-11-11T00:15:00.000002Z",
  filled_at: "2026-11-11T00:15:00.000001Z",
  cash_delta: "-1918.15",
  price: {
    price_kind: "modeled",
    model_version: "corporate_hqm_spot_v1",
    clean_per_100: "94.90749999999999999999999999999999999999999999999999",
    accrued_per_100: "1",
    dirty_per_100: "95.90749999999999999999999999999999999999999999999999",
    source_id: "treasury_hqm_eom",
    source_version: "curve-2026-10",
    observed_on: "2026-10-30",
  },
};

const metalBuy = {
  kind: "metal_trade",
  id: "metal_trade:9007199254740993",
  asset_type: "metal",
  symbol: "XAU",
  name: "Gold",
  side: "buy",
  quantity: "0.001",
  cash_delta: "-3.83",
  recorded_at: "2026-12-10T00:16:00.000001Z",
  filled_at: "2026-12-10T00:16:00.000001Z",
  mark: {
    quote_id: "9007199254740995",
    price: "3829.9999900000000000",
    price_date: "2026-12-09",
    observed_at: "2026-12-09T00:00:00Z",
    published_at: "2026-12-10T00:15:00Z",
    source: "worldspotrate",
    mode: "daily_reference",
    basis: "utc_daily_composite_close",
  },
};

it("retains mixed metal fills and forwards the filtered v6 cursor unchanged", async () => {
  const sell = { ...metalBuy, id: "metal_trade:2", side: "sell", cash_delta: "3.83" };
  const filters = { activity: "buy", asset: "metal" } as const;
  const cursor = token(
    JSON.stringify({
      v: 6,
      portfolio_id: "1",
      recorded_at: metalBuy.recorded_at,
      kind_rank: 8,
      source_id: "9007199254740993",
      ...filters,
    }),
  );
  const body = { items: [metalBuy], next_cursor: cursor };
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))));
  vi.stubGlobal("fetch", mock);

  expect(isEventHistoryPage(page([metalBuy, sell, bondBuy, trade, dividend]))).toBe(true);
  expect(isEventHistoryPage(page([sell]), "1", { activity: "sell", asset: "metal" })).toBe(true);
  expect(isEventHistoryPage(page([sell]), "1", filters)).toBe(false);
  expect(isEventHistoryPage(page([metalBuy]), "1", { activity: "buy", asset: "stock" })).toBe(
    false,
  );
  expect(isEventHistoryPage(body, "2", filters)).toBe(false);
  expect(isEventHistoryPage(body, "1", { activity: "sell", asset: "metal" })).toBe(false);
  expect(await fetchEventHistory("1", { cursor, ...filters })).toEqual(body);
  expect(mock).toHaveBeenCalledWith(
    `/api/v2/portfolios/1/event-history?cursor=${cursor}&activity=buy&asset=metal`,
    expect.objectContaining({ cache: "no-store" }),
  );
});

it("validates exact metal cash and reconciles half-even boundaries", () => {
  for (const [price, amount] of [
    ["3825", "-3.82"],
    ["3825.00000001", "-3.83"],
    ["3835", "-3.84"],
  ]) {
    expect(
      isEventHistoryPage(
        page([{ ...metalBuy, cash_delta: amount, mark: { ...metalBuy.mark, price } }]),
      ),
    ).toBe(true);
  }
  for (const mutated of [
    { ...metalBuy, id: "trade:2" },
    { ...metalBuy, asset_type: "stock" },
    { ...metalBuy, name: "Silver" },
    { ...metalBuy, catalog_id: "1" },
    { ...metalBuy, quantity: "0.000" },
    { ...metalBuy, quantity: "0.0010" },
    { ...metalBuy, cash_delta: "3.83" },
    { ...metalBuy, cash_delta: "-3.830" },
    { ...metalBuy, cash_delta: "-3.84" },
    { ...metalBuy, filled_at: "2026-12-10T00:16:00.000002Z" },
    { ...metalBuy, mark: { ...metalBuy.mark, price: "3829.999999999" } },
    { ...metalBuy, mark: { ...metalBuy.mark, quote_id: "9223372036854775808" } },
    { ...metalBuy, mark: { ...metalBuy.mark, source: "unreviewed" } },
    { ...metalBuy, mark: { ...metalBuy.mark, observed_at: "2026-12-09T00:00:00.000001Z" } },
    { ...metalBuy, mark: { ...metalBuy.mark, published_at: "2026-12-11T00:00:00Z" } },
    { ...metalBuy, mark: { ...metalBuy.mark, published_at: "2026-12-10T00:16:00.000002Z" } },
  ]) {
    expect(isEventHistoryPage(page([mutated])), JSON.stringify(mutated)).toBe(false);
  }
});

it("preserves co-due receipts, New York fill dates and the full precision locked price", () => {
  const sell = { ...bondBuy, id: "bond_trade:2", side: "sell", cash_delta: "1918.15" };
  expect(isEventHistoryPage(page([bondPrincipal, bondCoupon, trade, bondBuy, sell]))).toBe(true);
  expect(isEventHistoryPage(page([bondBuy]), "1", { activity: "buy", asset: "bond" })).toBe(true);
  expect(isEventHistoryPage(page([sell]), "1", { activity: "sell", asset: "bond" })).toBe(true);
  expect(isEventHistoryPage(page([bondBuy]), "1", { activity: "sell", asset: "bond" })).toBe(false);
  expect(isEventHistoryPage(page([bondCoupon]), "1", { activity: "dividend", asset: "all" })).toBe(
    false,
  );
});

it("reconciles an exact half-even tie and the smallest retained price difference", () => {
  for (const [price, amount] of [
    ["100.005", "-100.00"],
    ["100.005" + "0".repeat(96) + "1", "-100.01"],
  ]) {
    const fill = {
      ...bondBuy,
      face: "100",
      cash_delta: amount,
      price: { ...bondBuy.price, clean_per_100: price, accrued_per_100: "0", dirty_per_100: price },
    };
    expect(isEventHistoryPage(page([fill]))).toBe(true);
    expect(isEventHistoryPage(page([{ ...fill, cash_delta: "-100.02" }]))).toBe(false);
  }
});

it("rejects malformed or inconsistent bond dates, economics and issue identity", () => {
  for (const mutated of [
    { ...bondCoupon, issue_key: "" },
    { ...bondCoupon, effective_on: "2030-02-31" },
    { ...bondCoupon, effective_on: "2030-11-20" },
    { ...bondCoupon, face: "2000.25" },
    { ...bondCoupon, cash_delta: "41.49" },
    { ...bondCoupon, coupon_percent: "4.15e0" },
    { ...bondCoupon, catalog_id: "2" },
    { ...bondPrincipal, retired_cost_basis: "-1918.15" },
    { ...bondPrincipal, cash_delta: "-2000.00" },
    { ...bondBuy, recorded_at: "2026-11-11T00:15:00Z" },
    { ...bondBuy, effective_on: "2026-11-11" },
    { ...bondBuy, filled_at: "2026-11-11T00:15:00.000003Z" },
    { ...bondBuy, cash_delta: "1918.15" },
    { ...bondBuy, price: { ...bondBuy.price, clean_per_100: 94.9075 } },
    { ...bondBuy, price: { ...bondBuy.price, dirty_per_100: "95.9076" } },
    { ...bondBuy, price: { ...bondBuy.price, observed_on: "2026-11-11" } },
  ]) {
    expect(isEventHistoryPage(page([mutated])), JSON.stringify(mutated)).toBe(false);
  }
});

it("sends a v5 coupon cursor unchanged and accepts an empty incompatible filter", async () => {
  const filters = { activity: "coupon", asset: "bond" } as const;
  const cursor = token(
    JSON.stringify({ ...cursorBody, v: 5, kind_rank: 6, source_id: "3", ...filters }),
  );
  const mock = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(page([bondCoupon]))))
    .mockResolvedValueOnce(new Response(JSON.stringify(page([]))));
  vi.stubGlobal("fetch", mock);

  expect(await fetchEventHistory("1", { ...filters, cursor })).toEqual(page([bondCoupon]));
  expect(mock.mock.calls[0]?.[0]).toBe(
    `/api/v2/portfolios/1/event-history?cursor=${cursor}&activity=coupon&asset=bond`,
  );
  expect(await fetchEventHistory("1", { activity: "coupon", asset: "stock" })).toEqual(page([]));
});
it.each([
  "!",
  "a",
  "A".repeat(513),
  token("null"),
  token("{bad}"),
  token(JSON.stringify({ ...cursorBody, v: 1 })),
  token(JSON.stringify({ ...cursorBody, kind_rank: 5 })),
  token(JSON.stringify({ ...cursorBody, source_id: "01" })),
  token(JSON.stringify({ ...cursorBody, recorded_at: "2026-11-12T15:00:00Z" })),
  token('{"v":2,"v":2,"recorded_at":"2026-11-12T15:00:00.000001Z","kind_rank":3,"source_id":"1"}'),
  token(JSON.stringify({ ...cursorBody, extra: true })),
])("rejects noncanonical cursor %s", (next_cursor) => {
  expect(isEventHistoryPage({ items: [], next_cursor })).toBe(false);
});
it("projects an existing immutable stock receipt without recalculating its fill", () => {
  const f = fillFixture();
  expect(
    isEventHistoryPage(
      page([
        {
          kind: "trade",
          id: `trade:${f.trade_id}`,
          recorded_at: f.executed_at,
          asset_type: "stock",
          symbol: f.symbol,
          name: f.company_name,
          cash_delta: f.cash_delta,
          side: f.side,
          quantity: f.quantity,
          exec_price: f.exec_price,
          fee: f.fee,
          filled_at: f.executed_at,
          source: f.source,
          feed: f.feed,
          quote_at: f.event_at,
        },
      ]),
    ),
  ).toBe(true);
});
it("retains stable catalog identity across every event and its original dividend", () => {
  const issue = { catalog_id: "9007199254740993", symbol: "4Q.A+/=C" };
  const paid = { ...dividend, ...issue };
  const corrected = { ...correction, ...issue, original: paid };
  const catalogTrade = {
    ...trade,
    ...issue,
    id: "trade:2",
    asset_type: "stock",
    quantity: "1",
    exec_price: "1.00",
    fee: "0",
    feed: "iex",
    source: "alpaca",
    quote_at: trade.recorded_at,
  };
  expect(
    isEventHistoryPage(page([catalogTrade, trade, corrected, paid, { ...split, ...issue }])),
  ).toBe(true);
  for (const changes of [
    { catalog_id: null },
    { catalog_id: "01" },
    { catalog_id: "9223372036854775808" },
    { symbol: "@123" },
    { asset_type: "crypto" },
    { provider_asset_id: "fixture-extra-field" },
  ]) {
    expect(isEventHistoryPage(page([{ ...catalogTrade, ...changes }]))).toBe(false);
  }
  expect(
    isEventHistoryPage(page([{ ...corrected, original: { ...paid, catalog_id: "31" } }])),
  ).toBe(false);
});
it("distinguishes verified zero and exact half-even ties from unknown terms", () => {
  for (const [rate, amount] of [
    ["0.005", "0.00"],
    ["0.015", "0.02"],
    ["0.025", "0.02"],
    ["0", "0.00"],
  ]) {
    expect(
      isEventHistoryPage(
        page([
          {
            ...dividend,
            eligible_quantity: "1",
            rate,
            credited_amount: amount,
            cash_delta: amount,
            ex_date: null,
            record_date: null,
          },
        ]),
      ),
    ).toBe(true);
  }
});
it.each([
  { eligible_quantity: "1000000000000" },
  { eligible_quantity: "-1" },
  { rate: "-0" },
  { rate: "-1" },
  { rate: "999999999999.999999999" },
  { credited_amount: "999999999999.99999999" },
  { recorded_at: "0000-01-01T00:00:00Z" },
  { recorded_at: "2026-11-12T15:00:60Z" },
  { name: "x".repeat(257) },
  { name: "a\nb" },
  { asset_type: "crypto" },
  { kind: "income" },
  { cutoff: "2026-11-13T00:00:00Z" },
])("rejects unsupported dividend range or identity %o", (change) => {
  expect(isEventHistoryPage(page([{ ...dividend, ...change }]))).toBe(false);
});
it("rejects stock fractional shares, false feed and foreign original chronology", () => {
  const stock = {
    ...trade,
    asset_type: "stock",
    quantity: "1",
    fee: "0",
    source: "alpaca",
    feed: "iex",
    quote_at: trade.filled_at,
  };
  for (const change of [
    { quantity: "1.5" },
    { source: null },
    { feed: "sip" },
    { quote_at: "2026-11-13T00:00:00Z" },
    { fee: "0.01" },
  ])
    expect(isEventHistoryPage(page([{ ...stock, ...change }]))).toBe(false);
  expect(isEventHistoryPage(page([{ ...correction, recorded_at: "2026-11-12T14:00:00Z" }]))).toBe(
    false,
  );
});

it("accepts an exact tiny rate and bigint identity without financial coercion", () => {
  expect(isEventHistoryPage(page())).toBe(true);
});
it("accepts a real sell cash sign and rejects negative zero/noncanonical encodings", () => {
  expect(isEventHistoryPage(page([{ ...trade, side: "sell", cash_delta: "0.01" }]))).toBe(true);
  expect(isEventHistoryPage({ items: [], next_cursor: "Zh" })).toBe(false);
  for (const change of [
    { cash_delta: "-0.00" },
    { side: "short" },
    { exec_price: "0" },
    { quantity: "NaN" },
    { exec_price: "1000000000000" },
    { extra: 1 },
  ])
    expect(isEventHistoryPage(page([{ ...trade, ...change }]))).toBe(false);
});
it("accepts legacy fractional crypto, whole stock and a basis-conserving split", () => {
  expect(isEventHistoryPage(page([trade, split]))).toBe(true);
  expect(
    isEventHistoryPage(
      page([
        {
          ...trade,
          asset_type: "stock",
          symbol: "AAPL",
          quantity: "2",
          source: "alpaca",
          feed: "iex",
          quote_at: "2026-11-12T16:59:59Z",
          fee: "0.00",
        },
      ]),
    ),
  ).toBe(true);
});
it("preserves a signed applied correction with an offpage original", () => {
  const valid = {
    ...correction,
    terms: { ...correction.terms, eligible_quantity: "50000000", rate: "0.00000001" },
  };
  expect(isEventHistoryPage(page([valid]))).toBe(true);
});
it("preserves uncertain unknown terms and accepts all fixed outcomes", () => {
  expect(
    isEventHistoryPage(
      page([
        {
          ...correction,
          outcome: "held_uncertain",
          reason: "terms_unverified",
          cash_delta: "0.00",
          applied_delta: "0.00",
          proposed_delta: null,
          desired_total: null,
          terms: null,
        },
      ]),
    ),
  ).toBe(true);
  expect(
    isEventHistoryPage(
      page([
        {
          ...correction,
          outcome: "held_unaffordable",
          reason: "insufficient_cash",
          cash_delta: "0.00",
          applied_delta: "0.00",
          terms: { ...correction.terms, eligible_quantity: "50000000", rate: "0.00000001" },
        },
      ]),
    ),
  ).toBe(true);
  expect(
    isEventHistoryPage(
      page([
        {
          ...correction,
          outcome: "verified_no_change",
          reason: "target_unchanged",
          cash_delta: "0.00",
          applied_delta: "0.00",
          proposed_delta: "0.00",
          desired_total: "1.00",
          terms: { ...correction.terms, eligible_quantity: "100000000", rate: "0.00000001" },
        },
      ]),
    ),
  ).toBe(true);
});
it.each([
  { cash_delta: "0.99" },
  { rate: "1e-8" },
  { rate: 0.01 },
  { eligible_quantity: "1.5" },
  { id: "dividend:01" },
  { id: "dividend:9223372036854775808" },
  { payment_reference: "dividend:2" },
  { cutoff: "2026-02-30T00:00:00Z" },
  { ex_date: "2026-02-30" },
  { payable_date: "2026-13-01" },
  { recorded_at: "2026-11-12T15:00:00+00:00" },
  { rate: "9".repeat(513) },
  { name: "" },
  { credited_at: "2026-11-13T00:00:00Z" },
  { credited_amount: "1.001" },
  { alien: true },
])("rejects whole page on malformed dividend %o", (change) => {
  expect(isEventHistoryPage(page([trade, { ...dividend, ...change }]))).toBe(false);
});
it.each([
  { original: { ...dividend, id: "dividend:4", payment_reference: "dividend:4" } },
  { decision_reference: "dividend_correction:13" },
  { cash_delta: "-0.49" },
  { outcome: "paid" },
  { reason: "<script>" },
  { original: null },
  { outcome: "held_uncertain", reason: "terms_unverified", applied_delta: "1.00" },
  { outcome: "held_uncertain", reason: "terms_unverified", desired_total: "0.00" },
])("rejects broken correction lineage or held cash %o", (change) => {
  expect(isEventHistoryPage(page([{ ...correction, ...change }]))).toBe(false);
});
it("rejects malformed split/trade/page data", () => {
  for (const change of [
    { quantity_after: "7" },
    { cost_basis_after: "99.00" },
    { cash_delta: "1.00" },
    { ratio_new: "0" },
  ])
    expect(isEventHistoryPage(page([{ ...split, ...change }]))).toBe(false);
  for (const change of [
    { quantity: "0" },
    { fee: "-0.01" },
    { filled_at: "bad" },
    { cash_delta: "1.00" },
  ])
    expect(isEventHistoryPage(page([{ ...trade, ...change }]))).toBe(false);
  for (const value of [
    null,
    {},
    { items: [], next_cursor: "bad=" },
    page(Array(101).fill(dividend)),
    page([dividend, dividend]),
  ])
    expect(isEventHistoryPage(value)).toBe(false);
});
it("fetches only the isolated read-only endpoint with abort and no-store", async () => {
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(page()))));
  vi.stubGlobal("fetch", mock);
  const signal = new AbortController().signal;
  expect(await fetchEventHistory("1", { limit: 25 }, signal)).toEqual(page());
  expect(mock.mock.calls[0]).toEqual([
    "/api/v2/portfolios/1/event-history?limit=25",
    expect.objectContaining({ signal, cache: "no-store", method: "GET" }),
  ]);
});
it("rejects malformed network results and invalid request bounds", async () => {
  const mock = vi.fn(() => Promise.resolve(new Response(JSON.stringify({ items: null }))));
  vi.stubGlobal("fetch", mock);
  await expect(fetchEventHistory("1")).rejects.toThrow("Unexpected event history response");
  for (const args of [{ limit: 0 }, { limit: 101 }, { limit: 1.5 }, { cursor: "a".repeat(513) }])
    await expect(fetchEventHistory("1", args)).rejects.toThrow("Invalid event history request");
});
it("propagates abort and the existing 401 auth error", async () => {
  const controller = new AbortController();
  controller.abort();
  await expect(fetchEventHistory("1", {}, controller.signal)).rejects.toMatchObject({
    name: "AbortError",
  });
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(JSON.stringify({ detail: { code: "unauthenticated" } }), { status: 401 }),
    ),
  );
  await expect(fetchEventHistory("1")).rejects.toBeInstanceOf(ApiError);
});

it("accepts the unmodified correction baseline before rejection mutations", () => {
  expect(isEventHistoryPage(page([correction]))).toBe(true);
});

it.each([
  { terms: null },
  { terms: { ...correction.terms, unexpected: true } },
  { terms: { ...correction.terms, eligible_quantity: "0.5" } },
  { desired_total: "0.501" },
  { proposed_delta: "-0.501" },
  { terms: { ...correction.terms, rate: "0.00000002" } },
  { cumulative_applied_before: "0.99" },
])("rejects inconsistent verified correction terms from a valid baseline %o", (change) => {
  expect(isEventHistoryPage(page([correction]))).toBe(true);
  expect(isEventHistoryPage(page([{ ...correction, ...change }]))).toBe(false);
});
