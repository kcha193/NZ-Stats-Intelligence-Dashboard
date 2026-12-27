import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { InstitutionOutlook as Outlook, OutlookMeasure } from "@/api/bank";
import { outlookOption } from "@/charts/outlook";
import { TEST_THEME } from "@/charts/theme";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import { InstitutionOutlook } from "./InstitutionOutlook";

vi.mock("@/charts/EChart", () => ({ EChart: ({ ariaLabel }: { ariaLabel: string }) => <div role="img" aria-label={ariaLabel} /> }));

/** SYNTHETIC: fictitious institutions and invented values. */
const CPI: OutlookMeasure = {
  key: "cpi_inflation:annual", indicator: "cpi_inflation", title: "Annual CPI inflation", definition: "SYNTHETIC definition.", unit: "percent", decimals: 1,
  actual_source: "Stats NZ", actuals: [{ period: "2026-06", value: 7.1 }, { period: "2026-09", value: 7.2 }],
  paths: [
    { key: "example_a", name: "Example Bank A", kind: "bank", published_on: "2026-11-01", points: [{ period: "2026-12", value: 7.4 }] },
    { key: "example_ref", name: "Example Central Bank", kind: "central_bank", published_on: "2026-12-01", points: [{ period: "2026-09", value: 7.3 }, { period: "2026-12", value: 7.5 }, { period: "2027-03", value: 7.6 }] },
  ],
};
const cover = (key: string, name: string, state: Outlook["coverage"][number]["state"], reason: string | null = null) =>
  ["gdp", "cpi_inflation", "unemployment", "ocr"].map((indicator) => ({
    institution_key: key, institution_name: name, kind: "bank" as const, indicator, state, figures: state === "current" ? 3 : 0,
    published_on: state === "current" ? "2026-11-01" : null, reason,
  }));
const DATA: Outlook = {
  measures: [CPI],
  coverage: [...cover("example_a", "Example Bank A", "current"), ...cover("example_b", "Example Bank B", "not_permitted", "SYNTHETIC reason.")],
};
const ON = { "/api/capabilities": { internal_drafts: true } };
const ROUTE = "/api/internal/bank-intelligence/outlook";

it("puts the official result beside each institution's own forecasts and leaves gaps as gaps", async () => {
  mockApi({ ...ON, [ROUTE]: DATA });
  renderWithProviders(<InstitutionOutlook />);
  const table = await screen.findByRole("region", { name: "Annual CPI inflation, by quarter" });
  const rows = within(table).getAllByRole("row").map((r) => r.textContent);
  expect(rows[0]).toBe("SourceSep 2026 (official)Dec 2026Mar 2027");
  expect(rows[1]).toBe("Stats NZ7.2%not yet publishednot yet published");
  expect(rows[2]).toBe("Example Bank APublished 1 Nov 2026–7.4%–");
  expect(rows[3]).toBe("Example Central BankPublished 1 Dec 20267.3% forecast7.5%7.6%");
});

it("says when only references forecast a measure, and never calls that a consensus", async () => {
  mockApi({ ...ON, [ROUTE]: { ...DATA, measures: [{ ...CPI, paths: [CPI.paths[1]] }] } });
  renderWithProviders(<InstitutionOutlook />);
  expect(await screen.findByText(/no consensus to show/)).toBeInTheDocument();
  expect(screen.queryByText(/Median/)).not.toBeInTheDocument();
});

it("shows what is held for every institution, and an indicator with nothing says so", async () => {
  mockApi({ ...ON, [ROUTE]: DATA });
  renderWithProviders(<InstitutionOutlook />);
  const table = await screen.findByRole("region", { name: "Forecast coverage" });
  expect(within(table).getAllByText("No access")).toHaveLength(4);
  expect(screen.getByText("No access: SYNTHETIC reason.")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("radio", { name: "GDP" }));
  expect(screen.getByText(/No institution has a current, verified forecast/)).toBeInTheDocument();
});

it("asks for nothing and shows nothing while internal analysis is off", async () => {
  const fetch = mockApi({ "/api/capabilities": { internal_drafts: false }, [ROUTE]: DATA });
  const { container } = renderWithProviders(<InstitutionOutlook />);
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  expect(fetch.mock.calls.every(([u]) => !String(u).includes("bank-intelligence"))).toBe(true);
  expect(container.textContent).toBe("");
});

it("draws one axis, one solid official line and a dashed line for each institution, coloured by its kind", () => {
  const o = outlookOption(CPI, TEST_THEME) as { yAxis: unknown; series: { name: string; data: (number | null)[]; lineStyle: { type: string; color: string } }[] };
  expect(Array.isArray(o.yAxis)).toBe(false);
  expect(o.series.map((s) => [s.name, s.lineStyle.type, s.lineStyle.color])).toEqual([
    ["Official", "solid", TEST_THEME.text], ["Example Bank A", "dashed", TEST_THEME.series[0]], ["Example Central Bank", "dashed", TEST_THEME.series[1]],
  ]);
  expect(o.series[0].data).toEqual([7.1, 7.2, null, null]);
  const only = outlookOption({ ...CPI, paths: [CPI.paths[1]] }, TEST_THEME) as typeof o;
  expect(only.series[1].lineStyle.color).toBe(TEST_THEME.series[1]);
});

it("escapes an institution's name in the tooltip", () => {
  const o = outlookOption({ ...CPI, paths: [{ ...CPI.paths[0], name: "<b>x</b>" }] }, TEST_THEME) as { tooltip: { formatter: (p: { dataIndex: number }) => string } };
  expect(o.tooltip.formatter({ dataIndex: 2 })).toContain("&lt;b&gt;x&lt;/b&gt;");
});
