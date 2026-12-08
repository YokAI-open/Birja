import { afterEach, expect, it, vi } from "vitest";
import { confirmBondOrder, fetchBondIssue, fetchBonds, validBondFace } from "./bonds";

const market = {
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

const response = (value: unknown, status = 200) =>
  new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "bj_csrf=; max-age=0; path=/";
});

it("decodes signed-in discovery without converting any modeled price to a number", async () => {
  const fetchMock = vi.fn().mockResolvedValue(response({ items: [market] }));
  vi.stubGlobal("fetch", fetchMock);
  expect(await fetchBonds(" U.S. Treasury ")).toEqual([market]);
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v2/bonds?q=U.S.+Treasury",
    expect.objectContaining({ cache: "no-store" }),
  );
});

it.each([
  { issue_key: "another-note" },
  { price: { ...market.price, clean_per_100: 99.96 } },
  { price: { ...market.price, observed_on: "2026-02-31" } },
  { price: { ...market.price, model_version: "corporate_hqm_spot_v1" } },
  { market_session: "market_closed" },
  { valid_until: null },
  { valid_until: "2026-12-07T15:00:00Z" },
  { state: "market_closed", market_session: "market_closed" },
])("rejects malformed or mismatched bond details %#", async (changes) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({ ...market, ...changes })));
  await expect(fetchBondIssue("treasury-note")).rejects.toThrow("Unexpected bond response");
});

it("uses the immutable original path, key and body and rejects a different receipt", async () => {
  document.cookie = "bj_csrf=test; path=/";
  const request = {
    side: "buy" as const,
    face: "100",
    preview_token: "123." + "a".repeat(64),
    idempotency_key: "bace4800-ac89-4aba-8a36-8a9b91d60cb3",
  };
  const fetchMock = vi.fn().mockResolvedValue(
    response(
      {
        ...request,
        portfolio_id: "2",
        issue_key: market.issue_key,
        issuer: market.issuer,
        clean_amount: "99.96",
        accrued_interest: "0.66",
        total: "100.62",
        cash_before: "10000.00",
        cash_delta: "-100.62",
        cash_after: "9899.38",
        face_before: "0",
        face_after: "100",
        price: { ...market.price, dirty_per_100: "100.62", accrued_per_100: "0.66020630" },
        trade_id: "8",
        executed_at: market.as_of,
      },
      201,
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  await expect(confirmBondOrder("1", market.issue_key, request, () => true)).rejects.toThrow(
    "Unexpected bond response",
  );
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v2/portfolios/1/bonds/treasury-note/trade/confirm",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify(request),
      cache: "no-store",
      headers: expect.any(Headers),
    }),
  );
  expect(fetchMock.mock.calls[0]?.[1].headers.get("X-CSRF-Token")).toBe("test");
});

it("accepts only positive whole-USD face within the server limit", () => {
  for (const value of ["100", "100.0", "999999999999"]) expect(validBondFace(value)).toBe(true);
  for (const value of ["0", "100.1", "1e2", "1000000000000", "0100"])
    expect(validBondFace(value)).toBe(false);
});
