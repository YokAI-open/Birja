import { afterEach, expect, it, vi } from "vitest";
import {
  fetchMetalMarket,
  fetchMetals,
  formatMetalDate,
  formatMetalPrice,
  validMetalQuantity,
} from "./metals";

const mark = {
  quote_id: "8",
  price: "3832.4650000000",
  price_date: "2026-12-09",
  observed_at: "2026-12-09T00:00:00Z",
  published_at: "2026-12-10T00:15:00Z",
  source: "worldspotrate",
  mode: "daily_reference",
  basis: "utc_daily_composite_close",
};
const market = {
  symbol: "XAU",
  name: "Gold",
  state: "publication_pending",
  mark,
  as_of: "2026-12-11T00:10:00Z",
  valid_until: "2026-12-11T04:00:00Z",
};
const response = (value: unknown) => Promise.resolve(new Response(JSON.stringify(value)));
afterEach(() => vi.unstubAllGlobals());

it("validates roster order and keeps equivalent trailing precision exact", async () => {
  const rows = [
    market,
    { ...market, symbol: "XAG", name: "Silver" },
    { ...market, symbol: "XPT", name: "Platinum" },
  ];
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(() => response({ items: rows })),
  );
  expect(await fetchMetals()).toEqual(rows);
  expect(formatMetalPrice(mark.price)).toBe("$3,832.465");
});

it.each(["Pacific/Honolulu", "Pacific/Kiritimati"])(
  "keeps the original UTC day in %s",
  (timeZone) => {
    // The formatter binds UTC; compare an instant that falls on different days in these zones.
    const local = new Intl.DateTimeFormat("en-US", { timeZone, day: "numeric" });
    expect(local.format(new Date("2026-12-09T00:00:00Z"))).toBe(
      timeZone === "Pacific/Honolulu" ? "8" : "9",
    );
    expect(formatMetalDate("2026-12-09")).toBe("Dec 9, 2026 (UTC)");
  },
);

it.each([
  { symbol: "XPT", name: "Platinum" },
  { valid_until: "2026-12-11T00:10:00Z" },
  { state: "review_unavailable" },
  { mark: null },
  { mark: { ...mark, price: "3832.465000001" } },
  { mark: { ...mark, observed_at: "2026-12-08T00:00:00Z" } },
])("rejects mismatched and impossible market responses %#", async (patch) => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(() => response({ ...market, ...patch })),
  );
  await expect(fetchMetalMarket("XAU")).rejects.toThrow("Unexpected metal response");
});

it("accepts positive exact thousandths and equivalent trailing zeroes", () => {
  for (const value of ["0.001", "12.30000", "1"]) expect(validMetalQuantity(value)).toBe(true);
  for (const value of ["0", "0.0001", "1e-3", "-1", "01.0", "1000000000000"])
    expect(validMetalQuantity(value)).toBe(false);
});
