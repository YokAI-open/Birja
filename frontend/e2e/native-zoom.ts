import { chromium, expect, type Page } from "@playwright/test";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

export async function widths(
  page: Page,
): Promise<{ viewport: number; content: number; ratio: number }> {
  return await page.evaluate(`({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
    ratio: window.devicePixelRatio,
  })`);
}

export async function atNativeZoom<T>(
  source: Page,
  url: string,
  ready: (page: Page) => Promise<void>,
  check: (page: Page) => Promise<T>,
) {
  // This extension only sets the tab setting behind the Chromium Zoom menu.
  const tmp = await mkdtemp(join(tmpdir(), "birja-metal-native-zoom-"));
  const extension = join(tmp, "extension");
  try {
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
      await context.addCookies(await source.context().cookies());
      const page = context.pages()[0];
      await page.goto(url);
      await ready(page);
      const desktop = await widths(page);
      const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
      const zoom = await worker.evaluate(async (tabUrl) => {
        type BrowserTabs = {
          query(filter: Record<string, never>): Promise<{ id: number; url: string }[]>;
          setZoom(id: number, zoom: number): Promise<void>;
          getZoom(id: number): Promise<number>;
        };
        const tabs = (globalThis as unknown as { chrome: { tabs: BrowserTabs } }).chrome.tabs;
        const tab = (await tabs.query({})).find((candidate) => candidate.url === tabUrl);
        if (!tab) throw new Error("Native Chromium tab was not found");
        await tabs.setZoom(tab.id, 2);
        return await tabs.getZoom(tab.id);
      }, page.url());
      expect(zoom).toBe(2);
      await expect
        .poll(async () => (await widths(page)).viewport)
        .toBeLessThan(desktop.viewport * 0.6);
      const doubled = await widths(page);
      expect(desktop.content).toBeLessThanOrEqual(desktop.viewport);
      expect(doubled.content).toBeLessThanOrEqual(doubled.viewport);
      expect(doubled.ratio).toBe(desktop.ratio * 2);
      const result = await check(page);
      const layout = await widths(page);
      expect(layout.content).toBeLessThanOrEqual(layout.viewport);
      const cdp = await context.newCDPSession(page);
      const screenshot = await cdp.send("Page.captureScreenshot", {
        format: "png",
        fromSurface: true,
        captureBeyondViewport: false,
      });
      await cdp.detach();
      const png = Buffer.from(screenshot.data, "base64");
      expect(png.readUInt32BE(16)).toBe(layout.viewport * layout.ratio);
      return { png, desktop, zoom, doubled, layout, result };
    } finally {
      await context.close();
    }
  } finally {
    await rm(tmp, { recursive: true });
  }
}
