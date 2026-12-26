import type { BankForecast, BankForecasts } from "@/api/bank";
import { formatForecastValue } from "@/charts/forecasts";
import { formatCivilDate } from "@/lib/format";
import { UNIT_LABELS } from "@/pages/ResearchDetail";
import { ADJUSTMENT_LABELS, INDICATOR_NAMES } from "./labels";

/** Left out only because the bank has a newer report that was not (fully) read. Any other reason is not listed here. */
const NOT_CURRENT = new Set(["newer_report_not_read", "newer_report_incomplete"]);
const id = (summary: number, path: string | null) => `${summary}|${path ?? ""}`;

const target = ({ forecast: f, adjustment }: BankForecast) =>
  JSON.stringify([f.institution.key, f.indicator_label, f.unit, adjustment, f.scenario, f.horizon]);

export function earlierForecasts(data: BankForecasts, indicator: string): BankForecast[] {
  const held = new Set(data.excluded.filter((e) => NOT_CURRENT.has(e.code)).map((e) => id(e.summary_id, e.claim_path)));
  const found = data.forecasts.filter((f) => f.forecast.indicator === indicator && held.has(id(f.forecast.summary_id, f.claim_path)));
  // Every older report is held back too, so keep only the newest figure for the same measure and period.
  const newest = new Map<string, string>();
  for (const f of found) {
    const date = f.forecast.published_on ?? "";
    if (date >= (newest.get(target(f)) ?? "")) newest.set(target(f), date);
  }
  return found.filter((f) => (f.forecast.published_on ?? "") === newest.get(target(f)));
}

export const dateLabel = (f: BankForecast) =>
  `${f.date_basis === "as_at" ? "As at" : "Published"} ${formatCivilDate(f.forecast.published_on)}`;

/**
 * The newest figures read from a bank whose later report was not read. They are shown with their date and never mixed
 * with current forecasts: the consensus, the spread and the table above leave them out.
 */
export function BankEarlier({ items, indicator, onSelect }: { items: BankForecast[]; indicator: string; onSelect: (f: BankForecast) => void }) {
  if (items.length === 0) return null;
  const name = INDICATOR_NAMES[indicator] ?? indicator;
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-semibold">Latest figures read, not confirmed as current</h4>
      <p className="max-w-[70ch] text-sm text-muted-foreground">
        The bank has published a newer report whose figures could not be read, so it may have changed these. They are left out of the
        table above, the consensus and the spread.
      </p>
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[32rem] border-collapse text-sm">
          <caption className="sr-only">{name} forecasts not confirmed as current, with the date of each</caption>
          <thead>
            <tr className="border-b-2 border-rule-strong text-left">
              <th scope="col" className="py-2 pr-4 font-medium">Target period</th>
              <th scope="col" className="py-2 pr-4 font-medium">Bank</th>
              <th scope="col" className="py-2 pr-4 font-medium">Measure</th>
              <th scope="col" className="py-2 pr-4 font-medium">Date</th>
              <th scope="col" className="py-2 text-right font-medium">Forecast</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const f = item.forecast;
              const shown = formatForecastValue(f.value ?? 0, UNIT_LABELS[f.unit ?? ""] ?? f.unit ?? "");
              return (
                <tr key={id(f.summary_id, item.claim_path)} className="border-b">
                  <th scope="row" className="py-2 pr-4 text-left font-normal">{f.horizon}</th>
                  <td className="py-2 pr-4">{f.institution.name}</td>
                  <td className="py-2 pr-4 text-muted-foreground">
                    {[f.indicator_label, ADJUSTMENT_LABELS[item.adjustment]].filter(Boolean).join(", ")}
                  </td>
                  <td className="py-2 pr-4 text-muted-foreground">{dateLabel(item)}</td>
                  <td className="py-2 text-right tabular-nums">
                    <button
                      type="button"
                      aria-label={`${f.institution.name}, ${f.horizon}: ${shown}, not confirmed as current`}
                      onClick={() => onSelect(item)}
                      className="min-h-11 rounded px-2 underline decoration-dotted underline-offset-4 hover:bg-muted focus-visible:outline focus-visible:outline-2"
                    >
                      {shown}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
