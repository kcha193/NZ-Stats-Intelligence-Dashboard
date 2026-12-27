import type { Accuracy, ConsensusCell, Intelligence, RevisionTable, Scored, Surprise } from "@/api/intelligence";

/** SYNTHETIC: fictitious institutions and invented figures, for tests and screenshots of states the real data cannot reach. */
const CPI = "cpi_inflation:annual";
const QUARTERS = ["2026-12", "2027-03", "2027-06", "2027-09"];
const change = (target: string, old: number, now: number, material = false) =>
  ({ target, from_day: "2026-09-02", to_day: "2026-12-09", old, new: now, change: Number((now - old).toFixed(1)), material });

export const REVISION: RevisionTable = {
  institution: "example_cb", institution_name: "Example Central Bank", measure: CPI, vintages: ["2026-09-02", "2026-12-09"], targets: QUARTERS,
  values: [[7.0, 6.8, 6.1, null], [7.0, 7.3, 6.0, 5.9]],
  changes: [change("2026-12", 7.0, 7.0), change("2027-03", 6.8, 7.3, true), change("2027-06", 6.1, 6.0)],
  cumulative: { "2026-12": 0, "2027-03": 0.5, "2027-06": -0.1 }, threshold: 0.4,
  threshold_basis: "0.4 points, the median quarterly move of the official figure over ten years",
  up: 1, down: 1, unchanged: 1, material: 1, mean: 0.133333, mean_absolute: 0.2, largest: change("2027-03", 6.8, 7.3, true),
};
const scored = (i: number, bucket: Scored["bucket"] = "h1"): Scored => ({
  institution: "example_cb", institution_name: "Example Central Bank", measure: CPI, published_on: `202${i % 6}-02-15`, target: `202${i % 6}-0${i % 2 ? 6 : 3}`,
  horizon: 1, bucket, forecast: 7.1, restated: false, first: 7.0, first_basis: "first_release", first_released_on: "2026-10-22", latest: 7.2,
  error_first: 0.1, error_latest: -0.1, no_change: 6.7,
});
const surprise = (target: string, size: number, earlier: number, ranked = false): Surprise => ({
  institution: "example_cb", institution_name: "Example Central Bank", measure: CPI, target, released_on: "2026-10-22", forecast_published_on: "2026-09-02",
  forecast: 7.0, actual: Number((7 + size).toFixed(1)), actual_basis: "first_release", surprise: size,
  direction: size > 0 ? "above" : size < 0 ? "below" : "in_line", earlier, percentile: ranked ? 75 : null, standardised: ranked ? 1.8 : null,
});
const nobody: Pick<ConsensusCell, "median" | "mean" | "low" | "high" | "lower_quartile" | "upper_quartile" | "standard_deviation" | "oldest_days"> =
  { median: null, mean: null, low: null, high: null, lower_quartile: null, upper_quartile: null, standard_deviation: null, oldest_days: null };
const REFERENCE = [{ institution_name: "Example Central Bank", published_on: "2026-12-09", value: 7.3 }];

/** One reference institution, two publications, one result: the shape of the real data at the end of 2026. */
export const THIN: Intelligence = {
  as_of: "2026-12-27", min_metric: 8, min_consensus: 3,
  measures: [{ key: CPI, indicator: "cpi_inflation", title: "Annual CPI inflation", definition: "SYNTHETIC", source: "Stats NZ", decimals: 1 }],
  coverage: [{ institution: "example_cb", institution_name: "Example Central Bank", kind: "central_bank", measure: CPI, vintages: 2, first_published_on: "2026-09-02", last_published_on: "2026-12-09", first_target: "2026-09", last_target: "2027-09", forecasts: 9, restated: 4, scored: 1 }],
  facts: [
    { id: "outcome-1", kind: "outcome", measure: CPI, text: "SYNTHETIC: annual CPI inflation was 7.2% in the September 2026 quarter.", source: "Stats NZ" },
    { id: "surprise-2", kind: "surprise", measure: CPI, text: "SYNTHETIC: 0.2 points above the forecast of 7.0%.", source: "Example Central Bank, document of 9 December 2026; Stats NZ" },
  ],
  insights: [], ai_state: "not_permitted", revisions: [REVISION], scored: [scored(4)], pending: 8, excluded: {},
  accuracy: (["first", "latest"] as const).map((against): Accuracy => ({
    institution: "example_cb", institution_name: "Example Central Bank", measure: CPI, bucket: "h1", against, segment: null, n: 1, first_target: "2024-03", last_target: "2024-03",
    bias: null, mae: null, rmse: null, median_ae: null, mae_low: null, mae_high: null, direction_hits: null, direction_n: null, relative: [], reason: "Needs 8 scored quarters; 1 so far.",
  })),
  rankings: [],
  rule_records: [{ measure: CPI, rule: "no_change", steps: 1, n: 80, first_target: "2006-12", last_target: "2026-09", bias: 0, mae: 0.52, rmse: 0.74, median_ae: 0.4, mae_low: 0.39, mae_high: 0.65, dm_p_value: null }],
  surprises: [surprise("2026-09", 0.2, 0)],
  surprise_indices: [{ institution_name: "Example Central Bank", value: null, target: null, reason: "SYNTHETIC reason: needs 12 earlier ones each." }],
  consensus: QUARTERS.map((target) => ({ measure: CPI, target, state: "no_bank", n: 0, banks: [], references: REFERENCE, stale: [], ...nobody })),
};

const bank = (x: string, value: number) => ({ institution_name: `Example Bank ${x}`, published_on: "2026-11-01", value });
/** What the page shows once enough has been scored and three banks forecast. */
export const RICH: Intelligence = {
  ...THIN, ai_state: "shown",
  insights: [{ statement: "SYNTHETIC: inflation was 0.2 points above the forecast.", interpretation: "SYNTHETIC: this may suggest firmer price pressures.", fact_ids: ["surprise-2"], model: "example-local-model", created_at: "2026-12-27T21:00:00+13:00" }],
  scored: Array.from({ length: 12 }, (_, i) => scored(i, i < 8 ? "h1" : "h4")),
  accuracy: [{
    institution: "example_cb", institution_name: "Example Central Bank", measure: CPI, bucket: "h1", against: "first", segment: null, n: 24, first_target: "2020-03", last_target: "2025-12",
    bias: 0.12, mae: 0.34, rmse: 0.45, median_ae: 0.3, mae_low: 0.25, mae_high: 0.44, direction_hits: 15, direction_n: 22,
    relative: [{ rule: "no_change", n: 24, mae_ratio: 0.71, rmse_ratio: 0.7, dm_statistic: null, dm_p_value: null, on_revised_data: 3 }], reason: null,
  }],
  rankings: [{ measure: CPI, bucket: "h1", against: "first", names: ["Example Bank A", "Example Central Bank"], mae: [0.31, 0.34], n: 12, reason: null }],
  surprises: ["2025-09", "2025-12", "2026-03", "2026-06", "2026-09"].map((q, i) => surprise(q, [0.3, -0.2, 0, 0.1, 0.4][i], 9 + i, true)),
  surprise_indices: [{ institution_name: "Example Central Bank", value: 0.64, target: "2026-09", reason: null }],
  consensus: [
    { measure: CPI, target: "2026-12", state: "consensus", n: 4, banks: [bank("A", 7.0), bank("B", 7.2), bank("C", 7.4), bank("D", 8.0)], references: REFERENCE, stale: ["Example Bank E"],
      median: 7.3, mean: 7.4, low: 7.0, high: 8.0, lower_quartile: 7.15, upper_quartile: 7.55, standard_deviation: 0.432049, oldest_days: 56 },
    { measure: CPI, target: "2027-03", state: "two_banks", n: 2, banks: [bank("A", 7.0), bank("B", 7.2)], references: [], stale: [], ...nobody, low: 7.0, high: 7.2, oldest_days: 56 },
    { measure: CPI, target: "2027-06", state: "one_bank", n: 1, banks: [bank("A", 7.0)], references: [], stale: [], ...nobody, low: 7.0, high: 7.0, oldest_days: 56 },
  ],
};
