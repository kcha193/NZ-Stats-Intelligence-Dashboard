import { useState } from "react";
import { Link } from "react-router-dom";
import { useOcr } from "@/api/hooks";
import type { OfficialCashRate as Ocr } from "@/api/types";
import { ChartCard } from "@/charts/ChartCard";
import { appliesFrom, decisionsSince, effectiveDecisions, isPending, ocrOption, showOcr } from "@/charts/ocr";
import { useChartTheme } from "@/charts/theme";
import { ErrorState } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatAklDateTime, formatCivilDate } from "@/lib/format";
import { ROUTE_META } from "@/seo/routes";
import { useDocumentTitle } from "@/seo/useDocumentTitle";

const RANGES = [{ value: "5", label: "5 years" }, { value: "10", label: "10 years" }, { value: "all", label: "Since 1999" }];
const RECENT = 12;

function change(bp: number | null): string {
  if (bp === null) return "First decision";
  if (bp === 0) return "No change";
  return `${bp > 0 ? "Up" : "Down"} ${Math.abs(bp)} basis points`;
}

function inForceFrom(data: Ocr, d: Ocr["decisions"][number]): string {
  if (isPending(data, d)) return "Not yet in force";
  if (d.effective_on) return formatCivilDate(d.effective_on);
  return d.change_bp === 0 ? "Unchanged" : "Date not held";
}

function Fact({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="border-t border-rule-strong/30 pt-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
      {note && <dd className="text-xs text-muted-foreground">{note}</dd>}
    </div>
  );
}

function Dashboard({ data }: { data: Ocr }) {
  const theme = useChartTheme();
  const [range, setRange] = useState("10");
  const years = range === "all" ? null : Number(range);
  const newest = data.decisions.at(-1)!;
  const moved = effectiveDecisions(data).reverse().find((d) => d.change_bp);
  return (
    <div className="space-y-6">
      {data.stale && (
        <p role="note" className="rounded-md border p-4 text-sm">
          Not confirmed since {formatAklDateTime(data.checked_at)}. The Reserve Bank may have announced a decision since then.
        </p>
      )}
      {data.pending && (
        <p role="note" className="rounded-md border p-4 text-sm">
          Announced on {formatCivilDate(data.pending.announced_on)}: {showOcr(data.pending.rate)}. It is not yet in force.
        </p>
      )}
      <dl className="grid gap-4 sm:grid-cols-3">
        <Fact label="Rate in force" value={showOcr(data.rate)} note={`Confirmed to ${formatCivilDate(data.rates_through)}`} />
        <Fact label="Latest decision" value={change(newest.change_bp)} note={`Announced ${formatCivilDate(newest.announced_on)}${data.pending ? ", not yet in force" : ""}`} />
        <Fact label="Last change took effect" value={moved ? formatCivilDate(appliesFrom(moved)) : "None on record"} note={moved ? change(moved.change_bp) : undefined} />
      </dl>
      <ChartCard
        title="Official Cash Rate" question="How has the policy rate moved? It holds from one decision to the next." unit="percent"
        source={{ label: data.source, url: data.rates_url, updated: data.announced_on, captured: data.checked_at }}
        caveat="Drawn from the day each rate applied. For decisions before 2018 only the announcement date is held, usually one day earlier."
        controls={<Segmented label="History" value={range} onChange={setRange} options={RANGES} />}
        option={ocrOption(data, years, theme)} ariaLabel="Official Cash Rate history" csvFilename="official-cash-rate.csv"
        csvRows={decisionsSince(data, years).map((d) => ({
          announced_on: d.announced_on, effective_on: d.effective_on, rate: d.rate, change_basis_points: d.change_bp, unit: "percent",
        }))}
      />
      <section aria-labelledby="ocr-decisions" className="space-y-2">
        <h2 id="ocr-decisions" className="text-lg font-semibold">Recent decisions</h2>
        <div role="region" aria-label="Decisions table" tabIndex={0} className="overflow-x-auto">
          <table className="w-full min-w-[30rem] border-collapse text-sm tabular-nums">
            <thead>
              <tr className="border-b-2 border-rule-strong text-left">
                {["Announced", "In force from", "Rate", "Change"].map((h) => <th key={h} scope="col" className="py-2 pr-4 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {data.decisions.slice(-RECENT).reverse().map((d) => (
                <tr key={d.announced_on} className="border-b">
                  <th scope="row" className="py-2 pr-4 text-left font-normal">{formatCivilDate(d.announced_on)}</th>
                  <td className="py-2 pr-4">{inForceFrom(data, d)}</td>
                  <td className="py-2 pr-4">{showOcr(d.rate)}</td>
                  <td className="py-2 pr-4">{change(d.change_bp)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <p className="max-w-[70ch] text-sm text-muted-foreground">
        Source: {data.source}, <a className="underline underline-offset-2" href={data.decisions_url}>monetary policy decisions</a> and
        table B2 (series {data.series_id}). The two are stored only when they agree. Checked {formatAklDateTime(data.checked_at)}.
        These are the rates the Bank set; institutions&apos; forecasts are on the <Link className="underline underline-offset-2" to="/economic-outlook">economic outlook</Link> page.
      </p>
    </div>
  );
}

/** The public site holds no rate and a new local installation has none yet: both say the same thing. */
function NothingHeld() {
  return (
    <section aria-labelledby="ocr-status" className="rounded-md border p-4">
      <h2 id="ocr-status" className="text-lg font-semibold">No rate is held here</h2>
      <p className="mt-2 text-sm">
        The Official Cash Rate is set and published by the Reserve Bank of New Zealand. It appears here only on a computer that holds its
        own copy of the Bank&apos;s decisions and daily rates, so this page shows no figure.
      </p>
      <p className="mt-2 text-sm"><Link className="underline underline-offset-2" to="/economic-outlook">Economic outlook</Link></p>
    </section>
  );
}

export default function OfficialCashRate() {
  useDocumentTitle(ROUTE_META["/ocr"].title);
  const ocr = useOcr();
  return (
    <div className="max-w-5xl space-y-5">
      <header>
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Monetary policy</p>
        <h1 className="text-xl font-semibold tracking-tight">Official Cash Rate</h1>
      </header>
      {ocr.isError ? <ErrorState error={ocr.error} onRetry={() => void ocr.refetch()} />
        : ocr.isPending ? <p role="status" className="text-sm text-muted-foreground">Loading</p>
        : ocr.data ? <Dashboard data={ocr.data} /> : <NothingHeld />}
    </div>
  );
}
