import type { Intelligence, IntelMeasure, Surprise } from "@/api/intelligence";
import { EChart } from "@/charts/EChart";
import { surpriseOption } from "@/charts/intelligence";
import { useChartTheme } from "@/charts/theme";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "./Section";
import { BASIS_LABELS, rate, signed } from "./words";

const WORDS: Record<Surprise["direction"], string> = { above: "Above forecast", below: "Below forecast", in_line: "In line" };
const MIN_CHART = 4;

function Series({ items, m }: { items: Surprise[]; m: IntelMeasure }) {
  const theme = useChartTheme();
  return (
    <figure aria-label={`${m.title}: surprises against ${items[0].institution_name}`} className="border-t pt-5">
      <figcaption className="type-card">{m.title} against {items[0].institution_name}</figcaption>
      <EChart option={surpriseOption(items, m.decimals, theme)} height={220} ariaLabel={`${m.title}: result minus forecast for each quarter, in percentage points`} />
    </figure>
  );
}

export function Surprises({ data, measures }: { data: Intelligence; measures: IntelMeasure[] }) {
  const of = new Map(measures.map((m) => [m.key, m]));
  const mine = data.surprises.filter((s) => of.has(s.measure));
  const recent = [...mine].sort((a, b) => b.released_on.localeCompare(a.released_on)).slice(0, 12);
  const series = [...new Set(mine.map((s) => `${s.institution}|${s.measure}`))]
    .map((key) => mine.filter((s) => `${s.institution}|${s.measure}` === key)).filter((x) => x.length >= MIN_CHART);
  return (
    <Section id="surprises-title" title="Economic surprises"
      lead="The official result minus the last forecast published before the day it came out. It says how a result compared with what was expected, and nothing about markets or policy.">
      {recent.length === 0 ? <Thin>No result of this indicator has a forecast published before it, so there is no surprise to measure.</Thin> : (
        <DataTable label="Recent surprises" caption="Recent official results against the last forecast made before each, in percentage points"
          columns={[{ label: "Result" }, { label: "Forecast" }, { label: "Actual", numeric: true }, { label: "Expected", numeric: true }, { label: "Surprise", numeric: true }, { label: "Size against earlier ones" }]}>
          {recent.map((s) => {
            const m = of.get(s.measure)!;
            return (
              <tr key={`${s.institution}${s.measure}${s.target}`} className="border-b">
                <th scope="row" className={ROW_HEAD}>{m.title}<span className="block text-xs text-muted-foreground">{monthLabel(s.target)} quarter, out {formatCivilDate(s.released_on)}</span></th>
                <td className={TEXT}>{s.institution_name}<span className="block text-xs text-muted-foreground">{formatCivilDate(s.forecast_published_on)}</span></td>
                <td className={NUM}>{rate(s.actual, m.decimals)}<span className="block text-xs text-muted-foreground">{BASIS_LABELS[s.actual_basis]}</span></td>
                <td className={NUM}>{rate(s.forecast, m.decimals)}</td>
                <td className={`${NUM} font-medium`}>{signed(s.surprise, m.decimals)}<span className="block text-xs font-normal text-muted-foreground">{WORDS[s.direction]}</span></td>
                <td className={TEXT}>{s.percentile === null
                  ? <span className="text-muted-foreground">Not enough history: {s.earlier} earlier, 8 needed</span>
                  : <>Larger than {Math.round(s.percentile)}% of {s.earlier}{s.standardised !== null && `; ${signed(s.standardised, 1)} times the usual size`}</>}</td>
              </tr>
            );
          })}
        </DataTable>
      )}
      {series.map((items) => <Series key={`${items[0].institution}${items[0].measure}`} items={items} m={of.get(items[0].measure)!} />)}
      {data.surprise_indices.map((i) => (
        <div key={i.institution_name} className="text-sm">
          <h3 className="type-card">Activity surprise index, against {i.institution_name}</h3>
          {i.value === null
            ? <p className="mt-1 max-w-[70ch] text-muted-foreground">Not calculated. {i.reason}</p>
            : <p className="mt-1 max-w-[70ch]"><span className="text-lg font-semibold tabular-nums">{signed(i.value, 1)}</span> for the {monthLabel(i.target!)} quarter. Zero means as expected; above zero means stronger growth or lower unemployment than expected. It is the plain average of the two standardised surprises; prices are left out.</p>}
        </div>
      ))}
    </Section>
  );
}
