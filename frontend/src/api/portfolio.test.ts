import { afterEach, expect, it, vi } from "vitest";
import { fetchPortfolio, isPortfolio } from "./portfolio";
import {
  bondPortfolio,
  cashPortfolio,
  mixedPortfolio,
  stockHolding,
} from "@/test/portfolioFixtures";
afterEach(() => vi.unstubAllGlobals());
it("accepts exact complete, incomplete and dated mixed snapshots", () => {
  expect(isPortfolio(cashPortfolio())).toBe(true);
  expect(isPortfolio(mixedPortfolio())).toBe(true);
  const p = mixedPortfolio();
  Object.assign(p, {
    valuation_complete: false,
    known_value: "9796.00",
    unvalued_holding_count: 1,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    class_values: { cash: p.cash, stocks: null, crypto: "0" },
    class_allocation_percent: { cash: null, stocks: null, crypto: null },
  });
  Object.assign(p.holdings[0], {
    average_cost: null,
    mid: null,
    current_value: null,
    unrealized_pl: null,
    unrealized_pl_percent: null,
    allocation_percent: null,
    as_of: null,
    age_seconds: null,
    status: "unpriced",
    stock_mark: {
      mark_mode: "unavailable",
      valuation_reason: "action_unavailable",
      source: null,
      feed: null,
      event_at: null,
      collected_at: null,
      historical_admission_until: null,
      retained_until: null,
      valid_until: null,
      authority: null,
      units_safe: false,
    },
  });
  expect(isPortfolio(p)).toBe(true);
  for (const mode of ["closed", "halted"] as const) {
    const dated = mixedPortfolio();
    dated.holdings[0].stock_mark!.mark_mode = mode;
    dated.valued_at = "2026-11-10T15:10:00Z";
    expect(isPortfolio(dated)).toBe(true);
  }
});
it("counts unvalued bonds alongside visible holdings and accepts zero or legacy counts", () => {
  const mixed = mixedPortfolio();
  const unvalued = {
    ...mixed,
    unvalued_bond_count: 1,
    unvalued_holding_count: 1,
    valuation_complete: false,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    class_allocation_percent: { cash: null, stocks: null, crypto: null },
    holdings: mixed.holdings.map((holding) => ({ ...holding, allocation_percent: null })),
  };
  expect(isPortfolio(unvalued)).toBe(true);
  expect(isPortfolio({ ...mixed, unvalued_bond_count: 0 })).toBe(true);
  expect(isPortfolio({ ...mixed, unvalued_bond_count: 1, unvalued_holding_count: 1 })).toBe(false);
  expect(isPortfolio({ ...unvalued, unvalued_holding_count: 2 })).toBe(false);
  expect(isPortfolio({ ...unvalued, total_value: mixed.known_value })).toBe(false);
  for (const invalid of [-1, 0.5, "1", null, undefined, Number.MAX_SAFE_INTEGER + 1]) {
    expect(isPortfolio({ ...unvalued, unvalued_bond_count: invalid })).toBe(false);
  }
});
it("accepts one exact unpriced metal holding without a fabricated price or stock identity", () => {
  const p = cashPortfolio();
  const metal = {
    ...stockHolding(),
    asset_class: "metal",
    symbol: "XAU",
    name: "Gold",
    stock_mark: null,
    provider_asset_id: null,
    quantity: "0.00100000",
    cost_basis: "3.83",
    average_cost: "3830.00000000",
    mid: null,
    current_value: null,
    unrealized_pl: null,
    unrealized_pl_percent: null,
    allocation_percent: null,
    as_of: null,
    age_seconds: null,
    status: "unpriced",
  };
  const statement = {
    ...p,
    valuation_complete: false,
    unvalued_holding_count: 1,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    class_values: { ...p.class_values, bonds: "0.00" },
    class_allocation_percent: { cash: null, stocks: null, crypto: null, bonds: null },
    pending_bond_cash: [],
    holdings: [metal],
  };
  expect(isPortfolio(statement)).toBe(true);
  expect(isPortfolio({ ...statement, unvalued_holding_count: 2 })).toBe(false);
  for (const invalid of [
    { mid: "3800.00" },
    { symbol: "BTC" },
    { provider_asset_id: "mistyped" },
    { quantity: "0.00101000" },
    { allocation_percent: "1.00" },
  ]) {
    expect(isPortfolio({ ...statement, holdings: [{ ...metal, ...invalid }] })).toBe(false);
  }
});
it("accepts 0031 par, a modeled price at full precision, and a sold-out seller's coupon", () => {
  const due = bondPortfolio();
  expect(isPortfolio(due)).toBe(true);

  const price = "100.6601234567890123456789012345678901234567890123456789012345";
  const modeled = {
    ...cashPortfolio(),
    cash: "9899.34",
    cash_allocation_percent: "98.99",
    class_values: { ...due.class_values, cash: "9899.34", bonds: "100.66" },
    class_allocation_percent: { ...due.class_allocation_percent, cash: "98.99", bonds: "1.01" },
    prices_as_of: due.valued_at,
    pending_bond_cash: [],
    holdings: [
      {
        ...due.holdings[0],
        bond_mark: {
          ...due.holdings[0].bond_mark,
          state: "modeled",
          source_id: "treasury_cmt",
          clean_per_100: "99.1601234567890123456789012345678901234567890123456789012345",
          accrued_per_100: "1.5",
          dirty_per_100: price,
        },
        quantity: "100.00000000",
        mid: "1.006601234567890123456789012345678901234567890123456789012345",
        cost_basis: "100.66",
        average_cost: "1.00660000",
        current_value: "100.66",
        allocation_percent: "1.01",
      },
    ],
  };
  expect(isPortfolio(modeled)).toBe(true);

  const sold = {
    ...cashPortfolio(),
    total_value: "10041.50",
    known_value: "10041.50",
    total_pl: "41.50",
    total_pl_percent: "0.42",
    cash_allocation_percent: "99.59",
    class_allocation_percent: { ...due.class_allocation_percent, cash: "99.59", bonds: "0.41" },
    class_values: { ...due.class_values, cash: "10000.00", bonds: "41.50" },
    pending_bond_cash: [due.pending_bond_cash[0]],
  };
  expect(isPortfolio(sold)).toBe(true);
});

it("reads exact licensed metal facts, including a zero-cent value and zero basis", () => {
  const portfolio = cashPortfolio();
  portfolio.starting_cash = "10000.01";
  portfolio.total_pl = "-0.00";
  const mark = {
    state: "valued",
    reason: null,
    price_date: "2026-11-10",
    basis: "utc_daily_composite_close",
    source: "worldspotrate",
    attribution: "WorldSpotRate",
    license_url: "https://creativecommons.org/licenses/by/4.0/",
    valid_until: "2026-11-10T15:00:10.000001Z",
    observation_id: "9223372036854775807",
    review_revision: "9007199254740993",
  };
  const metal = {
    ...stockHolding(),
    asset_class: "metal",
    symbol: "XAU",
    name: "Gold",
    provider_asset_id: null,
    stock_mark: null,
    metal_mark: mark,
    quantity: "0.00100000",
    cost_basis: "0.00",
    average_cost: "0.00000000",
    mid: "5.00000000",
    current_value: "0.00",
    unrealized_pl: "0.00",
    unrealized_pl_percent: null,
    allocation_percent: "0.00",
    as_of: "2026-11-10T00:00:00Z",
    age_seconds: 54010,
  };
  const complete = {
    ...portfolio,
    class_values: { ...portfolio.class_values, bonds: "0.00", metals: "0.00" },
    class_allocation_percent: {
      ...portfolio.class_allocation_percent,
      bonds: "0.00",
      metals: "0.00",
    },
    pending_bond_cash: [],
    prices_as_of: metal.as_of,
    holdings: [metal],
  };
  expect(isPortfolio(complete)).toBe(true);
  for (const change of [
    { valid_until: "2026-11-10T15:00:10+00:00" },
    { valid_until: "2026-11-10T16:00:10+01:00" },
    { price_date: "2026-11-09" },
    { license_url: "https://example.com/license" },
    { observation_id: "9223372036854775808" },
    { review_revision: "09007199254740993" },
    { attribution: "" },
  ]) {
    expect(
      isPortfolio({
        ...complete,
        holdings: [{ ...complete.holdings[0], metal_mark: { ...mark, ...change } }],
      }),
    ).toBe(false);
  }
  for (const change of [
    { metal_mark: undefined },
    { is_active: false },
    { quantity: "0.00099999" },
    { mid: "0.00000000" },
    { current_value: null },
    { current_value: "0.01" },
    { unrealized_pl: "0.01" },
    { unrealized_pl_percent: "0.00" },
  ]) {
    expect(isPortfolio({ ...complete, holdings: [{ ...complete.holdings[0], ...change }] })).toBe(
      false,
    );
  }
  expect(isPortfolio({ ...complete, holdings: [metal, { ...metal, coin_id: "999" }] })).toBe(false);
  const unavailable = {
    ...complete,
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    valuation_complete: false,
    unvalued_holding_count: 1,
    class_values: { ...complete.class_values, metals: null },
    class_allocation_percent: { cash: null, stocks: null, crypto: null, bonds: null, metals: null },
    prices_as_of: null,
    holdings: [
      {
        ...complete.holdings[0],
        mid: null,
        current_value: null,
        unrealized_pl: null,
        allocation_percent: null,
        as_of: null,
        age_seconds: null,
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
          review_revision: mark.review_revision,
        },
      },
    ],
  };
  expect(isPortfolio(unavailable)).toBe(true);
  expect(isPortfolio({ ...unavailable, class_values: complete.class_values })).toBe(false);
});

it("keeps the cent carried by an exact bond model mark just above a half cent", () => {
  const portfolio = bondPortfolio();
  const priceTail = "0".repeat(56) + "1";
  const modeled = {
    ...portfolio,
    known_value: "9980.01",
    total_value: "9980.01",
    total_pl: "-19.99",
    total_pl_percent: "-0.20",
    cash_allocation_percent: "80.16",
    class_values: { ...portfolio.class_values, bonds: "1980.01" },
    class_allocation_percent: {
      ...portfolio.class_allocation_percent,
      cash: "80.16",
      bonds: "19.84",
    },
    pending_bond_cash: [],
    holdings: [
      {
        ...portfolio.holdings[0],
        mid: "0.9900025" + priceTail,
        current_value: "1980.01",
        unrealized_pl: "-19.99",
        unrealized_pl_percent: "-1.00",
        allocation_percent: "19.84",
        bond_mark: {
          ...portfolio.holdings[0].bond_mark,
          state: "modeled",
          source_id: "treasury_hqm_eom",
          clean_per_100: "98.00025" + priceTail,
          accrued_per_100: "1",
          dirty_per_100: "99.00025" + priceTail,
        },
      },
    ],
  };
  expect(isPortfolio(modeled)).toBe(true);
  expect(
    isPortfolio({ ...modeled, class_values: { ...modeled.class_values, bonds: "1980.00" } }),
  ).toBe(false);
});

it("counts a missing bond mark once and keeps separately known coupon cash", () => {
  const due = bondPortfolio();
  const unavailable = {
    ...due,
    valuation_complete: false,
    known_value: "8041.50",
    total_value: null,
    total_pl: null,
    total_pl_percent: null,
    cash_allocation_percent: null,
    prices_as_of: null,
    class_values: { ...due.class_values, bonds: null },
    class_allocation_percent: { cash: null, stocks: null, crypto: null, bonds: null },
    pending_bond_cash: [due.pending_bond_cash[0]],
    unvalued_holding_count: 1,
    unvalued_bond_count: 1,
    holdings: [
      {
        ...due.holdings[0],
        bond_mark: {
          state: "unavailable",
          reason: "observation_expired",
          source_id: null,
          source_version: null,
          observed_on: null,
          valuation_date: null,
          clean_per_100: null,
          accrued_per_100: null,
          dirty_per_100: null,
        },
        mid: null,
        current_value: null,
        unrealized_pl: null,
        unrealized_pl_percent: null,
        allocation_percent: null,
        as_of: null,
        age_seconds: null,
        status: "unpriced",
      },
    ],
  };
  expect(isPortfolio(unavailable)).toBe(true);
  expect(isPortfolio({ ...unavailable, holdings: [] })).toBe(true);
  expect(isPortfolio({ ...unavailable, unvalued_holding_count: 2 })).toBe(false);
  expect(isPortfolio({ ...unavailable, unvalued_bond_count: 0 })).toBe(false);
});

it("rejects partial bond wire shapes and inconsistent pending money or provenance", () => {
  const due = bondPortfolio();
  const [coupon, principal] = due.pending_bond_cash;
  for (const change of [
    { pending_bond_cash: null },
    { class_values: cashPortfolio().class_values },
    { class_allocation_percent: cashPortfolio().class_allocation_percent },
    { known_value: "12041.50", total_value: "12041.50", total_pl: "2041.50" },
    { pending_bond_cash: [coupon, principal, coupon] },
    { pending_bond_cash: [{ ...coupon, issue_key: "Not an issue" }, principal] },
    { pending_bond_cash: [{ ...coupon, effective_on: "2026-02-30" }, principal] },
    { pending_bond_cash: [{ ...coupon, amount: 41.5 }, principal] },
    { pending_bond_cash: [{ ...coupon, amount: "41.501" }, principal] },
    { pending_bond_cash: [{ ...coupon, included_in_holding_value: true }, principal] },
    { pending_bond_cash: [coupon, { ...principal, amount: "2001.00" }] },
    { pending_bond_cash: [coupon, { ...principal, included_in_holding_value: false }] },
    { pending_bond_cash: [coupon] },
    { holdings: [{ ...due.holdings[0], issue_key: "other-issue" }] },
    { holdings: [{ ...due.holdings[0], provider_asset_id: "stock-provider" }] },
    { holdings: [{ ...due.holdings[0], quantity: "2000.01" }] },
    {
      holdings: [
        {
          ...due.holdings[0],
          bond_mark: { ...due.holdings[0].bond_mark, source_version: null },
        },
      ],
    },
  ])
    expect(isPortfolio({ ...due, ...change })).toBe(false);
});

it.each([
  "cash",
  "starting_cash",
  "total_value",
  "total_pl",
  "total_pl_percent",
  "cash_allocation_percent",
  "known_value",
])("rejects invalid bounded decimals in %s", (field) => {
  for (const value of [2, "1e2", "NaN", undefined, "9".repeat(39), "0.0000000001", "01", "+2"])
    expect(isPortfolio({ ...cashPortfolio(), [field]: value })).toBe(false);
});
it("rejects contradictory complete/count/classes/nulls and extra fields", () => {
  const p = mixedPortfolio();
  for (const change of [
    { unvalued_holding_count: 1 },
    { valuation_complete: false },
    { total_value: null },
    { known_value: "10" },
    { total_pl: "0" },
    { other: true },
    { total_pl_percent: null },
    { class_values: { cash: "1", stocks: "202", crypto: "0" } },
    { class_values: { cash: p.cash, stocks: null, crypto: "0" } },
    { class_allocation_percent: { cash: "101", stocks: "0", crypto: "0" } },
    { holdings: [stockHolding(), stockHolding()] },
    { valued_at: "2026-11-10T00:00:00" },
    { prices_as_of: "2026-02-30T00:00:00Z" },
    { fresh_seconds: -1 },
    { fresh_seconds: 301 },
  ])
    expect(isPortfolio({ ...p, ...change })).toBe(false);
});
it("rejects unsafe stock marks and inconsistent holding facts", () => {
  for (const change of [
    { coin_id: "0" },
    { coin_id: "9223372036854775808" },
    { quantity: "1.1" },
    { quantity: "0" },
    { asset_class: "bond" },
    { provider_asset_id: null },
    { stock_mark: null },
    { average_cost: null },
    { status: "unavailable" },
    { age_seconds: -1 },
    { mid: null },
    { current_value: null },
    { as_of: null },
  ])
    expect(isPortfolio({ ...mixedPortfolio(), holdings: [{ ...stockHolding(), ...change }] })).toBe(
      false,
    );
  for (const change of [
    { feed: "sip" },
    { source: "other" },
    { units_safe: false },
    { retained_until: "2026-11-10T15:00:09Z" },
    { authority: null },
    { other: true },
    { event_at: "2026-11-10T15:00:02Z" },
  ]) {
    const h = stockHolding();
    Object.assign(h.stock_mark!, change);
    expect(isPortfolio({ ...mixedPortfolio(), holdings: [h] })).toBe(false);
  }
});
it("GETs through shared client with cancellation/no-store and rejects malformed bodies", async () => {
  const body = mixedPortfolio();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(body)))
    .mockResolvedValueOnce(new Response("{}"));
  vi.stubGlobal("fetch", fetch);
  const signal = new AbortController().signal;
  expect(await fetchPortfolio("1", signal)).toEqual(body);
  expect(fetch.mock.calls[0][0]).toBe("/api/v2/portfolios/1");
  expect(fetch.mock.calls[0][1]).toMatchObject({ signal, cache: "no-store" });
  await expect(fetchPortfolio("1")).rejects.toThrow("Unexpected portfolio response");
});
it("rejects a source timestamp after valuation and prices attached to unavailable authority", () => {
  const future = mixedPortfolio();
  future.valued_at = "2026-11-10T14:59:59Z";
  expect(isPortfolio(future)).toBe(false);
  const p = mixedPortfolio();
  p.holdings[0].stock_mark = {
    mark_mode: "unavailable",
    valuation_reason: "action_unavailable",
    source: null,
    feed: null,
    event_at: null,
    collected_at: null,
    historical_admission_until: null,
    retained_until: null,
    valid_until: null,
    authority: null,
    units_safe: false,
  };
  expect(isPortfolio(p)).toBe(false);
});
