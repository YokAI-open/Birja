import { expect, test, type Locator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { portfolioId, signInNewUser } from "./helpers.js";
import { atNativeZoom, widths } from "./native-zoom.js";
import { stockFixture } from "./stock-trade-fixtures.js";

const root = fileURLToPath(new URL("../../", import.meta.url));
const api = "/api/v2/portfolios";
const treasury = "us-treasury-note-2029-10-15-4875";
const metals = ["XAU", "XAG", "XPT"] as const;
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const holdingFilter = (page: Page) => page.getByRole("combobox", { name: "Filter holdings" });
const eventFilter = (page: Page) => page.getByRole("combobox", { name: "Filter assets" });
const history = (id: string) => `${api}/${id}/event-history`;
const along = (name: string, page: Page) => page.locator("summary").filter({ hasText: name });

type EventHistoryPage = {
  items: { id: string; asset_type: "stock" | "crypto" | "bond" | "metal" }[];
  next_cursor: string | null;
};
type Portfolio = { holdings: { symbol: string; current_value: string | null }[] };
type PortfolioValueHistory = {
  portfolios: {
    portfolio_id: string;
    points: {
      utc_day: string;
      metal_holdings?: {
        symbol: string;
        current_value: string | null;
        cost_basis: string;
        quantity: string;
      }[];
    }[];
  }[];
};

function fixture(service: "backend" | "scheduler", script: string, ...args: string[]) {
  expect(process.env.COMPOSE_PROJECT_NAME).toBe("birja-phase09-e2e-test");
  const collection = service === "scheduler" && script === "metal-price" && args[0] !== "capture";
  return JSON.parse(
    execFileSync(
      "docker",
      [
        "compose",
        "exec",
        "-T",
        ...(collection ? ["-e", "METAL_COLLECTION_ENABLED=true"] : []),
        service,
        "python",
        `/e2e/${script}-fixture.py`,
        ...args,
      ],
      { cwd: root, encoding: "utf8", timeout: 45000 },
    ) || "null",
  );
}

async function get<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path);
  expect(response.status(), path).toBe(200);
  return response.json();
}

const post = (page: Page, path: string) =>
  page.waitForResponse(
    (reply) => new URL(reply.url()).pathname === path && reply.request().method() === "POST",
  );

async function addSibling(page: Page) {
  expect((await page.request.get("/api/v1/auth/csrf")).status()).toBe(204);
  const csrf = (await page.context().cookies()).find(({ name }) => name === "bj_csrf")!;
  const response = await page.request.post(api, {
    headers: { "X-CSRF-Token": csrf.value, "Idempotency-Key": crypto.randomUUID() },
    data: { name: "Mixed strategy", description: "" },
  });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

async function twoStep(
  page: Page,
  endpoint: string,
  side: "buy" | "sell",
  field: Locator,
  qty: string,
) {
  await page
    .getByRole("radio", { name: side === "buy" ? "Buy" : "Sell", exact: true })
    .press("Space");
  await field.fill(qty);
  const preview = post(page, `${endpoint}/preview`);
  await expect(button(page, "Preview trade")).toBeEnabled();
  await button(page, "Preview trade").press("Enter");
  expect((await preview).status()).toBe(200);
  const fill = post(page, `${endpoint}/confirm`);
  await expect(button(page, `Confirm ${side}`)).toBeEnabled();
  await button(page, `Confirm ${side}`).press("Enter");
  const response = await fill;
  expect(response.status()).toBe(201);
  return response.json();
}

async function fillMetal(
  page: Page,
  id: string,
  symbol: (typeof metals)[number],
  side: "buy" | "sell",
) {
  await page.goto(`/portfolios/${id}/trade/metals/${symbol}`);
  const fill = await twoStep(
    page,
    `${api}/${id}/metals/${symbol}/trade`,
    side,
    page.getByRole("textbox", { name: "Quantity in troy ounces" }),
    "0.001",
  );
  expect(fill).toMatchObject({ portfolio_id: id, symbol, side, quantity: "0.001" });
  return fill;
}

async function fillOtherAssets(page: Page, id: string) {
  stockFixture("fresh");
  await page.goto(`/portfolios/${id}/trade/stocks/AAPL`);
  await page.getByLabel("Whole-share quantity").fill("1");
  await expect(button(page, "Preview trade")).toBeEnabled();
  await button(page, "Preview trade").click();
  await expect(button(page, "Confirm buy")).toBeEnabled();
  const stock = post(page, `${api}/${id}/stock-trades`);
  await button(page, "Confirm buy").click();
  expect((await stock).status()).toBe(201);
  await page.goto(`/portfolios/${id}/trade/bonds/${treasury}`);
  await twoStep(
    page,
    `${api}/${id}/bonds/${treasury}/trade`,
    "buy",
    page.getByRole("textbox", { name: "Face value", exact: true }),
    "1000",
  );
  await page.goto(`/portfolios/${id}/trade/BTC`);
  await page.getByLabel("Amount", { exact: true }).fill("100");
  for (let attempt = 0; attempt < 3; attempt++) {
    const fill = post(page, `${api}/${id}/trades`);
    await expect(button(page, "Confirm buy")).toBeEnabled();
    await button(page, "Confirm buy").click();
    const response = await fill;
    if (response.status() === 201) return;
    expect((await response.json()).detail.code).toBe("price_changed");
  }
  throw new Error("Crypto fill did not settle after three explicit confirmations");
}

async function seek(page: Page, id: string) {
  const complete = await get<EventHistoryPage>(page, history(id));
  const items = [];
  let cursor: string | null = null;
  for (let i = 0; i < complete.items.length; i++) {
    const query = new URLSearchParams({ limit: "1" });
    if (cursor) query.set("cursor", cursor);
    const next = await get<EventHistoryPage>(page, `${history(id)}?${query}`);
    expect(next.items).toHaveLength(1);
    items.push(next.items[0]);
    cursor = next.next_cursor;
  }
  expect(cursor).toBeNull();
  expect(items).toEqual(complete.items);
  return items;
}

async function horizontallyVisible(locator: Locator, page: Page) {
  await expect(locator).toBeVisible();
  const box = (await locator.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual((await widths(page)).viewport + 1);
}

async function filteredHistory(page: Page) {
  const filter = eventFilter(page);
  const rows = page.locator("summary.history-event-summary");
  await expect(rows).toHaveCount(4);
  await expect(rows.filter({ hasText: "BTC" })).toBeVisible();
  await filter.focus();
  await expect(filter).toBeFocused();
  await filter.press("End");
  await expect(filter).toHaveValue("metal");
  await expect(rows).toHaveCount(1);
  const row = along("Bought Gold", page);
  await row.press("Enter");
  await expect(row).toBeFocused();
  await expect(row).toContainText("0.001 oz t");
  await expect(row).toContainText("−$3.83");
  await expect(row.locator("time")).toHaveAttribute("datetime", /^2026-12-10T00:16:00/);
  await expect(page.getByText("Price per troy ounce")).toBeVisible();
  await expect(page.getByText("Daily reference", { exact: true })).toBeVisible();
  await horizontallyVisible(filter, page);
  await horizontallyVisible(row, page);
  return { filter: await filter.inputValue(), focusedDisclosure: true };
}

test("owned metal valuation and daily observations reconcile with mixed History and freeze on closure", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(150000);
  const evidence = process.env.BIRJA_PHASE33_EVIDENCE;
  expect(evidence).toMatch(/^\/tmp\/birja-phase09-browser-/);
  fixture("backend", "stock-trade", "metal-clock", "initial");
  await signInNewUser(page);
  const selected = await portfolioId(page);
  const sibling = await addSibling(page);
  const own = `${api}/${selected}`;
  const current = () => get<Portfolio>(page, own);
  const daily = () => get<PortfolioValueHistory>(page, `${api}/value-history`);
  const facts = () => fixture("backend", "stock-trade", "metal-facts", selected, sibling);
  const clock = (state: string) =>
    fixture("backend", "metal-price", "portfolio-clock", selected, state);
  const capture = (state: string) =>
    fixture("scheduler", "metal-price", "capture", selected, state);
  clock("initial");
  const fills = [];
  for (const symbol of metals) fills.push(await fillMetal(page, selected, symbol, "buy"));
  fills.push(await fillMetal(page, selected, "XAG", "buy"));
  fills.push(await fillMetal(page, selected, "XAG", "sell"));
  expect(fills.map(({ cash_delta }) => cash_delta)).toEqual([
    "-3.83",
    "-0.05",
    "-1.39",
    "-0.05",
    "0.05",
  ]);
  await fillMetal(page, sibling, "XAU", "buy");
  await fillOtherAssets(page, sibling);
  const siblingEvents = await seek(page, sibling);
  expect(siblingEvents.map(({ asset_type }) => asset_type).sort()).toEqual([
    "bond",
    "crypto",
    "metal",
    "stock",
  ]);
  await page.goto(`/portfolios/${sibling}`);
  const holdingList = page.getByRole("list", { name: "Holdings" });
  for (const ticker of ["AAPL", "BTC", "XAU"]) await expect(holdingList).toContainText(ticker);
  await expect(holdingList).toContainText("Treasury");
  await holdingFilter(page).selectOption("metal");
  await expect(holdingList).toContainText("XAU");
  await expect(holdingList).not.toContainText("BTC");

  // The earlier replacement slot also belongs to the Phase 33 trade journey.
  // Advance it before admitting later dates if that journey has not run yet.
  const prior = facts().slots.some(({ utc_day }: { utc_day: string }) => utc_day === "2026-12-11");
  expect(fixture("scheduler", "metal-price", "advanced")).toEqual({
    accepted: prior ? 0 : 3,
    attempts: prior ? 0 : 1,
    role: "birja_scheduler",
  });
  expect(fixture("scheduler", "metal-price", "portfolio")).toEqual({
    accepted: 3,
    attempts: 1,
    role: "birja_scheduler",
  });
  clock("complete");
  const complete = await current();
  expect(complete).toMatchObject({
    total_value: "10000.13",
    total_pl: "0.13",
    valuation_complete: true,
  });
  expect(complete.holdings.map(({ symbol, current_value }) => [symbol, current_value])).toEqual([
    ["XAG", "0.05"],
    ["XAU", "3.90"],
    ["XPT", "1.45"],
  ]);
  const completeCapture = capture("complete");
  expect(completeCapture).toMatchObject({ revision: "0033", role: "birja_scheduler", rejected: 0 });
  expect(completeCapture.accepted).toBeGreaterThanOrEqual(1);
  const completeDaily = (await daily()).portfolios.find(
    ({ portfolio_id }) => portfolio_id === selected,
  )!.points;
  expect(completeDaily).toMatchObject([
    { utc_day: "2026-12-12", total_value: "10000.13", valuation_complete: true },
  ]);
  expect(
    completeDaily[0].metal_holdings!.map(({ symbol, current_value, cost_basis, quantity }) => [
      symbol,
      current_value,
      cost_basis,
      quantity,
    ]),
  ).toEqual([
    ["XAU", "3.90", "3.83000000", "0.00100000"],
    ["XAG", "0.05", "0.05000000", "0.00100000"],
    ["XPT", "1.45", "1.39000000", "0.00100000"],
  ]);

  expect(fixture("scheduler", "metal-price", "portfolio-partial")).toEqual({
    accepted: 2,
    attempts: 1,
    role: "birja_scheduler",
  });
  clock("near-expiry");
  await page.clock.install();
  let statementRequests = 0;
  await page.route(`**${own}`, async (route) => {
    if (route.request().method() === "GET") statementRequests++;
    await route.continue();
  });
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(`/portfolios/${selected}`);
  const headline = page.getByRole("region", { name: "Total portfolio value" });
  await expect(headline).toContainText("$10,000.13");
  await expect(page.getByRole("region", { name: "Portfolio allocation" })).toContainText("Metals");
  await expect(holdingList).toContainText("Platinum");
  await horizontallyVisible(holdingFilter(page), page);
  expect(await widths(page)).toMatchObject({ viewport: 375, content: 375 });
  expect(statementRequests).toBe(1);
  await page.clock.runFor(9500);
  await expect(headline).toContainText("Known value: $10,000.08 — incomplete");
  await expect(holdingList).toContainText("Daily price expired.");
  await expect(page.getByRole("link", { name: "Trade Silver" })).toHaveCount(0);
  expect(statementRequests).toBe(1);
  await page.unroute(`**${own}`);
  clock("after-expiry");
  const incomplete = await current();
  expect(incomplete).toMatchObject({
    total_value: null,
    total_pl: null,
    known_value: "10000.08",
    unvalued_holding_count: 1,
  });
  const partialCapture = capture("after-expiry");
  expect(partialCapture).toMatchObject({ revision: "0033", role: "birja_scheduler", rejected: 0 });
  expect(partialCapture.accepted).toBeGreaterThanOrEqual(1);
  const points = (await daily()).portfolios.find(
    ({ portfolio_id }) => portfolio_id === selected,
  )!.points;
  expect(points[0]).toEqual(completeDaily[0]);
  expect(points[1]).toMatchObject({
    utc_day: "2026-12-13",
    total_value: null,
    valuation_complete: false,
  });
  expect(points[1].metal_holdings?.find(({ symbol }) => symbol === "XAG")).toMatchObject({
    quantity: "0.00100000",
    cost_basis: "0.05000000",
    current_value: null,
    unavailable_reason: "price_expired",
  });

  const events = await seek(page, selected);
  expect(events).toHaveLength(5);
  fills.forEach(({ trade_id, symbol, side, cash_delta }) => {
    expect(events.find(({ id }) => id === `metal_trade:${trade_id}`)).toMatchObject({
      kind: "metal_trade",
      asset_type: "metal",
      symbol,
      side,
      cash_delta,
      mark: { price_date: "2026-12-09", source: "worldspotrate" },
    });
  });
  await page.goto(`/portfolios/${sibling}/history`);
  await filteredHistory(page);
  expect(await widths(page)).toMatchObject({ viewport: 375, content: 375 });
  const mobile = await page.screenshot();
  const { png, desktop, zoom, doubled, layout, result } = await atNativeZoom(
    page,
    `${baseURL}/portfolios/${sibling}/history`,
    async (native) => {
      await expect(along("Bought Gold", native)).toBeVisible();
    },
    filteredHistory,
  );

  const before = facts();
  expect(before).toMatchObject({ cash: "9994.73", closed_at: null });
  expect(before.positions).toEqual([
    { symbol: "XAG", quantity: "0.00100000", cost_basis: "0.05000000" },
    { symbol: "XAU", quantity: "0.00100000", cost_basis: "3.83000000" },
    { symbol: "XPT", quantity: "0.00100000", cost_basis: "1.39000000" },
  ]);
  expect(
    before.daily.map(({ total_value }: { total_value: string | null }) => total_value),
  ).toEqual(["10000.13", null]);
  expect(before.daily_metals).toHaveLength(6);
  for (const point of points) {
    for (const holding of point.metal_holdings!) {
      expect(
        before.daily_metals.find(
          ({ utc_day, symbol }: { utc_day: string; symbol: string }) =>
            utc_day === point.utc_day && symbol === holding.symbol,
        ),
      ).toMatchObject(holding);
    }
  }
  expect(before.trades.map(({ id }: { id: string }) => id)).toEqual(
    fills.map(({ trade_id }) => trade_id),
  );
  await page.goto(`/portfolios/${selected}`);
  const remove = button(page, "Remove portfolio");
  await expect(remove).toBeEnabled();
  await remove.press("Enter");
  await expect(button(page, "Keep portfolio")).toBeFocused();
  const closed = page.waitForResponse(
    (response) =>
      response.request().method() === "DELETE" && new URL(response.url()).pathname === own,
  );
  await button(page, "Delete portfolio").press("Enter");
  expect((await closed).status()).toBe(200);
  await expect(page).toHaveURL("/portfolios");
  for (const path of [own, history(selected)]) {
    const refused = await page.request.get(path);
    expect(refused.status()).toBe(404);
    expect(await refused.json()).toEqual({ detail: { code: "portfolio_unavailable" } });
    expect(refused.headers()["cache-control"]).toContain("no-store");
  }
  expect((await daily()).portfolios.some(({ portfolio_id }) => portfolio_id === selected)).toBe(
    false,
  );
  expect(await seek(page, sibling)).toEqual(siblingEvents);
  capture("after-expiry");
  const after = facts();
  expect(after.closed_at).toBeTruthy();
  expect({ ...after, closed_at: null }).toEqual(before);
  await writeFile(
    join(evidence!, "metal-portfolio-settlement.json"),
    JSON.stringify(
      {
        completeCapture,
        partialCapture,
        complete,
        incomplete,
        points,
        events,
        siblingEvents,
        before,
        after,
      },
      null,
      2,
    ),
    { flag: "wx" },
  );
  await writeFile(
    join(evidence!, "metal-portfolio-native-zoom.json"),
    JSON.stringify({ desktop, zoom, doubled, layout, result }),
    { flag: "wx" },
  );
  await writeFile(join(evidence!, "metal-portfolio-history-375.png"), mobile, { flag: "wx" });
  await writeFile(join(evidence!, "metal-portfolio-history-native-200.png"), png, { flag: "wx" });
});
