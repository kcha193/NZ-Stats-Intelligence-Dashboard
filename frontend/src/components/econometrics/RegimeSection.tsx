import type { EconRun, GrowthPoint, InflationPoint, Regimes, StateModel } from "@/api/econometrics";
import { ChartCard } from "@/charts/ChartCard";
import { regimeOption } from "@/charts/econometrics";
import { useChartTheme } from "@/charts/theme";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "@/components/intelligence/Section";
import { formatNumber, monthLabel } from "@/lib/format";
import { RULES, pct, quarter } from "./words";

const NAMES: Record<string, string> = { hmm1: "One state", hmm2: "Two states", hmm3: "Three states", msar: "Two states with memory of last quarter" };
const RECENT = 8;
/** Why no model was used, from its own test results. */
function whyNone(models: StateModel[]): string {
  const one = models.find((m) => m.states === 1);
  const fits = models.filter((m) => m.states > 1 && one && m.bic < one.bic);
  return fits.length > 0 && fits.every((m) => (m.agreement ?? 0) < 0.8)
    ? "with later quarters in hand they change too many of their own earlier calls" : "none did better than a single average";
}
const STATES: Record<number, string> = { 2: "A two-state", 3: "A three-state" };
/** With memory of last quarter the stored levels are intercepts, not averages, so none is quoted. */
function averages(m: StateModel): string {
  if (m.model === "msar") return "It allows for last quarter's growth, so its states have no fixed average to quote.";
  return `That state averages ${pct(m.means[0], 2)} a quarter, against ${m.means.slice(1).map((v) => pct(v, 2)).join(" and ")} in the ${m.states > 2 ? "others" : "other"}: ${m.means[0] < 0 ? "falling output" : "slower growth, not falling output"}.`;
}
const chance = (v: number | null) => (v === null ? "–" : `${Math.round(v * 100)}%`);

function Models({ title, models }: { title: string; models: StateModel[] }) {
  return (
    <DataTable label={title} caption={`${title}: a model with states is used only when it beats one state and stays stable`} wide="44rem"
      columns={[{ label: "Model" }, { label: "Average in each state" }, { label: "Fit (BIC, lower is better)", numeric: true }, { label: "Forecast score (higher is better)", numeric: true },
        { label: "Same call later", numeric: true }, { label: "Used" }]}>
      {models.map((m) => (
        <tr key={m.model} className="border-b">
          <th scope="row" className={ROW_HEAD}>{NAMES[m.model] ?? m.model}</th>
          <td className={TEXT}>{m.means.map((v) => formatNumber(v, { decimals: 2 })).join(", ")}</td>
          <td className={NUM}>{formatNumber(m.bic, { decimals: 1 })}</td>
          <td className={NUM}>{formatNumber(m.log_score, { decimals: 2 })}</td>
          <td className={NUM}>{chance(m.agreement)}</td>
          <td className={TEXT}>{m.states === 1 ? "Baseline" : m.supported ? "Passed" : "No"}</td>
        </tr>
      ))}
    </DataTable>
  );
}

function Growth({ g, at }: { g: Regimes<GrowthPoint>; at: string }) {
  const theme = useChartTheme();
  const last = g.path.at(-1)!;
  const chosen = g.models.find((m) => m.model === g.chosen);
  const drawn = g.path.filter((p) => p.filtered !== null);
  return (
    <div className="space-y-5">
      <h3 className="type-card">Growth: {RULES[last.rule].toLowerCase()} in the {quarter(last.quarter)}</h3>
      <p className="max-w-[70ch] text-sm">
        {chosen && last.filtered !== null
          ? `${STATES[chosen.states] ?? "A"} model puts the chance of the slowest state at ${chance(last.filtered)}. ${averages(chosen)}`
          : `No growth model earned a place: ${whyNone(g.models)}, so no chance is given.`}
      </p>
      {chosen && drawn.length > 1 && (
        <ChartCard title="Chance of the slower growth state" question="What could be said at the time, and what later figures made of it?" unit="percent"
          source={{ label: "Stats NZ, Gross domestic product, own calculation", calculated: at }}
          caveat="The solid line uses only quarters up to each point, on figures as they stand now. The dashed line also uses later quarters, so it was never available at the time."
          option={regimeOption(drawn, theme)} height={300} csvFilename="growth-states.csv"
          ariaLabel={`What the model could say at the time, and with hindsight, from ${monthLabel(drawn[0].quarter)} to ${monthLabel(last.quarter)}`}
          csvRows={drawn.map((p) => ({ period: p.quarter, growth: p.growth, rule: RULES[p.rule], said_at_the_time: Number(p.filtered!.toFixed(3)), with_hindsight: p.smoothed === null ? null : Number(p.smoothed.toFixed(3)) }))} />
      )}
      <div className="max-w-3xl">
      <DataTable label="Growth by quarter" caption="Growth and the rule in recent quarters" wide={chosen ? "32rem" : "18rem"}
        columns={[{ label: "Quarter" }, { label: "Growth", numeric: true }, { label: "Rule" }, ...(chosen ? [{ label: "Slower state, at the time", numeric: true }] : [])]}>
        {g.path.slice(-RECENT).reverse().map((p) => (
          <tr key={p.quarter} className="border-b">
            <th scope="row" className={ROW_HEAD}>{monthLabel(p.quarter)}</th><td className={NUM}>{pct(p.growth)}</td><td className={TEXT}>{RULES[p.rule]}</td>{chosen && <td className={NUM}>{chance(p.filtered)}</td>}
          </tr>
        ))}
      </DataTable>
      </div>
      <p className="type-note max-w-[80ch]">
        The rule uses the average growth of the last two quarters. Contraction: below zero. Recovery: not below zero, with GDP under its earlier peak. Slowdown: under half the usual pace.
        Expansion: the rest. New Zealand has no official recession dates, and these are this project's words, not an official ruling.
        {g.breaks.length > 0 && ` The average itself appears to have shifted around ${g.breaks.map(monthLabel).join(" and ")}.`}
      </p>
    </div>
  );
}

function Inflation({ g }: { g: Regimes<InflationPoint> }) {
  const last = g.path.at(-1)!;
  return (
    <div className="space-y-3">
      <h3 className="type-card">Inflation: {last.rule === "inside" ? "inside" : last.rule} the 1% to 3% range and {last.move}</h3>
      <p className="max-w-[70ch] text-sm">
        Annual inflation was {pct(last.annual)} in the {quarter(last.quarter)}.
        {g.chosen === null && ` No inflation model earned a place: ${whyNone(g.models)}, so no chance is given.`}
        {g.breaks.length > 0 && ` The pace of price rises appears to have shifted around ${g.breaks.map(monthLabel).join(" and ")}.`}
      </p>
    </div>
  );
}

/** Why a part is missing: it broke, or there was too little to work with. */
const missing = (failed: boolean, what: string) => (
  <Thin>{failed ? `The phases of ${what} could not be worked out. The nowcasts do not use them.` : `Too few quarters are held without a gap to describe phases of ${what}.`}</Thin>
);

export function RegimeSection({ growth, inflation, failed, at }: {
  growth: Regimes<GrowthPoint> | null; inflation: Regimes<InflationPoint> | null; failed: EconRun["failed"]; at: string;
}) {
  return (
    <Section id="regimes-title" title="Economic regimes" lead="Which phase growth and inflation are in, by a fixed rule, and whether a statistical model can tell the phases apart.">
      {growth?.path.length ? <Growth g={growth} at={at} /> : missing(failed.includes("growth"), "growth")}
      {inflation?.path.length ? <Inflation g={inflation} /> : missing(failed.includes("inflation"), "inflation")}
      {(growth || inflation) && (
        <details>
          <summary className="min-h-11 cursor-pointer py-3 text-sm text-accent-ink underline underline-offset-4 focus-visible:outline focus-visible:outline-2 sm:min-h-0 sm:py-1">How the models were chosen</summary>
          <div className="mt-3 space-y-6">
            {growth && <Models title="Growth models" models={growth.models} />}
            {inflation && <Models title="Inflation models" models={inflation.models} />}
          </div>
        </details>
      )}
    </Section>
  );
}
