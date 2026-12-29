/**
 * Inflation and the track record (Phase 5C), hand-written like `econometrics.ts`: internal routes, mounted only on loopback with the
 * internal drafts on. It mirrors `research/prospective/api_models.py`. Never requested on the static site.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson } from "./client";
import type { Horizon, Target } from "./econometrics";
import { DASHBOARD_CLIENT, internalIsOn, orUnpublished } from "./hooks";

/** Only forecasts stored before their result count. `supported`: smaller errors on at least eight quarters. `better`: also unlikely to be chance. */
export type Standing = "too_few" | "benchmark" | "experimental" | "supported" | "better";
export type ForecastStatus = { checked_at: string | null; outcome: "stored" | "unchanged" | "no_data" | "failed" | null };
export type Range = { level: number; low: number; high: number };
export type StoredForecast = {
  target: Target; quarter: string; horizon: Horizon; model: string; title: string; benchmark: boolean; shown: boolean; value: number; annual: number | null;
  family: string | null; ranges: Range[]; errors: number; counts: boolean; reason: "already_published" | "inputs_differ" | null; created_at: string; judged: number;
};
export type PricePart = { slug: string; name: string; share: number; change: number; points: number; known_months: number };
export type Parts = { parts: PricePart[]; rest_share: number; rest_change: number; rest_points: number; left_out: Record<string, string> };
export type EventKey = "gdp_falls" | "inflation_above_3" | "inflation_eases" | "unemployment_rises";
export type EventChance = { target: Target; quarter: string; horizon: Horizon; model: string; title: string; event: EventKey; probability: number | null; withheld: string | null; n: number; events: number };
export type PathStep = { created_at: string; horizon: Horizon; value: number; low: number | null; high: number | null };
export type OpenQuarter = {
  quarter: string; horizon: Horizon; due: string | null; forecasts: StoredForecast[]; parts: Parts | null; paths: { model: string; title: string; steps: PathStep[] }[];
  lowest: number; highest: number;
};
export type PriceGroup = { slug: string; name: string; month: string; share: number; monthly: number | null; annual: number | null; points: number | null; history: Record<string, number> };
export type MonthlyPrices = {
  month: string; published_at: string; captured_at: string; groups: PriceGroup[]; missing: string[]; share: number;
  together_monthly: number | null; together_annual: number | null; together: Record<string, number>;
};
export type Comparison = {
  model: string; title: string; horizon: Horizon; sample: "all" | "calm" | "recent"; n: number; rmse: number; mae: number; bias: number; rmse_ratio: number;
  mae_ratio: number; wins: number; worst: string; ratio_without_worst: number;
};
export type PrimaryTest = { hypothesis: string; model: string; reference: string; horizon: Horizon; n: number; rmse_ratio: number | null; p_value: number | null };
export type PastPoint = { quarter: string; actual: number; components: number | null; mean4: number | null };
export type Exploratory = { references: Record<string, string>; rows: Comparison[]; primary: PrimaryTest[]; points: Partial<Record<Horizon, PastPoint[]>> };
export type InflationPage = {
  status: ForecastStatus;
  state: { id: number; created_at: string; cutoff: string; design_version: string; code_version: string; fingerprint: string; weights_changed: string[] } | null;
  monthly: MonthlyPrices | null; quarters: OpenQuarter[]; events: EventChance[]; exploratory: Exploratory | null;
};

export type LevelRecord = { level: number; hits: number; n: number; width: number; supported: boolean };
export type FamilyRecord = { family: string; n: number; wis: number; crps: number | null; levels: LevelRecord[]; pit: number[] | null; supported: boolean };
export type Calibration = { target: Target; horizon: Horizon; model: string; title: string; chosen: string | null; families: FamilyRecord[] };
export type TrackRow = {
  target: Target; horizon: Horizon; model: string; title: string; reference: string; standing: Standing; quarters: number; pairs: number; rmse: number | null;
  mae: number | null; bias: number | null; rmse_ratio: number | null; mae_ratio: number | null; p_value: number | null; coverage: Record<string, [number, number]>;
};
export type Judged = {
  target: Target; quarter: string; horizon: Horizon; model: string; title: string; shown: boolean; value: number; made_at: string; published_at: string;
  first: number; corrected: number | null; latest: number; inside: boolean | null;
};
export type Waiting = { target: Target; quarter: string; horizon: Horizon; models: number; made_at: string; due: string | null };
export type Vintage = { slug: string; releases: number; captured: number; published: number; corrected: number; first: string | null; last: string | null; captured_from: string | null };
export type TrackPage = {
  status: ForecastStatus; needs: { supported: number; coverage: number; test: number }; began: string | null; archived: number; waiting: Waiting[];
  records: TrackRow[]; judged: Judged[]; left_out: Record<string, number>; calibration: Calibration[]; vintages: Vintage[];
};

function useView<T>(name: string, path: string) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ["econometrics", name],
    queryFn: async ({ signal }) => ((await internalIsOn(client)) ? orUnpublished(getJson<T>(`/api/internal/econometrics/${path}`, signal, DASHBOARD_CLIENT)) : null),
  });
}
export const useInflation = () => useView<InflationPage>("inflation", "inflation");
export const useTrackRecord = () => useView<TrackPage>("track", "track-record");
