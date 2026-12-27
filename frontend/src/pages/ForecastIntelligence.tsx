import { useState } from "react";
import { useInstitutionOutlook } from "@/api/bank";
import { useIntelligence, type Intelligence } from "@/api/intelligence";
import { Accuracy } from "@/components/intelligence/Accuracy";
import { Consensus } from "@/components/intelligence/Consensus";
import { Insights } from "@/components/intelligence/Insights";
import { Revisions } from "@/components/intelligence/Revisions";
import { DataTable, NUM, ROW_HEAD, Section, TEXT } from "@/components/intelligence/Section";
import { Surprises } from "@/components/intelligence/Surprises";
import { InstitutionOutlook } from "@/components/outlook/bank/InstitutionOutlook";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatCivilDate, monthLabel } from "@/lib/format";
import { useDocumentTitle } from "@/seo/useDocumentTitle";

const INDICATORS = [
  { value: "cpi_inflation", label: "CPI" }, { value: "gdp", label: "GDP" },
  { value: "unemployment", label: "Unemployment" }, { value: "ocr", label: "OCR" },
];

function Coverage({ data }: { data: Intelligence }) {
  const title = new Map(data.measures.map((m) => [m.key, m.title]));
  return (
    <Section id="coverage-title" title="What this rests on"
      lead="Every publication held, by institution and measure. Forecasts read from a later document that repeats an earlier projection are counted as restated.">
      <DataTable label="Forecasts held" caption="Forecast publications held for each institution and measure" wide="52rem"
        columns={[{ label: "Institution" }, { label: "Measure" }, { label: "Publications", numeric: true }, { label: "Published" }, { label: "Quarters forecast" }, { label: "Forecasts (restated)", numeric: true }, { label: "Met a result", numeric: true }]}>
        {data.coverage.map((c) => (
          <tr key={`${c.institution}${c.measure}`} className="border-b">
            <th scope="row" className={ROW_HEAD}>{c.institution_name}</th>
            <td className={TEXT}>{title.get(c.measure)}</td>
            <td className={NUM}>{c.vintages}</td>
            <td className={TEXT}>{formatCivilDate(c.first_published_on)}{c.vintages > 1 && ` to ${formatCivilDate(c.last_published_on)}`}</td>
            <td className={TEXT}>{monthLabel(c.first_target)} to {monthLabel(c.last_target)}</td>
            <td className={NUM}>{c.forecasts} ({c.restated})</td>
            <td className={NUM}>{c.scored}</td>
          </tr>
        ))}
      </DataTable>
    </Section>
  );
}

function Body({ data }: { data: Intelligence }) {
  const [indicator, setIndicator] = useState("cpi_inflation");
  const measures = data.measures.filter((m) => m.indicator === indicator);
  return (
    <div className="space-y-14">
      <Insights data={data} />
      <div className="sticky top-0 z-20 -mx-4 flex flex-wrap items-center gap-3 border-y bg-background px-4 py-2 lg:-mx-8 lg:px-8 print:static">
        <Segmented label="Indicator" value={indicator} onChange={setIndicator} options={INDICATORS} />
        <p className="hidden text-xs text-muted-foreground sm:block">Applies to every section below.</p>
      </div>
      <InstitutionOutlook indicator={indicator} />
      <Revisions tables={data.revisions} measures={measures} />
      <Surprises data={data} measures={measures} />
      <Accuracy data={data} measures={measures} />
      <Consensus data={data} measures={measures} />
      <Coverage data={data} />
    </div>
  );
}

/** Forecasts evaluated against results (Phase 4AV). Local only: with internal analysis off it says so and asks for nothing. */
export default function ForecastIntelligence() {
  useDocumentTitle("Forecast intelligence");
  const query = useIntelligence();
  const outlook = useInstitutionOutlook(); // asked for with the rest, so its section never arrives late and moves the page
  return (
    <div className="space-y-10">
      <header className="border-b-2 border-rule-strong pb-7">
        <h1 className="type-masthead">Forecast intelligence</h1>
        <p className="mt-4 max-w-[58ch] text-lg leading-relaxed text-muted-foreground">
          What was expected, what happened, and how the expectations have moved since.
        </p>
        {query.data && <p className="mt-3 text-xs text-muted-foreground">Calculated from figures held on {formatCivilDate(query.data.as_of)}. For personal use on this computer.</p>}
      </header>
      <QueryBoundary query={{ ...query, isLoading: query.isLoading || outlook.isLoading }}>
        {(data) => (data && data.coverage.length > 0 ? <Body data={data} /> : (
          <p className="max-w-[65ch] text-sm text-muted-foreground">
            No forecasts can be shown here. This page exists only on a local server with internal analysis switched on, and needs at least one
            forecast document whose figures were read and checked.
          </p>
        ))}
      </QueryBoundary>
    </div>
  );
}
