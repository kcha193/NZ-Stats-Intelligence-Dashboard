import { useState } from "react";
import type { EconRun } from "@/api/econometrics";
import { ChartCard } from "@/charts/ChartCard";
import { momentumOption } from "@/charts/econometrics";
import { useChartTheme } from "@/charts/theme";
import { Section, Thin } from "@/components/intelligence/Section";
import { Segmented } from "@/components/Segmented";
import { formatNumber, monthLabel } from "@/lib/format";
import { passed } from "./words";

const MIN_MONTHS = 24;
type Span = "3" | "10" | "all";
const SPANS: { value: Span; label: string }[] = [{ value: "3", label: "3 years" }, { value: "10", label: "10 years" }, { value: "all", label: "All" }];

export function Momentum({ run }: { run: EconRun }) {
  const theme = useChartTheme();
  const [span, setSpan] = useState<Span>("3");
  const points = span === "all" ? run.factor : run.factor.slice(-12 * Number(span));
  const last = run.factor.at(-1);
  const alone = run.cells.flatMap((c) => (c.target === "gdp" ? c.models.filter((m) => m.model === "dfm") : []));
  const verdict = alone.length > 0 && !alone.some((m) => passed(m.status)) ? " On its own it has not passed the tests against a simple rule for GDP." : "";
  return (
    <Section id="momentum-title" title="Economic momentum" lead="What monthly card spending says about the pace of the economy, months before GDP.">
      {run.failed.includes("factor") ? <Thin>The common movement of card spending could not be worked out. The nowcasts do not use this chart.</Thin> : run.factor.length < MIN_MONTHS || !last ? <Thin>Too few months of card spending are held without a gap to measure what the industries have in common.</Thin> : (
        <>
          <p className="max-w-[70ch] text-sm">
            In {monthLabel(last.month)} the factor was {formatNumber(last.value, { decimals: 1 })}: spending growth was {last.value < 0 ? "weaker" : "stronger"} than usual across the industries together.
          </p>
          <ChartCard title="Card spending, what the industries have in common" question="Is spending growing faster or slower than usual?"
            unit="standard deviations of a usual month, three-month average" source={{ label: "Stats NZ, Electronic card transactions, own calculation", calculated: run.created_at }}
            caveat={`Zero is usual growth, not no growth. It is worked out again with every release, so past months can change.${verdict}`}
            option={momentumOption(points, theme)} height={280}
            ariaLabel={`Common factor of card spending from ${monthLabel(points[0].month)} to ${monthLabel(last.month)}, last ${formatNumber(last.value, { decimals: 1 })}`}
            csvFilename="card-spending-factor.csv" csvRows={points.map((p) => ({ period: p.month, factor: Number(p.value.toFixed(3)) }))}
            controls={<Segmented<Span> label="Period shown" value={span} onChange={setSpan} options={SPANS} />} />
        </>
      )}
    </Section>
  );
}
