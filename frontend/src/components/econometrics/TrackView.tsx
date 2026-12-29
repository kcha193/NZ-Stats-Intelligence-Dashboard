import { useState } from "react";
import type { Target } from "@/api/econometrics";
import { useTrackRecord, type Calibration, type LevelRecord, type TrackPage, type Waiting } from "@/api/inflation";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "@/components/intelligence/Section";
import { pValue } from "@/components/intelligence/words";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatAklDate, formatNumber, monthLabel } from "@/lib/format";
import { FAMILIES, NOT_JUDGED, PRICE_HORIZONS, STANDINGS } from "./inflationWords";
import { HORIZONS, RELEASES, TARGETS, pct, quarter } from "./words";

const LINK = "min-h-11 cursor-pointer py-3 text-sm text-accent-ink underline underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 sm:min-h-0 sm:py-1";
const two = (v: number | null) => (v === null ? "–" : formatNumber(v, { decimals: 2 }));
const known = (t: Target, h: Waiting["horizon"]) => (t === "cpi" ? PRICE_HORIZONS : HORIZONS)[h].short;
const NAMES: Record<string, string> = { ...RELEASES, "selected-price-indexes": "Monthly prices" };

function Verdict({ page }: { page: TrackPage }) {
  const judged = new Set(page.judged.map((j) => `${j.target}${j.quarter}`)).size;
  const best = page.records.filter((r) => r.standing === "better").length;
  const next = page.waiting.map((w) => w.due).filter((d): d is string => d !== null).sort()[0];
  const text = page.archived === 0 ? "No forecast is stored yet."
    : judged === 0 ? `No forecast made in advance has a result yet, so nothing here shows that a model works.${next ? ` The first result is due ${formatAklDate(next)}.` : ""}`
      : best > 0 ? `${best} ${best === 1 ? "model does" : "models do"} better than the simple rule on forecasts made in advance.`
        : `${judged} ${judged === 1 ? "result has" : "results have"} come out since forecasts were first stored. No model has shown that it beats the simple rule.`;
  return <p className="type-card max-w-[48ch] font-normal leading-snug">{text}</p>;
}

function WaitingTable({ rows }: { rows: Waiting[] }) {
  if (rows.length === 0) return <Thin>No forecast is waiting for a result.</Thin>;
  return (
    <DataTable label="Forecasts waiting for a result" caption="Stored forecasts of quarters without a result" wide="40rem"
      columns={[{ label: "Forecast" }, { label: "Known when made" }, { label: "Models", numeric: true }, { label: "Stored" }, { label: "Result due" }]}>
      {rows.map((w) => (
        <tr key={`${w.target}${w.quarter}${w.horizon}`} className="border-b">
          <th scope="row" className={ROW_HEAD}>{TARGETS[w.target].title}, {quarter(w.quarter)}</th><td className={TEXT}>{known(w.target, w.horizon)}</td>
          <td className={NUM}>{w.models}</td><td className={TEXT}>{formatAklDate(w.made_at)}</td><td className={TEXT}>{w.due ? formatAklDate(w.due) : "Not announced"}</td>
        </tr>
      ))}
    </DataTable>
  );
}

function Results({ page }: { page: TrackPage }) {
  const { records, judged, needs } = page;
  if (records.length === 0) return null;
  return (
    <Section id="records-title" title="Results so far" lead={`Each quarter counts once for each model and point in the quarter: the last forecast stored before the result, against the first figure published. A comparison needs ${needs.supported} quarters.`}>
      <DataTable label="Results by model" caption="Errors of forecasts made in advance, by model" wide="56rem"
        columns={[{ label: "Model" }, { label: "Forecast" }, { label: "Known when made" }, { label: "Standing" }, { label: "Quarters", numeric: true }, { label: "Error against the rule", numeric: true }, { label: "Chance finding (adjusted p)", numeric: true }, { label: "80% range held", numeric: true }]}>
        {records.map((r) => (
          <tr key={`${r.target}${r.horizon}${r.model}`} className="border-b">
            <th scope="row" className={ROW_HEAD}>{r.title}</th><td className={TEXT}>{TARGETS[r.target].short}</td><td className={TEXT}>{known(r.target, r.horizon)}</td><td className={TEXT}>{STANDINGS[r.standing]}</td>
            <td className={NUM}>{r.quarters}</td><td className={NUM}>{two(r.rmse_ratio)}</td><td className={NUM}>{r.p_value === null ? "–" : pValue(r.p_value)}</td>
            <td className={NUM}>{r.coverage["0.8"] ? `${r.coverage["0.8"][0]} of ${r.coverage["0.8"][1]}` : "–"}</td>
          </tr>
        ))}
      </DataTable>
      <DataTable label="Forecast and result" caption="Each forecast made in advance beside the first published result" wide="56rem"
        columns={[{ label: "Forecast" }, { label: "Model" }, { label: "Stored" }, { label: "Said", numeric: true }, { label: "First result", numeric: true }, { label: "Now", numeric: true }, { label: "80% range" }]}>
        {judged.map((j) => (
          <tr key={`${j.target}${j.quarter}${j.horizon}${j.model}`} className="border-b">
            <th scope="row" className={ROW_HEAD}>{TARGETS[j.target].short}, {quarter(j.quarter)}</th><td className={TEXT}>{j.title}</td><td className={TEXT}>{formatAklDate(j.made_at)}</td>
            <td className={NUM}>{pct(j.value)}</td><td className={NUM}>{pct(j.first)}{j.corrected !== null && <span className="block text-xs text-muted-foreground">Corrected to {pct(j.corrected)}</span>}</td><td className={NUM}>{pct(j.latest)}</td>
            <td className={TEXT}>{j.inside === null ? "None given" : j.inside ? "Held" : "Missed"}</td>
          </tr>
        ))}
      </DataTable>
    </Section>
  );
}

const held = (l: LevelRecord | undefined) => (l ? `${l.hits} of ${l.n}` : "–");

function Ranges({ all }: { all: Calibration[] }) {
  const targets = (Object.keys(TARGETS) as Target[]).filter((t) => all.some((c) => c.target === t));
  const [wanted, setTarget] = useState<Target>("cpi");
  const [picked, setPicked] = useState<string | null>(null);
  if (targets.length === 0) return null;
  const target = targets.includes(wanted) ? wanted : targets[0];
  const rows = all.filter((c) => c.target === target);
  const key = (c: Calibration) => `${c.horizon}/${c.model}`;
  const one = rows.find((c) => key(c) === picked) ?? rows.find((c) => c.chosen) ?? rows[0];
  return (
    <Section id="ranges-title" title="Do the ranges hold?" lead="Each past range was built only from errors known at the time. An 80% range should hold about eight results in ten. These are past quarters already seen, so the counts are a first check. A range is shown elsewhere only if it passes here on at least 20 quarters.">
      <div><Segmented label="What is forecast" value={target} onChange={(t) => { setTarget(t); setPicked(null); }} options={targets.map((t) => ({ value: t, label: TARGETS[t].short }))} /></div>
      <DataTable label="Ranges by model" caption="How often past ranges held the result, by model" wide="52rem"
        columns={[{ label: "Model" }, { label: "Known when made" }, { label: "Way of making it" }, { label: "50% held", numeric: true }, { label: "80% held", numeric: true }, { label: "95% held", numeric: true }, { label: "Width of 80%, points", numeric: true }]}>
        {rows.map((c) => {
          const f = c.families.find((x) => x.family === c.chosen), at = (l: number) => f?.levels.find((x) => x.level === l);
          return (
            <tr key={key(c)} className="border-b">
              <th scope="row" className={ROW_HEAD}>{c.title}</th><td className={TEXT}>{known(c.target, c.horizon)}</td>
              <td className={TEXT}>{f ? FAMILIES[f.family] ?? f.family : `None held up${c.families[0] ? ` on ${c.families[0].n} quarters` : ": too few quarters"}`}</td>
              <td className={NUM}>{held(at(0.5))}</td><td className={NUM}>{held(at(0.8))}</td><td className={NUM}>{held(at(0.95))}</td><td className={NUM}>{two(at(0.8)?.width ?? null)}</td>
            </tr>
          );
        })}
      </DataTable>
      <details>
        <summary className={LINK}>Compare every way of making the range</summary>
        <div className="mt-3 space-y-3">
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted-foreground">Model</span>
            <select value={key(one)} onChange={(e) => setPicked(e.target.value)} className="min-h-11 max-w-[80vw] rounded-md border bg-background px-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 sm:min-h-8">
              {rows.map((c) => <option key={key(c)} value={key(c)}>{c.title}, {known(c.target, c.horizon)}</option>)}
            </select>
          </label>
          <DataTable label="Ways of making the range" caption={`Every way of making the range for ${one.title}. A smaller score is better.`} wide="52rem"
            columns={[{ label: "Way of making it" }, { label: "Quarters", numeric: true }, { label: "Interval score", numeric: true }, { label: "CRPS", numeric: true }, { label: "50% held", numeric: true }, { label: "80% held", numeric: true }, { label: "Results in each fifth" }]}>
            {one.families.map((f) => (
              <tr key={f.family} className="border-b">
                <th scope="row" className={ROW_HEAD}>{FAMILIES[f.family] ?? f.family}{f.family === one.chosen && <span className="block text-xs text-muted-foreground">Used</span>}</th>
                <td className={NUM}>{f.n}</td><td className={NUM}>{formatNumber(f.wis, { decimals: 3 })}</td><td className={NUM}>{f.crps === null ? "–" : formatNumber(f.crps, { decimals: 3 })}</td>
                <td className={NUM}>{held(f.levels.find((l) => l.level === 0.5))}</td><td className={NUM}>{held(f.levels.find((l) => l.level === 0.8))}</td><td className={TEXT}>{f.pit ? f.pit.join(", ") : "–"}</td>
              </tr>
            ))}
          </DataTable>
          <p className="type-note max-w-[75ch]">The interval score is the weighted interval score of the median and the 50% and 80% ranges. If a distribution is right, each fifth of it holds about the same number of results. Economic errors depend on each other, so no way of making a range comes with a guarantee.</p>
        </div>
      </details>
    </Section>
  );
}

function Copies({ page }: { page: TrackPage }) {
  if (page.vintages.length === 0) return null;
  return (
    <Section id="copies-title" title="What was really known at the time" lead="A real test needs the figures as they stood on the day. A copy made within a week of its release is that. A release fetched later is the original file, but copied afterwards. Before the first one held, only revised figures exist.">
      <DataTable label="Stored copies" caption="Releases held for each source, by when they were copied" wide="40rem"
        columns={[{ label: "Source" }, { label: "Releases held", numeric: true }, { label: "Copied in the week", numeric: true }, { label: "Copied later", numeric: true }, { label: "Corrected since", numeric: true }, { label: "From" }]}>
        {page.vintages.map((v) => (
          <tr key={v.slug} className="border-b">
            <th scope="row" className={ROW_HEAD}>{NAMES[v.slug] ?? v.slug}</th><td className={NUM}>{v.releases}</td><td className={NUM}>{v.captured}</td><td className={NUM}>{v.published}</td><td className={NUM}>{v.corrected}</td>
            <td className={TEXT}>{v.first ? monthLabel(v.first) : "None held"}</td>
          </tr>
        ))}
      </DataTable>
    </Section>
  );
}

function Body({ page }: { page: TrackPage }) {
  const { needs } = page, out = Object.entries(page.left_out);
  return (
    <div className="space-y-16">
      {page.status.outcome === "failed" && <p role="status" className="max-w-[70ch] border-l-2 border-destructive pl-3 text-sm">The last check failed, so forecasts made since may be missing.</p>}
      <Verdict page={page} />
      <Section id="waiting-title" title="Waiting for a result" lead="Every forecast is stored when it is made and cannot be changed afterwards. It is judged by itself once the official figure is out.">
        <WaitingTable rows={page.waiting} />
        <ul className="max-w-[70ch] list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>{needs.supported} quarters before a model is compared with the simple rule: about two years.</li>
          <li>{needs.coverage} quarters before anything is said about its ranges.</li>
          <li>{needs.test} quarters before “better” can be more than luck.</li>
        </ul>
        {out.length > 0 && <p className="text-sm text-muted-foreground">Not counted: {out.map(([k, n]) => `${n} ${NOT_JUDGED[k] ?? k}`).join("; ")}.</p>}
      </Section>
      <Results page={page} />
      <Ranges all={page.calibration} />
      <Copies page={page} />
      {page.began && <p className="type-note">{page.archived} forecasts stored since {formatAklDate(page.began)}.</p>}
    </div>
  );
}

export function TrackView() {
  const query = useTrackRecord();
  return <QueryBoundary query={query} keepLoaded>{(page) => (page === null ? <Thin>The track record exists only on a local server with internal analysis switched on.</Thin> : <Body page={page} />)}</QueryBoundary>;
}
