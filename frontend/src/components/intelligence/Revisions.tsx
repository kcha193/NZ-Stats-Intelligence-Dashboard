import { useState } from "react";
import type { IntelMeasure, RevisionTable } from "@/api/intelligence";
import { EChart } from "@/charts/EChart";
import { vintageOption } from "@/charts/intelligence";
import { useChartTheme } from "@/charts/theme";
import { Segmented } from "@/components/Segmented";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { Section, Thin } from "./Section";
import { rate, signed } from "./words";

type Mode = "changes" | "levels";
const MODES: { value: Mode; label: string }[] = [{ value: "changes", label: "Changes" }, { value: "levels", label: "Levels" }];

/** Colour only helps the eye along the row: every cell states its own number, signed when it is a change. */
function shade(value: number | null, max: number, mode: Mode): string | undefined {
  if (value === null || max === 0 || value === 0) return undefined;
  const pole = mode === "levels" || value > 0 ? "var(--chart-1)" : "var(--chart-2)";
  return `color-mix(in srgb, ${pole} ${Math.round(8 + (Math.abs(value) / max) * 27)}%, transparent)`;
}

function VintageTable({ t, m, mode }: { t: RevisionTable; m: IntelMeasure; mode: Mode }) {
  const changes = new Map(t.changes.map((c) => [`${c.to_day}|${c.target}`, c]));
  const max = Math.max(0, ...(mode === "changes" ? t.changes.map((c) => Math.abs(c.change)) : t.values.flat().map((v) => Math.abs(v ?? 0))));
  const label = mode === "changes" ? "change in percentage points from the forecast before" : "forecast in percent";
  return (
    <div role="region" aria-label={`${m.title}, ${mode} by publication`} tabIndex={0} className="relative overflow-x-auto">
      <table className="w-full min-w-[56rem] border-separate border-spacing-0.5 text-xs tabular-nums">
        <caption className="pb-2 text-left text-xs text-muted-foreground">
          Rows: publication date. Columns: the quarter forecast. Cells: {label}.
          {mode === "changes" && t.threshold !== null && <> An asterisk marks a change of at least {t.threshold_basis}.</>}
        </caption>
        <thead>
          <tr>
            <th scope="col" className="py-1.5 pr-3 text-left font-medium">Published</th>
            {t.targets.map((q) => <th key={q} scope="col" className="px-2 py-1.5 text-right font-medium">{monthLabel(q)}</th>)}
          </tr>
        </thead>
        <tbody>
          {t.vintages.map((day, i) => (mode === "levels" || i > 0) && (
            <tr key={day}>
              <th scope="row" className="whitespace-nowrap py-1.5 pr-3 text-left font-normal">{formatCivilDate(day)}</th>
              {t.targets.map((q, j) => {
                const c = changes.get(`${day}|${q}`);
                const value = mode === "levels" ? t.values[i][j] : (c?.change ?? null);
                const text = value === null ? (t.values[i][j] === null ? "–" : "new") : mode === "levels" ? rate(value, m.decimals) : signed(value, m.decimals);
                return (
                  <td key={q} className="whitespace-nowrap rounded-sm px-2 py-1.5 text-right" style={{ background: shade(value, max, mode) }}>
                    <span className={value === null ? "text-muted-foreground" : ""}>{text}</span>
                    {mode === "changes" && c?.material && <><span aria-hidden>*</span><span className="sr-only"> (large)</span></>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OneRevision({ t, m }: { t: RevisionTable; m: IntelMeasure }) {
  const theme = useChartTheme();
  const [mode, setMode] = useState<Mode>("changes");
  const [picked, setPicked] = useState<string | null>(null);
  const day = picked && t.vintages.includes(picked) ? picked : t.vintages.at(-1)!;
  const before = t.vintages[t.vintages.indexOf(day) - 1] ?? null;
  const n = t.changes.length;
  return (
    <article aria-label={`${m.title}: ${t.institution_name}`} className="space-y-4 border-t pt-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 className="type-card">{m.title}</h3>
          <p className="mt-1 text-sm text-muted-foreground">{t.institution_name}</p>
        </div>
        {t.vintages.length > 1 && (
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            Forecast published
            <select value={day} onChange={(e) => setPicked(e.target.value)} className="min-h-11 rounded-md border bg-background px-2 py-1 text-foreground sm:min-h-0">
              {[...t.vintages].reverse().map((d) => <option key={d} value={d}>{formatCivilDate(d)}</option>)}
            </select>
          </label>
        )}
      </div>
      {t.largest ? (
        <p className="max-w-[70ch] text-sm leading-relaxed">
          {n} forecasts can be compared: {t.up} raised, {t.down} lowered, {t.unchanged} unchanged.
          {" "}The average change was {signed(t.mean!, m.decimals + 1)} points. The largest was {signed(t.largest.change, m.decimals)} points
          for the {monthLabel(t.largest.target)} quarter, from {rate(t.largest.old, m.decimals)} to {rate(t.largest.new, m.decimals)}.
        </p>
      ) : <Thin>Only one publication of this measure is held, so there is nothing to compare yet.</Thin>}
      <EChart option={vintageOption(t, before, day, m.decimals, theme)} height={260}
        ariaLabel={`${m.title}: ${t.institution_name}, ${before ? `forecasts published ${formatCivilDate(before)} and ${formatCivilDate(day)}` : `forecast published ${formatCivilDate(day)}`}`} />
      {n > 0 && (
        <div className="space-y-3">
          <div><Segmented<Mode> label={`Show ${m.title} as`} value={mode} onChange={setMode} options={MODES} /></div>
          <VintageTable t={t} m={m} mode={mode} />
        </div>
      )}
    </article>
  );
}

export function Revisions({ tables, measures }: { tables: RevisionTable[]; measures: IntelMeasure[] }) {
  const mine = measures.flatMap((m) => tables.filter((t) => t.measure === m.key).map((t) => ({ t, m })))
    .sort((a, b) => b.t.changes.length - a.t.changes.length);
  const [some, rest] = [mine.filter((x) => x.t.changes.length > 0), mine.filter((x) => x.t.changes.length === 0)];
  return (
    <Section id="revisions-title" title="Forecast revisions"
      lead="How one institution's forecast of the same quarter has moved between publications. A quarter that enters a projection for the first time is marked new; it is not a revision.">
      {some.length === 0 && <Thin>No institution has two forecasts of the same quarter for this indicator, so no revision can be shown.</Thin>}
      {some.map(({ t, m }) => <OneRevision key={`${t.institution}${t.measure}`} t={t} m={m} />)}
      {some.length > 0 && rest.length > 0 && (
        <p className="text-xs text-muted-foreground">Held from one publication only, so not compared: {rest.map(({ t, m }) => `${m.title} (${t.institution_name})`).join("; ")}.</p>
      )}
    </Section>
  );
}
