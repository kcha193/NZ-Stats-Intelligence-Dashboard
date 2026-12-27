/**
 * Forecast intelligence (Phase 4AV), hand-written like `bank.ts`: one internal route, mounted only on loopback with the
 * internal drafts on. It mirrors `research/intelligence/models.py`. Never requested on the static site.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useBankRoute } from "./bank";
import { draftsAreOn } from "./hooks";

export type Against = "first" | "latest";
export type Bucket = "backcast" | "nowcast" | "h1" | "h2" | "h3" | "h4" | "h5_8" | "h9";
export type Rule = "no_change" | "ten_year_mean";
export type FactKind = "outcome" | "official_revision" | "surprise" | "revision" | "disagreement" | "uncertainty" | "gap";
export type ObservedBasis = "first_release" | "own_release_captured_late" | "later_release" | "latest" | "not_revised";

export type IntelMeasure = { key: string; indicator: string; title: string; definition: string; source: string; decimals: number };
export type IntelCoverage = {
  institution: string; institution_name: string; kind: string; measure: string; vintages: number;
  first_published_on: string; last_published_on: string; first_target: string; last_target: string;
  forecasts: number; restated: number; scored: number;
};
export type IntelFact = { id: string; kind: FactKind; measure: string; text: string; source: string };
export type IntelInsight = { statement: string; interpretation: string; fact_ids: string[]; model: string; created_at: string };
export type Change = { target: string; from_day: string; to_day: string; old: number; new: number; change: number; material: boolean };
export type RevisionTable = {
  institution: string; institution_name: string; measure: string; vintages: string[]; targets: string[];
  values: (number | null)[][]; changes: Change[]; cumulative: Record<string, number>;
  threshold: number | null; threshold_basis: string | null; up: number; down: number; unchanged: number; material: number;
  mean: number | null; mean_absolute: number | null; largest: Change | null;
};
export type Scored = {
  institution: string; institution_name: string; measure: string; published_on: string; target: string; horizon: number;
  bucket: Bucket; forecast: number; restated: boolean; first: number; first_basis: ObservedBasis; first_released_on: string;
  latest: number; error_first: number; error_latest: number; no_change: number | null;
};
export type Relative = {
  rule: Rule; n: number; mae_ratio: number | null; rmse_ratio: number | null;
  dm_statistic: number | null; dm_p_value: number | null; on_revised_data: number;
};
export type Accuracy = {
  institution: string; institution_name: string; measure: string; bucket: Bucket; against: Against; segment: string | null;
  n: number; first_target: string; last_target: string; bias: number | null; mae: number | null; rmse: number | null;
  median_ae: number | null; mae_low: number | null; mae_high: number | null; direction_hits: number | null;
  direction_n: number | null; relative: Relative[]; reason: string | null;
};
export type Ranking = { measure: string; bucket: Bucket; against: Against; names: string[]; mae: number[]; n: number; reason: string | null };
export type RuleRecord = {
  measure: string; rule: Rule; steps: number; n: number; first_target: string; last_target: string; bias: number; mae: number;
  rmse: number; median_ae: number; mae_low: number | null; mae_high: number | null; dm_p_value: number | null;
};
export type Surprise = {
  institution: string; institution_name: string; measure: string; target: string; released_on: string;
  forecast_published_on: string; forecast: number; actual: number; actual_basis: ObservedBasis; surprise: number;
  direction: "above" | "below" | "in_line"; earlier: number; percentile: number | null; standardised: number | null;
};
export type SurpriseIndex = { institution_name: string; value: number | null; target: string | null; reason: string | null };
export type Held = { institution_name: string; published_on: string; value: number };
export type ConsensusCell = {
  measure: string; target: string; state: "no_bank" | "one_bank" | "two_banks" | "consensus"; n: number; banks: Held[];
  references: Held[]; stale: string[]; median: number | null; mean: number | null; low: number | null; high: number | null;
  lower_quartile: number | null; upper_quartile: number | null; standard_deviation: number | null; oldest_days: number | null;
};
export type Intelligence = {
  as_of: string; measures: IntelMeasure[]; coverage: IntelCoverage[]; facts: IntelFact[]; insights: IntelInsight[];
  ai_state: "shown" | "not_run" | "none_passed" | "not_permitted"; revisions: RevisionTable[]; scored: Scored[]; pending: number;
  excluded: Record<string, number>; accuracy: Accuracy[]; rankings: Ranking[]; rule_records: RuleRecord[]; surprises: Surprise[];
  surprise_indices: SurpriseIndex[]; consensus: ConsensusCell[]; min_metric: number; min_consensus: number;
};

export const useIntelligence = () => useBankRoute<Intelligence>("intelligence");

/** Whether the internal pages exist on this server, for the navigation. False while unknown and on the static site. */
export function useInternalPages(): boolean {
  const client = useQueryClient();
  return useQuery({ queryKey: ["internal-pages"], queryFn: () => draftsAreOn(client) }).data === true;
}
