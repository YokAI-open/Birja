import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { expect, type Page } from "@playwright/test";
import type { TradeReceipt } from "./phase25-review-capture.js";

// frontend/e2e/ -> repo root, where docker-compose.yml lives.
const repoRoot = fileURLToPath(new URL("../../", import.meta.url));

const escapeRegExp = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Dev email backend prints "DEV EMAIL to=<email> code=<6 digits>" to the backend log.
 * Reading it with a fixed-argv docker call is the only retrieval path: no debug route exists.
 */
export async function readCodeFromLogs(email: string, previous?: string): Promise<string> {
  const pattern = new RegExp(`DEV EMAIL to=${escapeRegExp(email)} code=(\\d{6})`, "g");
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    const logs = execFileSync(
      "docker",
      ["compose", "logs", "--no-color", "--since", "5m", "backend"],
      {
        cwd: repoRoot,
        encoding: "utf8",
      },
    );
    const last = [...logs.matchAll(pattern)].at(-1);
    if (last?.[1] && last[1] !== previous) {
      return last[1];
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`No sign-in code found in backend logs for ${email}`);
}

/** Signs a brand-new throwaway user in through the UI and returns their email. */
export async function signInNewUser(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send code" }).click();
  const code = await readCodeFromLogs(email);
  await page.getByLabel("6-digit code").fill(code);
  await page.getByRole("button", { name: "Sign in" }).click();
  // The click does not wait for verification's fetch or route transition.
  // Callers may immediately navigate; prove authentication completed first.
  await expect(page.getByRole("heading", { name: "Markets", exact: true })).toBeVisible();
  return email;
}

/** Resolve only the actual sole owned active root created for this test user. */
export async function portfolioId(page: Page): Promise<string> {
  const response = await page.request.get("/api/v2/portfolios");
  expect(response.status()).toBe(200);
  const roots = await response.json();
  expect(roots).toHaveLength(1);
  expect(roots[0].id).toMatch(/^[1-9]\d*$/);
  return roots[0].id;
}

export async function portfolioApi(page: Page, suffix = ""): Promise<string> {
  return `/api/v2/portfolios/${await portfolioId(page)}${suffix}`;
}

// Fake prices move on each minute boundary, so a legitimate price_changed can happen between
// preview and confirm (TRADE-05). Confirm again, bounded to 3 attempts.
export async function confirmUntilFilled(
  page: Page,
  button: "Confirm buy" | "Confirm sell",
): Promise<TradeReceipt> {
  const filled = page.getByRole("heading", { name: "Order filled" });
  const changed = page.getByText("Price updated. Please review again.");
  const endpoint = await portfolioApi(page, "/trades");
  for (let attempt = 0; attempt < 3; attempt++) {
    const reply = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === endpoint && response.request().method() === "POST",
    );
    await page.getByRole("button", { name: button }).click();
    const result = await reply;
    await expect(filled.or(changed)).toBeVisible();
    if (result.status() === 201) {
      await expect(filled).toBeFocused();
      return result.json();
    }
    expect(result.status()).toBe(409);
    expect((await result.json()).detail.code).toBe("price_changed");
  }
  throw new Error(`${button} did not fill after 3 attempts`);
}
