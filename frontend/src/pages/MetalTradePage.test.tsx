import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "@/App";
import type { MetalTradeContext } from "@/api/metals";
import { renderWithClient } from "@/test/render";

const asOf = "2026-12-10T00:20:00Z";
const deadline = "2026-12-10T00:20:45Z";
const mark = {
  quote_id: "8",
  price: "3832.46500000",
  price_date: "2026-12-09",
  observed_at: "2026-12-09T00:00:00Z",
  published_at: "2026-12-10T00:15:00Z",
  source: "worldspotrate",
  mode: "daily_reference",
  basis: "utc_daily_composite_close",
} as const;
const context = (id: string, side: "buy" | "sell" = "buy"): MetalTradeContext => ({
  portfolio_id: id,
  metal: { symbol: "XAU", name: "Gold", state: "ready", as_of: asOf, valid_until: deadline, mark },
  cash: side === "buy" ? "10000.00" : "9996.17",
  held_quantity: side === "buy" ? "0.000" : "0.001",
});
const apiPath = (id: string) => `/api/v2/portfolios/${id}/metals/XAU/trade`;
const ticket = (id: string) => `/portfolios/${id}/trade/metals/XAU`;

function setup(
  order: (path: string, body: Record<string, unknown> | null) => Promise<Response> | Response,
  read: (id: string) => MetalTradeContext = context,
) {
  document.cookie = "bj_csrf=test; path=/";
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/v2/me") return Response.json({ email: "owner@example.test" });
    if (path === "/api/v2/portfolios")
      return Response.json([
        { id: "1", name: "First strategy" },
        { id: "2", name: "Metal strategy" },
      ]);
    for (const id of ["1", "2"]) {
      if (path === apiPath(id)) return Response.json(read(id));
      if (path.startsWith(apiPath(id) + "/"))
        return order(
          path,
          init?.body == null ? null : (JSON.parse(String(init.body)) as Record<string, unknown>),
        );
    }
    return Response.json({}, { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { ...renderWithClient(<App />, { route: ticket("2") }), fetchMock };
}

afterEach(() => {
  cleanup();
  document.cookie = "bj_csrf=; max-age=0; path=/";
  vi.unstubAllGlobals();
});

it.each(["buy", "sell"] as const)(
  "shows the exact %s review and original receipt on the owned route",
  async (side) => {
    const isBuy = side === "buy";
    const execution = {
      portfolio_id: "2",
      symbol: "XAU",
      name: "Gold",
      side,
      quantity: "0.001",
      mark,
      cash_before: isBuy ? "10000.00" : "9996.17",
      cash_after: isBuy ? "9996.17" : "10000.00",
      cash_delta: isBuy ? "-3.83" : "3.83",
      quantity_before: isBuy ? "0.000" : "0.001",
      quantity_after: isBuy ? "0.001" : "0.000",
    };
    const { user, fetchMock } = setup(
      (path, body) => {
        expect(body?.side).toBe(side);
        expect(body?.quantity).toBe("0.001");
        if (path.endsWith("/preview"))
          return Response.json({
            ...execution,
            preview_token: "123." + "a".repeat(64),
            as_of: asOf,
            valid_until: deadline,
          });
        return Response.json(
          {
            ...execution,
            trade_id: "9",
            idempotency_key: body?.idempotency_key,
            executed_at: asOf,
          },
          { status: 201 },
        );
      },
      (id) => context(id, side),
    );
    expect(await screen.findByRole("heading", { name: "Trade Gold" })).toBeVisible();
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(screen.getByRole("combobox")).toHaveValue("2");
    if (!isBuy) await user.click(await screen.findByRole("radio", { name: "Sell" }));
    const input = await screen.findByRole("textbox", { name: "Quantity in troy ounces" });
    await user.type(input, "0.001{Enter}");
    const action = await screen.findByRole("button", {
      name: isBuy ? "Confirm buy" : "Confirm sell",
    });
    expect(screen.queryByRole("button", { name: "Preview trade" })).toBeNull();
    const review = screen.getByRole("region", { name: "Trade preview" });
    expect(within(review).getByText(isBuy ? "−$3.83" : "+$3.83")).toBeVisible();
    expect(screen.getByRole("link", { name: "WorldSpotRate" })).toBeVisible();
    action.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { name: isBuy ? "Bought" : "Sold" })).toBeVisible();
    const result = screen.getByRole("region", { name: "Trade result" });
    expect(within(result).getByText("Quantity").nextElementSibling).toHaveTextContent("0.001 oz t");
    expect(within(result).getByText("Quantity owned").nextElementSibling).toHaveTextContent(
      isBuy ? "0.001 oz t" : "0.000 oz t",
    );
    expect(within(result).getByText("$3,832.465")).toBeVisible();
    expect(within(result).getByText("Dec 9, 2026 (UTC)")).toBeVisible();
    expect(within(result).getByRole("link", { name: "CC BY 4.0" })).toBeVisible();
    expect(within(result).getByText(isBuy ? "$9,996.17" : "$10,000.00")).toBeVisible();
    expect(within(result).getByRole("link", { name: "Portfolio" })).toHaveAttribute(
      "href",
      "/portfolios/2",
    );
    expect(within(result).getByRole("button", { name: "Trade again" })).toBeVisible();
    expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/confirm"))).toHaveLength(1);
  },
);

it("switches portfolio on the same metal and keeps a blocked dated mark with no eligible action", async () => {
  const { user, fetchMock } = setup(
    () => {
      throw new Error("An unavailable metal cannot be submitted");
    },
    (id) => ({
      ...context(id),
      metal: { ...context(id).metal, state: "price_expired", valid_until: null },
    }),
  );
  const input = await screen.findByRole("textbox", { name: "Quantity in troy ounces" });
  expect(screen.getByText("Daily price expired.")).toBeVisible();
  expect(screen.getByText("$3,832.465")).toBeVisible();
  await user.type(input, "0.0001");
  expect(input).toHaveAccessibleDescription(
    "Enter a positive amount in increments of 0.001 troy ounce.",
  );
  expect(screen.queryByRole("button", { name: "Preview trade" })).toBeNull();
  await user.selectOptions(screen.getByRole("combobox"), "1");
  expect(await screen.findByRole("textbox", { name: "Quantity in troy ounces" })).toHaveValue("");
  expect(screen.getByRole("combobox")).toHaveValue("1");
  expect(fetchMock.mock.calls.some(([path]) => path === apiPath("1"))).toBe(true);
});
