import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { InflationPage, TrackPage } from "@/api/inflation";
import { contributionsOption, forecastRangesOption, pastForecastsOption } from "@/charts/inflation";
import { TEST_THEME } from "@/charts/theme";
import { INFLATION_PAGE, JUDGED, PRICES, QUARTER, RULE, TRACK_PAGE, forecast, record } from "@/components/econometrics/inflationTestData";
import { chance } from "@/components/econometrics/inflationWords";
import { PAGE } from "@/components/econometrics/testData";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import Econometrics from "./Econometrics";

vi.mock("@/charts/EChart", () => ({ EChart: ({ ariaLabel }: { ariaLabel: string }) => <div role="img" aria-label={ariaLabel} /> }));

const ROUTE = "/api/internal/econometrics";
const show = (view: string, over: { inflation?: Partial<InflationPage>; track?: Partial<TrackPage> } = {}) => {
  const fetch = mockApi({
    "/api/capabilities": { internal_drafts: true }, [ROUTE]: PAGE, [`${ROUTE}/refresh`]: PAGE.status,
    [`${ROUTE}/inflation`]: { ...INFLATION_PAGE, ...over.inflation }, [`${ROUTE}/track-record`]: { ...TRACK_PAGE, ...over.track },
  });
  renderWithProviders(<Econometrics />, { route: `/econometrics${view}` });
  return fetch;
};
const region = (name: string | RegExp) => screen.findByRole("region", { name });

it("opens on the nowcasts and reads the other views only when asked", async () => {
  const fetch = show("");
  await region("Nowcast overview");
  expect(fetch.mock.calls.map((c) => String(c[0])).filter((u) => /inflation|track/.test(u))).toEqual([]);
  await userEvent.click(screen.getByRole("radio", { name: "Inflation" }));
  expect(await region("Monthly prices")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Nowcast overview" })).not.toBeInTheDocument();
});

it("never calls the monthly prices the CPI", async () => {
  show("?view=inflation");
  const prices = await region("Monthly prices");
  expect(prices).toHaveTextContent("46.5% of the basket, so this is not the CPI");
  expect(prices).toHaveTextContent("Together these prices fell 0.9% in Nov 2026 and are 5.4% higher than a year earlier.");
});

it("does not add the groups up after a reweighting, and says which models stop", async () => {
  show("?view=inflation", { inflation: { monthly: { ...INFLATION_PAGE.monthly!, together_monthly: null, together_annual: null }, state: { ...INFLATION_PAGE.state!, weights_changed: ["Food"] } } });
  expect(await region("Monthly prices")).toHaveTextContent("The groups are not added together");
  expect(screen.getByText(/has changed the weight of Food/)).toBeInTheDocument();
});

it("keeps the simple rule as the page's figure and calls the price estimate an experiment", async () => {
  show("?view=inflation");
  const open = await region("Consumer prices, Dec 2026 quarter");
  expect(within(open).getByRole("article", { name: "This page's figure: the simple rule" })).toHaveTextContent("0.9%");
  expect(within(open).getByRole("article", { name: "What monthly prices suggest: an experiment" })).toHaveTextContent("Judged on 0 quarters forecast in advance");
  expect(open).toHaveTextContent("Monthly prices point to a figure 0.5 points higher.");
  expect(open).toHaveTextContent("Domestic flights (too short a history since the last reweighting)");
  expect(open).toHaveTextContent("Only one set of forecasts of this quarter is stored");
});

it("names the model when the page's figure is not the simple rule", async () => {
  show("?view=inflation", { inflation: { quarters: [{ ...QUARTER, forecasts: [{ ...RULE, model: "ridge", title: "Ridge regression", benchmark: false }, PRICES] }] } });
  const open = await region("Consumer prices, Dec 2026 quarter");
  expect(within(open).getByRole("article", { name: "This page's figure: Ridge regression" })).toBeInTheDocument();
  expect(open).toHaveTextContent("Ridge regression stays until forecasts made in advance show the same.");
  expect(open).not.toHaveTextContent("simple rule");
});

it("gives no range that was not earned", async () => {
  show("?view=inflation", { inflation: { quarters: [{ ...QUARTER, forecasts: [RULE, { ...PRICES, family: null, ranges: [] }] }] } });
  const open = await region("Consumer prices, Dec 2026 quarter");
  expect(within(open).getByRole("article", { name: /experiment/ })).toHaveTextContent("No range is given: too few past errors");
});

it("says when a forecast will never be judged", async () => {
  show("?view=inflation", { inflation: { quarters: [{ ...QUARTER, forecasts: QUARTER.forecasts.map((f) => ({ ...f, counts: false, reason: "already_published" as const })) }] } });
  expect(await region("Consumer prices, Dec 2026 quarter")).toHaveTextContent("4 of these forecasts will not be judged: the result was already out");
});

it("gives a chance or the reason there is none, and no recession", async () => {
  show("?view=inflation");
  const chances = await region("Chances of events");
  const table = (name: RegExp) => within(chances).getByRole("row", { name });
  expect(table(/above 3%/)).toHaveTextContent("95% or more");
  expect(table(/GDP falls/)).toHaveTextContent("21%");
  expect(table(/Unemployment is higher/)).toHaveTextContent("Not given");
  expect(table(/Unemployment is higher/)).toHaveTextContent("No clearly better than how often it happened before.");
  expect(chances).toHaveTextContent("One quarter of falling output is not a recession");
});

it("labels past quarters exploratory", async () => {
  show("?view=inflation");
  const past = await region("On past quarters");
  expect(past).toHaveTextContent("this shows promise, not proof");
  const row = within(within(past).getByRole("region", { name: "Errors on past quarters" })).getByRole("row", { name: /Sum of components/ });
  expect(row).toHaveTextContent("0.600.57–0.6530 of 40");
  expect(past).toHaveTextContent("adjusted p 0.04");
});

it("shows the prices when there is no forecast, and says so when there is neither", async () => {
  show("?view=inflation", { inflation: { state: null, quarters: [], events: [], exploratory: null } });
  expect(await region("Monthly prices")).toBeInTheDocument();
  expect(screen.getByText(/No forecasts are stored yet/)).toBeInTheDocument();
});

it("states that nothing is proven before the first result", async () => {
  show("?view=track");
  expect(await screen.findByText(/No forecast made in advance has a result yet, so nothing here shows that a model works. The first result is due 27 Jan 2027./)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Results so far" })).not.toBeInTheDocument();
  expect(await region("Waiting for a result")).toHaveTextContent("Not counted: 3 read other figures than the tests did.");
  const ranges = await region("Do the ranges hold?");
  expect(within(ranges).getAllByRole("row", { name: /Mean of the last four quarters/ })[0]).toHaveTextContent("16 of 4334 of 43");
  expect(within(ranges).getAllByRole("row", { name: /Bayesian bridge/ })[0]).toHaveTextContent("None held up on 19 quarters");
});

it("shows results against the first figure, and claims nothing on one quarter", async () => {
  show("?view=track", { track: { records: [record()], judged: [{ ...JUDGED, corrected: 1.3, latest: 1.3 }] } });
  const results = await region("Results so far");
  expect(within(results).getAllByRole("row", { name: /Sum of components/ })[0]).toHaveTextContent("Too few quarters1–––");
  expect(results).toHaveTextContent("1.2%Corrected to 1.3%1.3%Held");
  expect(screen.getByText(/1 result has come out .* No model has shown that it beats the simple rule/)).toBeInTheDocument();
});

it("only calls a model better when the server does", async () => {
  show("?view=track", { track: { records: [record({ standing: "better", quarters: 30, pairs: 30, rmse_ratio: 0.6, p_value: 0.01, coverage: { "0.8": [25, 30] } })], judged: [JUDGED] } });
  expect(await screen.findByText("1 model does better than the simple rule on forecasts made in advance.")).toBeInTheDocument();
  expect(await region("Results so far")).toHaveTextContent("Better, unlikely by chance300.600.0125 of 30");
});

it("draws a range only for models that have one, and never beyond 95% certainty", () => {
  const option = forecastRangesOption([RULE, PRICES, forecast("x", "<b>None</b>", 1)], TEST_THEME) as { series: { markLine: { data: { coord: [number, number] }[][] } }[]; tooltip: { formatter: (p: object) => string } };
  expect(new Set(option.series[0].markLine.data.map((d) => d[0].coord[1]))).toEqual(new Set([0, 1]));
  expect(option.tooltip.formatter({ dataIndex: 2 })).toContain("&lt;b&gt;None");
  expect([chance(0.95), chance(0.05), chance(0.244)]).toEqual(["95% or more", "5% or less", "24%"]);
});

it("keeps a gap in past quarters a gap", () => {
  const option = pastForecastsOption([{ quarter: "2026-03", actual: 1, components: null, mean4: 0.8 }, { quarter: "2026-09", actual: 1, components: 1, mean4: 0.8 }], { components: "C", mean4: "M" }, TEST_THEME) as { series: { data: unknown[] }[] };
  expect(option.series.map((s) => s.data)).toEqual([[1, null, 1], [null, null, 1], [0.8, null, 0.8]]);
  const bars = contributionsOption([{ name: "A", points: -0.1 }], TEST_THEME) as { series: { label: { position: string; formatter: (p: object) => string } }[] };
  expect(bars.series[0].label.position).toBe("right"); // of a falling group: at zero, clear of its name
  expect(bars.series[0].label.formatter({ dataIndex: 0 })).toBe("\u22120.10");
});
