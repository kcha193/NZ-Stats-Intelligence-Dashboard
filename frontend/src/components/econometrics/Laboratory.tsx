import { useState } from "react";
import { useBacktest, type Cell, type EconRun, type Horizon, type ModelRow, type Target } from "@/api/econometrics";
import { ChartCard } from "@/charts/ChartCard";
import { backtestOption } from "@/charts/econometrics";
import { useChartTheme } from "@/charts/theme";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "@/components/intelligence/Section";
import { pValue } from "@/components/intelligence/words";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatNumber, monthLabel } from "@/lib/format";
import { HORIZONS, REASONS, STATUS, TARGETS, passed } from "./words";

type Years = "all" | "recent";
const YEARS: { value: Years; label: string }[] = [{ value: "all", label: "All years" }, { value: "recent", label: "Untouched years" }];
const two = (v: number | null) => (v === null ? "–" : formatNumber(v, { decimals: 2 }));
const span = (n: number, p: [string, string]) => (n === 1 ? `1 quarter, ${monthLabel(p[0])}` : `${n} quarters, ${monthLabel(p[0])} to ${monthLabel(p[1])}`);

function Results({ cell }: { cell: Cell }) {
  return (
    <DataTable label="Model results" caption="Errors of every model relative to the simple rule. Below 1.00 is better than the rule." wide="68rem"
      columns={[{ label: "Model" }, { label: "Standing" }, { label: "Error against the rule (95% range)", numeric: true }, { label: "Outside 2020 and 2021", numeric: true }, { label: "Untouched years", numeric: true },
        { label: "R², untouched years", numeric: true }, { label: "Chance finding (adjusted p)", numeric: true }, { label: "Range held", numeric: true }]}>
      {cell.models.map((m) => (
        <tr key={m.model} className="border-b align-top">
          <th scope="row" className={ROW_HEAD}>{m.title}{m.model === cell.reference && <span className="block text-xs text-muted-foreground">The simple rule to beat</span>}</th>
          <td className={`${TEXT} min-w-56`}>
            <span className={passed(m.status) ? "font-medium" : ""}>{STATUS[m.status]}</span>
            {m.reasons.length > 0 && <span className="block text-xs text-muted-foreground">{m.reasons.map((r) => REASONS[r]).join(". ")}</span>}
          </td>
          <td className={NUM}>{two(m.ratio)}{m.ratio_low !== null && m.model !== cell.reference && <span className="block text-xs text-muted-foreground">{two(m.ratio_low)} to {two(m.ratio_high)}</span>}</td>
          <td className={NUM}>{two(m.calm_ratio)}</td>
          <td className={NUM}>{two(m.holdout_ratio)}</td>
          <td className={NUM}>{two(m.holdout_r2)}</td>
          <td className={NUM}>{m.holm_p === null ? "–" : pValue(m.holm_p)}</td>
          <td className={NUM}>{m.covered === null ? "–" : `${m.covered} of ${m.coverage_of}`}</td>
        </tr>
      ))}
    </DataTable>
  );
}

function Splits({ cell, picked }: { cell: Cell; picked: ModelRow }) {
  const rule = cell.models.find((m) => m.model === cell.reference)!;
  return (
    <div className="max-w-3xl">
    <DataTable label="Results by period" caption={`Typical error of ${picked.title} and ${rule.title} in different conditions, in percentage points`} wide="34rem"
      columns={[{ label: "Quarters" }, { label: "Number", numeric: true }, { label: rule.title, numeric: true }, ...(picked.model === rule.model ? [] : [{ label: picked.title, numeric: true }])]}>
      {cell.splits.map((s) => (
        <tr key={s.name} className="border-b">
          <th scope="row" className={ROW_HEAD}>{s.name}</th><td className={NUM}>{s.n}</td><td className={NUM}>{two(s.rmse[rule.model] ?? null)}</td>
          {picked.model !== rule.model && <td className={NUM}>{two(s.rmse[picked.model] ?? null)}</td>}
        </tr>
      ))}
    </DataTable>
    </div>
  );
}

function Past({ run, cell, picked }: { run: EconRun; cell: Cell; picked: ModelRow }) {
  const theme = useChartTheme();
  const query = useBacktest(run.id, cell.target, cell.horizon);
  const [years, setYears] = useState<Years>("all");
  const rule = cell.models.find((m) => m.model === cell.reference)!;
  const drawn = picked.model === rule.model ? [rule] : [picked, rule];
  return (
    <QueryBoundary query={query}>
      {(data) => {
        if (!data || data.points.length === 0) return <Thin>The quarter by quarter results are not available.</Thin>;
        const untouched = data.points.filter((p) => p.quarter >= data.holdout_from);
        const points = years === "recent" && untouched.length > 0 ? untouched : data.points;
        return (
          <ChartCard title={`${TARGETS[cell.target].title}: forecast against result`} question={`How close was each, ${HORIZONS[cell.horizon].long}?`} unit="percent" height={320}
            source={{ label: "Stats NZ, own calculation", calculated: run.created_at }}
            caveat={`${untouched.length > 0 ? "Shaded: the untouched years, used once, after every choice was made. " : ""}Each forecast used only figures released by its day, but in their latest revised form.`}
            option={backtestOption({ ...data, points }, drawn, theme)} csvFilename={`backtest-${cell.target}-${cell.horizon}.csv`}
            ariaLabel={`${drawn.map((m) => m.title).join(" and ")} against the published result, ${monthLabel(points[0].quarter)} to ${monthLabel(points.at(-1)!.quarter)}`}
            csvRows={points.map((p) => ({ period: p.quarter, published: p.actual, ...Object.fromEntries(drawn.map((m) => [m.model, p.values[m.model] === undefined ? null : Number(p.values[m.model].toFixed(3))])) }))}
            tableColumns={[{ key: "period", label: "Quarter" }, { key: "published", label: "Published", numeric: true }, ...drawn.map((m) => ({ key: m.model, label: m.title, numeric: true }))]}
            controls={untouched.length > 0 && <Segmented<Years> label="Years shown" value={years} onChange={setYears} options={YEARS} />} />
        );
      }}
    </QueryBoundary>
  );
}

function Data({ run }: { run: EconRun }) {
  return (
    <details>
      <summary className="min-h-11 cursor-pointer py-3 text-sm text-accent-ink underline underline-offset-4 focus-visible:outline focus-visible:outline-2 sm:min-h-0 sm:py-1">The data behind it: {run.series.length} official series</summary>
      <div className="mt-3">
        <DataTable label="Data used" caption="Every official series used, with its coverage, release delay and stored copies" wide="60rem"
          columns={[{ label: "Series" }, { label: "Covers" }, { label: "Periods (missing)", numeric: true }, { label: "Days to release", numeric: true }, { label: "Copies held", numeric: true }, { label: "Average revision seen", numeric: true }]}>
          {run.series.map((s) => (
            <tr key={s.key} className="border-b">
              <th scope="row" className={ROW_HEAD}>{s.name}<span className="block text-xs text-muted-foreground">{s.frequency}, {s.unit}{s.adjusted ? ", seasonally adjusted" : ""}</span></th>
              <td className={TEXT}>{monthLabel(s.first)} to {monthLabel(s.last)}</td><td className={NUM}>{s.observations} ({s.missing})</td><td className={NUM}>{s.lag}</td>
              <td className={NUM}>{s.copies}</td><td className={NUM}>{s.mean_revision === null ? "–" : formatNumber(s.mean_revision, { decimals: 2 })}</td>
            </tr>
          ))}
        </DataTable>
      </div>
    </details>
  );
}

export function Laboratory({ run }: { run: EconRun }) {
  const live = run.nowcasts.find((n) => run.cells.some((c) => c.target === n.target));
  const [wanted, setTarget] = useState<Target>(live?.target ?? run.cells[0].target);
  const target = run.cells.some((c) => c.target === wanted) ? wanted : run.cells[0].target; // a new run may lack the one in view
  const [horizon, setHorizon] = useState<Horizon>(live?.horizon ?? run.cells[0].horizon);
  const [model, setModel] = useState<string | null>(null);
  const cells = run.cells.filter((c) => c.target === target);
  const cell = cells.find((c) => c.horizon === horizon) ?? cells.at(-1)!;
  // To begin with, the model with the smallest error over the years it was built on: never chosen on the untouched years.
  const best = cell.models.filter((m) => m.family !== "benchmark" && m.ratio !== null).sort((a, b) => a.ratio! - b.ratio!)[0];
  const picked = cell.models.find((m) => m.model === model) ?? best ?? cell.models[0];
  const real = run.real_time.filter((r) => r.origins > 0);
  const proven = run.cells.some((c) => c.models.some((m) => m.status === "proven"));
  const targets = (Object.keys(TARGETS) as Target[]).filter((t) => run.cells.some((c) => c.target === t));
  const change = (t: Target) => { // keep the point in the quarter where the new target has it
    const own = run.cells.filter((c) => c.target === t);
    setTarget(t); setModel(null);
    if (!own.some((c) => c.horizon === horizon)) setHorizon(own.at(-1)!.horizon);
  };
  return (
    <Section id="lab-title" title="Model laboratory" lead="Every model was tested on past quarters as if it were that day. A model replaces the simple rule only when it does better over the years it was built on, outside 2020 and 2021, and again in years it had never seen.">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented label="What is forecast" value={target} onChange={change} options={targets.map((t) => ({ value: t, label: TARGETS[t].short }))} />
        <Segmented label="How much was known" value={cell.horizon} onChange={(h) => { setHorizon(h); setModel(null); }} options={cells.map((c) => ({ value: c.horizon, label: HORIZONS[c.horizon].short }))} />
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Model</span>
          <select value={picked.model} onChange={(e) => setModel(e.target.value)} className="min-h-11 max-w-[60vw] rounded-md border bg-background px-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 sm:min-h-8">
            {cell.models.map((m) => <option key={m.model} value={m.model}>{m.title}</option>)}
          </select>
        </label>
      </div>
      <Past run={run} cell={cell} picked={picked} />
      <Results cell={cell} />
      <Splits cell={cell} picked={picked} />
      <div className="max-w-[80ch] space-y-2 text-sm text-muted-foreground">
        <p>Built on: {span(cell.development_n, cell.development)}. {cell.holdout ? `Untouched until the end: ${span(cell.holdout_n, cell.holdout)}.` : "The untouched years have not been used."}</p>
        <p>
          The tests use today's revised figures, because few first-published copies are held.{" "}
          {real.length > 0 && `Test days on which every figure had already been copied here: ${real.map((r) => `${TARGETS[r.target].short} ${r.real_time} of ${r.origins}`).join(", ")}. The tests do not use those copies. `}
          {proven ? "Only a model marked “Passed on new data” has also been checked on nowcasts stored before the result." : "So nothing here is proven."} A model that did well may do worse in real use.
        </p>
      </div>
      <Data run={run} />
    </Section>
  );
}
