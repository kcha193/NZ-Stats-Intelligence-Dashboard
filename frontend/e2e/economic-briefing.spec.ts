import { expect, test, type Page } from "@playwright/test";
import { EARLIER, LOOK_BACK, PAGE } from "../src/components/briefing/testData";
import { STATIC } from "./mode";

// SYNTHETIC: fictitious figures and institutions. The internal routes are stubbed; no model or outside request is made.
const open = async (page: Page, body: unknown = PAGE) => {
  await page.route("**/api/capabilities", (route) => route.fulfill({ json: { research_public: false, internal_drafts: true } }));
  await page.route("**/api/internal/briefing", (route) => route.fulfill({ json: body }));
  await page.route("**/api/internal/briefing/history", (route) => route.fulfill({ json: EARLIER }));
  await page.route("**/api/internal/briefing/developments?*", (route) => route.fulfill({ json: LOOK_BACK }));
  await page.route("**/api/internal/briefing/refresh", (route) => route.fulfill({ json: PAGE.status }));
  await page.goto("/briefing");
  await expect(page.getByRole("heading", { level: 2, name: "Sources and method" })).toBeVisible();
};

test("the public site has no such page and no link to it", async ({ page }) => {
  test.skip(!STATIC, "Static build only.");
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Briefing", exact: true })).toHaveCount(0);
  for (const path of ["/briefing", "/briefing/1"]) expect((await page.goto(path))?.status()).toBe(404);
});

for (const scheme of ["light", "dark"] as const) {
  test(`every section renders in ${scheme} mode, and opening it writes nothing but one request to compare`, async ({ page }) => {
    test.skip(STATIC, "Internal only.");
    const errors: string[] = [], writes: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => { if (r.method() !== "GET") writes.push(new URL(r.url()).pathname); });
    await page.emulateMedia({ colorScheme: scheme });
    await open(page);
    for (const name of ["Executive summary", "What has changed", "Reading them together", "The economy, area by area", "Forecasts, revisions and surprises", "What it could mean for retail banking", "What comes next", "Look back", "Sources and method"]) {
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    }
    expect([errors, writes]).toEqual([[], ["/api/internal/briefing/refresh"]]);
  });
}

test("a phone needs no sideways scroll, closed or with all evidence open", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await page.setViewportSize({ width: 375, height: 800 });
  await open(page);
  const spill = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(await spill()).toBeLessThanOrEqual(1);
  await page.evaluate(() => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
  expect(await spill()).toBeLessThanOrEqual(1);
});

test("evidence opens from the keyboard", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await open(page);
  await page.getByText("Evidence for the summary").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Stored as vintage 9").first()).toBeVisible();
});

test("without a local model the briefing is whole and says there is none", async ({ page }) => {
  test.skip(STATIC, "Internal only.");
  await open(page, { ...PAGE, briefing: { ...PAGE.briefing, readings: { ...PAGE.briefing!.readings, state: "not_configured", items: [], model: null } } });
  await expect(page.getByText(/No local AI model is set up/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Executive summary" })).toContainText("7.7%");
});
