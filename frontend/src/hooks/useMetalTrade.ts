import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import {
  confirmMetalOrder,
  fetchMetalReceipt,
  fetchMetalTradeContext,
  metalConfirmationRefusal,
  metalDeadline,
  metalDecimal,
  previewMetalOrder,
  validMetalQuantity,
  type MetalAttempt,
  type MetalOrder,
  type MetalPreview,
  type MetalReceipt,
  type MetalSymbol,
  type MetalTradeContext,
} from "@/api/metals";
import { eventHistorySession } from "./useEventHistory";
import { useNow } from "./useNow";
import type { PortfolioTarget } from "./usePortfolioTarget";
import { financialScope, revokePortfolioTarget } from "./useQuote";

type TimedPreview = MetalPreview & { deadline: number };
type TimedContext = MetalTradeContext & { deadline: number | null };
type TradeState = {
  phase: "draft" | "loading_preview" | "preview" | "submitting" | "unknown" | "filled";
  side: MetalOrder["side"];
  quantity: string;
  quote: TimedPreview | null;
  attempt: MetalAttempt | null;
  receipt: MetalReceipt | null;
  previousCashDelta: string | null;
  error: string | null;
};

const draft = (): TradeState => ({
  phase: "draft",
  side: "buy",
  quantity: "",
  quote: null,
  attempt: null,
  receipt: null,
  previousCashDelta: null,
  error: null,
});

function executable(context: TimedContext | undefined) {
  return context?.deadline != null && performance.now() < context.deadline;
}

function matchingQuote(quote: TimedPreview, context: TimedContext | undefined) {
  const mark = context?.metal.mark;
  if (!context || !mark || !executable(context)) return false;
  return (
    performance.now() < quote.deadline &&
    mark.quote_id === quote.mark.quote_id &&
    metalDecimal(mark.price) === metalDecimal(quote.mark.price) &&
    quote.cash_before === context.cash &&
    quote.quantity_before === context.held_quantity
  );
}

const locked = (phase: TradeState["phase"]) =>
  phase === "submitting" || phase === "unknown" || phase === "filled";

const initialized = new WeakSet<QueryClient>();

function clearOldScopes(client: QueryClient) {
  if (initialized.has(client)) return;
  initialized.add(client);
  let owner = eventHistorySession(client).email;
  client.getQueryCache().subscribe(() => {
    const next = eventHistorySession(client).email;
    if (owner === next) return;
    const previous = owner;
    owner = next;
    if (previous !== null) {
      for (const prefix of ["metalTradeState", "metalTradeContext", "metals"]) {
        client.removeQueries({ queryKey: [prefix, previous] });
      }
    }
  });
}

export function useMetalTrade(target: PortfolioTarget, symbol: MetalSymbol) {
  useNow(1000);
  const client = useQueryClient();
  clearOldScopes(client);
  const scope = useMemo(() => financialScope(client, target), [client, target]);
  const { owner, portfolioId } = target;
  const key = useMemo(
    () => ["metalTradeState", owner, portfolioId, scope.epoch, symbol],
    [owner, portfolioId, scope.epoch, symbol],
  );
  const contextKey = ["metalTradeContext", owner, portfolioId, scope.epoch, symbol];
  const stateQuery = useQuery({
    queryKey: key,
    queryFn: draft,
    initialData: draft,
    enabled: false,
    gcTime: Infinity,
  });
  const activeView = useRef<readonly unknown[] | null>(null);
  const activePreview = useRef<AbortController | null>(null);
  useLayoutEffect(() => {
    activeView.current = key;
    return () => {
      activeView.current = null;
      activePreview.current?.abort();
      const saved = client.getQueryData<TradeState>(key);
      if (saved && !locked(saved.phase)) client.setQueryData(key, draft());
    };
  }, [client, key, scope]);

  const current = () => activeView.current === key && scope.current();
  const refuseTarget = (error: unknown) => {
    if (!current() || !(error instanceof ApiError)) return false;
    if (error.status === 401) {
      client.setQueryData(["me"], null);
      return true;
    }
    if (error.code === "portfolio_unavailable") {
      revokePortfolioTarget(client, target);
      return true;
    }
    return false;
  };
  const contextQuery = useQuery({
    queryKey: contextKey,
    queryFn: async ({ signal }): Promise<TimedContext> => {
      const started = performance.now();
      try {
        const response = await fetchMetalTradeContext(portfolioId, symbol, signal);
        signal.throwIfAborted();
        if (!scope.current()) throw new DOMException("Portfolio target changed", "AbortError");
        return { ...response, deadline: metalDeadline(response.metal, started) };
      } catch (error) {
        refuseTarget(error);
        throw error;
      }
    },
    enabled: scope.current(),
    retry: false,
    refetchInterval: 15_000,
    gcTime: 0,
  });
  const context = scope.current() && !contextQuery.isError ? contextQuery.data : undefined;
  const getContext = () =>
    client.getQueryState(contextKey)?.status === "success"
      ? client.getQueryData<TimedContext>(contextKey)
      : undefined;
  const getState = () => client.getQueryData<TradeState>(key) ?? draft();
  const state = scope.current() ? stateQuery.data : draft();
  const update = (change: Partial<TradeState>) => {
    if (current()) client.setQueryData(key, { ...getState(), ...change });
  };
  const quote = state.quote && matchingQuote(state.quote, context) ? state.quote : null;
  useEffect(() => {
    if (state.phase !== "preview" || quote || !scope.current()) return;
    client.setQueryData<TradeState>(key, (saved) =>
      saved?.phase === "preview" && saved.quote === state.quote
        ? {
            ...saved,
            phase: "draft",
            quote: null,
            previousCashDelta: saved.quote?.cash_delta ?? null,
            error: "preview_changed",
          }
        : saved,
    );
  }, [client, key, quote, scope, state.phase, state.quote]);

  const previewMutation = useMutation({
    mutationFn: ({ order, signal }: { order: MetalOrder; signal: AbortSignal }) =>
      previewMetalOrder(portfolioId, symbol, order, signal, current),
    gcTime: 0,
    retry: false,
  });
  const resolutionMutation = useMutation({
    mutationFn: ({
      attempt,
      action,
      original,
    }: {
      attempt: MetalAttempt;
      action: "confirm" | "receipt";
      original: () => boolean;
    }) =>
      action === "confirm"
        ? confirmMetalOrder(portfolioId, symbol, attempt, original)
        : fetchMetalReceipt(portfolioId, symbol, attempt, original),
    gcTime: 0,
    retry: false,
  });

  function edit(changes: Partial<MetalOrder>) {
    const order = getState();
    if (locked(order.phase)) return;
    activePreview.current?.abort();
    update({ ...draft(), side: order.side, quantity: order.quantity, ...changes });
  }

  async function preview(refreshFirst = false) {
    const saved = getState();
    if (
      !current() ||
      (!refreshFirst && !executable(getContext())) ||
      locked(saved.phase) ||
      saved.phase === "loading_preview" ||
      !validMetalQuantity(saved.quantity)
    )
      return;
    const controller = new AbortController();
    activePreview.current = controller;
    update({ phase: "loading_preview", quote: null, error: null });
    try {
      if (refreshFirst) {
        const refreshed = await contextQuery.refetch();
        if (controller.signal.aborted || !current()) return;
        if (refreshed.isError || !executable(refreshed.data)) {
          update({ phase: "draft", error: "preview_changed" });
          return;
        }
      }
      const started = performance.now();
      const response = await previewMutation.mutateAsync({
        order: { side: saved.side, quantity: saved.quantity },
        signal: controller.signal,
      });
      if (controller.signal.aborted || !current()) return;
      const next = {
        ...response,
        deadline: started + Date.parse(response.valid_until) - Date.parse(response.as_of),
      };
      let context = getContext();
      if (!matchingQuote(next, context)) {
        const refreshed = await contextQuery.refetch();
        context = refreshed.isError ? undefined : refreshed.data;
      }
      if (controller.signal.aborted || !current()) return;
      if (matchingQuote(next, context)) update({ phase: "preview", quote: next });
      else update({ phase: "draft", error: "preview_changed" });
    } catch (error) {
      if (controller.signal.aborted || !current() || refuseTarget(error)) return;
      update({
        phase: "draft",
        error: error instanceof ApiError ? (error.code ?? "preview_failed") : "preview_failed",
      });
      void contextQuery.refetch();
    } finally {
      if (activePreview.current === controller) {
        activePreview.current = null;
        previewMutation.reset();
      }
    }
  }

  async function resolve(attempt: MetalAttempt, action: "confirm" | "receipt") {
    if (!current() || !(target.isOriginalCurrent?.() ?? true)) return;
    const entry = client.getQueryCache().find({ queryKey: key, exact: true });
    update({ phase: "submitting", attempt, quote: null, error: null });
    const retained = () => {
      const session = eventHistorySession(client);
      return (
        session.email === owner &&
        session.epoch === scope.epoch &&
        client.getQueryCache().find({ queryKey: key, exact: true }) === entry &&
        getState().attempt?.idempotency_key === attempt.idempotency_key
      );
    };
    const original = () => current() && retained() && (target.isOriginalCurrent?.() ?? true);
    const unknown = (error = "result_unknown") => {
      if (retained()) client.setQueryData(key, { ...getState(), phase: "unknown", error });
    };
    try {
      const receipt = await resolutionMutation.mutateAsync({ attempt, action, original });
      if (!original()) {
        unknown();
        return;
      }
      update({ phase: "filled", receipt, attempt: null, previousCashDelta: null });
      void Promise.all([
        client.invalidateQueries({ queryKey: ["metalTradeContext", owner, portfolioId] }),
        client.invalidateQueries({ queryKey: ["portfolioOverview", owner, scope.epoch] }),
        client.invalidateQueries({ queryKey: ["portfolio", owner, portfolioId] }),
        client.invalidateQueries({ queryKey: ["eventHistory", owner, portfolioId, scope.epoch] }),
      ]);
    } catch (error) {
      if (!original() || refuseTarget(error)) {
        unknown();
        return;
      }
      const code = error instanceof ApiError ? error.code : null;
      const refusal = action === "confirm" ? metalConfirmationRefusal(error) : null;
      if (refusal !== null) {
        update({ phase: "draft", error: refusal, attempt: null });
        if (refusal === "preview_changed" || refusal === "preview_expired") await preview(true);
        else void contextQuery.refetch();
      } else {
        unknown(action === "receipt" && code === "receipt_not_found" ? code : undefined);
      }
    } finally {
      resolutionMutation.reset();
    }
  }

  async function confirm() {
    const { phase, quote } = getState();
    if (phase !== "preview" || !quote || !matchingQuote(quote, getContext())) return;
    update({ previousCashDelta: quote.cash_delta });
    await resolve(
      Object.freeze({
        side: quote.side,
        quantity: quote.quantity,
        preview_token: quote.preview_token,
        idempotency_key: crypto.randomUUID(),
      }),
      "confirm",
    );
  }

  return {
    ...state,
    quote,
    context,
    contextError: contextQuery.error,
    contextLoading: contextQuery.isPending,
    refreshContext: contextQuery.refetch,
    marketOpen: executable(context),
    canPreview:
      executable(context) &&
      !locked(state.phase) &&
      state.phase !== "loading_preview" &&
      validMetalQuantity(state.quantity),
    canConfirm: quote !== null && state.phase === "preview",
    preview: () => preview(),
    confirm,
    checkResult: async () => {
      const saved = getState();
      if (saved.phase === "unknown" && saved.attempt) await resolve(saved.attempt, "receipt");
    },
    retryOriginal: async () => {
      const saved = getState();
      if (saved.phase === "unknown" && saved.error === "receipt_not_found" && saved.attempt)
        await resolve(saved.attempt, "confirm");
    },
    setQuantity: (quantity: string) => edit({ quantity }),
    setSide: (side: MetalOrder["side"]) => edit({ side }),
    tradeAgain: () => {
      if (getState().phase === "filled") update(draft());
    },
  };
}
