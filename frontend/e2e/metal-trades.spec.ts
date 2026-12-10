import { chromium, expect, test, type Page, type Route } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { portfolioId, signInNewUser } from "./helpers.js";

const root = fileURLToPath(new URL("../../", import.meta.url));
const roster = [
  { symbol: "XAU", name: "Gold", unit: "3832.465", cents: "3.83" },
  { symbol: "XAG", name: "Silver", unit: "46.9825", cents: "0.05" },
  { symbol: "XPT", name: "Platinum", unit: "1390.015", cents: "1.39" },
] as const;
type Symbol = (typeof roster)[number]["symbol"];
type Side = "buy" | "sell";
type Receipt = {
  portfolio_id: string;
  trade_id: string;
  symbol: Symbol;
  side: Side;
  cash_delta: string;
  cash_before: string;
  cash_after: string;
  quantity: string;
  quantity_after: string;
  mark: { price: string; price_date: string; source: string };
};
type Facts = {
  cash: string;
  untouched_cash: string;
  untouched_writes: number;
  positions: { symbol: string; quantity: string; cost_basis: string }[];
  trades: Array<Record<string, string>>;
  slots: { utc_day: string; slot: number; state: string }[];
};

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const ticket = (portfolio: string, symbol: Symbol) =>
  `/portfolios/${portfolio}/trade/metals/${symbol}`;
const trade = (portfolio: string, symbol: Symbol) =>
  `/api/v2/portfolios/${portfolio}/metals/${symbol}/trade`;
const amount = (page: Page) => page.getByRole("textbox", { name: "Quantity in troy ounces" });
const chooser = (page: Page) => page.getByRole("combobox", { name: "Trading portfolio" });

function compose(...argv: string[]) {
  expect(process.env.COMPOSE_PROJECT_NAME).toBe("birja-phase09-e2e-test");
  return execFileSync("docker", ["compose", ...argv], {
    cwd: root,
    encoding: "utf8",
    timeout: 45000,
  });
}

function fixture(...argv: string[]) {
  return compose("exec", "-T", "backend", "python", "/e2e/stock-trade-fixture.py", ...argv);
}

function facts(first: string, other: string): Facts {
  return JSON.parse(fixture("metal-facts", first, other)) as Facts;
}

const watch = (page: Page, path: string, method: "POST" | "GET" = "POST") =>
  page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path && response.request().method() === method,
  );

async function csrf(page: Page) {
  await page.request.get("/api/v1/auth/csrf");
  const cookie = (await page.context().cookies()).find(({ name }) => name === "bj_csrf");
  expect(cookie).toBeDefined();
  return { "X-CSRF-Token": cookie!.value };
}

async function selectTrade(page: Page, portfolio: string, symbol: Symbol) {
  await page.goto(ticket(portfolio, symbol));
  await expect(amount(page)).toBeEnabled();
}

async function preview(
  page: Page,
  portfolio: string,
  symbol: Symbol,
  side: Side,
  quantity = "0.001",
) {
  const radio = page.getByRole("radio", { name: side === "buy" ? "Buy" : "Sell", exact: true });
  await radio.press("Space");
  await expect(radio).toBeChecked();
  await amount(page).fill(quantity);
  const response = watch(page, trade(portfolio, symbol) + "/preview");
  // Pressing Enter exercises the form's keyboard path.
  await amount(page).press("Enter");
  return await response;
}

async function fill(page: Page, portfolio: string, symbol: Symbol, side: Side): Promise<Receipt> {
  const prepared = await preview(page, portfolio, symbol, side);
  expect(prepared.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "Trade preview" })).toBeFocused();
  const response = watch(page, `${trade(portfolio, symbol)}/confirm`);
  await button(page, `Confirm ${side}`).press("Enter");
  const order = await response;
  expect(order.status()).toBe(201);
  await expect(
    page.getByRole("heading", { name: side === "buy" ? "Bought" : "Sold" }),
  ).toBeFocused();
  return await order.json();
}

async function widths(page: Page): Promise<{ viewport: number; content: number; ratio: number }> {
  return await page.evaluate(`({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
    ratio: window.devicePixelRatio,
  })`);
}

test("metal ticket stays operable on mobile and at native Chromium zoom", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(70000);
  fixture("metal-clock", "initial");
  await signInNewUser(page);
  const first = await portfolioId(page);
  await page.setViewportSize({ width: 375, height: 812 });
  await selectTrade(page, first, "XAU");
  await amount(page).fill("0.001");
  await amount(page).press("Tab");
  await expect(button(page, "Preview trade")).toBeFocused();
  expect(await widths(page)).toMatchObject({ viewport: 375, content: 375 });
  await amount(page).press("Enter");
  await expect(button(page, "Confirm buy")).toBeVisible();
  expect(await widths(page)).toMatchObject({ viewport: 375, content: 375 });

  // Native tab zoom is the Chromium setting behind the desktop Zoom menu.
  // A local extension only changes this page's zoom; it has no content scripts.
  const tmp = await mkdtemp(join(tmpdir(), "birja-metal-native-zoom-"));
  const extension = join(tmp, "extension");
  await mkdir(extension);
  await writeFile(
    join(extension, "manifest.json"),
    JSON.stringify({
      manifest_version: 3,
      name: "Birja native zoom evidence",
      version: "1.0",
      permissions: ["tabs"],
      background: { service_worker: "zoom.js" },
    }),
  );
  await writeFile(
    join(extension, "zoom.js"),
    "chrome.runtime.onInstalled.addListener(() => {});\n",
  );
  try {
    const context = await chromium.launchPersistentContext(join(tmp, "profile"), {
      channel: "chromium",
      headless: true,
      viewport: null,
      deviceScaleFactor: undefined,
      ignoreDefaultArgs: ["--disable-extensions"],
      args: [
        "--window-size=1280,900",
        `--disable-extensions-except=${extension}`,
        `--load-extension=${extension}`,
      ],
    });
    try {
      await context.addCookies(await page.context().cookies());
      const native = context.pages()[0];
      await native.goto(`${baseURL}${ticket(first, "XAU")}`);
      await expect(amount(native)).toBeVisible();
      const desktop = await widths(native);
      const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
      const zoom = await worker.evaluate(async (url) => {
        type BrowserTabs = {
          query(filter: Record<string, never>): Promise<{ id: number; url: string }[]>;
          setZoom(id: number, zoom: number): Promise<void>;
          getZoom(id: number): Promise<number>;
        };
        const tabs = (globalThis as unknown as { chrome: { tabs: BrowserTabs } }).chrome.tabs;
        const selected = (await tabs.query({})).find((candidate) => candidate.url === url);
        if (!selected) throw new Error("Native Chromium tab was not found");
        await tabs.setZoom(selected.id, 2);
        return await tabs.getZoom(selected.id);
      }, native.url());
      expect(zoom).toBe(2);
      await expect
        .poll(async () => (await widths(native)).viewport)
        .toBeLessThan(desktop.viewport * 0.6);
      const doubled = await widths(native);
      expect(desktop.content).toBeLessThanOrEqual(desktop.viewport);
      expect(doubled.content).toBeLessThanOrEqual(doubled.viewport);
      expect(doubled.ratio).toBe(desktop.ratio * 2);
      await amount(native).fill("0.001");
      await amount(native).press("Enter");
      await expect(native.getByRole("heading", { name: "Trade preview" })).toBeVisible();
      await expect(button(native, "Confirm buy")).toBeVisible();
      const finalLayout = await widths(native);
      expect(finalLayout.content).toBeLessThanOrEqual(finalLayout.viewport);
      const evidence = process.env.BIRJA_PHASE33_EVIDENCE;
      expect(evidence).toMatch(/^\/tmp\/birja-phase09-browser-/);
      const controls = [
        chooser(native),
        amount(native),
        button(native, "Confirm buy"),
        ...["Markets", "Portfolios", "History"].map((name) =>
          native.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }),
        ),
      ];
      for (const control of controls) {
        const box = await control.boundingBox();
        expect(box).not.toBeNull();
        expect(box!.x).toBeGreaterThanOrEqual(0);
        expect(box!.x + box!.width).toBeLessThanOrEqual(finalLayout.viewport + 1);
      }
      await button(native, "Confirm buy").scrollIntoViewIfNeeded();
      // Capture the physical viewport from Chromium. Playwright's full-page
      // capture applies a CSS-size clip to this null-viewport, native-zoom tab.
      const cdp = await context.newCDPSession(native);
      const screenshot = await cdp.send("Page.captureScreenshot", {
        format: "png",
        fromSurface: true,
        captureBeyondViewport: false,
      });
      await cdp.detach();
      const png = Buffer.from(screenshot.data, "base64");
      expect(png.readUInt32BE(16)).toBe(finalLayout.viewport * finalLayout.ratio);
      await writeFile(join(evidence!, "metal-native-200.png"), png, { flag: "wx" });
      await writeFile(
        join(evidence!, "metal-native-zoom.json"),
        JSON.stringify({ desktop, zoom, doubled, preview: finalLayout }),
        { flag: "wx" },
      );
    } finally {
      await context.close();
    }
  } finally {
    await rm(tmp, { recursive: true });
  }
});

test("six metal fills reconcile to the restricted ledger and survive price replacement", async ({
  page,
}) => {
  test.setTimeout(150000);
  const evidence = process.env.BIRJA_PHASE33_EVIDENCE;
  expect(evidence).toMatch(/^\/tmp\/birja-phase09-browser-/);
  await signInNewUser(page);
  const first = await portfolioId(page);
  const added = await page.request.post("/api/v2/portfolios", {
    headers: { ...(await csrf(page)), "Idempotency-Key": crypto.randomUUID() },
    data: { name: "Untouched strategy", description: "" },
  });
  expect(added.status()).toBe(201);
  const other = (await added.json()).id as string;

  await page.reload();
  await button(page, "Metals").press("Enter");
  await chooser(page).selectOption(first);
  const metals = page.getByRole("list", { name: "Metals", exact: true });
  for (const metal of roster) {
    await metals
      .getByRole("button", { name: new RegExp(`${metal.name}.*${metal.symbol}`) })
      .press("Enter");
    await expect(page.getByRole("link", { name: `Trade ${metal.name}` })).toBeVisible();
  }
  await metals.getByRole("button", { name: /Gold.*XAU/ }).press("Enter");
  await page.getByRole("link", { name: "Trade Gold" }).press("Enter");
  await expect(amount(page)).toBeEnabled();
  await expect(page).toHaveURL(new RegExp(`/trade/metals/XAU$`));
  if ((await chooser(page).inputValue()) !== first) await chooser(page).selectOption(first);
  // Invalid fractional steps are rejected before any preview can run.
  await amount(page).fill("0.0001");
  await expect(button(page, "Preview trade")).toBeDisabled();
  const unaffordable = await preview(page, first, "XAU", "buy", "1000");
  expect(unaffordable.status()).toBe(422);
  expect((await unaffordable.json()).detail.code).toBe("insufficient_cash");

  const firstPreview = await preview(page, first, "XAU", "buy");
  expect(firstPreview.status()).toBe(200);
  let original!: Receipt;
  let originalBody: unknown;
  let finish!: () => void;
  const hold = new Promise<void>((resolve) => {
    finish = resolve;
  });
  let committed!: () => void;
  const commit = new Promise<void>((resolve) => {
    committed = resolve;
  });
  const confirmPath = `${trade(first, "XAU")}/confirm`;
  const intercept = async (route: Route) => {
    originalBody = route.request().postDataJSON();
    const result = await route.fetch();
    expect(result.status()).toBe(201);
    original = await result.json();
    committed();
    await hold;
    await route.abort();
  };
  await page.route(`**${confirmPath}`, intercept, { times: 1 });
  await button(page, "Confirm buy").press("Enter");
  try {
    await commit;
    await chooser(page).selectOption(other);
    await expect(page).toHaveURL(new RegExp(ticket(other, "XAU") + "$"));
    await expect(page.getByText("Cash available $10,000.00")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Bought" })).toHaveCount(0);
  } finally {
    finish();
  }
  await chooser(page).selectOption(first);
  await expect(page).toHaveURL(new RegExp(ticket(first, "XAU") + "$"));
  const lookup = watch(
    page,
    `${trade(first, "XAU")}/receipts/${(originalBody as { idempotency_key: string }).idempotency_key}`,
    "GET",
  );
  await button(page, "Check trade").press("Enter");
  expect(await (await lookup).json()).toEqual(original);
  await expect(page.getByRole("heading", { name: "Bought" })).toBeFocused();

  const receipts = [original];
  for (const { symbol } of roster.slice(1)) {
    await selectTrade(page, first, symbol);
    receipts.push(await fill(page, first, symbol, "buy"));
  }
  const bought = facts(first, other);
  expect(bought.cash).toBe("9994.73");
  expect(bought.positions).toEqual([
    { symbol: "XAG", quantity: "0.00100000", cost_basis: "0.05000000" },
    { symbol: "XAU", quantity: "0.00100000", cost_basis: "3.83000000" },
    { symbol: "XPT", quantity: "0.00100000", cost_basis: "1.39000000" },
  ]);
  expect(bought.trades).toHaveLength(3);
  for (const { symbol } of roster) {
    await selectTrade(page, first, symbol);
    receipts.push(await fill(page, first, symbol, "sell"));
  }
  const sold = facts(first, other);
  expect(sold.cash).toBe("10000.00");
  expect(sold.untouched_cash).toBe("10000.00");
  expect(sold.untouched_writes).toBe(0);
  expect(sold.positions).toHaveLength(3);
  expect(
    sold.positions.every(
      ({ quantity, cost_basis }) => quantity === "0.00000000" && cost_basis === "0.00000000",
    ),
  ).toBe(true);
  expect(sold.trades).toHaveLength(6);
  expect(new Set(sold.trades.map(({ id }) => id)).size).toBe(6);
  for (const [index, receipt] of receipts.entries()) {
    const row = sold.trades[index];
    const metal = roster[index % 3];
    expect(receipt).toMatchObject({
      portfolio_id: first,
      symbol: metal.symbol,
      quantity: "0.001",
      cash_delta: `${index < 3 ? "-" : ""}${metal.cents}`,
      mark: { price_date: "2026-12-09", source: "worldspotrate" },
    });
    expect(row).toMatchObject({
      id: receipt.trade_id,
      symbol: metal.symbol,
      quantity: "0.00100000",
      side: receipt.side,
      cash_before: receipt.cash_before,
      cash_after: receipt.cash_after,
      cash_delta: receipt.cash_delta,
      price_date: "2026-12-09",
      source: "worldspotrate",
      basis: "utc_daily_composite_close",
      executed_at: "2026-12-10 00:16:00+00",
    });
    const [whole, fraction] = metal.unit.split(".");
    expect(row.price).toBe(`${whole}.${fraction.padEnd(8, "0")}`);
  }

  fixture("metal-clock", "pending");
  await selectTrade(page, first, "XAU");
  const prior = await preview(page, first, "XAU", "buy");
  expect(prior.status()).toBe(200);
  expect((await prior.json()).cash_delta).toBe("-3.83");
  const command = [
    "exec",
    "-T",
    "-e",
    "METAL_COLLECTION_ENABLED=true",
    "scheduler",
    "python",
    "/e2e/metal-price-fixture.py",
  ];
  // New worker process rerunning the old slot must make no provider request.
  expect(JSON.parse(compose(...command, "initial"))).toEqual({
    role: "birja_scheduler",
    accepted: 0,
    attempts: 0,
  });
  expect(JSON.parse(compose(...command, "advanced"))).toEqual({
    role: "birja_scheduler",
    accepted: 3,
    attempts: 1,
  });
  const repricedResponse = watch(page, `${trade(first, "XAU")}/confirm`);
  const newPreview = watch(page, `${trade(first, "XAU")}/preview`);
  await button(page, "Confirm buy").press("Enter");
  const rejection = await repricedResponse;
  expect(rejection.status()).toBe(409);
  expect((await rejection.json()).detail.outcome).toBe("not_filled");
  const replacement = await newPreview;
  expect(replacement.status()).toBe(200);
  expect((await replacement.json()).cash_delta).toBe("-5.83");
  await expect(button(page, "Confirm buy")).toBeEnabled();
  expect(facts(first, other).trades).toEqual(sold.trades);

  fixture("metal-clock", "expired");
  await selectTrade(page, first, "XAU");
  await expect(page.getByText("Daily price expired.")).toBeVisible();
  await expect(button(page, "Preview trade")).toHaveCount(0);
  const originalReplay = await page.request.post(confirmPath, {
    headers: await csrf(page),
    data: originalBody,
  });
  expect(originalReplay.status()).toBe(200);
  expect(await originalReplay.json()).toEqual(original);
  const final = facts(first, other);
  expect(final.trades).toEqual(sold.trades);
  expect(final.slots).toEqual([
    { utc_day: "2026-12-10", slot: 1, state: "complete" },
    { utc_day: "2026-12-11", slot: 1, state: "complete" },
  ]);
  await writeFile(
    join(evidence!, "metal-settlement.json"),
    JSON.stringify({ bought, sold, final }, null, 2),
    { flag: "wx" },
  );
});
