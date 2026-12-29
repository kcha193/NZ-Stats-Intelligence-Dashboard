/** SYNTHETIC forecasts: invented values, never real figures and never shown by the production build. */
import type { Calibration, Comparison, FamilyRecord, InflationPage, Judged, OpenQuarter, StoredForecast, TrackPage, TrackRow } from "@/api/inflation";

const MADE = "2026-12-29T16:00:00+13:00";
export const forecast = (model: string, title: string, value: number, over: Partial<StoredForecast> = {}): StoredForecast => ({
  target: "cpi", quarter: "2026-12", horizon: "h2", model, title, benchmark: false, shown: false, value, annual: value + 3, family: null, ranges: [], errors: 39, counts: true,
  reason: null, created_at: MADE, judged: 0, ...over,
});
const around = (v: number, a: number, b: number) => [{ level: 0.5, low: v - a, high: v + a }, { level: 0.8, low: v - b, high: v + b }];
export const RULE = forecast("mean4", "Mean of the last four quarters", 0.9, { benchmark: true, shown: true, family: "robust", ranges: [...around(0.9, 0.3, 0.6), { level: 0.95, low: 0, high: 1.8 }], errors: 63 });
export const PRICES = forecast("components", "Sum of components", 1.4, { family: "conformal", ranges: around(1.4, 0.2, 0.4) });
export const QUARTER: OpenQuarter = {
  quarter: "2026-12", horizon: "h2", due: "2027-01-27T10:45:00+13:00", lowest: 0.3, highest: 1.4,
  forecasts: [forecast("mean", "Training mean", 0.3, { benchmark: true }), RULE, PRICES, forecast("bridge_petrol", "Bridge: petrol price", 1.1)],
  parts: {
    parts: [{ slug: "food", name: "Food", share: 18, change: 0.5, points: 0.09, known_months: 2 }, { slug: "petrol", name: "Petrol", share: 4, change: 10, points: 0.4, known_months: 2 },
      { slug: "alcohol_tobacco", name: "Alcohol and tobacco", share: 5, change: -2, points: -0.1, known_months: 2 }],
    rest_share: 73, rest_change: 1.384, rest_points: 1.01, left_out: { "Domestic flights": "it has fewer than eight complete quarters" },
  },
  paths: [{ model: "components", title: "Sum of components", steps: [{ created_at: MADE, horizon: "h2", value: 1.4, low: 1, high: 1.8 }] }],
};
const row = (model: string, title: string, ratio: number, over: Partial<Comparison> = {}): Comparison => ({
  model, title, horizon: "h2", sample: "all", n: 40, rmse: 0.5 * ratio, mae: 0.3 * ratio, bias: 0, rmse_ratio: ratio, mae_ratio: ratio, wins: 30, worst: "2021-06", ratio_without_worst: ratio + 0.05, ...over,
});
export const INFLATION_PAGE: InflationPage = {
  status: { checked_at: MADE, outcome: "stored" },
  state: { id: 1, created_at: MADE, cutoff: "2026-12-18T10:45:00+13:00", design_version: "infl-design-1", code_version: "prosp-1", fingerprint: "abc123", weights_changed: [] },
  monthly: {
    month: "2026-11", published_at: "2026-12-18T10:45:00+13:00", captured_at: MADE, share: 46.5, missing: [], together_monthly: -0.9, together_annual: 5.4, together: { "2026-10": 1.2, "2026-11": -0.9 },
    groups: [{ slug: "food", name: "Food", month: "2026-11", share: 18.45, monthly: 0.5, annual: 3.2, points: 0.2, history: {} }, { slug: "petrol", name: "Petrol", month: "2026-11", share: 3.5, monthly: -7.8, annual: 25, points: -1.1, history: {} }],
  },
  quarters: [QUARTER],
  events: [
    { target: "cpi", quarter: "2026-12", horizon: "h2", model: "mean4", title: "Mean of the last four quarters", event: "inflation_above_3", probability: 0.95, withheld: null, n: 43, events: 18 },
    { target: "gdp", quarter: "2026-12", horizon: "h2", model: "mean", title: "Training mean", event: "gdp_falls", probability: 0.208, withheld: null, n: 43, events: 8 },
    { target: "unemployment", quarter: "2026-12", horizon: "h2", model: "last", title: "No change", event: "unemployment_rises", probability: null, withheld: "no_better_than_history", n: 43, events: 21 },
  ],
  exploratory: {
    references: { h0: "ar", h1: "mean4", h2: "mean4", h3: "mean4" },
    rows: [row("mean4", "Mean of the last four quarters", 1), row("components", "Sum of components", 0.6), row("components", "Sum of components", 0.57, { sample: "calm", n: 32 }), row("bridge_petrol", "Bridge: petrol price", 0.88), row("bridge_fuel", "Bridge: fuel spending", 1.17)],
    primary: [{ hypothesis: "H1", model: "components", reference: "mean4", horizon: "h2", n: 40, rmse_ratio: 0.6, p_value: 0.045 }],
    points: { h2: [{ quarter: "2026-06", actual: 1, components: 0.9, mean4: 0.8 }, { quarter: "2026-09", actual: 1.1, components: 1, mean4: 0.8 }] },
  },
};

const family = (name: string, over: Partial<FamilyRecord> = {}): FamilyRecord => ({
  family: name, n: 43, wis: 0.26, crps: 0.27, pit: [10, 4, 6, 17, 6], supported: true,
  levels: [{ level: 0.5, hits: 16, n: 43, width: 0.6, supported: true }, { level: 0.8, hits: 34, n: 43, width: 1.1, supported: true }], ...over,
});
const calibration = (model: string, title: string, over: Partial<Calibration> = {}): Calibration => ({ target: "cpi", horizon: "h2", model, title, chosen: "robust", families: [family("robust"), family("conformal", { crps: null, pit: null })], ...over });
export const TRACK_PAGE: TrackPage = {
  status: { checked_at: MADE, outcome: "stored" }, needs: { supported: 8, coverage: 20, test: 30 }, began: MADE, archived: 40,
  waiting: [{ target: "cpi", quarter: "2026-12", horizon: "h2", models: 15, made_at: MADE, due: "2027-01-27T10:45:00+13:00" }, { target: "gdp", quarter: "2026-12", horizon: "h2", models: 17, made_at: MADE, due: null }],
  records: [], judged: [], left_out: { inputs_differ: 3 },
  calibration: [calibration("mean4", "Mean of the last four quarters"), calibration("bayes_prices", "Bayesian bridge on prices", { chosen: null, families: [family("posterior", { n: 19, supported: false })] })],
  vintages: [{ slug: "selected-price-indexes", releases: 1, captured: 0, published: 1, corrected: 0, first: "2026-11", last: "2026-11", captured_from: null }],
};
export const record = (over: Partial<TrackRow> = {}): TrackRow => ({
  target: "cpi", horizon: "h2", model: "components", title: "Sum of components", reference: "Mean of the last four quarters", standing: "too_few", quarters: 1, pairs: 1, rmse: null, mae: null, bias: null,
  rmse_ratio: null, mae_ratio: null, p_value: null, coverage: {}, ...over,
});
export const JUDGED: Judged = {
  target: "cpi", quarter: "2026-12", horizon: "h2", model: "components", title: "Sum of components", shown: false, value: 1.4, made_at: MADE, published_at: "2027-01-27T10:45:00+13:00", first: 1.2, corrected: null, latest: 1.2, inside: true,
};
