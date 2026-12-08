import { execFileSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { portfolioId, signInNewUser } from "./helpers.js";

const root = fileURLToPath(new URL("../../", import.meta.url));
const api = "/api/v2/portfolios";
const treasury = "fixture-treasury-coupon";
const corporate = "fixture-corporate-redemption";
const issuer = "Fixture corporate bond";

function compose(...args: string[]) {
  expect(process.env.COMPOSE_PROJECT_NAME).toBe("birja-phase09-e2e-test");
  expect(new URL(process.env.E2E_BASE_URL ?? "").hostname).toBe("localhost");
  const evidence = process.env.BIRJA_PHASE30_EVIDENCE;
  expect(evidence).toMatch(/^\/tmp\/birja-phase09-browser-[a-zA-Z0-9_-]+$/);
  expect(process.env.COMPOSE_FILE).toBe(`${root}docker-compose.yml:${evidence}/override.yml`);
  expect(process.env.COMPOSE_ENV_FILES).toBe(`${evidence}/synthetic.env`);
  return execFileSync("docker", ["compose", ...args], {
    cwd: root,
    encoding: "utf8",
    timeout: 65_000,
  });
}

function fixture(action: "seed" | "facts" | "capture", selected: string, closing: string) {
  return JSON.parse(
    compose(
      "exec",
      "-T",
      "backend",
      "python",
      "/e2e/stock-trade-fixture.py",
      "bond-settlement-" + action,
      selected,
      closing,
    ),
  );
}

async function csrf(page: Page) {
  expect((await page.request.get("/api/v1/auth/csrf")).status()).toBe(204);
  const cookie = (await page.context().cookies()).find(({ name }) => name === "bj_csrf");
  expect(cookie).toBeDefined();
  return { "X-CSRF-Token": cookie!.value };
}

async function newPortfolio(page: Page, name: string) {
  const response = await page.request.post(api, {
    headers: { ...(await csrf(page)), "Idempotency-Key": crypto.randomUUID() },
    data: { name, description: "" },
  });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

async function json(page: Page, url: string) {
  const response = await page.request.get(url);
  expect(response.status()).toBe(200);
  return response.json();
}

function cents(input: string) {
  const match = /^(\d+)(?:\.(\d{1,2})0*)?$/.exec(input);
  expect(match).not.toBeNull();
  return BigInt(match![1]) * 100n + BigInt((match![2] ?? "").padEnd(2, "0"));
}

function artifact(info: TestInfo, file: string) {
  return join(process.env.BIRJA_PHASE30_EVIDENCE ?? info.outputDir, file);
}

async function reflow(page: Page, info: TestInfo, view: string, label: string) {
  const result = [];
  for (const width of [1280, 640, 375]) {
    await page.setViewportSize({ width, height: 900 });
    const control = page.getByRole("combobox", { name: label });
    await expect(control).toBeVisible();
    await control.focus();
    await expect(control).toBeFocused();
    await expect(control).toBeInViewport();
    const metrics = await page.evaluate<{
      width: number;
      scrollWidth: number;
      reducedMotion: boolean;
    }>(
      `({
        width: innerWidth,
        scrollWidth: document.documentElement.scrollWidth,
        reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches
      })`,
    );
    expect(metrics).toMatchObject({ width, reducedMotion: true });
    expect(metrics.scrollWidth).toBeLessThanOrEqual(width);
    result.push(metrics);
    await page.screenshot({ path: artifact(info, `bond-${view}-${width}.png`), fullPage: true });
  }
  return result;
}

test("isolated scheduler reconciles adjusted coupon and par in the compiled private workspace", async ({
  page,
}, info) => {
  test.setTimeout(180_000);
  page.setDefaultTimeout(10_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signInNewUser(page);
  const sibling = await portfolioId(page);
  const selected = await newPortfolio(page, "Coupon and maturity");
  const closing = await newPortfolio(page, "Frozen bond test");
  const route = `/portfolios/${selected}`;
  const scoped = `${api}/${selected}`;

  compose("stop", "scheduler");
  try {
    const seed = fixture("seed", selected, closing);
    const closed = await page.request.delete(`${api}/${closing}`, {
      headers: await csrf(page),
      data: {
        intent_key: crypto.randomUUID(),
        confirmation_name: "Frozen bond test",
        policy_version: "freeze_at_closure_v1",
      },
    });
    expect(closed.status()).toBe(200);
    expect(await closed.json()).toEqual({ portfolio_id: closing, state: "closed" });
    const originals = fixture("facts", selected, closing);
    expect(originals.closed_at).toBeTruthy();
    expect(originals.receipts).toEqual([]);
    const pending = await json(page, scoped);
    expect(pending).toMatchObject({
      valuation_complete: true,
      holdings: [
        {
          issue_key: corporate,
          quantity: "2000.00000000",
          current_value: "2000.00",
          cost_basis: seed.issues.corporate.cost_basis,
          bond_mark: { state: "principal_due" },
        },
      ],
    });
    expect(pending.pending_bond_cash).toHaveLength(3);
    expect(pending.pending_bond_cash).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          issue_key: treasury,
          kind: "coupon",
          amount: "2.44",
          included_in_holding_value: false,
        }),
        expect.objectContaining({
          issue_key: corporate,
          kind: "coupon",
          amount: "41.50",
          included_in_holding_value: false,
        }),
        expect.objectContaining({
          issue_key: corporate,
          kind: "principal",
          amount: "2000.00",
          included_in_holding_value: true,
        }),
      ]),
    );
    const dailyUrl = `${api}/value-history`;
    const series = async () => {
      const history = await json(page, dailyUrl);
      return history.portfolios.find(
        (item: { portfolio_id: string }) => item.portfolio_id === selected,
      ).points;
    };
    const older = (await series())[0];
    expect(older).toMatchObject({ total_value: "10000.00", valuation_complete: true });
    await page.goto(route);
    await page.getByRole("combobox", { name: "Filter holdings" }).selectOption("bond");
    const held = page.getByLabel(`Pending payments for ${issuer}`);
    await expect(held.getByText("$41.50", { exact: true })).toBeVisible();
    await expect(held.getByText("$2,000.00", { exact: true })).toBeVisible();
    const detached = page.getByRole("region", { name: "Pending bond cash" });
    await expect(detached.getByText("$2.44", { exact: true })).toBeVisible();
    const portfolioReflow = await reflow(page, info, "portfolio-pending", "Filter holdings");

    // The existing application scheduler runs on its enrolled PostgreSQL
    // identity. No one-off posting function is called from the browser harness.
    compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "60", "scheduler");
    await expect
      .poll(async () => (await json(page, scoped)).pending_bond_cash, { timeout: 25_000 })
      .toEqual([]);
    const settled = await json(page, scoped);
    expect(settled.holdings).toEqual([]);
    expect(settled.total_value).toBe(pending.total_value);
    expect(cents(settled.cash) - cents(pending.cash)).toBe(204394n);
    const posted = fixture("capture", selected, closing);
    expect(posted.closed_cash).toBe(originals.closed_cash);
    expect(posted.receipts).toHaveLength(3);
    expect(
      posted.receipts.every(
        (receipt: { portfolio_id: number }) => String(receipt.portfolio_id) === selected,
      ),
    ).toBe(true);
    const principal = posted.receipts.find(
      (receipt: { kind: string }) => receipt.kind === "principal",
    );
    expect(cents(principal.face_after)).toBe(0n);
    expect(cents(principal.basis_after)).toBe(0n);
    expect(cents(principal.basis_before)).toBe(cents(seed.issues.corporate.cost_basis));
    const points = await series();
    expect(points[0]).toEqual(older);
    expect(points.at(-1)).toMatchObject({
      total_value: settled.total_value,
      valuation_complete: true,
    });
    expect(points).toHaveLength(2);
    expect(await json(page, `${api}/${sibling}`)).toMatchObject({
      cash: "10000.00",
      holdings: [],
      pending_bond_cash: [],
    });
    expect((await page.request.get(`${api}/${closing}/event-history`)).status()).toBe(404);
    const frozenOrder = await page.request.post(
      `${api}/${closing}/bonds/${corporate}/trade/preview`,
      {
        headers: await csrf(page),
        data: { side: "buy", face: "2000" },
      },
    );
    expect(frozenOrder.status()).toBe(404);

    const events = `${scoped}/event-history?asset=bond`;
    const first = await json(page, events + "&limit=1");
    expect(first.items).toMatchObject([
      {
        kind: "principal",
        issue_key: corporate,
        cash_delta: "2000.00000000",
        effective_on: seed.issues.corporate.due_on,
        retired_cost_basis: seed.issues.corporate.cost_basis + "000000",
      },
    ]);
    const second = await json(
      page,
      events + "&limit=1&cursor=" + encodeURIComponent(first.next_cursor),
    );
    expect(second.items).toMatchObject([
      {
        kind: "coupon",
        issue_key: corporate,
        cash_delta: "41.50000000",
        effective_on: seed.issues.corporate.due_on,
        recorded_at: first.items[0].recorded_at,
      },
    ]);
    expect(first.items[0].id).not.toBe(second.items[0].id);
    const coupons = await json(page, events + "&activity=coupon");
    expect(coupons.items).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          issue_key: treasury,
          cash_delta: "2.44000000",
          effective_on: seed.issues.treasury.due_on,
        }),
        expect.objectContaining({ issue_key: corporate, cash_delta: "41.50000000" }),
      ]),
    );
    await page.goto(route + "/history");
    const asset = page.getByRole("combobox", { name: "Filter assets" });
    await asset.selectOption("bond");
    await expect(page.getByText("+$2,000.00", { exact: true })).toBeVisible();
    await expect(page.getByText("+$41.50", { exact: true })).toBeVisible();
    await expect(page.getByText("+$2.44", { exact: true })).toBeVisible();
    const historyReflow = await reflow(page, info, "settled-history", "Filter assets");
    await page.getByRole("combobox", { name: "Filter activity" }).selectOption("principal");
    await expect(page.getByText("+$2,000.00", { exact: true })).toBeVisible();
    await expect(page.getByText("+$41.50", { exact: true })).toHaveCount(0);

    compose(
      "up",
      "--force-recreate",
      "--no-deps",
      "--no-build",
      "-d",
      "--wait",
      "--wait-timeout",
      "60",
      "scheduler",
    );
    expect(fixture("facts", selected, closing)).toEqual(posted);
    await writeFile(
      artifact(info, "bond-payment-evidence.json"),
      JSON.stringify(
        {
          seed,
          pending,
          settled,
          points,
          posted,
          first: first.items,
          second: second.items,
          portfolioReflow,
          historyReflow,
          nativeZoomVerified: false,
        },
        null,
        2,
      ),
      { flag: "wx", mode: 0o600 },
    );
  } finally {
    compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "60", "scheduler");
  }
});
