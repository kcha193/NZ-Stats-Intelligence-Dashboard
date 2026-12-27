import type { ConsensusCell, Held, Intelligence, IntelMeasure } from "@/api/intelligence";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "./Section";
import { rate, stat } from "./words";

const AHEAD = 8;
const STATE: Record<ConsensusCell["state"], string> = { no_bank: "No bank", one_bank: "One bank, not a consensus", two_banks: "Two banks, a comparison", consensus: "Consensus" };
const names = (held: Held[], decimals: number) => held.map((h) => `${h.institution_name} ${rate(h.value, decimals)} (${formatCivilDate(h.published_on)})`).join("; ");

export function Consensus({ data, measures }: { data: Intelligence; measures: IntelMeasure[] }) {
  const shown = measures.map((m) => ({ m, cells: data.consensus.filter((c) => c.measure === m.key && c.n > 0).slice(0, AHEAD) })).filter((x) => x.cells.length > 0);
  const stale = [...new Set(data.consensus.filter((c) => measures.some((m) => m.key === c.measure)).flatMap((c) => c.stale))];
  return (
    <Section id="consensus-title" title="Consensus and disagreement"
      lead={`What the commercial banks expect together. It takes ${data.min_consensus} banks, one forecast each and none older than 180 days; the headline is the median, with every bank counted equally. The Reserve Bank and the Treasury are shown beside the banks and never counted.`}>
      {shown.length === 0 && <Thin>No commercial bank has a current forecast of this indicator that may be compared, so there is no consensus and no measure of disagreement. The Reserve Bank&apos;s own projections are above.</Thin>}
      {shown.map(({ m, cells }) => (
        <article key={m.key} aria-label={`${m.title}: consensus`} className="space-y-3 border-t pt-5">
          <h3 className="type-card">{m.title}</h3>
          <DataTable label={`${m.title}: banks together`} caption="The banks' forecasts together for each quarter ahead" wide="60rem"
            columns={[{ label: "Quarter" }, { label: "Coverage" }, { label: "Median", numeric: true }, { label: "Average", numeric: true }, { label: "Range", numeric: true }, { label: "Middle half", numeric: true }, { label: "Standard deviation", numeric: true }, { label: "Forecasts" }]}>
            {cells.map((c) => (
              <tr key={c.target} className="border-b align-top">
                <th scope="row" className={ROW_HEAD}>{monthLabel(c.target)}</th>
                <td className={TEXT}>{STATE[c.state]}<span className="block text-xs text-muted-foreground">{c.n} {c.n === 1 ? "bank" : "banks"}, oldest {c.oldest_days} days</span></td>
                <td className={`${NUM} font-medium`}>{c.median === null ? "–" : `${stat(c.median, m.decimals)}%`}</td>
                <td className={NUM}>{c.mean === null ? "–" : `${stat(c.mean, m.decimals)}%`}</td>
                <td className={NUM}>{c.n < 2 ? "–" : `${rate(c.low!, m.decimals)} to ${rate(c.high!, m.decimals)}`}</td>
                <td className={NUM}>{c.lower_quartile === null ? "–" : `${stat(c.lower_quartile, m.decimals)} to ${stat(c.upper_quartile, m.decimals)}%`}</td>
                <td className={NUM}>{stat(c.standard_deviation, m.decimals)}</td>
                <td className={`${TEXT} min-w-64 text-xs`}>{names(c.banks, m.decimals)}{c.references.length > 0 && <span className="block text-muted-foreground">Beside them: {names(c.references, m.decimals)}</span>}</td>
              </tr>
            ))}
          </DataTable>
        </article>
      ))}
      {stale.length > 0 && <p className="text-xs text-muted-foreground">Left out as older than 180 days: {stale.join(", ")}.</p>}
    </Section>
  );
}
