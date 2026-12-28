/**
 * Econometrics and nowcasting (Phase 5B), hand-written like `briefing.ts`: internal routes, mounted only on loopback with the
 * internal drafts on. It mirrors `research/econometrics/api_models.py`. Never requested on the static site.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, getJson } from "./client";
import { DASHBOARD_CLIENT, internalIsOn, orUnpublished } from "./hooks";

export type Target = "gdp" | "cpi" | "unemployment";
export type Horizon = "h0" | "h1" | "h2" | "h3" | "h4";
/** `benchmark`: a simple rule to beat. `experimental`: did not pass every test. `candidate`: passed them on past data only. */
export type ModelStatus = "benchmark" | "experimental" | "candidate" | "proven";
export type Reason =
  | "diagnostic" | "too_few" | "worse_development" | "worse_without_exceptional" | "no_holdout" | "worse_holdout" | "incomplete" | "not_comparable";
export type Part = { key: string; title: string; value: number };
export type Step = { day: string; releases: string[]; corrected?: string[]; value: number; change: number | null; real_time: boolean };
export type Alternative = { model: string; title: string; family: string; status: ModelStatus; value: number };
export type Nowcast = {
  target: Target; quarter: string; horizon: Horizon; model: string; title: string; family: string; status: ModelStatus; usual_gap: boolean;
  value: number; low: number | null; high: number | null; annual: number | null; base: number; parts: Part[]; weights: Part[]; path: Step[];
  training: { first: string; last: string; rows: number | null; penalty: number | null; predictors: string[] };
  alternatives: Alternative[]; previous: { value: number; created_at: string; model: string; title: string } | null;
  reserve_bank: { measure: string; value: number; published_on: string; compared_with: number; difference: number } | null;
};
export type ModelRow = {
  model: string; title: string; family: string; status: ModelStatus; reasons: Reason[]; n: number | null; rmse: number | null; mae: number | null;
  bias: number | null; median_ae: number | null; ratio: number | null; ratio_low: number | null; ratio_high: number | null; calm_ratio: number | null;
  r2: number | null; wins: number; direction_right: number; direction_of: number; holm_p: number | null; cw_p: number | null; better: boolean;
  holdout_n: number | null; holdout_rmse: number | null; holdout_ratio: number | null; holdout_r2: number | null; covered: number | null;
  coverage_of: number | null; coverage_width: number | null; interval_shown: boolean;
};
export type Cell = {
  target: Target; horizon: Horizon; reference: string; headline: string; development: [string, string]; development_n: number; holdout: [string, string] | null; holdout_n: number;
  models: ModelRow[]; splits: { name: string; n: number; rmse: Record<string, number> }[];
};
export type StateModel = {
  model: string; states: number; means: number[]; bic: number; log_score: number; agreement: number | null; later_start: number | null; supported: boolean;
};
export type GrowthPoint = { quarter: string; growth: number; rule: "contraction" | "recovery" | "slowdown" | "expansion"; filtered: number | null; smoothed: number | null };
export type InflationPoint = { quarter: string; annual: number; rule: "below" | "inside" | "above"; move: "rising" | "falling" | "steady"; filtered: number | null; smoothed: number | null };
export type Regimes<P> = { last: string; chosen: string | null; breaks: string[]; models: StateModel[]; path: P[] };
export type EconSeries = {
  key: string; name: string; frequency: string; unit: string; adjusted: boolean; first: string; last: string; observations: number;
  missing: number; lag: number; copies: number; revised: number; mean_revision: number | null;
};
export type EconRun = {
  id: number; created_at: string; design_version: string; code_version: string; fingerprint: string; seconds: number; nowcasts: Nowcast[];
  cells: Cell[]; growth: Regimes<GrowthPoint> | null; inflation: Regimes<InflationPoint> | null; factor: { month: string; value: number }[];
  series: EconSeries[]; real_time: { target: Target; real_time: number; origins: number }[];
  /** Parts of the regimes that broke, as against had too little data. */
  failed: ("growth" | "inflation" | "factor")[];
};
export type EconStatus = { building: boolean; checked_at: string | null; outcome: "stored" | "unchanged" | "no_data" | "failed" | null };
export type PastNowcast = { created_at: string; target: Target; quarter: string; horizon: Horizon; title: string; status: ModelStatus; value: number };
export type EconometricsPage = { run: EconRun | null; status: EconStatus; history: PastNowcast[] };
export type Backtest = { target: Target; horizon: Horizon; holdout_from: string; points: { quarter: string; actual: number; values: Record<string, number> }[] };

const ROOT = "/api/internal/econometrics";
const POLL_MS = 3_000;

/** Asked again only while the server is working something out. Off, 404 or static: null. */
export function useEconometrics() {
  const client = useQueryClient();
  return useQuery({
    queryKey: ["econometrics", "page"],
    queryFn: async ({ signal }) => ((await internalIsOn(client)) ? orUnpublished(getJson<EconometricsPage>(ROOT, signal, DASHBOARD_CLIENT)) : null),
    refetchInterval: (q) => (q.state.data?.status.building ? POLL_MS : false),
  });
}

/** `run` is part of the key: another run has other errors. */
export function useBacktest(run: number, target: Target, horizon: Horizon) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ["econometrics", "backtest", run, target, horizon],
    queryFn: async ({ signal }) =>
      (await internalIsOn(client)) ? orUnpublished(getJson<Backtest>(`${ROOT}/backtest/${target}/${horizon}?run=${run}`, signal, DASHBOARD_CLIENT)) : null,
  });
}

/** Ask the server to compare the figures it holds with the last run. It answers at once and computes only if they changed. */
export async function requestNowcasts(): Promise<void> {
  const res = await fetch(`${ROOT}/refresh`, { method: "POST", credentials: "same-origin", headers: { Accept: "application/json", ...DASHBOARD_CLIENT } });
  if (!res.ok) throw new ApiError(res.status, res.statusText || `HTTP ${res.status}`);
}
