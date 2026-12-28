/** SYNTHETIC nowcasts: invented values, never real figures and never shown by the production build. */
import type { Backtest, Cell, EconometricsPage, ModelRow, Nowcast, Regimes, GrowthPoint, InflationPoint, StateModel } from "@/api/econometrics";

const row = (model: string, title: string, over: Partial<ModelRow> = {}): ModelRow => ({
  model, title, family: "benchmark", status: "benchmark", reasons: [], n: 44, rmse: 2.8, mae: 1.2, bias: 0.1, median_ae: 0.5, ratio: 1, ratio_low: null,
  ratio_high: null, calm_ratio: 1, r2: 0, wins: 0, direction_right: 20, direction_of: 40, holm_p: null, cw_p: null, better: false, holdout_n: 19, holdout_rmse: 0.8,
  holdout_ratio: 1, holdout_r2: -0.02, covered: 34, coverage_of: 43, coverage_width: 1.6, interval_shown: true, ...over,
});
const MODELS = [
  row("mean", "Training mean"),
  row("last", "Last published figure", { ratio: 1.4, calm_ratio: 1.3, holdout_ratio: 1.9 }),
  row("bridge_cards", "Bridge: card spending", {
    family: "bridge", status: "experimental", reasons: ["worse_without_exceptional"], ratio: 0.5, ratio_low: 0.3, ratio_high: 1.2, calm_ratio: 1.14,
    holdout_ratio: 0.85, holm_p: 1, cw_p: 0.12, r2: 0.6, covered: 20,
  }),
];
export const CELL: Cell = {
  target: "gdp", horizon: "h2", reference: "mean", headline: "mean", development: ["2011-03", "2021-12"], development_n: 44, holdout: ["2022-03", "2026-09"], holdout_n: 19, models: MODELS,
  splits: [{ name: "2011 to 2019", n: 36, rmse: { mean: 0.5, last: 0.67, bridge_cards: 0.56 } }, { name: "March 2020 to December 2021", n: 8, rmse: { mean: 6.5, last: 9.1, bridge_cards: 3.1 } }],
};
export const NOWCAST: Nowcast = {
  target: "gdp", quarter: "2026-12", horizon: "h2", model: "mean", title: "Training mean", family: "benchmark", status: "benchmark", usual_gap: true,
  value: 0.58, low: -0.46, high: 1.62, annual: null, base: 0.58, parts: [], weights: [],
  path: [
    { day: "2026-10-01", releases: [], value: 0.61, change: null, real_time: false },
    { day: "2026-10-22", releases: ["consumers-price-index"], value: 0.61, change: 0, real_time: false },
    { day: "2026-12-17", releases: ["gross-domestic-product"], value: 0.58, change: -0.03, real_time: false },
  ],
  training: { first: "2003-09", last: "2026-09", rows: null, penalty: null, predictors: [] },
  alternatives: [{ model: "bridge_cards", title: "Bridge: card spending", family: "bridge", status: "experimental", value: 0.24 }],
  previous: null, reserve_bank: null,
};
export const CPI: Nowcast = {
  ...NOWCAST, target: "cpi", model: "mean4", title: "Mean of the last four quarters", value: 0.92, low: 0.38, high: 1.46, annual: 4.03,
  reserve_bank: { measure: "cpi_inflation:annual", value: 3.8, published_on: "2026-12-09", compared_with: 4.03, difference: 0.23 },
  previous: { value: 0.8, created_at: "2026-12-10T09:00:00+13:00", model: "mean4", title: "Mean of the last four quarters" },
};
export const JOBS: Nowcast = { ...NOWCAST, target: "unemployment", model: "last", title: "Last published figure", value: 5.7, low: 5.4, high: 6, path: [{ day: "2026-10-01", releases: [], value: 5.7, change: null, real_time: false }] };

const state = (model: string, states: number, means: number[], over: Partial<StateModel> = {}): StateModel => ({
  model, states, means, bic: 440, log_score: -1.45, agreement: 0.5, later_start: 0.8, supported: false, ...over,
});
export const GROWTH: Regimes<GrowthPoint> = {
  last: "2026-09", chosen: "hmm2", breaks: ["1992-12"],
  models: [state("hmm1", 1, [0.6], { agreement: null, later_start: null }), state("hmm2", 2, [0.25, 0.88], { supported: true, agreement: 0.84 })],
  path: [
    { quarter: "2026-03", growth: 0.8, rule: "expansion", filtered: 0.37, smoothed: 0.41 },
    { quarter: "2026-06", growth: 0, rule: "expansion", filtered: 0.5, smoothed: 0.42 },
    { quarter: "2026-09", growth: 0.3, rule: "slowdown", filtered: 0.4, smoothed: 0.4 },
  ],
};
export const INFLATION: Regimes<InflationPoint> = {
  last: "2026-09", chosen: null, breaks: ["2021-06", "2023-12"], models: [state("hmm1", 1, [0], { agreement: null, later_start: null }), state("hmm2", 2, [-0.1, 0.8])],
  path: [{ quarter: "2026-09", annual: 3.7, rule: "above", move: "rising", filtered: null, smoothed: null }],
};
const months = Array.from({ length: 30 }, (_, i) => `${2024 + Math.floor((i + 5) / 12)}-${String(((i + 5) % 12) + 1).padStart(2, "0")}`);

export const PAGE: EconometricsPage = {
  run: {
    id: 3, created_at: "2026-12-28T10:00:00+13:00", design_version: "econ-design-1", code_version: "econ-4", fingerprint: "abc123abc123", seconds: 40,
    nowcasts: [NOWCAST, CPI, JOBS], cells: [CELL, { ...CELL, horizon: "h1" }, { ...CELL, target: "cpi" }], growth: GROWTH, inflation: INFLATION,
    factor: months.map((month, i) => ({ month, value: 1 - i * 0.1 })),
    series: [{ key: "gdp", name: "Quarterly GDP growth", frequency: "quarterly", unit: "percent", adjusted: true, first: "1986-09", last: "2026-09", observations: 161, missing: 0, lag: 79, copies: 3, revised: 53, mean_revision: 0.11 }],
    real_time: [{ target: "gdp", real_time: 0, origins: 315 }, { target: "cpi", real_time: 0, origins: 252 }],
    failed: [],
  },
  status: { building: false, checked_at: "2026-12-28T10:00:00+13:00", outcome: "stored" },
  history: [{ created_at: "2026-12-28T10:00:00+13:00", target: "gdp", quarter: "2026-12", horizon: "h2", title: "Training mean", status: "benchmark", value: 0.58 }],
};
export const BACKTEST: Backtest = {
  target: "gdp", horizon: "h2", holdout_from: "2022-03",
  points: ["2021-06", "2021-09", "2021-12", "2022-03", "2022-06"].map((quarter, i) => ({ quarter, actual: i - 1, values: { mean: 0.6, last: i - 2, bridge_cards: i * 0.8 } })),
};
