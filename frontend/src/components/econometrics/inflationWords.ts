import type { EventKey, Standing } from "@/api/inflation";
import type { Horizon } from "@/api/econometrics";
import { formatNumber } from "@/lib/format";

/** For consumer prices the point in the quarter is set by the months of prices already published. */
export const PRICE_HORIZONS: Record<Horizon, { short: string; long: string }> = {
  h0: { short: "No prices yet", long: "before any monthly prices of the quarter" },
  h1: { short: "1 month", long: "with one month of prices published" },
  h2: { short: "2 months", long: "with two months of prices published" },
  h3: { short: "3 months", long: "with all three months of prices published" },
  h4: { short: "Day before", long: "the day before the result is published" },
};
export const EVENTS: Record<EventKey, string> = {
  gdp_falls: "GDP falls over the quarter", inflation_above_3: "Annual inflation is above 3%", inflation_eases: "Annual inflation is lower than the quarter before",
  unemployment_rises: "Unemployment is higher than the quarter before",
};
export const WITHHELD: Record<string, string> = {
  few_forecasts: "Too few past forecasts to test it.",
  event_too_rare: "The event happened too rarely, or too often, to test it.",
  no_better_than_history: "No clearly better than how often it happened before.",
  not_calibrated: "Past chances were too high or too low.",
  origin_not_tested: "The quarter before has no result yet, or this forecast read other figures than the tests did.",
};
export const LEFT_OUT: Record<string, string> = {
  "its prices are not held": "prices not held", "it was not yet measured every month": "not measured every month before",
  "it has fewer than eight complete quarters": "too short a history since the last reweighting",
};
export const STANDINGS: Record<Standing, string> = {
  too_few: "Too few quarters", benchmark: "Simple rule", experimental: "No better so far", supported: "Smaller errors so far", better: "Better, unlikely by chance",
};
export const FAMILIES: Record<string, string> = {
  empirical: "Past errors as they were", gaussian: "Normal", student_t: "Student t", robust: "Normal, robust spread", conformal: "Conformal", adaptive: "Adaptive conformal", posterior: "The model's own",
};
export const NOT_JUDGED: Record<string, string> = {
  already_published: "made after the result was out", inputs_differ: "read other figures than the tests did", release_not_stored: "the first published result is not held",
};
/** The archive never says less than 5% or more than 95%. */
export const chance = (p: number) => (p >= 0.95 ? "95% or more" : p <= 0.05 ? "5% or less" : `${formatNumber(Math.round(p * 100), { decimals: 0 })}%`);
