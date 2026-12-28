import type { Horizon, ModelStatus, Nowcast, Reason, Target } from "@/api/econometrics";
import { formatNumber, monthLabel } from "@/lib/format";

export const TARGETS: Record<Target, { title: string; short: string }> = {
  gdp: { title: "Quarterly GDP growth", short: "GDP" },
  cpi: { title: "Consumer prices", short: "CPI" },
  unemployment: { title: "Unemployment rate", short: "Unemployment" },
};
/** How much was known: by the months of card spending already published, which is how the tests define each point. */
export const HORIZONS: Record<Horizon, { short: string; long: string }> = {
  h0: { short: "Quarter start", long: "on the first day of the quarter" },
  h1: { short: "1 month", long: "with one month of card spending published" },
  h2: { short: "2 months", long: "with two months of card spending published" },
  h3: { short: "3 months", long: "with three months of card spending published" },
  h4: { short: "Day before", long: "the day before the result is published" },
};
export const STATUS: Record<ModelStatus, string> = {
  benchmark: "Simple rule", experimental: "Experimental", candidate: "Passed on past data", proven: "Passed on new data",
};
export const REASONS: Record<Reason, string> = {
  diagnostic: "Shown for comparison only",
  too_few: "Too few quarters to judge",
  worse_development: "Worse than the simple rule over the years it was built on",
  worse_without_exceptional: "Worse than the simple rule outside 2020 and 2021",
  no_holdout: "Not tested on the untouched years",
  worse_holdout: "Worse than the simple rule in the untouched years",
  incomplete: "Not worked out for every quarter",
  not_comparable: "Cannot be compared with the simple rule: too few quarters, or a rule that made no error",
};
export const RELEASES: Record<string, string> = {
  "gross-domestic-product": "GDP", "consumers-price-index": "CPI", "labour-market-statistics": "Labour market",
  "electronic-card-transactions": "Card spending", "international-migration": "Migration", "official-cash-rate": "Cash rate",
};
export const RULES = { contraction: "Contraction", recovery: "Recovery", slowdown: "Slowdown", expansion: "Expansion" } as const;

export const pct = (v: number, decimals = 1) => `${formatNumber(v, { decimals })}%`;
export const signed = (v: number, decimals = 2) => formatNumber(v, { signed: true, decimals });
export const quarter = (q: string) => `${monthLabel(q)} quarter`;
export const nowcastName = (n: Pick<Nowcast, "target" | "quarter">) => `${TARGETS[n.target].title}, ${quarter(n.quarter)}`;
/** "0.2 points higher": never a sign alone. Compared at the printed decimal. */
export function compared(difference: number): string {
  const size = formatNumber(Math.abs(difference), { decimals: 1 });
  return size === "0.0" ? "the same" : `${size} points ${difference > 0 ? "higher" : "lower"}`;
}
export const passed = (s: ModelStatus) => s === "candidate" || s === "proven";
