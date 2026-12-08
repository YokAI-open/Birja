import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import App from "@/App";
import type { BondTradeContext } from "@/api/bonds";

const issueKey = "northern-trust-note-2030-11-19-4150";
const ticket = (portfolioId: string) => "/portfolios/" + portfolioId + "/trade/bonds/" + issueKey;
const apiPath = (portfolioId: string) =>
  "/api/v2/portfolios/" + portfolioId + "/bonds/" + issueKey + "/trade";
const asOf = "2026-12-07T16:00:00Z";
const deadline = "2026-12-07T16:00:45Z";
const source = {
  price_kind: "modeled",
  model_version: "corporate_hqm_spot_v1",
  source_id: "treasury_hqm_eom",
  observed_on: "2026-11-30",
  valuation_date: "2026-12-07",
  clean_per_100: "95.69712148",
} as const;
const bond = {
  issue_key: issueKey,
  issuer: "Northern Trust Corporation",
  category: "corporate",
  coupon_percent: "4.150",
  maturity_date: "2030-11-19",
  next_coupon_date: "2027-05-19",
  minimum_face: "2000",
  face_increment: "1000",
  price: source,
  state: "open",
  market_session: "open",
  next_open_at: null,
  as_of: asOf,
  valid_until: deadline,
} as const;

function context(portfolioId: string): BondTradeContext {
  return {
    portfolio_id: portfolioId,
    bond,
    cash: "10000.00",
    held_face: "0",
    valid_until: deadline,
  };
}

function execution(portfolioId: string, side: "buy" | "sell") {
  return {
    portfolio_id: portfolioId,
    issue_key: issueKey,
    issuer: bond.issuer,
    side,
    face: "2000",
    clean_amount: "1913.94",
    accrued_interest: "3.92",
    total: "1917.86",
    cash_before: side === "buy" ? "10000.00" : "8082.14",
    cash_delta: side === "buy" ? "-1917.86" : "1917.86",
    cash_after: side === "buy" ? "8082.14" : "10000.00",
    face_before: side === "buy" ? "0" : "2000",
    face_after: side === "buy" ? "2000" : "0",
    price: { ...source, dirty_per_100: "95.89307370", accrued_per_100: "0.19595222" },
  };
}

function preview(portfolioId: string, side: "buy" | "sell") {
  return {
    ...execution(portfolioId, side),
    preview_token: "123." + "a".repeat(64),
    valid_until: deadline,
  };
}

const clients: QueryClient[] = [];
function setup(
  order: (path: string, body: Record<string, unknown> | null) => Promise<Response> | Response,
  readContext: (id: string) => BondTradeContext = context,
  route = ticket("2"),
) {
  document.cookie = "bj_csrf=test; path=/";
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/v2/me") return Response.json({ email: "owner@example.test" });
    if (path === "/api/v2/portfolios")
      return Response.json([
        { id: "1", name: "First strategy" },
        { id: "2", name: "Income strategy" },
      ]);
    for (const id of ["1", "2"]) {
      if (path === apiPath(id)) return Response.json(readContext(id));
      if (path.startsWith(apiPath(id) + "/")) {
        const body =
          init?.body == null ? null : (JSON.parse(String(init.body)) as Record<string, unknown>);
        return order(path, body);
      }
    }
    return Response.json({}, { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { user: userEvent.setup(), fetchMock };
}

afterEach(() => {
  cleanup();
  clients.splice(0).forEach((client) => client.clear());
  document.cookie = "bj_csrf=; max-age=0; path=/";
  vi.unstubAllGlobals();
});

async function requestPreview(user: ReturnType<typeof userEvent.setup>) {
  const face = await screen.findByRole("textbox", { name: "Face value" });
  await user.clear(face);
  await user.type(face, "2000");
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
}

it.each(["buy", "sell"] as const)(
  "shows exact %s amounts and one result in the selected portfolio",
  async (side) => {
    const { user, fetchMock } = setup(
      (path, body) => {
        expect(body?.side).toBe(side);
        expect(body?.face).toBe("2000");
        if (path.endsWith("/preview")) return Response.json(preview("2", side));
        return Response.json(
          {
            ...execution("2", side),
            trade_id: "8",
            idempotency_key: body!.idempotency_key,
            executed_at: asOf,
          },
          { status: 201 },
        );
      },
      side === "sell" ? (id) => ({ ...context(id), cash: "8082.14", held_face: "2000" }) : context,
    );
    expect(
      await screen.findByRole("heading", { name: "Trade Northern Trust Corporation" }),
    ).toBeVisible();
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(screen.getByRole("combobox")).toHaveValue("2");
    if (side === "sell") await user.click(screen.getByRole("radio", { name: "Sell" }));
    await requestPreview(user);
    const result = await screen.findByRole("button", {
      name: side === "buy" ? "Confirm buy" : "Confirm sell",
    });
    const breakdown = screen.getByRole("region", { name: "Trade preview" });
    expect(within(breakdown).getByText("$1,913.94")).toBeVisible();
    expect(within(breakdown).getByText("$3.92")).toBeVisible();
    expect(within(breakdown).getByText(side === "buy" ? "−$1,917.86" : "+$1,917.86")).toBeVisible();
    expect(screen.getByText(/Treasury HQM/)).toBeVisible();
    await user.click(result);
    expect(
      await screen.findByRole("heading", { name: side === "buy" ? "Bought" : "Sold" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Portfolio" })).toHaveAttribute(
      "href",
      "/portfolios/2",
    );
    expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/confirm"))).toHaveLength(1);
  },
);

it("requires a new review after price changes and checks rather than resubmitting a lost response", async () => {
  let confirmations = 0;
  let originalKey: unknown;
  const { user } = setup((path, body) => {
    if (path.endsWith("/preview")) return Response.json(preview("2", "buy"));
    if (path.endsWith("/confirm")) {
      if (confirmations++ === 0)
        return Response.json(
          { detail: { code: "preview_changed", outcome: "not_filled" } },
          { status: 409 },
        );
      originalKey = body!.idempotency_key;
      return Promise.reject(new TypeError("disconnected"));
    }
    expect(path).toBe(apiPath("2") + "/receipts/" + originalKey);
    return Response.json({
      ...execution("2", "buy"),
      trade_id: "8",
      idempotency_key: originalKey,
      executed_at: asOf,
    });
  });
  await requestPreview(user);
  await user.click(await screen.findByRole("button", { name: "Confirm buy" }));
  expect(await screen.findByText(/Price changed/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Confirm buy" })).not.toBeInTheDocument();
  expect(confirmations).toBe(1);
  await user.click(screen.getByRole("button", { name: "Preview trade" }));
  await user.click(await screen.findByRole("button", { name: "Confirm buy" }));
  await user.click(await screen.findByRole("button", { name: "Check trade" }));
  expect(await screen.findByRole("heading", { name: "Bought" })).toBeVisible();
  expect(confirmations).toBe(2);
});

it("leaves recovery when retrying the original order returns a definitive maturity refusal", async () => {
  let original: Record<string, unknown> | null = null;
  let confirmations = 0;
  const { user } = setup((path, body) => {
    if (path.endsWith("/preview")) return Response.json(preview("2", "buy"));
    if (path.endsWith("/confirm")) {
      if (confirmations++ === 0) {
        original = body;
        return Promise.reject(new TypeError("disconnected"));
      }
      expect(body).toEqual(original);
      return Response.json(
        { detail: { code: "terms_matured", outcome: "not_filled" } },
        { status: 409 },
      );
    }
    expect(path).toBe(apiPath("2") + "/receipts/" + original?.idempotency_key);
    return Response.json({ detail: { code: "receipt_not_found" } }, { status: 404 });
  });
  await requestPreview(user);
  await user.click(await screen.findByRole("button", { name: "Confirm buy" }));
  await user.click(await screen.findByRole("button", { name: "Check trade" }));
  await user.click(await screen.findByRole("button", { name: "Retry original trade" }));
  expect(await screen.findByText("This bond has matured.")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Trade result" })).not.toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Face value" })).toHaveValue("2000");
  expect(confirmations).toBe(2);
});

it("shows a verified closed price and preserves the issue when switching portfolio", async () => {
  const { user, fetchMock } = setup(
    () => {
      throw new Error("closed market must not send an order");
    },
    (id) => ({
      ...context(id),
      valid_until: null,
      bond: { ...bond, state: "market_closed", market_session: "market_closed", valid_until: null },
    }),
  );
  expect(await screen.findByText("Market closed.")).toBeVisible();
  expect(screen.getByText(/Treasury HQM/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Preview trade" })).not.toBeInTheDocument();
  await user.selectOptions(screen.getByRole("combobox"), "1");
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([path]) => path === apiPath("1"))).toBe(true),
  );
  expect(await screen.findByText("Market closed.")).toBeVisible();
});

it("places invalid remaining face next to the bound input", async () => {
  const { user } = setup(() =>
    Response.json({ detail: { code: "invalid_remaining_face" } }, { status: 422 }),
  );
  await requestPreview(user);
  expect(await screen.findByRole("alert")).toHaveTextContent(/valid lot/i);
  const field = screen.getByRole("textbox", { name: "Face value" });
  expect(field).toHaveAttribute("aria-invalid", "true");
  expect(field).toHaveAccessibleDescription(/valid lot/i);
  expect(screen.queryByRole("button", { name: "Confirm buy" })).not.toBeInTheDocument();
});
