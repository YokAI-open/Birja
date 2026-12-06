import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import * as bonds from "@/api/bonds";
import { ApiError } from "@/api/client";
import { portfolioTargetFixture } from "@/test/portfolioTargetFixture";
import { useBondTrade } from "./useBondTrade";

vi.mock("@/api/bonds", async (importOriginal) => ({
  ...(await importOriginal<typeof bonds>()),
  fetchBondTradeContext: vi.fn(),
  previewBondOrder: vi.fn(),
  confirmBondOrder: vi.fn(),
  fetchBondReceipt: vi.fn(),
}));

const asOf = "2026-12-07T16:00:00Z";
const deadline = "2026-12-07T17:00:00Z";
const issueKey = "treasury-note";
const mark = {
  price_kind: "modeled",
  model_version: "treasury_cmt_ytm_v1",
  source_id: "treasury_cmt",
  observed_on: "2026-12-03",
  valuation_date: "2026-12-07",
  clean_per_100: "99.96",
} as const;
const bond = {
  issue_key: issueKey,
  issuer: "U.S. Treasury",
  category: "treasury",
  coupon_percent: "4.875",
  maturity_date: "2029-10-15",
  next_coupon_date: "2027-04-15",
  minimum_face: "100",
  face_increment: "100",
  as_of: asOf,
  state: "open",
  market_session: "open",
  next_open_at: null,
  price: mark,
} as const;
const details = {
  portfolio_id: "1",
  issue_key: issueKey,
  issuer: bond.issuer,
  side: "buy" as const,
  face: "100",
  clean_amount: "99.96",
  accrued_interest: "0.66",
  total: "100.62",
  cash_before: "10000.00",
  cash_delta: "-100.62",
  cash_after: "9899.38",
  face_before: "0",
  face_after: "100",
  price: { ...mark, dirty_per_100: "100.62", accrued_per_100: "0.66" },
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(bonds.fetchBondTradeContext).mockImplementation(async (portfolioId) => ({
    portfolio_id: portfolioId,
    cash: "10000.00",
    held_face: "0",
    bond,
    valid_until: deadline,
  }));
  vi.mocked(bonds.previewBondOrder).mockResolvedValue({
    ...details,
    preview_token: "123." + "a".repeat(64),
    valid_until: deadline,
  });
});

function setup() {
  const client = new QueryClient();
  client.setQueryData(["me"], { email: "first@example.test" });
  const targets = {
    "1": portfolioTargetFixture(client, "first@example.test", "1"),
    "2": portfolioTargetFixture(client, "first@example.test", "2"),
  };
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const view = renderHook(({ id }) => useBondTrade(targets[id], issueKey), {
    initialProps: { id: "1" as keyof typeof targets },
    wrapper,
  });
  return { ...view, client };
}

async function prepare(result: ReturnType<typeof setup>["result"]) {
  await waitFor(() => expect(result.current.context).toBeDefined());
  act(() => result.current.setFace("100"));
  await act(async () => result.current.preview());
  expect(result.current.quote?.cash_delta).toBe("-100.62");
}

it("invalidates a preview on an edit and never confirms the previous side", async () => {
  const { result } = setup();
  await prepare(result);
  act(() => result.current.setSide("sell"));
  expect(result.current.quote).toBeNull();
  expect(result.current.canConfirm).toBe(false);
  await act(async () => result.current.confirm());
  expect(bonds.confirmBondOrder).not.toHaveBeenCalled();
});

it("requires a fresh explicit confirmation after the server changes the order", async () => {
  const { result } = setup();
  await prepare(result);
  vi.mocked(bonds.confirmBondOrder).mockRejectedValueOnce(
    new ApiError(409, "preview_changed", "Changed", null),
  );
  await act(async () => result.current.confirm());
  expect(result.current.quote).toBeNull();
  expect(result.current.previousCashDelta).toBe("-100.62");
  await act(async () => result.current.preview());
  expect(result.current.canConfirm).toBe(true);
  expect(bonds.confirmBondOrder).toHaveBeenCalledTimes(1);
});

it("recovers only the original active portfolio after a lost response and target change", async () => {
  const { result, rerender, client } = setup();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await prepare(result);
  let reject!: (error: Error) => void;
  vi.mocked(bonds.confirmBondOrder).mockReturnValueOnce(
    new Promise((_, refuse) => { reject = refuse; }),
  );
  act(() => { void result.current.confirm(); });
  await waitFor(() => expect(bonds.confirmBondOrder).toHaveBeenCalledTimes(1));
  const attempt = vi.mocked(bonds.confirmBondOrder).mock.calls[0]![2];
  rerender({ id: "2" });
  await act(async () => reject(new TypeError("disconnected")));
  expect(result.current.attempt).toBeNull();
  await act(async () => result.current.checkResult());
  expect(bonds.fetchBondReceipt).not.toHaveBeenCalled();
  rerender({ id: "1" });
  expect(result.current.phase).toBe("unknown");
  vi.mocked(bonds.fetchBondReceipt).mockResolvedValueOnce({
    ...details,
    trade_id: "8",
    idempotency_key: attempt.idempotency_key,
    executed_at: asOf,
  });
  await act(async () => result.current.checkResult());
  expect(bonds.fetchBondReceipt).toHaveBeenCalledWith(
    "1", issueKey, attempt.idempotency_key, expect.any(Function),
  );
  expect(result.current.receipt?.trade_id).toBe("8");
  expect(invalidate).toHaveBeenCalledWith({
    queryKey: ["portfolio", "first@example.test", "1"],
  });
  expect(bonds.confirmBondOrder).toHaveBeenCalledTimes(1);
});
