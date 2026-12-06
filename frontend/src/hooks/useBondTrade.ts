import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import {
  confirmBondOrder,
  fetchBondReceipt,
  fetchBondTradeContext,
  previewBondOrder,
  validBondFace,
  type BondAttempt,
  type BondOrder,
  type BondPreview,
  type BondReceipt,
  type BondTradeContext,
} from "@/api/bonds";
import { eventHistorySession } from "./useEventHistory";
import { useNow } from "./useNow";
import type { PortfolioTarget } from "./usePortfolioTarget";
import { financialScope, revokePortfolioTarget } from "./useQuote";

type TradeState = {
  phase: "draft" | "loading_preview" | "preview" | "submitting" | "unknown" | "filled";
  side: BondOrder["side"];
  face: string;
  quote: BondPreview | null;
  attempt: BondAttempt | null;
  receipt: BondReceipt | null;
  previousCashDelta: string | null;
  error: string | null;
};

const draft = (): TradeState => ({
  phase: "draft",
  side: "buy",
  face: "",
  quote: null,
  attempt: null,
  receipt: null,
  previousCashDelta: null,
  error: null,
});

type TimedContext = BondTradeContext & { receivedAt: number; requestTime: number };

function executable(context: TimedContext | undefined) {
  if (context?.bond.state !== "open" || !context.valid_until) return false;
  // A local clock can redraw a deadline but only a server response opens trading.
  const upper =
    Date.parse(context.bond.as_of) + context.requestTime + (performance.now() - context.receivedAt);
  return upper < Date.parse(context.valid_until);
}

const decimal = (value: string) => value.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");

function matchingQuote(quote: BondPreview, context: TimedContext | undefined) {
  if (!context?.bond.price || !executable(context)) return false;
  const { price } = context.bond;
  const upper =
    Date.parse(context.bond.as_of) + context.requestTime + (performance.now() - context.receivedAt);
  return (
    upper < Date.parse(quote.valid_until) &&
    price.source_id === quote.price.source_id &&
    price.model_version === quote.price.model_version &&
    price.observed_on === quote.price.observed_on &&
    price.valuation_date === quote.price.valuation_date &&
    decimal(price.clean_per_100) === decimal(quote.price.clean_per_100) &&
    decimal(quote.cash_before) === decimal(context.cash) &&
    decimal(quote.face_before) === decimal(context.held_face)
  );
}

const locked = (phase: TradeState["phase"]) =>
  phase === "submitting" || phase === "unknown" || phase === "filled";

const refusals = new Set([
  "bond_not_found",
  "entitlement_window",
  "idempotency_conflict",
  "insufficient_cash",
  "insufficient_face",
  "invalid_face",
  "invalid_remaining_face",
  "market_closed",
  "matured",
  "numeric_range",
  "observation_expired",
  "order_calendar_unavailable",
  "preview_changed",
  "preview_expired",
  "quote_unavailable",
  "source_use_expired",
  "terms_review_expired",
  "terms_unreviewed",
]);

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
      client.removeQueries({ queryKey: ["bondTradeState", previous] });
      client.removeQueries({ queryKey: ["bondTradeContext", previous] });
      client.removeQueries({ queryKey: ["bonds", previous] });
    }
  });
}

export function useBondTrade(target: PortfolioTarget, issueKey: string) {
  useNow(1000);
  const client = useQueryClient();
  clearOldScopes(client);
  const scope = useMemo(() => financialScope(client, target), [client, target]);
  const { owner, portfolioId } = target;
  const key = useMemo(
    () => ["bondTradeState", owner, portfolioId, scope.epoch, issueKey],
    [owner, portfolioId, scope.epoch, issueKey],
  );
  const contextKey = ["bondTradeContext", owner, portfolioId, scope.epoch, issueKey];
  const stateQuery = useQuery({
    queryKey: key,
    queryFn: draft,
    initialData: draft,
    enabled: false,
    gcTime: Infinity,
  });
  const mounted = useRef(false);
  const activePreview = useRef<AbortController | null>(null);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      activePreview.current?.abort();
      // Retain only the original submitted attempt or receipt on navigation.
      const saved = client.getQueryData<TradeState>(key);
      if (saved && !locked(saved.phase)) client.setQueryData(key, draft());
    };
  }, [client, key, scope]);

  const current = () => mounted.current && scope.current();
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
        const response = await fetchBondTradeContext(portfolioId, issueKey, signal);
        signal.throwIfAborted();
        if (!scope.current()) throw new DOMException("Portfolio target changed", "AbortError");
        const receivedAt = performance.now();
        return { ...response, receivedAt, requestTime: receivedAt - started };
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
    mutationFn: ({ order, signal }: { order: BondOrder; signal: AbortSignal }) =>
      previewBondOrder(portfolioId, issueKey, order, signal, current),
    gcTime: 0,
    retry: false,
  });
  const resolutionMutation = useMutation({
    mutationFn: ({
      attempt,
      action,
      original,
    }: {
      attempt: BondAttempt;
      action: "confirm" | "receipt";
      original: () => boolean;
    }) =>
      action === "confirm"
        ? confirmBondOrder(portfolioId, issueKey, attempt, original)
        : fetchBondReceipt(portfolioId, issueKey, attempt.idempotency_key, original),
    gcTime: 0,
    retry: false,
  });

  function edit(changes: Partial<BondOrder>) {
    const order = getState();
    if (locked(order.phase)) return;
    activePreview.current?.abort();
    update({ ...draft(), side: order.side, face: order.face, ...changes });
  }

  async function preview() {
    const saved = getState();
    if (
      !current() ||
      !executable(getContext()) ||
      locked(saved.phase) ||
      saved.phase === "loading_preview" ||
      !validBondFace(saved.face)
    )
      return;
    const controller = new AbortController();
    activePreview.current = controller;
    update({ phase: "loading_preview", quote: null, error: null });
    try {
      const next = await previewMutation.mutateAsync({
        order: { side: saved.side, face: saved.face },
        signal: controller.signal,
      });
      if (controller.signal.aborted || !current()) return;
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
      previewMutation.reset();
    }
  }

  async function resolve(attempt: BondAttempt, action: "confirm" | "receipt") {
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
        client.invalidateQueries({ queryKey: ["bondTradeContext", owner, portfolioId] }),
        client.invalidateQueries({ queryKey: ["bonds", owner] }),
        client.invalidateQueries({ queryKey: ["portfolioOverview", owner, scope.epoch] }),
        client.invalidateQueries({ queryKey: ["portfolio", owner, portfolioId] }),
      ]);
    } catch (error) {
      if (!original() || refuseTarget(error)) {
        unknown();
        return;
      }
      const code = error instanceof ApiError ? error.code : null;
      if (action === "confirm" && code !== null && refusals.has(code)) {
        update({ phase: "draft", error: code, attempt: null });
        void contextQuery.refetch();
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
        face: quote.face,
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
      validBondFace(state.face),
    canConfirm: quote !== null && state.phase === "preview",
    preview,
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
    setFace: (face: string) => edit({ face }),
    setSide: (side: BondOrder["side"]) => edit({ side }),
    tradeAgain: () => {
      if (getState().phase === "filled") update(draft());
    },
  };
}
