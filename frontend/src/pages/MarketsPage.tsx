import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { MarketHistoryChange, MarketHistoryChart } from "@/components/MarketHistoryChart";
import { MarketOpening } from "@/components/MarketOpening";
import { PortfolioSwitcher } from "@/components/PortfolioSwitcher";
import { StockHistoryChart } from "@/components/StockHistoryChart";
import { ApiError } from "@/api/client";
import {
  bondSourceLabel,
  bondStateMessage,
  bondTradeRoute,
  fetchBondIssue,
  fetchBonds,
  formatBondDate,
  formatBondFace,
} from "@/api/bonds";
import {
  fetchMetalMarket,
  fetchMetals,
  formatMetalDate,
  formatMetalPrice,
  METAL_SOURCE,
  metalDeadline,
  metalDecimal,
  metalStateMessage,
  metalTradeRoute,
  type MetalMarket,
  type MetalSymbol,
} from "@/api/metals";
import type { HistoryInstrument, HistoryRange } from "@/api/marketHistory";
import type { StockCatalogItem } from "@/api/stockCatalog";
import type { StockItem } from "@/api/stocks";
import { stockActionSummary } from "@/lib/stockActionCopy";
import { useNow } from "@/hooks/useNow";
import { eventHistorySession } from "@/hooks/useEventHistory";
import { useMarketHistory } from "@/hooks/useMarketHistory";
import { usePrices } from "@/hooks/usePrices";
import {
  catalogDisplay,
  useSelectedCatalogPrice,
  useStockCatalogSearch,
} from "@/hooks/useStockCatalog";
import { useStocks } from "@/hooks/useStocks";
import { formatAge, freshnessStatus, statusLabel } from "@/lib/age";
import { fullLocalTimestamp } from "@/lib/financialDisplay";
import krakenReference from "@/lib/krakenAssets.json";
import { formatQuantity, formatUnitPrice, formatUsd } from "@/lib/money";
import "./markets.css";

type Market = "crypto" | "stock";
type MarketRow = {
  key: string;
  symbol: string;
  name: string;
  age_seconds?: number;
  price?: string;
  listing?: StockCatalogItem;
};

const stockRestrictions: Record<StockItem["execution_reason"], string> = {
  available: "Market open",
  phase_disabled: "Stock trading is unavailable.",
  permission_unavailable: "Stock data is paused.",
  action_unavailable: "Corporate-action checks unavailable.",
  units_changed: "Stock units changed. Waiting for a new quote.",
  halted: "Trading halted.",
  frozen: "Trading frozen.",
  status_unavailable: "Stock status is unverified.",
  session_unavailable: "Market hours haven’t been confirmed.",
  market_closed: "Market closed.",
  quote_unavailable: "Waiting for a verified IEX quote.",
  quote_stale: "This quote is out of date.",
  receipt_unavailable: "Check the previous order result before trading again.",
};

const coinStamps: Record<string, string> = { BTC: "₿", ETH: "Ξ", DOGE: "Ð" };
const cryptoNames: Readonly<Record<string, string>> = krakenReference.assets;
const cryptoCatalog = Object.entries(cryptoNames).map(([symbol, name]) => ({
  key: symbol,
  symbol,
  name,
}));
const CRYPTO_SEARCH_LIMIT = 20;

function cryptoSearchRank({ symbol, name }: MarketRow, term: string) {
  const ticker = symbol.toLowerCase();
  const label = name.toLowerCase();
  const exchangeName = cryptoNames[symbol]?.toLowerCase();
  if (ticker === term) return 0;
  if (label === term || exchangeName === term) return 1;
  if (ticker.startsWith(term)) return 2;
  if (label.startsWith(term) || exchangeName?.startsWith(term)) return 3;
  if (ticker.includes(term) || label.includes(term) || exchangeName?.includes(term)) return 4;
  return Infinity;
}

function AssetStamp({ symbol, crypto }: { symbol: string; crypto: boolean }) {
  return (
    <span className="market-stamp" aria-hidden="true" data-coin={crypto ? symbol : undefined}>
      {(crypto && coinStamps[symbol]) || symbol.charAt(0)}
    </span>
  );
}

function BondMarkets({
  search,
  onSearch,
  selection,
  onSelection,
  portfolioId,
  portfolioBlock,
  now,
}: {
  search: string;
  onSearch: (value: string) => void;
  selection: string | undefined;
  onSelection: (key: string) => void;
  portfolioId?: string;
  portfolioBlock?: "pending" | "unavailable";
  now: number;
}) {
  const client = useQueryClient();
  const { email, epoch } = eventHistorySession(client);
  const [composing, setComposing] = useState(false);
  const input = search.trim();
  const [submitted, setSubmitted] = useState(input);
  const [expiredCutoff, setExpiredCutoff] = useState<string | null>(null);
  const searchField = useRef<HTMLInputElement>(null);
  const selectedRow = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (composing || submitted === input) return;
    const timeout = window.setTimeout(() => setSubmitted(input), 200);
    return () => window.clearTimeout(timeout);
  }, [composing, input, submitted]);
  const ready = email !== null && !composing && submitted === input;
  const list = useQuery({
    queryKey: ["bonds", email, epoch, "search", submitted],
    queryFn: ({ signal }) => fetchBonds(submitted, signal),
    enabled: ready,
    retry: false,
    gcTime: 0,
    refetchInterval: 30_000,
  });
  const items = ready && !list.isError ? list.data : undefined;
  const selected = items?.find((item) => item.issue_key === selection) ?? items?.[0];
  const issueKey = selected?.issue_key;
  const detail = useQuery({
    queryKey: ["bonds", email, epoch, "detail", issueKey],
    queryFn: async ({ signal }) => {
      const started = performance.now();
      const bond = await fetchBondIssue(issueKey!, signal);
      // Anchor server time to the start of the request. This includes the
      // entire round trip in elapsed time and keeps a skewed device clock out.
      const tradeUntil =
        bond.valid_until === null
          ? null
          : started + (Date.parse(bond.valid_until) - Date.parse(bond.as_of));
      const expiredOnArrival = tradeUntil !== null && performance.now() >= tradeUntil;
      return { bond, tradeUntil, expiredOnArrival };
    },
    enabled: ready && issueKey !== undefined,
    retry: false,
    gcTime: 0,
    refetchInterval: 30_000,
  });
  const timedDetail = !detail.isError ? detail.data : undefined;
  const bond = timedDetail?.bond;
  const tradeUntil = timedDetail?.tradeUntil ?? null;
  const cutoff = bond?.valid_until ? bond.issue_key + "/" + bond.valid_until : null;
  const expired =
    cutoff !== null && (cutoff === expiredCutoff || timedDetail?.expiredOnArrival === true);
  const { refetch: refetchDetail } = detail;
  useEffect(() => {
    if (cutoff === null || tradeUntil === null || cutoff === expiredCutoff) return;
    const timer = window.setTimeout(
      () => {
        setExpiredCutoff(cutoff);
        void refetchDetail({ cancelRefetch: false });
      },
      Math.max(0, Math.ceil(tradeUntil - performance.now())),
    );
    return () => window.clearTimeout(timer);
  }, [cutoff, expiredCutoff, refetchDetail, tradeUntil]);
  const closed = bond?.market_session === "market_closed";
  const reason = expired ? "Checking trading availability…" : bond && bondStateMessage(bond.state);
  const category = selected?.category === "treasury" ? "Treasury" : "Corporate";
  const restoreFocus = useCallback((panel: HTMLElement | null) => {
    if (!panel) return;
    return () => {
      if (!panel.contains(document.activeElement)) return;
      requestAnimationFrame(() => {
        if (!panel.isConnected && document.activeElement === document.body)
          searchField.current?.focus();
      });
    };
  }, []);

  return (
    <div className="market-workspace">
      <section aria-label="Find a bond" className="min-w-0">
        <label htmlFor="bond-search" className="sr-only">
          Search bonds
        </label>
        <div className="market-search">
          <Search aria-hidden="true" size={16} />
          <input
            id="bond-search"
            ref={searchField}
            type="search"
            value={search}
            maxLength={80}
            placeholder="Issuer or issue ID"
            onCompositionStart={() => setComposing(true)}
            onCompositionEnd={(event) => {
              onSearch(event.currentTarget.value);
              setComposing(false);
            }}
            onChange={(event) => onSearch(event.target.value)}
          />
        </div>
        {!ready || list.isPending ? (
          <p role="status">{input ? "Searching bonds…" : "Loading bonds…"}</p>
        ) : list.isError ? (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <p role="status">Couldn’t load bonds.</p>
            <button
              type="button"
              className="min-h-11 underline"
              onClick={() => void list.refetch()}
            >
              Try again
            </button>
          </div>
        ) : items?.length ? (
          <>
            <div className="market-list-columns bond-market-columns" aria-hidden="true">
              <span>Issuer</span>
              <span>Price per $100 face</span>
            </div>
            <ul aria-label="Bonds" className="market-list">
              {items.map((item) => {
                const active = item.issue_key === issueKey;
                const mark = active && bond ? bond.price : item.price;
                return (
                  <li key={item.issue_key} className="border-b border-border last:border-b-0">
                    <button
                      type="button"
                      ref={active ? selectedRow : undefined}
                      aria-current={active ? true : undefined}
                      className="market-row bond-market-columns"
                      onClick={() => {
                        onSelection(item.issue_key);
                        if (window.matchMedia?.("(width < 48rem)").matches)
                          requestAnimationFrame(() => heading.current?.focus());
                      }}
                    >
                      <span className="min-w-0 wrap-anywhere">
                        <span className="block font-semibold">{item.issuer}</span>
                        <span className="text-sm text-muted-foreground">
                          {item.coupon_percent !== null &&
                            formatQuantity(item.coupon_percent) + "% · "}
                          {item.maturity_date
                            ? formatBondDate(item.maturity_date)
                            : item.category === "treasury"
                              ? "Treasury"
                              : "Corporate"}
                        </span>
                      </span>
                      {mark && (
                        <span className="market-row-price">
                          {formatUsd(mark.clean_per_100)}
                          <span className="sr-only"> modeled price per $100 face</span>
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <p role="status">
            {input
              ? "No matching bonds. Try another issuer or issue ID."
              : "No bonds are available yet."}
          </p>
        )}
      </section>
      {selected && (
        <section ref={restoreFocus} className="market-detail" aria-labelledby="market-bond">
          <button
            type="button"
            className="mb-3 min-h-11 underline md:hidden"
            onClick={() => (selectedRow.current ?? searchField.current)?.focus()}
          >
            Back to results
          </button>
          <h2
            id="market-bond"
            ref={heading}
            tabIndex={-1}
            className="scroll-mt-4 text-2xl leading-tight font-semibold tracking-tight wrap-anywhere"
          >
            {selected.issuer}
          </h2>
          <p className="text-sm text-muted-foreground">{category}</p>
          {detail.isError ? (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <p role="status">Couldn’t load this bond.</p>
              <button
                type="button"
                className="min-h-11 underline"
                onClick={() => void detail.refetch()}
              >
                Try again
              </button>
            </div>
          ) : !bond ? (
            <p role="status" className="mt-4">
              Loading bond details…
            </p>
          ) : (
            <>
              <div className="mt-4 space-y-2 border-y border-border py-4">
                {bond.price && (
                  <div>
                    <p className="text-3xl font-semibold tabular-nums wrap-anywhere">
                      {formatUsd(bond.price.clean_per_100)}
                    </p>
                    <p className="text-sm text-muted-foreground">
                      Modeled price per $100 face · {bondSourceLabel(bond.price)}
                    </p>
                  </div>
                )}
                {(closed || reason) && (
                  <div className="text-sm text-muted-foreground">
                    <p role="status">{closed ? "Market closed." : reason}</p>
                    {closed && <MarketOpening nextOpen={bond.next_open_at} now={now} />}
                    {closed && bond.state !== "market_closed" && <p>{reason}</p>}
                  </div>
                )}
              </div>
              <dl className="bond-market-terms py-4">
                {bond.coupon_percent !== null && (
                  <div>
                    <dt>Coupon</dt>
                    <dd>{formatQuantity(bond.coupon_percent)}%</dd>
                  </div>
                )}
                {bond.maturity_date && (
                  <div>
                    <dt>Maturity</dt>
                    <dd>{formatBondDate(bond.maturity_date)}</dd>
                  </div>
                )}
                {bond.next_coupon_date && (
                  <div>
                    <dt>Next coupon</dt>
                    <dd>{formatBondDate(bond.next_coupon_date)}</dd>
                  </div>
                )}
              </dl>
              {bond.minimum_face && bond.face_increment && (
                <p className="text-sm text-muted-foreground">
                  Minimum {formatBondFace(bond.minimum_face)} face ·{" "}
                  {formatBondFace(bond.face_increment)} increments
                </p>
              )}
              {bond.state === "open" && bond.price && !expired && (
                <div className="market-action-row">
                  {portfolioBlock === "pending" ? (
                    <p role="status" className="text-muted-foreground">
                      Checking your trading portfolio…
                    </p>
                  ) : portfolioBlock === "unavailable" ? (
                    <Link className="inline-flex min-h-11 items-center underline" to="/portfolios">
                      Choose an available portfolio
                    </Link>
                  ) : (
                    <Link
                      className="market-action inline-flex min-h-11 items-center justify-center rounded-pill px-5 py-2 font-semibold"
                      aria-label={"Trade " + bond.issuer}
                      to={
                        portfolioId
                          ? bondTradeRoute(portfolioId, bond.issue_key)
                          : "/trade/bonds/" + bond.issue_key
                      }
                    >
                      Trade
                    </Link>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}

type TimedMetalMarket = {
  market: MetalMarket;
  deadline: number | null;
  expiredOnArrival: boolean;
};

function timedMetalMarket(market: MetalMarket, started: number): TimedMetalMarket {
  const deadline = metalDeadline(market, started);
  return { market, deadline, expiredOnArrival: deadline !== null && performance.now() >= deadline };
}

async function fetchTimedMetalRoster({ signal }: { signal: AbortSignal }) {
  const started = performance.now();
  return (await fetchMetals(signal)).map((market) => timedMetalMarket(market, started));
}

function latestMetalMarket(roster: TimedMetalMarket, detail?: TimedMetalMarket) {
  if (!detail) return roster;
  const difference = Date.parse(detail.market.as_of) - Date.parse(roster.market.as_of);
  if (difference) return difference > 0 ? detail : roster;

  // At equal server times, neither endpoint can grant permission the other withheld.
  const rosterMark = roster.market.mark;
  const detailMark = detail.market.mark;
  if (!rosterMark) return roster;
  if (!detailMark) return detail;
  if (
    rosterMark.quote_id !== detailMark.quote_id ||
    metalDecimal(rosterMark.price) !== metalDecimal(detailMark.price)
  ) {
    return {
      market: {
        ...roster.market,
        mark: null,
        valid_until: null,
        state: "review_unavailable" as const,
      },
      deadline: null,
      expiredOnArrival: false,
    };
  }
  if (roster.deadline === null) return roster;
  if (detail.deadline === null) return detail;
  return roster.deadline <= detail.deadline ? roster : detail;
}

function MetalMarkets({
  selection,
  onSelection,
  portfolioId,
  portfolioBlock,
}: {
  selection: MetalSymbol | undefined;
  onSelection: (symbol: MetalSymbol) => void;
  portfolioId?: string;
  portfolioBlock?: "pending" | "unavailable";
}) {
  const client = useQueryClient();
  const { email, epoch } = eventHistorySession(client);
  const [expiredCutoff, setExpiredCutoff] = useState<string | null>(null);
  const selectedRow = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const list = useQuery({
    queryKey: ["metals", email, epoch, "list"],
    queryFn: fetchTimedMetalRoster,
    enabled: email !== null,
    retry: false,
    gcTime: 0,
    refetchInterval: 30_000,
  });
  const roster = list.data;
  const visibleIndex =
    roster && !list.isError
      ? Math.max(
          0,
          roster.findIndex(({ market }) => market.symbol === selection),
        )
      : -1;
  const details = useQueries({
    // Keep permission from a visited row while rendering the roster. Only the
    // selected row fetches or refreshes its detail endpoint.
    queries: (roster ?? []).map(({ market: { symbol } }, index) => ({
      queryKey: ["metals", email, epoch, "detail", symbol],
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const started = performance.now();
        return timedMetalMarket(await fetchMetalMarket(symbol, signal), started);
      },
      enabled: email !== null && index === visibleIndex,
      retry: false,
      gcTime: 0,
      refetchInterval: 30_000,
    })),
  });
  const items = !list.isError
    ? roster?.map((row, index) => latestMetalMarket(row, details[index]?.data))
    : undefined;
  const timed = items?.[visibleIndex];
  const detail = details[visibleIndex];
  const market = timed?.market;
  const deadline = timed?.deadline ?? null;
  const cutoff = market?.valid_until ? `${market.symbol}/${market.valid_until}` : null;
  const expired = timed?.expiredOnArrival === true || (cutoff !== null && cutoff === expiredCutoff);
  const refetchDetail = detail?.refetch;
  const { refetch: refetchList } = list;
  useEffect(() => {
    if (deadline === null || cutoff === null || cutoff === expiredCutoff) return;
    const timer = window.setTimeout(
      () => {
        setExpiredCutoff(cutoff);
        void refetchList({ cancelRefetch: false });
        void refetchDetail?.({ cancelRefetch: false });
      },
      Math.max(0, Math.ceil(deadline - performance.now())),
    );
    return () => window.clearTimeout(timer);
  }, [cutoff, deadline, expiredCutoff, refetchDetail, refetchList]);
  const eligible = market?.mark != null && deadline !== null && !expired;
  const executable = eligible && detail?.data !== undefined && !detail.isError;
  const reason = market && metalStateMessage(market.state, eligible);
  const hasVisiblePrice = Boolean(items?.some(({ market }) => market.mark));

  function select(symbol: MetalSymbol) {
    onSelection(symbol);
    if (window.matchMedia?.("(width < 48rem)").matches) {
      requestAnimationFrame(() => heading.current?.focus());
    }
  }

  return (
    <>
      <div className="market-workspace">
        <section aria-label="Find a metal" className="min-w-0">
          {list.isError ? (
            <div className="flex flex-wrap items-center gap-3">
              <p role="status">Couldn’t load metals.</p>
              <button
                type="button"
                className="min-h-11 underline"
                onClick={() => void list.refetch()}
              >
                Try again
              </button>
            </div>
          ) : !items ? (
            <div className="metal-market-skeleton" aria-busy="true">
              <span role="status" className="sr-only">
                Loading metals…
              </span>
              <span />
              <span />
              <span />
            </div>
          ) : (
            <ul aria-label="Metals" className="market-list">
              {items.map(({ market: item }) => {
                const active = market?.symbol === item.symbol;
                const { mark } = item;
                return (
                  <li key={item.symbol}>
                    <button
                      type="button"
                      ref={active ? selectedRow : undefined}
                      aria-current={active ? true : undefined}
                      aria-label={`${item.name} ${item.symbol}${mark ? ` ${formatMetalPrice(mark.price)}` : ""}`}
                      className="market-row metal-market-columns"
                      onClick={() => select(item.symbol)}
                    >
                      <span className="market-row-identity">
                        <AssetStamp symbol={item.symbol} crypto={false} />
                        <span className="min-w-0 text-left">
                          <span className="block font-semibold">{item.name}</span>
                          <span className="block text-sm text-muted-foreground">{item.symbol}</span>
                        </span>
                      </span>
                      <span className="market-row-price">
                        {mark ? formatMetalPrice(mark.price) : "—"}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
        {market && (
          <section className="market-detail" aria-labelledby="market-metal">
            <button
              type="button"
              className="mb-3 min-h-11 underline md:hidden"
              onClick={() => selectedRow.current?.focus()}
            >
              Back to results
            </button>
            <h2
              id="market-metal"
              ref={heading}
              tabIndex={-1}
              className="scroll-mt-4 text-2xl leading-tight font-semibold tracking-tight"
            >
              {market.name}
            </h2>
            {detail?.isError ? (
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <p role="status">Couldn’t load this metal.</p>
                <button
                  type="button"
                  className="min-h-11 underline"
                  onClick={() => void refetchDetail?.()}
                >
                  Try again
                </button>
              </div>
            ) : (
              <>
                {market.mark && (
                  <div className="metal-market-price mt-4 border-y border-border py-4">
                    <p className="text-3xl font-semibold tabular-nums wrap-anywhere">
                      {formatMetalPrice(market.mark.price)}
                    </p>
                    <p className="text-sm text-muted-foreground">per troy ounce</p>
                    <p className="mt-2 text-sm text-muted-foreground">
                      Daily reference ·{" "}
                      <time dateTime={market.mark.price_date}>
                        {formatMetalDate(market.mark.price_date)}
                      </time>
                    </p>
                  </div>
                )}
                {reason && (
                  <p role="status" className="mt-4 text-sm text-muted-foreground">
                    {reason}
                  </p>
                )}
                {executable && (
                  <div className="market-action-row">
                    {portfolioBlock === "pending" ? (
                      <p role="status" className="text-muted-foreground">
                        Checking your trading portfolio…
                      </p>
                    ) : !portfolioId || portfolioBlock === "unavailable" ? (
                      <Link
                        className="inline-flex min-h-11 items-center underline"
                        to="/portfolios"
                      >
                        Choose an available portfolio
                      </Link>
                    ) : (
                      <Link
                        className="market-action inline-flex min-h-11 items-center justify-center rounded-pill px-5 py-2 font-semibold"
                        aria-label={`Trade ${market.name}`}
                        to={metalTradeRoute(portfolioId, market.symbol)}
                      >
                        Trade
                      </Link>
                    )}
                  </div>
                )}
              </>
            )}
          </section>
        )}
      </div>
      {hasVisiblePrice && (
        <p className="market-source-credit text-sm text-muted-foreground">
          Daily composite close by <a href={METAL_SOURCE.data}>WorldSpotRate</a> ·{" "}
          <a href={METAL_SOURCE.license}>CC BY 4.0</a>
        </p>
      )}
    </>
  );
}

export default function MarketsPage({
  portfolioId,
  onSelectPortfolio,
  portfolioBlock,
  stockAccess = true,
}: {
  portfolioId?: string;
  onSelectPortfolio?: (id: string) => void;
  portfolioBlock?: "pending" | "unavailable";
  stockAccess?: boolean;
}) {
  const [market, setMarket] = useState<Market>("stock");
  const [extraMarket, setExtraMarket] = useState<"bond" | "metal" | null>(null);
  const [metalSelection, setMetalSelection] = useState<MetalSymbol>();
  const [bondSearch, setBondSearch] = useState("");
  const [bondSelection, setBondSelection] = useState<string>();
  const [search, setSearch] = useState("");
  const [composing, setComposing] = useState(false);
  const [submittedSearch, setSubmittedSearch] = useState("");
  const [storedCatalogIntent, setCatalogIntent] = useState<StockCatalogItem | null>(null);
  const [selection, setSelection] = useState<string>();
  const [range, setRange] = useState<HistoryRange>("1W");
  const assetHeading = useRef<HTMLHeadingElement>(null);
  const selectedRow = useRef<HTMLButtonElement>(null);
  const searchField = useRef<HTMLInputElement>(null);
  const restoreFocusFromRemovedDetail = useCallback((panel: HTMLElement | null) => {
    if (!panel) return;
    return () => {
      if (!panel.contains(document.activeElement)) return;
      requestAnimationFrame(() => {
        if (!panel.isConnected && document.activeElement === document.body) {
          searchField.current?.focus();
        }
      });
    };
  }, []);
  const prices = usePrices();
  const stocks = useStocks(stockAccess);
  const stockMarket = stockAccess && market === "stock";
  const catalogIntent = stockMarket ? storedCatalogIntent : null;
  const query = stockMarket ? stocks : prices;
  const input = search.trim();
  const searchingStocks = stockMarket && !composing && input.length > 0;
  const searchReady = searchingStocks && submittedSearch === input;
  useEffect(() => {
    if (!searchingStocks) return;
    const timeout = window.setTimeout(() => setSubmittedSearch(input), 250);
    return () => window.clearTimeout(timeout);
  }, [input, searchingStocks]);
  const catalog = useStockCatalogSearch(searchReady ? input : null);
  const catalogData = searchReady && catalog.data?.state === "ready" ? catalog.data : null;
  const waitingForCatalog =
    searchingStocks && catalog.enabled && (!searchReady || (catalog.isPending && !catalogData));
  const catalogUnavailable =
    searchReady && catalog.enabled && (catalog.isError || catalog.data?.state === "unavailable");
  const now = useNow(1000);
  const permitted = stocks.data?.admission.state === "approved";
  const coins = prices.data?.items ?? [];
  const stockItems = stockMarket ? (stocks.data?.items ?? []) : [];
  const assets: MarketRow[] = stockMarket
    ? stockItems.map((item) => ({
        key: item.symbol,
        symbol: item.symbol,
        name: item.company_name,
        price: permitted ? item.quote?.mid : undefined,
      }))
    : coins.map((item) => ({ ...item, key: item.symbol }));
  const term = input.toLowerCase();
  const cryptoTerm = term === "xbt" ? "btc" : term;
  const pricedSymbols = new Set(coins.map(({ symbol }) => symbol));
  const cryptoMatches =
    !stockMarket && term
      ? [...assets, ...cryptoCatalog.filter(({ symbol }) => !pricedSymbols.has(symbol))]
          .map((item) => ({ item, rank: cryptoSearchRank(item, cryptoTerm) }))
          .filter(({ rank }) => Number.isFinite(rank))
          .sort(
            (a, b) =>
              a.rank - b.rank ||
              Number(pricedSymbols.has(b.item.symbol)) - Number(pricedSymbols.has(a.item.symbol)) ||
              a.item.symbol.localeCompare(b.item.symbol),
          )
      : null;
  const results: MarketRow[] = catalogData
    ? catalogData.items.map((item) => ({
        key: item.catalog_id,
        symbol: item.ticker,
        name: item.company_name,
        listing: item,
      }))
    : waitingForCatalog
      ? []
      : (cryptoMatches?.slice(0, CRYPTO_SEARCH_LIMIT).map(({ item }) => item) ??
        assets.filter(
          ({ symbol, name }) =>
            symbol.toLowerCase().includes(term) || name.toLowerCase().includes(term),
        ));
  const asset = catalogData
    ? results.find(({ key }) => key === catalogIntent?.catalog_id)
    : catalogIntent
      ? undefined
      : (results.find(({ key }) => key === selection) ?? results[0]);
  const catalogMatch = asset?.listing;
  const stock = stockMarket
    ? stockItems.find(
        ({ symbol, listing_exchange }) =>
          symbol === asset?.symbol &&
          (!catalogMatch ||
            (catalogMatch.state === "active" &&
              catalogMatch.listing_exchange === listing_exchange)),
      )
    : undefined;
  // The catalog indexes featured listings as well. They use the featured quote and ticket.
  const catalogListing = stock ? undefined : catalogMatch;
  const versionChanged =
    catalogListing !== undefined &&
    catalogListing.listing_version !== catalogIntent?.listing_version;
  const selectedQuote = useSelectedCatalogPrice(
    versionChanged ? null : (catalogListing ?? null),
    now,
  );
  const quoteView = selectedQuote.data;
  const catalogMark = quoteView ? catalogDisplay(quoteView, now) : null;
  const catalogRestriction = quoteView?.execution_reason;
  const executionMessage =
    catalogRestriction && catalogRestriction !== "read_only" && catalogRestriction !== "available"
      ? stockRestrictions[catalogRestriction]
      : null;
  const priceError = selectedQuote.error instanceof ApiError ? selectedQuote.error.code : null;
  const listingChanged = versionChanged || priceError === "listing_changed";
  const missingListing = priceError === "stock_catalog_not_found";
  const quoteFailure = listingChanged
    ? versionChanged
      ? "This listing changed. Select it again to check its price."
      : "This listing changed. Refresh stock search."
    : missingListing
      ? "This listing is no longer available."
      : priceError === "queue_full"
        ? "Stock price requests are temporarily limited."
        : selectedQuote.isError
          ? "Couldn’t load this stock price."
          : (catalogMark?.message ?? executionMessage);
  const retryPrice =
    (!listingChanged && !missingListing && selectedQuote.isError) || catalogMark?.retryable;
  const coin = stockMarket ? undefined : coins.find(({ symbol }) => symbol === asset?.symbol);
  const discoveryOnly = !stockMarket && !coin;
  const marketClosed = catalogListing ? catalogMark?.closed : stock?.session.state === "closed";
  const nextOpen = catalogListing ? quoteView?.session.next_open_at : stock?.session.next_open_at;
  const elapsed = Math.max(0, Math.floor((now - prices.dataUpdatedAt) / 1000));
  const age = coin ? coin.age_seconds + elapsed : null;
  const fresh =
    age !== null &&
    prices.data &&
    freshnessStatus(age, prices.data.fresh_seconds, prices.data.stale_seconds) === "fresh";
  const stockQuote = permitted ? stock?.quote : null;
  const stockRestriction = stock
    ? !permitted
      ? stockRestrictions.permission_unavailable
      : stock.session.state === "unknown" && stock.action.state === "unknown"
        ? stockRestrictions.session_unavailable
        : stock.action.state !== "current"
          ? stockActionSummary(stock.action)
          : stock.session.state === "unknown"
            ? stockRestrictions.session_unavailable
            : stock.execution_reason === "phase_disabled" && stock.quote_reason === "stale"
              ? stockRestrictions.quote_stale
              : stock.execution_reason === "phase_disabled" && stock.quote_reason === "missing"
                ? stockRestrictions.quote_unavailable
                : stockRestrictions[stock.execution_reason]
    : null;
  const action = catalogListing
    ? quoteView?.read_only === false &&
      catalogRestriction === "available" &&
      !selectedQuote.isError &&
      !marketClosed &&
      catalogMark?.quote
      ? "Trade"
      : "View details"
    : stock
      ? stock.execution_enabled && permitted && !marketClosed
        ? "Trade"
        : "View details"
      : fresh
        ? "Trade"
        : "Check price";
  const prefix = portfolioId ? `/portfolios/${encodeURIComponent(portfolioId)}` : "";
  const rawPrice = catalogMark?.quote?.mid ?? stockQuote?.mid ?? asset?.price;
  const price = rawPrice ? formatUnitPrice(rawPrice) : null;
  const closingMarkTime = marketClosed
    ? (catalogMark?.quote?.event_at ?? stockQuote?.event_at)
    : undefined;
  const historyInstrument: HistoryInstrument | null = coin
    ? { kind: "crypto", symbol: coin.symbol }
    : null;
  const stockChartExchange = catalogListing
    ? !listingChanged && !missingListing && catalogListing.state === "active"
      ? catalogListing.listing_exchange
      : null
    : stock?.listing_exchange;
  const history = useMarketHistory(historyInstrument, range);
  const dayChange = history.response?.series?.day_change_pct;
  const open =
    !marketClosed && (stockRestriction === "Market open" || quoteView?.session.state === "open");

  function selectMarket(next: Market) {
    setExtraMarket(null);
    if (next === market) return;
    setMarket(next);
    setSearch("");
    setSubmittedSearch("");
    setComposing(false);
    setCatalogIntent(null);
    setSelection(undefined);
    setRange("1W");
  }

  function pickAsset(item: MarketRow) {
    setCatalogIntent(item.listing ?? null);
    setSelection(item.key);
    if (asset?.key !== item.key) setRange("1W");
    if (window.matchMedia?.("(width < 48rem)").matches) {
      requestAnimationFrame(() => assetHeading.current?.focus());
    }
  }

  const header = (
    <>
      <h1 className="sr-only">Markets</h1>
      <div className="market-toolbar">
        <div role="group" aria-label="Asset class" className="flex flex-wrap gap-x-6">
          {stockAccess && (
            <button
              type="button"
              aria-pressed={extraMarket === null && stockMarket}
              className="market-tab"
              onClick={() => selectMarket("stock")}
            >
              US stocks
            </button>
          )}
          <button
            type="button"
            aria-pressed={extraMarket === null && !stockMarket}
            className="market-tab"
            onClick={() => selectMarket("crypto")}
          >
            Crypto
          </button>
          <button
            type="button"
            aria-pressed={extraMarket === "bond"}
            className="market-tab"
            onClick={() => setExtraMarket("bond")}
          >
            Bonds
          </button>
          <button
            type="button"
            aria-pressed={extraMarket === "metal"}
            className="market-tab"
            onClick={() => setExtraMarket("metal")}
          >
            Metals
          </button>
        </div>
        {onSelectPortfolio && (
          <PortfolioSwitcher portfolioId={portfolioId} onSelect={onSelectPortfolio} inline />
        )}
      </div>
    </>
  );
  if (extraMarket === "bond")
    return (
      <div className="markets">
        {header}
        <BondMarkets
          search={bondSearch}
          onSearch={setBondSearch}
          selection={bondSelection}
          onSelection={setBondSelection}
          portfolioId={portfolioId}
          portfolioBlock={portfolioBlock}
          now={now}
        />
      </div>
    );

  if (extraMarket === "metal")
    return (
      <div className="markets">
        {header}
        <MetalMarkets
          selection={metalSelection}
          onSelection={setMetalSelection}
          portfolioId={portfolioId}
          portfolioBlock={portfolioBlock}
        />
      </div>
    );

  return (
    <div className="markets">
      {header}
      <div className="market-workspace">
        <section aria-label="Find an asset" className="min-w-0">
          <label htmlFor="market-search" className="sr-only">
            {stockMarket ? "Search stocks" : "Search by name or symbol"}
          </label>
          <div className="market-search">
            <Search aria-hidden="true" size={16} />
            <input
              id="market-search"
              ref={searchField}
              type="search"
              value={search}
              maxLength={80}
              placeholder="Name or ticker"
              onCompositionStart={() => setComposing(true)}
              onCompositionEnd={(event) => {
                setSearch(event.currentTarget.value);
                setComposing(false);
              }}
              onChange={(event) => {
                setSearch(event.target.value);
                setSubmittedSearch("");
                setCatalogIntent(null);
                setRange("1W");
              }}
            />
          </div>
          {waitingForCatalog && <p role="status">Searching stocks…</p>}
          {catalogUnavailable && (
            <div role="status" className="mb-3 flex flex-wrap items-center gap-3 text-sm">
              <p>
                {catalogData
                  ? "Couldn’t refresh stock search. Showing the last available results."
                  : "Catalog search is unavailable. The original stocks are still available."}
              </p>
              <button
                type="button"
                className="min-h-11 underline"
                disabled={catalog.isFetching}
                onClick={() => void catalog.refetch()}
              >
                Try stock search again
              </button>
            </div>
          )}
          {catalogData && results.length > 0 && (
            <p
              role="status"
              className={
                catalogData.has_more ? "mb-3 text-sm text-[var(--market-muted)]" : "sr-only"
              }
            >
              {catalogData.has_more
                ? "More than 20 stocks match. Refine your search."
                : `${results.length} ${results.length === 1 ? "stock matches" : "stocks match"} your search.`}
            </p>
          )}
          {cryptoMatches && cryptoMatches.length > CRYPTO_SEARCH_LIMIT && (
            <p role="status" className="mb-3 text-sm text-[var(--market-muted)]">
              More than {CRYPTO_SEARCH_LIMIT} coins match. Refine your search.
            </p>
          )}
          {!catalogData &&
            !waitingForCatalog &&
            !catalogUnavailable &&
            (query.isPending ? (
              <p role="status">Loading {stockMarket ? "stocks" : "prices"}…</p>
            ) : query.isError || (stockMarket && stocks.data && !permitted && !marketClosed) ? (
              <div role="status" className="mb-3 flex flex-wrap items-center gap-3 text-sm">
                <p>
                  {query.isError
                    ? query.data
                      ? "Couldn’t refresh. Showing the last available update."
                      : "Couldn’t load this market."
                    : stockRestrictions.permission_unavailable}
                </p>
                <button
                  type="button"
                  className="min-h-11 underline"
                  disabled={query.isFetching}
                  onClick={() => void query.refetch()}
                >
                  Try again
                </button>
              </div>
            ) : null)}
          {results.length > 0 ? (
            <>
              <div className="market-list-columns" aria-hidden="true">
                <span>Asset</span>
                <span>Price</span>
                <span>Day</span>
              </div>
              <ul aria-label={stockMarket ? "US stocks" : "Crypto"} className="market-list">
                {results.map((item) => {
                  const { key, symbol, name, listing } = item;
                  const selected = asset?.key === key;
                  const value = selected ? rawPrice : item.price;
                  const status =
                    item.age_seconds !== undefined && prices.data
                      ? freshnessStatus(
                          item.age_seconds + elapsed,
                          prices.data.fresh_seconds,
                          prices.data.stale_seconds,
                        )
                      : undefined;
                  return (
                    <li key={key} className="border-b border-border last:border-b-0">
                      <button
                        type="button"
                        ref={selected ? selectedRow : undefined}
                        aria-current={selected ? true : undefined}
                        className="market-row"
                        onClick={() => pickAsset(item)}
                      >
                        <span className="market-row-identity">
                          <AssetStamp symbol={symbol} crypto={!stockMarket} />
                          <span className="flex min-w-0 flex-col wrap-anywhere">
                            {(listing || symbol !== name) && (
                              <span className="order-2 text-xs text-muted-foreground">{name}</span>
                            )}{" "}
                            <span className="font-semibold">
                              {symbol}
                              {listing && (
                                <>
                                  {" "}
                                  <span className="text-xs font-normal text-muted-foreground">
                                    {`· ${listing.listing_exchange}`}
                                    {listing.share_class && ` · Class ${listing.share_class}`}
                                  </span>
                                </>
                              )}
                            </span>
                          </span>
                        </span>
                        <span className="market-row-price">
                          {value && (
                            <>
                              {formatUnitPrice(value)}
                              {status && status !== "fresh" && (
                                <span className="block text-xs font-normal text-muted-foreground">
                                  {statusLabel(status)}
                                </span>
                              )}
                            </>
                          )}
                        </span>
                        <span className="market-row-day">
                          {selected && dayChange != null ? (
                            <>
                              <span className="sr-only">Day change </span>
                              <MarketHistoryChange value={dayChange} />
                            </>
                          ) : (
                            <span className="sr-only">Day change unavailable</span>
                          )}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              <p className="market-list-count">
                {results.length}{" "}
                {catalogData
                  ? results.length === 1
                    ? "result"
                    : "results"
                  : stockMarket
                    ? "featured stocks"
                    : "cryptocurrencies"}
              </p>
              {!catalogData &&
                stockMarket &&
                permitted &&
                stockItems.some((item) => item.quote) && (
                  <p className="mt-2 text-xs text-muted-foreground">
                    IEX prices · Midpoint
                    {stocks.data?.attribution.required_text && (
                      <span className="block">{stocks.data.attribution.required_text}</span>
                    )}
                  </p>
                )}
            </>
          ) : catalogData ? (
            <p role="status">No matching stocks. Try another name or ticker.</p>
          ) : !waitingForCatalog && !catalogUnavailable && !query.isPending && !query.isError ? (
            <p role="status">
              {term
                ? stockMarket
                  ? "No matching stocks. Try another name or ticker."
                  : "No assets match your search."
                : "Prices are loading. They appear within a minute."}
            </p>
          ) : null}
        </section>
        {asset && (
          <section
            ref={restoreFocusFromRemovedDetail}
            aria-labelledby="market-asset"
            className="market-detail"
          >
            <button
              type="button"
              className="mb-3 min-h-11 underline md:hidden"
              onClick={() => {
                requestAnimationFrame(() => (selectedRow.current ?? searchField.current)?.focus());
              }}
            >
              Back to results
            </button>
            <div className="market-detail-heading">
              <div className="market-row-identity">
                <AssetStamp symbol={asset.symbol} crypto={!stockMarket} />
                <div className="min-w-0">
                  <h2
                    id="market-asset"
                    ref={assetHeading}
                    tabIndex={-1}
                    className="scroll-mt-4 text-2xl leading-tight font-semibold tracking-tight wrap-anywhere"
                  >
                    {asset.name}
                  </h2>
                  <p className="text-sm wrap-anywhere text-muted-foreground">
                    {asset.symbol} ·{" "}
                    {catalogListing?.listing_exchange ?? stock?.listing_exchange ?? "Crypto"}
                    {catalogListing?.share_class && ` · Class ${catalogListing.share_class}`}
                  </p>
                </div>
              </div>
              {marketClosed ? (
                <div className="market-session text-muted-foreground">
                  <p role="status" className="font-semibold">
                    Market closed
                  </p>
                  <p className="empty:hidden">
                    <MarketOpening nextOpen={nextOpen} now={now} />
                  </p>
                </div>
              ) : (
                (open || (coin && fresh)) && (
                  <p role="status" className="market-session market-session-open">
                    {coin ? "Trading open" : "Market open"}
                  </p>
                )
              )}
            </div>
            <div className="market-quote">
              <div className="market-quote-value">
                {price && (
                  <p
                    className="market-main-price"
                    title={closingMarkTime ? fullLocalTimestamp(closingMarkTime) : undefined}
                  >
                    {price}
                    {closingMarkTime && (
                      <time className="sr-only" dateTime={closingMarkTime}>
                        {" As of "}
                        {fullLocalTimestamp(closingMarkTime)}
                      </time>
                    )}
                  </p>
                )}
                {dayChange != null && (
                  <p className="text-sm tabular-nums">
                    <MarketHistoryChange value={dayChange} />{" "}
                    <span className="text-muted-foreground">
                      {coin ? "24 hr" : open ? "today" : "last session"}
                    </span>
                  </p>
                )}
              </div>
              {coin && age !== null && (
                <p className="mt-2 text-[var(--market-muted)]">
                  <time dateTime={coin.as_of} title={coin.as_of}>
                    Updated {formatAge(age)}
                  </time>
                  {!fresh && " · Trading needs a fresh price"}
                </p>
              )}
              {stockQuote && !marketClosed && (
                <p className="mt-2 text-[var(--market-muted)]">
                  IEX midpoint ·{" "}
                  <time dateTime={stockQuote.event_at} title={stockQuote.event_at}>
                    Updated {formatAge(stockQuote.age_seconds)}
                  </time>
                </p>
              )}
              {catalogListing && !marketClosed && catalogMark?.quote && (
                <p className="mt-2 text-[var(--market-muted)]">
                  IEX midpoint ·{" "}
                  <time dateTime={catalogMark.quote.event_at} title={catalogMark.quote.event_at}>
                    {new Date(catalogMark.quote.event_at).toLocaleString()}
                  </time>
                </p>
              )}
              {catalogListing && !marketClosed && (selectedQuote.isFetching || quoteFailure) && (
                <p role="status" className="mt-2 text-[var(--market-muted)]">
                  {selectedQuote.isFetching ? "Checking stock price…" : quoteFailure}
                </p>
              )}
              {catalogListing && (priceError === "listing_changed" || missingListing) && (
                <button
                  type="button"
                  className="min-h-11 underline"
                  onClick={() => {
                    setCatalogIntent(null);
                    void catalog.refetch();
                    requestAnimationFrame(() => searchField.current?.focus());
                  }}
                >
                  Refresh stock search
                </button>
              )}
              {catalogListing && !marketClosed && retryPrice && !selectedQuote.isFetching && (
                <button
                  type="button"
                  className="min-h-11 underline"
                  onClick={() => void selectedQuote.refetch()}
                >
                  Retry price
                </button>
              )}
              {stock && !marketClosed && stockRestriction !== "Market open" && (
                <div className="mt-2 space-y-2">
                  <p
                    role="status"
                    className={
                      permitted
                        ? "text-[var(--market-muted)]"
                        : "text-[var(--market-muted)] md:hidden"
                    }
                  >
                    {stockRestriction}
                  </p>
                </div>
              )}
            </div>
            {historyInstrument && (
              <MarketHistoryChart
                symbol={asset.symbol}
                range={range}
                onRange={setRange}
                {...history}
              />
            )}
            {stockChartExchange && (
              <StockHistoryChart
                exchange={stockChartExchange}
                ticker={asset.symbol}
                range={range}
                onRange={setRange}
              />
            )}
            <div className="market-action-row">
              {discoveryOnly && (
                <p className="text-muted-foreground">
                  Trading is unavailable for this coin in Birja.
                </p>
              )}
              {!discoveryOnly && portfolioBlock === "pending" && (
                <p className="text-muted-foreground" role="status">
                  Checking your trading portfolio…
                </p>
              )}
              {!discoveryOnly && portfolioBlock === "unavailable" && (
                <Link className="inline-flex min-h-11 items-center underline" to="/portfolios">
                  Choose an available portfolio
                </Link>
              )}
              {!discoveryOnly &&
                !portfolioBlock &&
                !listingChanged &&
                !missingListing &&
                (!catalogListing || !selectedQuote.isFetching) && (
                  <Link
                    className="market-action inline-flex min-h-11 items-center justify-center rounded-pill px-5 py-2 font-semibold"
                    to={
                      catalogListing
                        ? `${prefix}/trade/catalog/${catalogListing.catalog_id}`
                        : `${prefix}/trade/${stockMarket ? "stocks/" : ""}${encodeURIComponent(asset.symbol)}`
                    }
                    aria-label={`${action} ${asset.symbol}`}
                  >
                    {action} {asset.symbol}
                  </Link>
                )}
            </div>
            {stockQuote && stocks.data?.attribution.required_text && (
              <p className="mt-3 text-xs text-[var(--market-muted)] md:hidden">
                {stocks.data.attribution.required_text}
              </p>
            )}
          </section>
        )}
        {!asset && catalogData && results.length > 0 && (
          <section
            aria-label="Asset details"
            className="hidden rounded-card border border-border bg-card p-7 text-muted-foreground md:block"
          >
            Select a stock to see its price.
          </section>
        )}
      </div>
    </div>
  );
}
