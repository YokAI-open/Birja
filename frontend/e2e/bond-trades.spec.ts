import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { portfolioId, signInNewUser } from "./helpers.js";

const root = fileURLToPath(new URL("../../", import.meta.url));
const api = "/api/v2/portfolios";
const treasury = "us-treasury-note-2029-10-15-4875";
const corporate = "northern-trust-note-2030-11-19-4150";
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const nav = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true });
const trade = (id: string, issue: string) => `${api}/${id}/bonds/${issue}/trade`;
const bondTradeRoute = (id: string, issue: string) => `/portfolios/${id}/trade/bonds/${issue}`;

type BondMarket = { issuer: string; state: string; price: Record<string, string> | null };
type BondTradeContext = { cash: string; held_face: string; bond: BondMarket };
type BondCash = {
  portfolio_id: string;
  issue_key: string;
  side: "buy" | "sell";
  face: string;
  clean_amount: string;
  accrued_interest: string;
  total: string;
  cash_before: string;
  cash_delta: string;
  cash_after: string;
  face_before: string;
  face_after: string;
  price: Record<string, string>;
};
type BondPreview = BondCash & { preview_token: string; valid_until: string };
type BondReceipt = BondCash & { trade_id: string; idempotency_key: string; executed_at: string };
type Publication = {
  issue_key: string;
  order_total: string;
  statement_total: string;
  observed_on: string;
};
type Publications = { as_of: string; publications: Publication[] };
type Measurement = {
  innerWidth: number;
  clientWidth: number;
  scrollWidth: number;
  devicePixelRatio: number;
  reducedMotion: boolean;
};

function fixture(operation: "bond-reprice" | "bond-clock", state?: "open" | "closed" | "stale") {
  expect(process.env.COMPOSE_PROJECT_NAME).toBe("birja-phase09-e2e-test");
  return execFileSync(
    "docker",
    [
      "compose",
      "exec",
      "-T",
      "backend",
      "python",
      "/e2e/stock-trade-fixture.py",
      operation,
      ...(state ? [state] : []),
    ],
    { cwd: root, encoding: "utf8", timeout: 20_000 },
  );
}

function artifact(info: TestInfo, name: string) {
  const directory = process.env.BIRJA_PHASE29_EVIDENCE;
  return directory ? join(directory, name) : info.outputPath(name);
}

async function context(page: Page, id: string, issue: string) {
  const response = await page.request.get(trade(id, issue));
  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toBe("no-store");
  return response.json() as Promise<BondTradeContext>;
}

async function createStrategy(page: Page) {
  await page.request.get("/api/v1/auth/csrf");
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === "bj_csrf")!;
  const response = await page.request.post(api, {
    headers: { "X-CSRF-Token": csrf.value, "Idempotency-Key": crypto.randomUUID() },
    data: { name: "Income strategy", description: "" },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

async function market(page: Page, issue: string, observedOn: string) {
  await nav(page, "Markets").click();
  await button(page, "Bonds").click();
  const search = page.getByRole("searchbox", { name: "Search bonds", exact: true });
  await search.fill(issue);
  const response = await page.request.get(`/api/v2/bonds/${issue}`);
  expect(response.status()).toBe(200);
  const detail = (await response.json()) as BondMarket;
  expect(detail.price).toMatchObject({ price_kind: "modeled", observed_on: observedOn });
  await page
    .getByRole("list", { name: "Bonds", exact: true })
    .getByRole("button", { name: new RegExp(detail.issuer.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) })
    .click();
  const link = page.getByRole("link", { name: `Trade ${detail.issuer}`, exact: true });
  await expect(link).toBeVisible();
  await link.click();
  return detail.issuer;
}

async function preview(page: Page, endpoint: string, side: "buy" | "sell", face: string) {
  const radio = page.getByRole("radio", { name: side === "buy" ? "Buy" : "Sell", exact: true });
  await radio.click();
  await expect(radio).toBeChecked();
  await page.getByRole("textbox", { name: "Face value", exact: true }).fill(face);
  const reply = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${endpoint}/preview`,
  );
  await button(page, "Preview trade").click();
  const response = await reply;
  expect(response.status()).toBe(200);
  await expect(button(page, `Confirm ${side}`)).toBeEnabled();
  return response.json() as Promise<BondPreview>;
}

async function confirm(page: Page, endpoint: string, side: "buy" | "sell") {
  const reply = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${endpoint}/confirm`,
  );
  await button(page, `Confirm ${side}`).click();
  const response = await reply;
  expect(response.status()).toBe(201);
  return response.json() as Promise<BondReceipt>;
}

function cashEvidence(quote: BondPreview) {
  const {
    portfolio_id,
    issue_key,
    side,
    face,
    clean_amount,
    accrued_interest,
    total,
    cash_before,
    cash_delta,
    cash_after,
    face_before,
    face_after,
    price,
  } = quote;
  return {
    portfolio_id,
    issue_key,
    side,
    face,
    clean_amount,
    accrued_interest,
    total,
    cash_before,
    cash_delta,
    cash_after,
    face_before,
    face_after,
    price,
  };
}

async function capturePreview(page: Page, info: TestInfo, name: string) {
  const samples = [];
  for (const width of [1280, 640, 375]) {
    await page.setViewportSize({ width, height: 900 });
    const confirmButton = button(page, "Confirm buy");
    await expect(confirmButton).toBeEnabled();
    await confirmButton.focus();
    await expect(confirmButton).toBeFocused();
    await confirmButton.scrollIntoViewIfNeeded();
    await expect(confirmButton).toBeInViewport();
    const measurement = await page.evaluate<Measurement>(`({
      innerWidth,
      clientWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth,
      devicePixelRatio,
      reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches
    })`);
    expect(measurement.innerWidth).toBe(width);
    expect(measurement.scrollWidth).toBeLessThanOrEqual(measurement.clientWidth);
    expect(measurement.reducedMotion).toBe(true);
    samples.push(measurement);
    await page.screenshot({ path: artifact(info, `${name}-${width}.png`), fullPage: true });
  }
  return samples;
}

test("isolated browser settles both bond categories in the chosen portfolio", async ({
  page,
}, info) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(10_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signInNewUser(page);
  const original = await portfolioId(page);
  const selected = await createStrategy(page);
  expect(original).not.toBe(selected);
  const seed = JSON.parse(
    await readFile(join(process.env.BIRJA_PHASE29_EVIDENCE!, "bond-publication.log"), "utf8"),
  ) as Publications;
  const treasurySeed = seed.publications.find((item) => item.issue_key === treasury)!;
  const corporateSeed = seed.publications.find((item) => item.issue_key === corporate)!;
  // Setup creates the strategy via the authenticated API. Reload its browser list.
  await page.reload();
  const treasuryIssuer = await market(page, treasury, treasurySeed.observed_on);
  await expect(
    page.getByRole("heading", { name: "Portfolio required", exact: true }),
  ).toBeVisible();
  const picker = page.getByRole("combobox", { name: "Trading portfolio", exact: true });
  await picker.selectOption(selected);
  await expect(page).toHaveURL(bondTradeRoute(selected, treasury));
  await expect(
    page.getByRole("heading", { name: `Trade ${treasuryIssuer}`, exact: true }),
  ).toBeVisible();
  const t = trade(selected, treasury);
  const fills = [];

  const old = await preview(page, t, "buy", "100");
  expect(old).toMatchObject({
    cash_before: "10000.00",
    total: treasurySeed.order_total,
    face_after: "100",
  });
  const swapped = JSON.parse(fixture("bond-reprice")) as Publications;
  const [replacement] = swapped.publications;
  expect(replacement.issue_key).toBe(treasury);
  expect(replacement.order_total).not.toBe(old.total);
  const rejected = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${t}/confirm`,
  );
  await button(page, "Confirm buy").click();
  const oldReply = await rejected;
  expect(oldReply.status()).toBe(409);
  expect(await oldReply.json()).toMatchObject({ detail: { code: "preview_changed" } });
  await expect(page.getByRole("status").filter({ hasText: "Price changed" })).toBeVisible();
  expect(await context(page, selected, treasury)).toMatchObject({
    cash: "10000.00",
    held_face: "0",
  });
  const newQuote = await preview(page, t, "buy", "100");
  expect(newQuote).toMatchObject({
    cash_before: "10000.00",
    total: replacement.order_total,
    face_after: "100",
  });
  const measurements = await capturePreview(page, info, "bond-preview");

  // Let the real server commit, then drop the response before the browser sees it.
  const firstConfirmation: { saved?: BondReceipt } = {};
  let confirmRequests = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === `${t}/confirm`) confirmRequests += 1;
  });
  await page.route(
    `**${t}/confirm`,
    async (route) => {
      const upstream = await route.fetch();
      expect(upstream.status()).toBe(201);
      firstConfirmation.saved = (await upstream.json()) as BondReceipt;
      await route.abort("failed");
    },
    { times: 1 },
  );
  await button(page, "Confirm buy").press("Enter");
  await expect(button(page, "Check trade")).toBeVisible();
  expect(firstConfirmation.saved).toMatchObject(cashEvidence(newQuote));
  const saved = firstConfirmation.saved!;
  const recovered = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${t}/receipts/${saved.idempotency_key}`,
  );
  await button(page, "Check trade").click();
  expect(await (await recovered).json()).toEqual(saved);
  expect(confirmRequests).toBe(1);
  const furtherConfirmationRequests = confirmRequests - 1;
  await expect(page.getByRole("heading", { name: "Bought", exact: true })).toBeFocused();
  await page.screenshot({ path: artifact(info, "bond-recovered-receipt-375.png"), fullPage: true });
  fills.push(saved);

  expect(await context(page, original, treasury)).toMatchObject({
    cash: "10000.00",
    held_face: "0",
  });
  expect(
    (
      await page.request.get(`${trade(original, treasury)}/receipts/${saved.idempotency_key}`)
    ).status(),
  ).toBe(404);
  await page
    .getByRole("region", { name: "Trade result", exact: true })
    .getByRole("link", { name: "Portfolio", exact: true })
    .click();
  const withBond = await page.request.get(`${api}/${selected}`);
  expect(withBond.status()).toBe(200);
  const portfolio = await withBond.json();
  expect(portfolio.unvalued_bond_count ?? 0).toBe(0);
  expect(portfolio).toMatchObject({
    cash: saved.cash_after,
    valuation_complete: true,
    holdings: [
      {
        asset_class: "bond",
        issue_key: treasury,
        quantity: "100.00000000",
        cost_basis: saved.total,
        current_value: replacement.statement_total,
        bond_mark: { state: "modeled", observed_on: replacement.observed_on },
      },
    ],
    pending_bond_cash: [],
  });
  await nav(page, "History").click();
  await expect(page.getByRole("heading", { name: "History", exact: true })).toBeVisible();
  const history = await page.request.get(`${api}/${selected}/event-history`);
  expect(history.status()).toBe(200);
  expect(await history.json()).toMatchObject({
    items: [
      {
        kind: "bond_trade",
        side: "buy",
        issue_key: treasury,
        face: "100.00000000",
        cash_delta: saved.cash_delta + "000000",
        effective_on: seed.as_of.slice(0, 10),
      },
    ],
  });

  await page.goto(bondTradeRoute(selected, treasury));
  await picker.selectOption(original);
  await expect(page).toHaveURL(bondTradeRoute(original, treasury));
  await expect(page.getByRole("heading", { name: "Bought", exact: true })).toHaveCount(0);
  await picker.selectOption(selected);
  await expect(page).toHaveURL(bondTradeRoute(selected, treasury));
  const sell = await preview(page, t, "sell", "100");
  const sold = await confirm(page, t, "sell");
  expect(sold).toMatchObject(cashEvidence(sell));
  expect(sold).toMatchObject({ cash_after: "10000.00", cash_delta: saved.total, face_after: "0" });
  fills.push(sold);

  await page.setViewportSize({ width: 1280, height: 900 });
  const corporateIssuer = await market(page, corporate, corporateSeed.observed_on);
  await picker.selectOption(selected);
  await expect(page).toHaveURL(bondTradeRoute(selected, corporate));
  await expect(
    page.getByRole("heading", { name: `Trade ${corporateIssuer}`, exact: true }),
  ).toBeVisible();
  const c = trade(selected, corporate);
  await page.getByRole("textbox", { name: "Face value", exact: true }).fill("1000");
  const invalidLot = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${c}/preview`,
  );
  await button(page, "Preview trade").click();
  const invalidLotResponse = await invalidLot;
  expect(invalidLotResponse.status()).toBe(422);
  expect(await invalidLotResponse.json()).toMatchObject({ detail: { code: "invalid_face" } });
  await expect(page.getByRole("alert").filter({ hasText: "minimum and increment" })).toBeVisible();
  const buyCorp = await preview(page, c, "buy", "2000");
  const boughtCorp = await confirm(page, c, "buy");
  expect(boughtCorp).toMatchObject(cashEvidence(buyCorp));
  expect(boughtCorp).toMatchObject({ total: corporateSeed.order_total, face_after: "2000" });
  fills.push(boughtCorp);
  await button(page, "Trade again").click();
  const sellCorp = await preview(page, c, "sell", "2000");
  const soldCorp = await confirm(page, c, "sell");
  expect(soldCorp).toMatchObject(cashEvidence(sellCorp));
  expect(soldCorp).toMatchObject({
    cash_after: "10000.00",
    cash_delta: boughtCorp.total,
    face_after: "0",
  });
  fills.push(soldCorp);
  expect(new Set(fills.map((fill) => fill.trade_id)).size).toBe(4);
  expect(await context(page, original, corporate)).toMatchObject({
    cash: "10000.00",
    held_face: "0",
  });

  try {
    fixture("bond-clock", "closed");
    await page.goto(bondTradeRoute(selected, treasury));
    await expect(page.getByText("Market closed.", { exact: true })).toBeVisible();
    const closedMark = (await context(page, selected, treasury)).bond.price;
    expect(closedMark?.price_kind).toBe("modeled");
    await expect(button(page, "Preview trade")).toHaveCount(0);
    fixture("bond-clock", "stale");
    await page.reload();
    expect((await context(page, selected, treasury)).bond).toMatchObject({
      state: "observation_expired",
      price: null,
    });
    await expect(
      page.getByText("The modeled price is out of date.", { exact: true }),
    ).toBeVisible();
    await expect(button(page, "Preview trade")).toHaveCount(0);
  } finally {
    fixture("bond-clock", "open");
  }

  await nav(page, "Markets").click();
  await button(page, "Crypto").click();
  await expect(
    page.getByRole("list", { name: "Crypto", exact: true }).getByRole("button", { name: /BTC/ }),
  ).toBeVisible();
  await button(page, "US stocks").click();
  await expect(
    page
      .getByRole("list", { name: "US stocks", exact: true })
      .getByRole("button", { name: /AAPL/ }),
  ).toBeVisible();
  // The record holds only synthetic finance and bounded fixture observations.
  await writeFile(
    artifact(info, "bond-browser-evidence.json"),
    JSON.stringify(
      {
        selected,
        original,
        fills,
        swapped,
        measurements,
        refusedOldTotal: old.total,
        droppedResponseRecovered: true,
        furtherConfirmationRequests,
        closedAndStaleRefused: true,
      },
      null,
      2,
    ),
    { flag: "wx", mode: 0o600 },
  );
});
