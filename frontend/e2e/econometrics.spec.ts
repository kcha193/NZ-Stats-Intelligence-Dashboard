import { expect, test } from "@playwright/test";
import { INFLATION_PAGE, TRACK_PAGE } from "../src/components/econometrics/inflationTestData";
import { BACKTEST, PAGE } from "../src/components/econometrics/testData";
import { STATIC } from "./mode";

// SYNTHETIC values. The internal routes are stubbed: no model runs and nothing outside is asked.
const ROOT = "**/api/internal/econometrics";
const open = async (page: import("@playwright/test").Page) => {
  await page.route("**/api/capabilities", (route) => route.fulfill({ json: { research_public: false, internal_drafts: true } }));
  await page.route(ROOT, (route) => route.fulfill({ json: PAGE }));
  await page.route(`${ROOT}/backtest/**`, (route) => route.fulfill({ json: BACKTEST }));
  await page.route(`${ROOT}/inflation`, (route) => route.fulfill({ json: INFLATION_PAGE }));
  await page.route(`${ROOT}/track-record`, (route) => route.fulfill({ json: TRACK_PAGE }));
  await page.route(`${ROOT}/refresh`, (route) => route.fulfill({ json: PAGE.status }));
  await page.goto("/econometrics");
  await expect(page.getByRole("heading", { level: 2, name: "Nowcast overview" })).toBeVisible();
};

test("the public site has no such page and no link to it", async ({ page }) => {
  test.skip(!STATIC, "Static build only.");
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Nowcasts", exact: true })).toHaveCount(0);
  expect((await page.goto("/econometrics"))?.status()).toBe(404);
});

for (const scheme of ["light", "dark"] as const) {
  test(`every section renders without a page error in ${scheme} mode`, async ({ page }) => {
    test.skip(STATIC, "Internal only.");
    const errors: string[] = [];
    const writes: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => { if (r.method() !== "GET") writes.push(new URL(r.url()).pathname); });
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    for (const name of ["Nowcast overview", "Economic momentum", "Economic regimes", "Model laboratory", "Nowcast revisions"]) {
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    }
    await expect(page.locator("canvas")).toHaveCount(3);
    expect(errors).toEqual([]);
    expect(new Set(writes)).toEqual(new Set(["/api/internal/econometrics/refresh"]));
  });
}

test("a phone needs no sideways scroll", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await page.setViewportSize({ width: 375, height: 800 });
  await open(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
});

test("the laboratory works from the keyboard", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await open(page);
  const lab = page.getByRole("region", { name: "Model laboratory" });
  await lab.getByRole("radio", { name: "GDP" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(lab.getByRole("radio", { name: "CPI" })).toBeChecked();
  await expect(lab.getByText(/Consumer prices: forecast against result/)).toBeVisible();
  await lab.getByRole("combobox", { name: "Model" }).selectOption("last");
  await expect(lab.getByRole("img", { name: /Last published figure and Training mean/ })).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`inflation and the track record open from the keyboard and keep their address in ${scheme} mode`, async ({ page }) => {
    test.skip(STATIC, "Internal only.");
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    await page.getByRole("radio", { name: "Nowcasts" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(page).toHaveURL(/view=inflation/);
    for (const name of ["Monthly prices", "Consumer prices, Dec 2026 quarter", "Chances of events", "On past quarters"]) {
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    }
    await expect(page.locator("canvas")).toHaveCount(3);
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("region", { name: "Waiting for a result", exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("radio", { name: "Track record" })).toBeChecked();
    expect(errors).toEqual([]);
  });
}

test("the new views need no sideways scroll on a phone", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await page.setViewportSize({ width: 375, height: 800 });
  await open(page);
  for (const [view, heading] of [["inflation", "Monthly prices"], ["track", "Waiting for a result"]]) {
    await page.goto(`/econometrics?view=${view}`);
    await expect(page.getByRole("heading", { level: 2, name: heading })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  }
});
