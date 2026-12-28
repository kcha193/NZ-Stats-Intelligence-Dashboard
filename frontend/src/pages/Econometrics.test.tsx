import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { EconometricsPage } from "@/api/econometrics";
import App from "@/App";
import { backtestOption, momentumOption, regimeOption } from "@/charts/econometrics";
import { TEST_THEME } from "@/charts/theme";
import { BACKTEST, CELL, GROWTH, NOWCAST, PAGE } from "@/components/econometrics/testData";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import Econometrics from "./Econometrics";

vi.mock("@/charts/EChart", () => ({ EChart: ({ ariaLabel }: { ariaLabel: string }) => <div role="img" aria-label={ariaLabel} /> }));
afterEach(() => vi.unstubAllEnvs());

const ROUTE = "/api/internal/econometrics";
const REFRESH = { mode: "off", state: "never", failures: [], pending: [], latest: [] };
const routes = (body: unknown, on = true) => ({
  "/api/capabilities": { internal_drafts: on }, [ROUTE]: body, [`${ROUTE}/backtest/gdp/h2`]: BACKTEST, [`${ROUTE}/backtest/cpi/h2`]: { ...BACKTEST, target: "cpi" },
  [`${ROUTE}/refresh`]: { ...PAGE.status }, "/api/refresh/status": REFRESH,
});
const show = (body: unknown, on = true, over: Record<string, unknown> = {}) => {
  const fetch = mockApi({ ...routes(body, on), ...over });
  renderWithProviders(<Econometrics />);
  return fetch;
};
const region = (name: string) => screen.findByRole("region", { name });
const withRun = (over: Partial<NonNullable<EconometricsPage["run"]>>): EconometricsPage => ({ ...PAGE, run: { ...PAGE.run!, ...over } });

it("opens with the finding: no model beat the simple rules, so the figures come from simple rules", async () => {
  show(PAGE);
  expect(await screen.findByText(/No model has passed every test at this point in the quarter, so the three figures below come from simple rules/)).toBeInTheDocument();
});

it("says how many figures come from a model that passed, and that it is still not proven", async () => {
  show(withRun({ nowcasts: [{ ...NOWCAST, model: "ens_mean", title: "Mean of the models", family: "ensemble", status: "candidate" }, ...PAGE.run!.nowcasts.slice(1)] }));
  expect(await screen.findByText(/1 of the 3 figures below comes from a model that passed every test on past data/)).toBeInTheDocument();
  expect(within(await region("Nowcast overview")).getByText("Passed on past data")).toBeInTheDocument();
});

it("shows each nowcast with its range, its rule, what it rests on, and the Reserve Bank's figure for the same measure", async () => {
  show(PAGE);
  const overview = await region("Nowcast overview");
  const gdp = within(overview).getByRole("article", { name: "Quarterly GDP growth, Dec 2026 quarter" });
  expect(gdp).toHaveTextContent("0.6%");
  expect(gdp).toHaveTextContent("\u22120.5% to 1.6%");
  expect(gdp).toHaveTextContent("about four results in five fell within this distance");
  expect(gdp).toHaveTextContent("Training mean");
  expect(gdp).toHaveTextContent("Simple rule");
  expect(gdp).toHaveTextContent("No earlier nowcast of this quarter is stored");
  const cpi = within(overview).getByRole("article", { name: "Consumer prices, Dec 2026 quarter" });
  expect(cpi).toHaveTextContent("Annual inflation would be 4.0%");
  expect(cpi).toHaveTextContent("Reserve Bank, 9 Dec 2026: 3.8% for annual inflation. Ours is 0.2 points higher.");
  expect(cpi).toHaveTextContent("0.1 points higher than on 10 Dec 2026");
});

it("gives no range where none was earned", async () => {
  show(withRun({ nowcasts: [{ ...NOWCAST, low: null, high: null, usual_gap: false }] }));
  const gdp = await screen.findByRole("article", { name: /Quarterly GDP growth/ });
  expect(gdp).toHaveTextContent("No range is given");
  expect(gdp).toHaveTextContent("longer since the last published figure than in any past test");
});

it("lists what the other models say as experiments, not as answers", async () => {
  show(PAGE);
  const other = within(await screen.findByRole("article", { name: /Quarterly GDP growth/ })).getByRole("table", { name: /Other models/ });
  expect(within(other).getByRole("row", { name: /Bridge: card spending/ })).toHaveTextContent("Experimental0.2%");
});

it("explains contributions as arithmetic, never as causes", async () => {
  show(withRun({ nowcasts: [{ ...NOWCAST, base: 0.5, parts: [{ key: "cards", title: "Card spending", value: 0.08 }] }] }));
  const gdp = await screen.findByRole("article", { name: /Quarterly GDP growth/ });
  expect(gdp).toHaveTextContent("Card spending+0.08");
  expect(gdp).toHaveTextContent("not what caused growth");
});

it("labels live and hindsight probabilities apart and never calls a slow quarter a recession", async () => {
  show(PAGE);
  const regimes = await region("Economic regimes");
  expect(regimes).toHaveTextContent("Slowdown");
  expect(regimes).toHaveTextContent("40%");
  expect(regimes).toHaveTextContent("New Zealand has no official recession dates");
  expect(regimes).toHaveTextContent("slower growth, not falling output");
  expect(regimes).toHaveTextContent("No inflation model earned a place");
  expect(within(regimes).getByRole("img", { name: /What the model could say at the time.*with hindsight/ })).toBeInTheDocument();
});

it("gives no chance of a state when no growth model earned a place, and says why", async () => {
  const none = { ...GROWTH, chosen: null, models: GROWTH.models.map((m) => ({ ...m, supported: false, bic: m.states === 1 ? 445 : 430, agreement: m.states === 1 ? null : 0.67 })),
    path: GROWTH.path.map((p) => ({ ...p, filtered: null, smoothed: null })) };
  show(withRun({ growth: none }));
  const regimes = await region("Economic regimes");
  expect(regimes).toHaveTextContent("No growth model earned a place: with later quarters in hand they change too many of their own earlier calls, so no chance is given.");
  expect(within(regimes).queryByRole("img")).not.toBeInTheDocument();
  expect(within(regimes).queryByRole("columnheader", { name: /Slower state/ })).not.toBeInTheDocument();
  expect(regimes).toHaveTextContent("Slowdown"); // the rule still stands
});

it("names a correction of a release, not only new releases", async () => {
  const path = [...NOWCAST.path, { day: "2026-12-22", releases: [], corrected: ["gross-domestic-product"], value: 0.7, change: 0.12, real_time: true }];
  show(withRun({ nowcasts: [{ ...NOWCAST, path }] }));
  expect(await region("Nowcast revisions")).toHaveTextContent(/22 Dec 2026\s*GDP \(corrected\)/);
});

it("offers the untouched years only when there are any", async () => {
  const points = BACKTEST.points.filter((p) => p.quarter < BACKTEST.holdout_from);
  expect(points.length).toBeGreaterThan(0);
  show(PAGE, true, { [`${ROUTE}/backtest/gdp/h2`]: { ...BACKTEST, points } });
  const lab = await region("Model laboratory");
  expect(await within(lab).findByRole("img", { name: /against the published result/ })).toBeInTheDocument();
  expect(within(lab).queryByLabelText("Years shown")).not.toBeInTheDocument();
  expect(lab).not.toHaveTextContent("Shaded:");
});

it("shows the test results with the reason each model failed", async () => {
  show(PAGE);
  const lab = await region("Model laboratory");
  const table = await within(lab).findByRole("region", { name: "Model results" });
  expect(within(table).getByRole("row", { name: /Bridge: card spending/ })).toHaveTextContent("Worse than the simple rule outside 2020 and 2021");
  expect(lab).toHaveTextContent("44 quarters, Mar 2011 to Dec 2021");
  expect(lab).toHaveTextContent("19 quarters, Mar 2022 to Sep 2026");
  expect(lab).toHaveTextContent("0 of 315");
  expect(await within(lab).findByRole("img", { name: /Bridge: card spending and Training mean against the published result/ })).toBeInTheDocument();
});

it("changes target from the keyboard and asks only for that test", async () => {
  const fetch = show(PAGE);
  const lab = await region("Model laboratory");
  await userEvent.setup().click(within(lab).getByRole("radio", { name: "CPI" }));
  await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes("/backtest/cpi/h2"))).toBe(true));
  expect(fetch.mock.calls.some(([u]) => String(u).includes("/backtest/cpi/h1"))).toBe(false);
});

it("lists only the releases that moved a nowcast, and says the path was rebuilt", async () => {
  show(PAGE);
  const revisions = await region("Nowcast revisions");
  const table = within(revisions).getByRole("region", { name: "Quarterly GDP growth: changes" });
  expect(within(table).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["1 Oct 2026Quarter began0.61%–", "17 Dec 2026GDP0.58%\u22120.03"]);
  expect(revisions).toHaveTextContent("1 other release changed nothing");
  expect(revisions).toHaveTextContent("rebuilt from the copies of each release");
  expect(revisions).toHaveTextContent("Unemployment rate: no release has changed it yet");
});

it("draws nothing for data that are missing", async () => {
  show(withRun({ factor: [], growth: null, inflation: null }));
  expect(await region("Economic momentum")).toHaveTextContent("Too few months of card spending are held");
  expect(await region("Economic regimes")).toHaveTextContent("Too few quarters are held");
  expect(within(await region("Economic regimes")).queryByRole("img")).not.toBeInTheDocument();
});

it("says a first run is being worked out, and that a failed check left the older one", async () => {
  show({ run: null, status: { building: true, checked_at: null, outcome: null }, history: [] });
  expect(await screen.findByText(/The first nowcasts are being worked out/)).toBeInTheDocument();
});

it("warns when the last check failed", async () => {
  show({ ...PAGE, status: { building: false, checked_at: "2026-12-29T10:00:00+13:00", outcome: "failed" } });
  expect(await screen.findByText(/The last check failed, so these nowcasts may be behind the figures/)).toBeInTheDocument();
});

it("asks for nothing with internal analysis off", async () => {
  const fetch = show(PAGE, false);
  expect(await screen.findByText(/This page exists only on a local server/)).toBeInTheDocument();
  expect(fetch.mock.calls.some(([u]) => String(u).includes("econometrics"))).toBe(false);
});

it("is linked only where the internal pages exist, and has no route on the public site", async () => {
  mockApi(routes(PAGE));
  const { unmount } = renderWithProviders(<App />, { route: "/econometrics" });
  expect(await screen.findByRole("heading", { level: 1, name: "Econometrics and nowcasting" })).toBeInTheDocument();
  expect((await screen.findAllByRole("link", { name: /Nowcasts/ })).length).toBeGreaterThan(0);
  unmount();
  vi.stubEnv("VITE_DATA_MODE", "static");
  mockApi({});
  renderWithProviders(<App />, { route: "/econometrics" });
  expect(screen.queryByRole("heading", { level: 1, name: "Econometrics and nowcasting" })).not.toBeInTheDocument();
});

type S = { name: string; data: (number | null)[]; lineStyle?: { type?: string }; markArea?: unknown };
const series = (o: unknown) => (o as { series: S[] }).series;

it("draws hindsight dashed and quieter than what could be said at the time", () => {
  const [live, late] = series(regimeOption(GROWTH.path, TEST_THEME));
  expect([live.name, late.name]).toEqual(["Said at the time", "With hindsight"]);
  expect(live.data).toEqual([37, 50, 40]);
  expect(late.lineStyle?.type).toBe("dashed");
});

it("marks the untouched years and leaves a gap where a forecast is missing", () => {
  const points = [...BACKTEST.points.slice(0, 4), { quarter: "2022-06", actual: 1, values: { mean: 0.6 } }];
  const drawn = series(backtestOption({ ...BACKTEST, points }, [CELL.models[2], CELL.models[0]], TEST_THEME));
  expect(drawn.map((s) => s.name)).toEqual(["Published result", "Bridge: card spending", "Training mean"]);
  expect(drawn[1].data.at(-1)).toBeNull();
  expect(drawn[0].markArea).toBeDefined();
});

it("says its own figures were calculated, never that they were published", async () => {
  show(PAGE);
  const momentum = await region("Economic momentum");
  expect(momentum).toHaveTextContent("own calculation, calculated 28 Dec 2026");
  expect(await region("Economic regimes")).toHaveTextContent("own calculation, calculated 28 Dec 2026");
  expect(momentum).not.toHaveTextContent("published 28 Dec 2026");
});

it("escapes names in tooltips", () => {
  const option = backtestOption(BACKTEST, [{ ...CELL.models[0], title: "<img src=x>" }], TEST_THEME) as unknown as { tooltip: { formatter: (p: unknown) => string } };
  expect(option.tooltip.formatter([{ dataIndex: 0 }])).not.toContain("<img");
  expect(series(momentumOption(PAGE.run!.factor, TEST_THEME))[0].data).toHaveLength(30);
});
