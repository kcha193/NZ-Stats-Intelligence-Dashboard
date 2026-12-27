import type { Bucket, ObservedBasis, Rule } from "@/api/intelligence";
import { formatNumber } from "@/lib/format";

export const BUCKET_LABELS: Record<Bucket, string> = {
  backcast: "Quarter already over", nowcast: "Same quarter", h1: "1 quarter ahead", h2: "2 quarters ahead", h3: "3 quarters ahead",
  h4: "4 quarters ahead", h5_8: "5 to 8 quarters ahead", h9: "9 or more quarters ahead",
};
export const RULE_LABELS: Record<Rule, string> = { no_change: "No change", ten_year_mean: "Ten-year average" };
/** What the first figure of a quarter really is. Only a copy taken on the release day may be called first published. */
export const BASIS_LABELS: Record<ObservedBasis, string> = {
  first_release: "first published", own_release_captured_late: "earliest held", later_release: "from a later release",
  latest: "latest", not_revised: "not revised",
};
export const rate = (v: number, decimals: number) => `${formatNumber(v, { decimals })}%`;
export const signed = (v: number, decimals: number) => formatNumber(v, { signed: true, decimals });
/** A p-value is never shown as zero. */
export const pValue = (p: number) => (p < 0.01 ? "<0.01" : p.toFixed(2));
/** Statistics carry one more digit than the figures behind them. */
export const stat = (v: number | null, decimals: number) => (v === null ? "–" : formatNumber(v, { decimals: decimals + 1 }));
