import { useState } from "react";
import { useInstitutionOutlook, type OutlookCoverage, type OutlookMeasure } from "@/api/bank";
import { EChart } from "@/charts/EChart";
import { outlookOption, showRate } from "@/charts/outlook";
import { useChartTheme } from "@/charts/theme";
import { ErrorState } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { INDICATOR_NAMES } from "./labels";

const TABS = [
  { value: "cpi_inflation", label: "CPI" }, { value: "ocr", label: "OCR" },
  { value: "gdp", label: "GDP" }, { value: "unemployment", label: "Unemployment" },
];
const COVERAGE_LABELS: Record<OutlookCoverage["state"], string> = {
  current: "Current", held_back: "Held back", none: "None held", not_permitted: "No access",
};
const AHEAD = 6;

function Measure({ m }: { m: OutlookMeasure }) {
  const theme = useChartTheme();
  const last = m.actuals.at(-1);
  const ahead = [...new Set(m.paths.flatMap((p) => p.points.map((x) => x.period)))].sort()
    .filter((p) => !last || p > last.period).slice(0, AHEAD);
  const banks = m.paths.filter((p) => p.kind === "bank").length;
  return (
    <figure aria-label={m.title} className="border-t pt-5">
      <figcaption>
        <h3 className="type-card">{m.title}</h3>
        <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">{m.definition}</p>
      </figcaption>
      <EChart option={outlookOption(m, theme)} height={280} ariaLabel={`${m.title}: official results and forecasts by quarter`} />
      <div role="region" aria-label={`${m.title}, by quarter`} tabIndex={0} className="relative mt-3 overflow-x-auto">
        <table className="w-full min-w-[40rem] border-collapse text-sm tabular-nums">
          <caption className="sr-only">{m.title}: the latest official result and each institution&apos;s forecasts. A dash means no forecast for that quarter.</caption>
          <thead>
            <tr className="border-b-2 border-rule-strong text-left">
              <th scope="col" className="py-2 pr-4 font-medium">Source</th>
              {last && <th scope="col" className="px-3 py-2 text-right font-medium">{monthLabel(last.period)} (official)</th>}
              {ahead.map((p) => <th key={p} scope="col" className="px-3 py-2 text-right font-medium">{monthLabel(p)}</th>)}
            </tr>
          </thead>
          <tbody>
            {last && (
              <tr className="border-b">
                <th scope="row" className="min-w-36 py-2 pr-4 text-left font-normal">{m.actual_source}</th>
                <td className="px-3 py-2 text-right font-medium">{showRate(last.value, m.decimals)}</td>
                {ahead.map((p) => <td key={p} className="px-3 py-2 text-right text-muted-foreground">not yet published</td>)}
              </tr>
            )}
            {m.paths.map((p) => {
              const by = new Map(p.points.map((x) => [x.period, x.value]));
              const cell = (q: string) => (by.has(q) ? showRate(by.get(q)!, m.decimals) : "–");
              return (
                <tr key={p.key} className="border-b">
                  <th scope="row" className="min-w-36 py-2 pr-4 text-left font-normal">
                    {p.name}
                    <span className="block text-xs text-muted-foreground">Published {formatCivilDate(p.published_on)}</span>
                  </th>
                  {last && <td className="px-3 py-2 text-right">{by.has(last.period) ? `${cell(last.period)} forecast` : "–"}</td>}
                  {ahead.map((q) => <td key={q} className="px-3 py-2 text-right">{cell(q)}</td>)}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {banks === 0 && (
        <p className="mt-2 text-xs text-muted-foreground">No bank has a current forecast of this measure, so there is no consensus to show.</p>
      )}
    </figure>
  );
}

function Coverage({ rows }: { rows: OutlookCoverage[] }) {
  const indicators = [...new Set(rows.map((r) => r.indicator))];
  const institutions = [...new Map(rows.map((r) => [r.institution_key, r.institution_name]))];
  const reasons = [...new Map(rows.filter((r) => r.reason).map((r) => [`${r.state}|${r.reason}`, r])).values()];
  return (
    <div className="space-y-3">
      <h3 className="type-card">What is held</h3>
      <div role="region" aria-label="Forecast coverage" tabIndex={0} className="relative overflow-x-auto">
        <table className="w-full min-w-[36rem] border-collapse text-sm">
          <caption className="sr-only">Forecasts held for each institution and indicator</caption>
          <thead>
            <tr className="border-b-2 border-rule-strong text-left">
              <th scope="col" className="py-2 pr-4 font-medium">Institution</th>
              {indicators.map((i) => <th key={i} scope="col" className="px-3 py-2 font-medium">{INDICATOR_NAMES[i] ?? i}</th>)}
            </tr>
          </thead>
          <tbody>
            {institutions.map(([key, name]) => (
              <tr key={key} className="border-b">
                <th scope="row" className="min-w-36 py-2 pr-4 text-left font-normal">{name}</th>
                {indicators.map((i) => {
                  const r = rows.find((x) => x.institution_key === key && x.indicator === i)!;
                  return (
                    <td key={i} className={`px-3 py-2 ${r.state === "current" ? "font-medium" : "text-muted-foreground"}`}>
                      {COVERAGE_LABELS[r.state]}
                      {r.published_on && <span className="block text-xs font-normal text-muted-foreground">{formatCivilDate(r.published_on)}</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer">Why some are missing or held back</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
          {reasons.map((r) => <li key={`${r.state}|${r.reason}`}>{COVERAGE_LABELS[r.state]}: {r.reason}</li>)}
        </ul>
      </details>
    </div>
  );
}

/**
 * Official results beside each institution's current forecasts of exactly the same measure (Phase 4AU). Local only:
 * the hook asks for nothing on the public site or while internal analysis is off, and this then renders nothing.
 * `indicator`: chosen by the page around it, which then has the only control.
 */
export function InstitutionOutlook({ indicator: chosen }: { indicator?: string } = {}) {
  const outlook = useInstitutionOutlook();
  const [own, setIndicator] = useState("cpi_inflation");
  const indicator = chosen ?? own;
  if (outlook.isError) return <ErrorState error={outlook.error} onRetry={() => void outlook.refetch()} />;
  if (!outlook.data || outlook.data.coverage.length === 0) return null;
  const mine = outlook.data.measures.filter((m) => m.indicator === indicator);
  return (
    <section aria-labelledby="institution-outlook-title" className="space-y-8">
      <div>
        <h2 id="institution-outlook-title" className="type-section">Forecasts beside official results</h2>
        <p className="mt-2 max-w-[70ch] text-sm text-muted-foreground">
          Solid lines are published results; dashed lines are each institution&apos;s own forecasts, read from its published tables.
          Only identical measures share a chart. The Reserve Bank and the Treasury are references and never count as a bank.
        </p>
      </div>
      {!chosen && <Segmented label="Forecast measure" value={indicator} onChange={setIndicator} options={TABS} />}
      {mine.length === 0
        ? <p className="text-sm text-muted-foreground">No institution has a current, verified forecast of this indicator.</p>
        : mine.map((m) => <Measure key={m.key} m={m} />)}
      <Coverage rows={outlook.data.coverage} />
    </section>
  );
}
