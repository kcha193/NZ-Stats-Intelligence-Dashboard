import { useState } from "react";
import type { Accuracy as Cell, Against, Bucket, Intelligence, IntelMeasure } from "@/api/intelligence";
import { EChart } from "@/charts/EChart";
import { errorsOption } from "@/charts/intelligence";
import { useChartTheme } from "@/charts/theme";
import { Segmented } from "@/components/Segmented";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "./Section";
import { BASIS_LABELS, BUCKET_LABELS, RULE_LABELS, pValue, rate, signed, stat } from "./words";

const AGAINST: { value: Against; label: string }[] = [{ value: "first", label: "Earliest figure" }, { value: "latest", label: "Latest figure" }];
const SEGMENTS: Record<string, string> = {
  below: "Inflation below 1% when made", inside: "Inflation 1% to 3% when made", above: "Inflation above 3% when made", unknown: "Inflation not known",
};
const share = (v: number | null) => (v === null ? "–" : `${v.toFixed(2)}×`);

function Metrics({ cells, m }: { cells: Cell[]; m: IntelMeasure }) {
  return (
    <DataTable label={`${m.title}: accuracy`} caption="Error statistics by institution and horizon, in percentage points, with the number of quarters scored" wide="60rem"
      columns={[{ label: "Institution and horizon" }, { label: "Quarters", numeric: true }, { label: "Bias", numeric: true }, { label: "Mean absolute error (95% interval)", numeric: true },
        { label: "Root mean square", numeric: true }, { label: "Median", numeric: true }, { label: "Direction right", numeric: true }, { label: "Against no change", numeric: true }]}>
      {cells.map((c) => {
        const rule = c.relative.find((r) => r.rule === "no_change");
        return (
          <tr key={`${c.institution}${c.bucket}${c.segment}`} className="border-b">
            <th scope="row" className={ROW_HEAD}>{c.institution_name}<span className="block text-xs text-muted-foreground">{BUCKET_LABELS[c.bucket]}{c.segment && `. ${SEGMENTS[c.segment] ?? c.segment}`}</span></th>
            <td className={NUM}>{c.n}</td>
            <td className={NUM}>{c.bias === null ? "–" : signed(c.bias, m.decimals + 1)}</td>
            <td className={NUM}>{stat(c.mae, m.decimals)}{c.mae_low !== null && <span className="block text-xs text-muted-foreground">{stat(c.mae_low, m.decimals)} to {stat(c.mae_high, m.decimals)}</span>}</td>
            <td className={NUM}>{stat(c.rmse, m.decimals)}</td>
            <td className={NUM}>{stat(c.median_ae, m.decimals)}</td>
            <td className={NUM}>{c.direction_n ? `${c.direction_hits} of ${c.direction_n}` : "–"}</td>
            <td className={NUM}>{share(rule?.mae_ratio ?? null)}{rule?.dm_p_value != null && <span className="block text-xs text-muted-foreground">p {pValue(rule.dm_p_value)}</span>}</td>
          </tr>
        );
      })}
    </DataTable>
  );
}

function MeasureAccuracy({ data, m, against }: { data: Intelligence; m: IntelMeasure; against: Against }) {
  const theme = useChartTheme();
  const scored = data.scored.filter((s) => s.measure === m.key).sort((a, b) => b.target.localeCompare(a.target) || b.published_on.localeCompare(a.published_on));
  const cells = data.accuracy.filter((a) => a.measure === m.key && a.against === against);
  const known = cells.filter((c) => c.mae !== null);
  const rules = data.rule_records.filter((r) => r.measure === m.key);
  const ranks = data.rankings.filter((r) => r.measure === m.key && r.against === against);
  const buckets = (Object.keys(BUCKET_LABELS) as Bucket[]).filter((b) => scored.some((s) => s.bucket === b));
  const key = against === "first" ? "error_first" : "error_latest";
  return (
    <article aria-label={`${m.title}: accuracy`} className="space-y-5 border-t pt-5">
      <h3 className="type-card">{m.title}</h3>
      {m.indicator === "ocr" && (
        <p className="max-w-[62ch] text-sm text-muted-foreground">The Reserve Bank sets this rate itself, so a small error in its own near-term figure is no sign of forecasting skill.</p>
      )}
      {known.length > 0 && <Metrics cells={known} m={m} />}
      {known.length === 0 && (
        <Thin>
          {scored.length === 0
            ? "No forecast of this measure has met its result yet."
            : `Too few results to judge accuracy: ${scored.length} ${scored.length === 1 ? "forecast has" : "forecasts have"} met a result, and an average needs ${data.min_metric} quarters at the same horizon.`}
        </Thin>
      )}
      {ranks.filter((r) => r.names.length > 0).map((r) => (
        <p key={r.bucket} className="text-sm">{BUCKET_LABELS[r.bucket]}, on the same {r.n} quarters, from smallest average error: {r.names.map((x, i) => `${x} (${stat(r.mae[i], m.decimals)})`).join(", ")}.</p>
      ))}
      {scored.length >= data.min_metric && (
        <EChart option={errorsOption(scored, buckets.map((b) => ({ key: b, label: BUCKET_LABELS[b] })), key, m.decimals, theme)} height={240}
          ariaLabel={`${m.title}: each forecast error in percentage points, by horizon`} />
      )}
      {scored.length > 0 && (
        <DataTable label={`${m.title}: scored forecasts`} caption="Each forecast that has met its official result. Errors are the forecast minus the result, in percentage points."
          columns={[{ label: "Quarter" }, { label: "Forecast by" }, { label: "Horizon" }, { label: "Forecast", numeric: true }, { label: "Result", numeric: true }, { label: "Error", numeric: true }, { label: "Error of no change", numeric: true }]}>
          {scored.slice(0, 12).map((s) => {
            const actual = against === "first" ? s.first : s.latest;
            return (
              <tr key={`${s.institution}${s.published_on}${s.target}`} className="border-b">
                <th scope="row" className={ROW_HEAD}>{monthLabel(s.target)}</th>
                <td className={TEXT}>{s.institution_name}<span className="block text-xs text-muted-foreground">{formatCivilDate(s.published_on)}</span></td>
                <td className={TEXT}>{BUCKET_LABELS[s.bucket]}</td>
                <td className={NUM}>{rate(s.forecast, m.decimals)}</td>
                <td className={NUM}>{rate(actual, m.decimals)}<span className="block text-xs text-muted-foreground">{BASIS_LABELS[against === "first" ? s.first_basis : s.first_basis === "not_revised" ? "not_revised" : "latest"]}</span></td>
                <td className={`${NUM} font-medium`}>{signed(s[key], m.decimals)}</td>
                <td className={NUM}>{s.no_change === null ? "–" : signed(s.no_change - actual, m.decimals)}</td>
              </tr>
            );
          })}
        </DataTable>
      )}
      {rules.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer">How hard is this to forecast? Two simple rules on {rules[0].n} quarters</summary>
          <div className="mt-3 space-y-2">
            <DataTable label={`${m.title}: simple rules`} caption="Average errors of simple forecasting rules on the official history" wide="48rem"
              columns={[{ label: "Quarters from last known figure" }, { label: "Rule" }, { label: "Mean absolute error (95% interval)", numeric: true }, { label: "Median error", numeric: true }, { label: "Root mean square", numeric: true }, { label: "p, against no change", numeric: true }]}>
              {rules.map((r) => (
                <tr key={`${r.rule}${r.steps}`} className="border-b">
                  <th scope="row" className={ROW_HEAD}>{r.steps}</th>
                  <td className={TEXT}>{RULE_LABELS[r.rule]}</td>
                  <td className={NUM}>{stat(r.mae, m.decimals)}{r.mae_low !== null && <span className="text-xs text-muted-foreground"> ({stat(r.mae_low, m.decimals)} to {stat(r.mae_high, m.decimals)})</span>}</td>
                  <td className={NUM}>{stat(r.median_ae, m.decimals)}</td>
                  <td className={NUM}>{stat(r.rmse, m.decimals)}</td>
                  <td className={NUM}>{r.dm_p_value === null ? "–" : pValue(r.dm_p_value)}</td>
                </tr>
              ))}
            </DataTable>
            <p className="max-w-[70ch] text-xs text-muted-foreground">
              {monthLabel(rules[0].first_target)} to {monthLabel(rules[0].last_target)}, on today&apos;s revised figures, so this flatters the rules a little. Large errors in 2020 raise the averages; the median is less affected.
            </p>
          </div>
        </details>
      )}
    </article>
  );
}

export function Accuracy({ data, measures }: { data: Intelligence; measures: IntelMeasure[] }) {
  const [against, setAgainst] = useState<Against>("first");
  const institutions = new Set(data.scored.map((s) => s.institution)).size;
  return (
    <Section id="accuracy-title" title="Forecast accuracy"
      lead="Forecasts compared with the official result, counting only those published before the result came out. Errors are the forecast minus the result. Horizons are never mixed.">
      <div><Segmented<Against> label="Compare with" value={against} onChange={setAgainst} options={AGAINST} /></div>
      {institutions < 2 && <Thin>There is no ranking of institutions: it takes at least two of them, scored on the same {data.min_metric} quarters.</Thin>}
      {measures.map((m) => <MeasureAccuracy key={m.key} data={data} m={m} against={against} />)}
    </Section>
  );
}
