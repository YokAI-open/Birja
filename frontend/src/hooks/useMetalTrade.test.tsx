import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import * as metals from "@/api/metals";
import { ApiError } from "@/api/client";
import { portfolioTargetFixture } from "@/test/portfolioTargetFixture";
import { useMetalTrade } from "./useMetalTrade";

vi.mock("@/api/metals", async (importOriginal) => ({
  ...(await importOriginal<typeof metals>()),
  fetchMetalTradeContext: vi.fn(),
  previewMetalOrder: vi.fn(),
  confirmMetalOrder: vi.fn(),
  fetchMetalReceipt: vi.fn(),
}));

const asOf = "2026-12-10T00:30:00Z";
const deadline = "2026-12-11T04:00:00Z";
const symbol = "XAU";
const mark = {
  quote_id: "8",
  price: "3832.465",
  price_date: "2026-12-09",
  observed_at: "2026-12-09T00:00:00Z",
  published_at: "2026-12-10T00:15:00Z",
  source: "worldspotrate",
  mode: "daily_reference",
  basis: "utc_daily_composite_close",
} as const;
const metal = {
  symbol,
  name: "Gold",
  as_of: asOf,
  state: "ready",
  mark,
  valid_until: deadline,
} as const;
const details = {
  portfolio_id: "1",
  symbol,
  name: "Gold",
  side: "buy" as const,
  quantity: "0.001",
  cash_before: "10000.00",
  cash_delta: "-3.83",
  cash_after: "9996.17",
  quantity_before: "0.000",
  quantity_after: "0.001",
  mark,
} as const;
const preview = {
  ...details,
  preview_token: "123." + "a".repeat(64),
  as_of: asOf,
  valid_until: deadline,
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(metals.fetchMetalTradeContext).mockImplementation(async (portfolioId) => ({
    portfolio_id: portfolioId,
    cash: "10000.00",
    held_quantity: "0.000",
    metal,
  }));
  vi.mocked(metals.previewMetalOrder).mockResolvedValue(preview);
});

function setup() {
  const client = new QueryClient();
  client.setQueryData(["me"], { email: "first@example.test" });
  const targets = {
    "1": portfolioTargetFixture(client, "1")!,
    "2": portfolioTargetFixture(client, "2")!,
  };
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const view = renderHook(({ id }) => useMetalTrade(targets[id], symbol), {
    initialProps: { id: "1" as keyof typeof targets },
    wrapper,
  });
  return { ...view, client };
}

async function prepare(result: ReturnType<typeof setup>["result"]) {
  await waitFor(() => expect(result.current.context).toBeDefined());
  act(() => result.current.setQuantity("0.001"));
  await act(async () => result.current.preview());
  await waitFor(() => expect(result.current.quote?.cash_delta).toBe("-3.83"));
}

it("invalidates a preview on an edit and never confirms the previous side", async () => {
  const { result } = setup();
  await prepare(result);
  act(() => result.current.setSide("sell"));
  await waitFor(() => expect(result.current.quote).toBeNull());
  expect(result.current.canConfirm).toBe(false);
  await act(async () => result.current.confirm());
  expect(metals.confirmMetalOrder).not.toHaveBeenCalled();
});

it("requires a fresh explicit confirmation after the server changes the order", async () => {
  const { result } = setup();
  await prepare(result);
  vi.mocked(metals.confirmMetalOrder).mockRejectedValueOnce(
    new ApiError(409, "preview_changed", "Changed", null, {
      code: "preview_changed",
      outcome: "not_filled",
    }),
  );
  const newMark = { ...mark, quote_id: "9", price: "3850" };
  vi.mocked(metals.fetchMetalTradeContext).mockResolvedValue({
    portfolio_id: "1",
    cash: "10000.00",
    held_quantity: "0.000",
    metal: { ...metal, mark: newMark },
  });
  vi.mocked(metals.previewMetalOrder).mockResolvedValueOnce({
    ...preview,
    mark: newMark,
    cash_delta: "-3.85",
    cash_after: "9996.15",
  });
  await act(async () => result.current.confirm());
  await waitFor(() => expect(result.current.quote?.cash_delta).toBe("-3.85"));
  expect(result.current.previousCashDelta).toBe("-3.83");
  expect(result.current.canConfirm).toBe(true);
  expect(metals.confirmMetalOrder).toHaveBeenCalledTimes(1);
});

it("recovers only the original active portfolio after a lost response and target change", async () => {
  const { result, rerender, client } = setup();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await prepare(result);
  let reject!: (error: Error) => void;
  vi.mocked(metals.confirmMetalOrder).mockReturnValueOnce(
    new Promise((_, refuse) => {
      reject = refuse;
    }),
  );
  act(() => {
    void result.current.confirm();
  });
  await waitFor(() => expect(metals.confirmMetalOrder).toHaveBeenCalledTimes(1));
  const attempt = vi.mocked(metals.confirmMetalOrder).mock.calls[0]![2];
  rerender({ id: "2" });
  await act(async () => reject(new TypeError("disconnected")));
  expect(result.current.attempt).toBeNull();
  await act(async () => result.current.checkResult());
  expect(metals.fetchMetalReceipt).not.toHaveBeenCalled();
  rerender({ id: "1" });
  expect(result.current.phase).toBe("unknown");
  vi.mocked(metals.fetchMetalReceipt).mockResolvedValueOnce({
    ...details,
    trade_id: "8",
    idempotency_key: attempt.idempotency_key,
    executed_at: asOf,
  });
  await act(async () => result.current.checkResult());
  expect(metals.fetchMetalReceipt).toHaveBeenCalledWith("1", symbol, attempt, expect.any(Function));
  await waitFor(() => expect(result.current.receipt?.trade_id).toBe("8"));
  expect(invalidate).toHaveBeenCalledWith({
    queryKey: ["portfolio", "first@example.test", "1"],
  });
  expect(metals.confirmMetalOrder).toHaveBeenCalledTimes(1);
});

it("aborts an in-flight preview after editing without adopting its late response", async () => {
  const { result } = setup();
  await waitFor(() => expect(result.current.context).toBeDefined());
  let finish!: (quote: metals.MetalPreview) => void;
  vi.mocked(metals.previewMetalOrder).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  act(() => result.current.setQuantity("0.001"));
  act(() => {
    void result.current.preview();
  });
  await waitFor(() => expect(metals.previewMetalOrder).toHaveBeenCalledTimes(1));
  const signal = vi.mocked(metals.previewMetalOrder).mock.calls[0]![3];
  act(() => result.current.setQuantity("0.002"));
  expect(signal.aborted).toBe(true);
  await act(async () => finish({ ...preview, preview_token: "unused" }));
  await waitFor(() => expect(result.current.quantity).toBe("0.002"));
  expect(result.current.quote).toBeNull();
});

it("checks for a receipt before any user-directed retry of the same key and payload", async () => {
  const { result } = setup();
  await prepare(result);
  vi.mocked(metals.confirmMetalOrder).mockRejectedValueOnce(new TypeError("disconnected"));
  await act(async () => result.current.confirm());
  await waitFor(() => expect(result.current.phase).toBe("unknown"));
  const attempt = vi.mocked(metals.confirmMetalOrder).mock.calls[0]![2];
  await act(async () => result.current.retryOriginal());
  expect(metals.confirmMetalOrder).toHaveBeenCalledTimes(1);

  vi.mocked(metals.fetchMetalReceipt).mockRejectedValueOnce(
    new ApiError(404, "receipt_not_found", "Missing", null),
  );
  await act(async () => result.current.checkResult());
  await waitFor(() => expect(result.current.error).toBe("receipt_not_found"));
  expect(metals.confirmMetalOrder).toHaveBeenCalledTimes(1);
  vi.mocked(metals.confirmMetalOrder).mockResolvedValueOnce({
    ...details,
    trade_id: "8",
    idempotency_key: attempt.idempotency_key,
    executed_at: asOf,
  });
  await act(async () => result.current.retryOriginal());
  await waitFor(() => expect(result.current.receipt?.trade_id).toBe("8"));
  expect(vi.mocked(metals.confirmMetalOrder).mock.calls[1]![2]).toBe(attempt);
});
