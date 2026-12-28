import type { Nowcast, Part, Target } from "@/api/econometrics";
import { DataTable, NUM, ROW_HEAD, Section, TEXT } from "@/components/intelligence/Section";
import { formatAklDate, formatCivilDate, monthLabel } from "@/lib/format";
import { HORIZONS, STATUS, TARGETS, compared, nowcastName, passed, pct, quarter, signed } from "./words";

const LINK = "min-h-11 cursor-pointer py-3 text-sm text-accent-ink underline underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 sm:min-h-0 sm:py-1";

function Others({ n }: { n: Nowcast }) {
  return (
    <details>
      <summary className={LINK}>What the other {n.alternatives.length} models say</summary>
      <div className="mt-2">
        <DataTable label={`${nowcastName(n)}: other models`} caption={`Other models for ${nowcastName(n)}. None is this page's answer.`} wide="18rem"
          columns={[{ label: "Model" }, { label: "Standing" }, { label: "Says", numeric: true }]}>
          {n.alternatives.map((a) => (
            <tr key={a.model} className="border-b">
              <th scope="row" className={ROW_HEAD}>{a.title}</th><td className={TEXT}>{STATUS[a.status]}</td><td className={NUM}>{pct(a.value)}</td>
            </tr>
          ))}
        </DataTable>
      </div>
    </details>
  );
}

function PartTable({ n, title, rows, show, first }: { n: Nowcast; title: string; rows: Part[]; show: (v: number) => string; first?: [string, string] }) {
  return (
    <DataTable label={`${nowcastName(n)}: ${title}`} caption={`${title} of ${nowcastName(n)}`} wide="16rem" columns={[{ label: title }, { label: "Points", numeric: true }]}>
      {first && <tr className="border-b"><th scope="row" className={ROW_HEAD}>{first[0]}</th><td className={NUM}>{first[1]}</td></tr>}
      {rows.map((p) => <tr key={p.key} className="border-b"><th scope="row" className={ROW_HEAD}>{p.title}</th><td className={NUM}>{show(p.value)}</td></tr>)}
    </DataTable>
  );
}

function One({ n }: { n: Nowcast }) {
  const bank = n.reserve_bank;
  const moved = n.previous && compared(n.value - n.previous.value);
  return (
    <article aria-label={nowcastName(n)} className="min-w-0 space-y-4 border-t-2 border-rule-strong pt-4">
      <div>
        <h3 className="type-card">{TARGETS[n.target].title}</h3>
        <p className="text-sm text-muted-foreground">{quarter(n.quarter)}, judged by tests made {HORIZONS[n.horizon].long}</p>
      </div>
      <p className="type-figure text-5xl">{pct(n.value)}</p>
      {n.annual !== null && <p className="text-sm">Annual inflation would be {pct(n.annual)}.</p>}
      {n.low !== null && n.high !== null ? (
        <p className="text-sm">
          <span className="font-medium tabular-nums">{pct(n.low)} to {pct(n.high)}</span>
          <span className="block text-muted-foreground">In past tests about four results in five fell within this distance.</span>
        </p>
      ) : (
        <p className="text-sm text-muted-foreground">
          No range is given: {n.usual_gap ? "past errors do not support an honest one." : "it is longer since the last published figure than the tests allow for."}
        </p>
      )}
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 border-t pt-3 text-sm">
        <dt className="text-muted-foreground">Comes from</dt><dd>{n.title}</dd>
        <dt className="text-muted-foreground">Standing</dt><dd className={passed(n.status) ? "font-medium" : ""}>{STATUS[n.status]}</dd>
        <dt className="text-muted-foreground">Data used</dt><dd>{monthLabel(n.training.first)} to {monthLabel(n.training.last)}{n.training.predictors.length > 0 && `; ${n.training.predictors.join(", ")}`}</dd>
        <dt className="text-muted-foreground">Before</dt>
        <dd>
          {n.previous
            ? `${moved === "the same" ? "The same as" : `${first(moved!)} than`} on ${formatAklDate(n.previous.created_at)}${n.previous.model === n.model ? "" : `, when it came from ${n.previous.title}`}`
            : "No earlier nowcast of this quarter is stored."}
        </dd>
      </dl>
      {bank && (
        <p className="text-sm">
          Reserve Bank, {formatCivilDate(bank.published_on)}: {pct(bank.value)}{n.target === "cpi" && " for annual inflation"}. Ours is {compared(bank.difference)}.
        </p>
      )}
      {n.parts.length > 0 && (
        <div className="space-y-2">
          <PartTable n={n} title="How the figure adds up" rows={n.parts} show={signed} first={["Starting point", signed(n.base).replace("+", "")]} />
          <p className="type-note">This is how the model reaches its figure. It is not what caused {n.target === "gdp" ? "growth" : "the change"}.</p>
        </div>
      )}
      {n.weights.length > 0 && <PartTable n={n} title="Weight of each model" rows={n.weights} show={(v) => v.toFixed(2)} />}
      {n.alternatives.length > 0 && <Others n={n} />}
    </article>
  );
}
const first = (s: string) => s.replace(/^./, (c) => c.toUpperCase());

export function Overview({ nowcasts }: { nowcasts: Nowcast[] }) {
  const absent = (Object.keys(TARGETS) as Target[]).filter((t) => !nowcasts.some((n) => n.target === t));
  return (
    <Section id="overview-title" title="Nowcast overview" lead="An estimate of each quarter whose official result is not out yet, from official figures only. A simple rule is shown until a model passes every test against it.">
      <div className="grid gap-x-10 gap-y-12 md:grid-cols-2 xl:grid-cols-3">
        {nowcasts.map((n) => <One key={`${n.target}${n.quarter}`} n={n} />)}
      </div>
      {absent.length > 0 && <p className="max-w-[70ch] text-sm text-muted-foreground">No estimate is given for {absent.map((t) => TARGETS[t].short).join(" or ")}: the figures held do not support one.</p>}
    </Section>
  );
}
