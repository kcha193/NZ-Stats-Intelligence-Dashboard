import { expect, test } from "@playwright/test";
import { RICH, THIN } from "../src/components/intelligence/testData";
import { OUTLOOK } from "../src/components/outlook/bank/testData";
import { STATIC } from "./mode";

// SYNTHETIC: fictitious institutions and values. The internal routes are stubbed; no model or outside request is made.
const BASE = "**/api/internal/bank-intelligence";
const open = async (page: import("@playwright/test").Page, body: unknown) => {
  await page.route("**/api/capabilities", (route) => route.fulfill({ json: { research_public: false, internal_drafts: true } }));
  await page.route(`${BASE}/outlook`, (route) => route.fulfill({ json: OUTLOOK }));
  await page.route(`${BASE}/intelligence`, (route) => route.fulfill({ json: body }));
  await page.goto("/forecasts");
  await expect(page.getByRole("heading", { level: 2, name: "Forecast revisions" })).toBeVisible();
};

test("the public site has no such page and no link to it", async ({ page }) => {
  test.skip(!STATIC, "Static build only.");
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Forecasts", exact: true })).toHaveCount(0);
  expect((await page.goto("/forecasts"))?.status()).toBe(404);
});

for (const scheme of ["light", "dark"] as const) {
  test(`every section renders without a page error in ${scheme} mode`, async ({ page }) => {
    test.skip(STATIC, "Internal only.");
    const errors: string[] = [];
    const writes: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => { if (r.method() !== "GET") writes.push(r.url()); });
    await page.emulateMedia({ colorScheme: scheme });
    await open(page, RICH);
    for (const name of ["What the figures say", "Forecasts beside official results", "Forecast revisions", "Economic surprises", "Forecast accuracy", "Consensus and disagreement", "What this rests on"]) {
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    }
    expect(await page.locator("canvas").count()).toBeGreaterThanOrEqual(4);
    expect([errors, writes]).toEqual([[], []]);
  });
}

test("thin data gives sentences instead of charts, and a phone needs no sideways scroll", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await page.setViewportSize({ width: 375, height: 800 });
  await open(page, THIN);
  await expect(page.getByText(/Too few results to judge accuracy/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
});

test("the indicator control works from the keyboard and drives every section", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await open(page, THIN);
  await page.getByRole("radio", { name: "CPI" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText(/no revision can be shown/)).toBeVisible();
  await expect(page.getByText(/no surprise to measure/)).toBeVisible();
});
