import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import App from "@/App";
import { RICH, THIN } from "@/components/intelligence/testData";
import { errorsOption, surpriseOption, vintageOption } from "@/charts/intelligence";
import { TEST_THEME } from "@/charts/theme";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import ForecastIntelligence from "./ForecastIntelligence";

vi.mock("@/charts/EChart", () => ({ EChart: ({ ariaLabel }: { ariaLabel: string }) => <div role="img" aria-label={ariaLabel} /> }));
afterEach(() => vi.unstubAllEnvs());

const ROUTE = "/api/internal/bank-intelligence/intelligence";
const show = (body: unknown, on = true) => {
  const fetch = mockApi({ "/api/capabilities": { internal_drafts: on }, [ROUTE]: body, "/api/refresh/status": { mode: "off", state: "never", failures: [], pending: [], latest: [] } });
  renderWithProviders(<ForecastIntelligence />);
  return fetch;
};
const region = (name: string) => screen.findByRole("region", { name });

it("says in words what thin data cannot support, and draws nothing for it", async () => {
  show(THIN);
  const accuracy = await region("Forecast accuracy");
  expect(accuracy).toHaveTextContent("Too few results to judge accuracy: 1 forecast has met a result, and an average needs 8 quarters at the same horizon.");
  expect(accuracy).toHaveTextContent("There is no ranking of institutions");
  expect(within(accuracy).queryByRole("img")).not.toBeInTheDocument();
  expect(await region("Consensus and disagreement")).toHaveTextContent("so there is no consensus and no measure of disagreement");
  const surprises = await region("Economic surprises");
  expect(surprises).toHaveTextContent("Not enough history: 0 earlier, 8 needed");
  expect(surprises).toHaveTextContent("Not calculated. SYNTHETIC reason");
  expect(within(surprises).queryByRole("img")).not.toBeInTheDocument();
});

it("explains why there is no AI text and still states the calculated facts with their sources", async () => {
  show(THIN);
  const insights = await region("What the figures say");
  expect(insights).toHaveTextContent("no source of these forecasts has given permission for a language model to read them");
  expect(insights).toHaveTextContent("0.2 points above the forecast of 7.0%.Source: Example Central Bank, document of 9 December 2026; Stats NZ");
  expect(screen.queryByRole("list", { name: "AI economic insights" })).not.toBeInTheDocument();
});

it("keeps fact and AI interpretation apart, with the source and model of each", async () => {
  show(RICH);
  const item = within(await screen.findByRole("list", { name: "AI economic insights" })).getByRole("listitem");
  expect(item).toHaveTextContent("AI interpretation: SYNTHETIC: this may suggest firmer price pressures.");
  expect(item).toHaveTextContent("The first sentence is calculated. Interpretation written by example-local-model on 27 Dec 2026");
});

it("shows changes as signed numbers, marks large ones in words, and never calls a new quarter a revision", async () => {
  show(THIN);
  const table = await region("Annual CPI inflation, changes by publication");
  const rows = within(table).getAllByRole("row").map((r) => Array.from(r.children, (c) => c.textContent));
  expect(rows).toHaveLength(2); // the first publication held has nothing before it to be compared with
  expect(rows[1]).toEqual(["9 Dec 2026", "0.0", "+0.5* (large)", "\u22120.1", "new"]);
  await userEvent.setup().click(screen.getByRole("radio", { name: "Levels" }));
  expect(await region("Annual CPI inflation, levels by publication")).toHaveTextContent("7.3%");
});

it("lets an earlier publication be chosen", async () => {
  show(THIN);
  expect(await screen.findByRole("img", { name: /forecasts published 2 Sep 2026 and 9 Dec 2026/ })).toBeInTheDocument();
  await userEvent.setup().selectOptions(screen.getByRole("combobox", { name: "Forecast published" }), "2026-09-02");
  expect(screen.getByRole("img", { name: /: Example Central Bank, forecast published 2 Sep 2026$/ })).toBeInTheDocument();
});

it("gives every statistic its sample and interval once there is enough", async () => {
  show(RICH);
  const row = within(await region("Annual CPI inflation: accuracy")).getByRole("row", { name: /Example Central Bank/ });
  expect(within(row).getAllByRole("cell").map((c) => c.textContent)).toEqual(["24", "+0.12", "0.340.25 to 0.44", "0.45", "0.30", "15 of 22", "0.71×"]);
  expect(screen.getByText(/on the same 12 quarters, from smallest average error: Example Bank A \(0\.31\)/)).toBeInTheDocument();
});

it("compares with the latest figure on request", async () => {
  show(THIN);
  const table = await region("Annual CPI inflation: scored forecasts");
  expect(within(table).getAllByRole("cell").map((c) => c.textContent).slice(3, 5)).toEqual(["7.0%first published", "+0.1"]);
  await userEvent.setup().click(screen.getByRole("radio", { name: "Latest figure" }));
  expect(within(table).getAllByRole("cell").map((c) => c.textContent).slice(3, 5)).toEqual(["7.2%latest", "\u22120.1"]);
});

it("names a consensus only from three banks and says when there are fewer", async () => {
  show(RICH);
  const rows = within(await region("Annual CPI inflation: banks together")).getAllByRole("row").slice(1);
  expect(rows[0]).toHaveTextContent("Consensus4 banks, oldest 56 days7.30%7.40%7.0% to 8.0%7.15 to 7.55%0.43");
  expect(rows[0]).toHaveTextContent("Beside them: Example Central Bank 7.3%");
  expect(rows[1]).toHaveTextContent("Two banks, a comparison2 banks, oldest 56 days––7.0% to 7.2%––");
  expect(rows[2]).toHaveTextContent("One bank, not a consensus1 bank, oldest 56 days–––––");
  expect(screen.getByText("Left out as older than 180 days: Example Bank E.")).toBeInTheDocument();
});

it("an indicator with nothing says so in every section", async () => {
  show(THIN);
  await screen.findByRole("region", { name: "Forecast revisions" });
  await userEvent.setup().click(screen.getByRole("radio", { name: "GDP" }));
  expect(await region("Forecast revisions")).toHaveTextContent("no revision can be shown");
  expect(await region("Economic surprises")).toHaveTextContent("no surprise to measure");
});

it("waits for the outlook, so that no section is pushed down after it has been read", async () => {
  let release: (v: unknown) => void = () => {};
  const held = new Promise((r) => { release = r; });
  mockApi({ "/api/capabilities": { internal_drafts: true }, [ROUTE]: THIN });
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/outlook")) await held;
    return answer(input, init);
  });
  renderWithProviders(<ForecastIntelligence />);
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByRole("heading", { name: "Forecast revisions" })).not.toBeInTheDocument();
  release(null);
  expect(await screen.findByRole("heading", { name: "Forecast revisions" })).toBeInTheDocument();
});

it("says that the Reserve Bank sets the cash rate it forecasts, and only there", async () => {
  const rate = { ...THIN.measures[0], key: "ocr:quarterly_average", indicator: "ocr", title: "Official Cash Rate, quarterly average", decimals: 2 } as (typeof THIN.measures)[number];
  mockApi({ "/api/capabilities": { internal_drafts: true }, [ROUTE]: { ...THIN, measures: [...THIN.measures, rate] }, "/api/internal/bank-intelligence/outlook": { measures: [], coverage: [] } });
  renderWithProviders(<ForecastIntelligence />);
  await screen.findByRole("heading", { name: "Forecast revisions" });
  expect(screen.queryByText(/sets this rate itself/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("radio", { name: "OCR" }));
  expect(screen.getByText(/sets this rate itself/)).toBeInTheDocument();
});

it("asks for nothing while internal analysis is off, and says why the page is empty", async () => {
  const fetch = show(THIN, false);
  expect(await screen.findByText(/exists only on a local server with internal analysis switched on/)).toBeInTheDocument();
  expect(fetch.mock.calls.map(([url]) => String(url)).filter((u) => u.includes("internal"))).toEqual([]);
});

it("is in the navigation only where the internal pages exist", async () => {
  mockApi({ "/api/capabilities": { internal_drafts: true }, [ROUTE]: THIN });
  const on = renderWithProviders(<App />, { route: "/forecasts" });
  expect((await screen.findAllByRole("link", { name: "Forecasts" })).length).toBeGreaterThan(0);
  expect(await screen.findByRole("heading", { level: 1, name: "Forecast intelligence" })).toBeInTheDocument();
  on.unmount();
  mockApi({ "/api/capabilities": { internal_drafts: false } });
  renderWithProviders(<App />, { route: "/calendar" });
  expect(await screen.findAllByRole("link", { name: "Outlook" })).not.toHaveLength(0);
  expect(screen.queryByRole("link", { name: "Forecasts" })).not.toBeInTheDocument();
});

it("charts escape names and keep each vintage's own gaps", () => {
  const table = THIN.revisions[0];
  const option = vintageOption(table, "2026-09-02", "2026-12-09", 1, TEST_THEME) as { series: { data: (number | null)[] }[]; tooltip: { formatter: (p: unknown) => string } };
  expect(option.series.map((s) => s.data)).toEqual([[7.0, 6.8, 6.1, null], [7.0, 7.3, 6.0, 5.9]]);
  expect(option.tooltip.formatter([{ dataIndex: 1 }])).toContain("Change: <b>+0.5 points</b>");
  const evil = { ...RICH.scored[0], institution_name: "<img onerror=x>" };
  const errors = errorsOption([evil], [{ key: "h1", label: "x" }], "error_first", 1, TEST_THEME) as unknown as { tooltip: { formatter: (p: unknown) => string } };
  expect(errors.tooltip.formatter({ dataIndex: 0 })).not.toContain("<img");
  const bars = surpriseOption(RICH.surprises, 1, TEST_THEME) as { series: { data: { value: number }[] }[] };
  expect(bars.series[0].data.map((d) => d.value)).toEqual([0.3, -0.2, 0, 0.1, 0.4]);
});
