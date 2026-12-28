import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { EconometricsPage } from "@/api/econometrics";
import App from "@/App";
import { backtestOption, momentumOption, regimeOption } from "@/charts/econometrics";
import { TEST_THEME } from "@/charts/theme";
import { Laboratory } from "@/components/econometrics/Laboratory";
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
  expect(gdp).toHaveTextContent("longer since the last published figure than the tests allow for");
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
  expect(within(lab).queryByRole("radio", { name: "Untouched years" })).not.toBeInTheDocument();
  expect(lab).not.toHaveTextContent("Shaded:");
});

it("goes back to all years when the next target has no untouched ones", async () => {
  const early = BACKTEST.points.filter((p) => p.quarter < BACKTEST.holdout_from);
  show(PAGE, true, { [`${ROUTE}/backtest/cpi/h2`]: { ...BACKTEST, target: "cpi", points: early } });
  const user = userEvent.setup(), lab = await region("Model laboratory");
  await user.click(await within(lab).findByRole("radio", { name: "Untouched years" }));
  expect(await within(lab).findByRole("img", { name: /Mar 2022 to Jun 2022/ })).toBeInTheDocument();
  await user.click(within(lab).getByRole("radio", { name: "CPI" }));
  expect(await within(lab).findByRole("img", { name: /Jun 2021 to Dec 2021/ })).toBeInTheDocument();
  expect(within(lab).queryByRole("radio", { name: "Untouched years" })).not.toBeInTheDocument();
});

it("counts the quarters of a short history, where the models have no average of their own", async () => {
  const thin = { ...CELL, development: ["2021-06", "2021-12"] as [string, string], development_n: 3, holdout: ["2022-03", "2022-03"] as [string, string], holdout_n: 1,
    models: CELL.models.map((m) => ({ ...m, n: null, rmse: null, ratio: null, ratio_low: null, ratio_high: null, calm_ratio: null, r2: null, holdout_n: null, holdout_rmse: null,
      holdout_ratio: null, holdout_r2: null, holm_p: null, covered: null, coverage_of: null, coverage_width: null, interval_shown: false,
      reasons: m.family === "benchmark" ? [] : ["too_few" as const, "not_comparable" as const] })) };
  show(withRun({ cells: [thin] }));
  const lab = await region("Model laboratory");
  expect(lab).toHaveTextContent("Built on: 3 quarters, Jun 2021 to Dec 2021. Untouched until the end: 1 quarter, Mar 2022.");
  const row = within(await within(lab).findByRole("region", { name: "Model results" })).getByRole("row", { name: /Bridge: card spending/ });
  expect(row).toHaveTextContent("Too few quarters to judge. Cannot be compared with the simple rule");
  expect(row).not.toHaveTextContent(/NaN|null|undefined|0\.00/);
});

it("keeps a ratio of zero apart from one that does not exist", async () => {
  show(withRun({ cells: [{ ...CELL, models: [CELL.models[0], { ...CELL.models[2], ratio: 0, ratio_low: 0, ratio_high: 0, calm_ratio: null }] }] }));
  const table = await within(await region("Model laboratory")).findByRole("region", { name: "Model results" });
  const cells = within(within(table).getByRole("row", { name: /Bridge: card spending/ })).getAllByRole("cell").map((c) => c.textContent);
  expect(cells[1]).toBe("0.000.00 to 0.00");
  expect(cells[2]).toBe("–");
});

it("says so when no nowcast could be made, and names a target that has none", async () => {
  show(withRun({ nowcasts: [], cells: [], factor: [], growth: null, inflation: null, series: [], real_time: [] }));
  expect(await screen.findByText("The figures held do not support a nowcast yet.")).toBeInTheDocument();
  expect(await region("Nowcast overview")).toHaveTextContent("No estimate is given for GDP or CPI or Unemployment: the figures held do not support one.");
  expect(screen.queryByText(/the no figures/)).not.toBeInTheDocument();
});

it("opens the laboratory on a target that was tested", async () => {
  show(withRun({ cells: [{ ...CELL, target: "cpi" }] }));
  const lab = await region("Model laboratory");
  expect(await within(lab).findByRole("img", { name: /against the published result/ })).toBeInTheDocument();
});

it("does not say no model passed when one did but could not be used", async () => {
  show(withRun({ cells: [{ ...CELL, models: CELL.models.map((m) => (m.model === "bridge_cards" ? { ...m, status: "candidate" as const, reasons: [] } : m)) }] }));
  expect(await screen.findByText(/A model has passed every test, but it needs figures not held or adds too little to a plain average, so the three figures below come from simple rules/)).toBeInTheDocument();
});

it("keeps a page whose new run lacks the target in view", () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const lab = (cells: (typeof CELL)[]) => <QueryClientProvider client={client}><Laboratory run={{ ...PAGE.run!, cells }} /></QueryClientProvider>;
  const { rerender } = render(lab([CELL, { ...CELL, target: "cpi" }]));
  expect(screen.getByRole("radio", { name: "GDP" })).toBeChecked();
  rerender(lab([{ ...CELL, target: "cpi" }]));
  expect(screen.getByRole("radio", { name: "CPI" })).toBeChecked();
});

it("does not call copies that the tests never read real-time forecasts", async () => {
  show(PAGE);
  const lab = await region("Model laboratory");
  expect(lab).toHaveTextContent(/Test days on which every figure had already been copied here: .*The tests do not use those copies\. So nothing here is proven\./);
});

it("drops its fixed verdicts when a model has passed", async () => {
  const dfm = { ...CELL.models[2], model: "dfm", title: "Dynamic factor of card spending" };
  show(withRun({ cells: [{ ...CELL, models: [...CELL.models, dfm] }] }));
  expect(await region("Economic momentum")).toHaveTextContent("On its own it has not passed the tests against a simple rule for GDP.");
  cleanup();
  show(withRun({ cells: [{ ...CELL, models: [...CELL.models, { ...dfm, status: "proven", reasons: [] }] }] }));
  expect(await region("Economic momentum")).not.toHaveTextContent("simple rule for GDP");
  expect(await region("Model laboratory")).not.toHaveTextContent("nothing here is proven");
});

it("tells a part that broke from one with too little data", async () => {
  show(withRun({ factor: [], growth: null, inflation: null, failed: ["growth", "factor"] }));
  const regimes = await region("Economic regimes");
  expect(regimes).toHaveTextContent("The phases of growth could not be worked out. The nowcasts do not use them.");
  expect(regimes).toHaveTextContent("Too few quarters are held without a gap to describe phases of inflation");
  expect(await region("Economic momentum")).toHaveTextContent("could not be worked out");
});

it("says a path could not be rebuilt instead of that nothing changed", async () => {
  show(withRun({ nowcasts: [{ ...NOWCAST, path: [] }] }));
  expect(await region("Nowcast revisions")).toHaveTextContent("Quarterly GDP growth: how it moved cannot be rebuilt from the copies held.");
});

it("says a change can belong to another release when the day's copies were not held", async () => {
  const path = NOWCAST.path.map((s, i) => ({ ...s, change: i ? 0.1 : null, real_time: false }));
  show(withRun({ nowcasts: [{ ...NOWCAST, path }] }));
  expect(await region("Nowcast revisions")).toHaveTextContent("so a change can belong to another release than the one named");
  cleanup();
  show(withRun({ nowcasts: [{ ...NOWCAST, path: path.map((s) => ({ ...s, real_time: true })) }] }));
  expect(await region("Nowcast revisions")).not.toHaveTextContent("another release than the one named");
});

it("describes the model that was chosen: its number of states, and no average where there is none", async () => {
  const model = (m: string, states: number, means: number[]) => ({ ...GROWTH.models[1], model: m, states, means });
  show(withRun({ growth: { ...GROWTH, chosen: "hmm3", models: [GROWTH.models[0], model("hmm3", 3, [-0.4, 0.5, 1.2])] } }));
  const text = "A three-state model puts the chance of the slowest state at 40%. That state averages \u22120.40% a quarter, against 0.50% and 1.20% in the others: falling output.";
  expect(await region("Economic regimes")).toHaveTextContent(text);
});

it("quotes no average for a model with memory of last quarter", async () => {
  const msar = { ...GROWTH.models[1], model: "msar", means: [0.1, 0.7] };
  show(withRun({ growth: { ...GROWTH, chosen: "msar", models: [GROWTH.models[0], msar] } }));
  const regimes = await region("Economic regimes");
  expect(regimes).toHaveTextContent("its states have no fixed average to quote");
  expect(regimes).not.toHaveTextContent("That state averages");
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
  await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes(`/backtest/cpi/h2?run=${PAGE.run!.id}`))).toBe(true));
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
