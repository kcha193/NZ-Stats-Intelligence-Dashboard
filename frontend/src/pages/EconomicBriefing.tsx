import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { requestBriefing, useBriefing, useEarlierBriefing, type Briefing, type BriefingFact, type BriefingPage, type BriefingSection, type BriefingStatement, type ReadingState } from "@/api/briefing";
import { REFRESH_STATUS_KEY, requestRefresh } from "@/api/refresh";
import { Banking } from "@/components/briefing/Banking";
import { Evidence, pick } from "@/components/briefing/Evidence";
import { KeyFigures } from "@/components/briefing/Figures";
import { LookBack } from "@/components/briefing/LookBack";
import { Section, Thin } from "@/components/intelligence/Section";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Button } from "@/components/ui/button";
import { formatAklDate, formatAklDateTime } from "@/lib/format";
import { useDocumentTitle } from "@/seo/useDocumentTitle";

type Facts = Map<string, BriefingFact>;
const FORECASTS = "forecasts";

function Summary({ data, facts }: { data: Briefing; facts: Facts }) {
  const [first, ...rest] = data.leads;
  if (!first) return <Thin>Nothing in the figures held stands out, and no headline figure was published in the last hundred days.</Thin>;
  return (
    <section aria-labelledby="summary-title">
      <h2 id="summary-title" className="sr-only">Executive summary</h2>
      <article className="border-b pb-7">
        <h3 className="type-lead max-w-[22ch]">{first.headline}</h3>
        <p className="mt-4 max-w-[62ch] text-lg leading-relaxed">{first.text}</p>
        <p className="mt-2 max-w-[62ch] text-muted-foreground">{first.why}</p>
      </article>
      <ol className="grid gap-x-12 md:grid-cols-2">
        {rest.map((l) => (
          <li key={l.fact_id} className="border-b py-6">
            <h3 className="type-card">{l.headline}</h3>
            <p className="mt-2 max-w-[60ch] text-sm leading-relaxed">{l.text}</p>
            <p className="mt-1.5 max-w-[60ch] text-sm text-muted-foreground">{l.why}</p>
          </li>
        ))}
      </ol>
      <Evidence facts={pick(facts, data.leads.map((l) => l.fact_id))} what="the summary" />
    </section>
  );
}

function Changes({ data }: { data: Briefing }) {
  const items = { new: data.changes.filter((c) => c.kind === "new"), revised: data.changes.filter((c) => c.kind === "revised") };
  return (
    <Section id="changes-title" title="What has changed" lead="Since the last briefing, and each headline figure against the one before it.">
      {data.changed_since === null ? <Thin>There is no earlier briefing to compare this one with.</Thin> : (
        <div className="grid gap-x-12 gap-y-5 text-sm md:grid-cols-2">
          {([["new", "New"], ["revised", "Restated for the same period"]] as const).map(([kind, title]) => items[kind].length > 0 && (
            <div key={kind}>
              <h3 className="type-card">{title}</h3>
              <ul className="mt-2 divide-y">{items[kind].map((c) => <li key={c.fact_id} className="py-2">{c.text}</li>)}</ul>
            </div>
          ))}
          <p className="text-muted-foreground md:col-span-2">
            {data.changes.length === 0 && "No figure is new. "}
            {data.unchanged} {data.unchanged === 1 ? "statement is" : "statements are"} the same as in the briefing of {formatAklDate(data.changed_since)}.
          </p>
        </div>
      )}
      <KeyFigures facts={data.facts} />
    </Section>
  );
}

function Readings({ data, facts }: { data: Briefing; facts: Facts }) {
  const r = data.readings;
  if (r.state !== "shown") return null;
  return (
    <Section id="readings-title" title="Reading them together"
      lead={`AI interpretation, not fact. Written on this computer by ${r.model}, then checked against the figures automatically. It reads only official Stats NZ figures.`}>
      <ul className="grid gap-x-12 gap-y-5 md:grid-cols-2">
        {r.items.map((i) => (
          <li key={i.text} className="border-t pt-3">
            <p className="max-w-[60ch] leading-relaxed">{i.text}</p>
            <Evidence facts={pick(facts, i.fact_ids)} what="this interpretation" />
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** The lead figure, what the figures show together and anything out of the ordinary. The rest is one click away. */
function Area({ section, facts }: { section: BriefingSection; facts: Facts }) {
  const [head, ...rest] = section.statements;
  const matters = (x: BriefingStatement) => x.level !== "fact" || x.fact_ids.some((id) => facts.get(id)?.notable);
  const shown = rest.filter(matters), more = rest.length - shown.length;
  return (
    <article className="grid gap-x-10 gap-y-2 py-7 lg:grid-cols-[14rem_1fr]">
      <h3 className="type-card">{section.title}</h3>
      <div className="max-w-[68ch]">
        <p className="font-medium leading-relaxed">{head.text}</p>
        {shown.length > 0 && <p className="mt-2 leading-relaxed text-foreground/85">{shown.map((x) => x.text).join(" ")}</p>}
        <Evidence facts={pick(facts, section.statements.flatMap((x) => x.fact_ids))} what={section.title.toLowerCase()} more={more} />
      </div>
    </article>
  );
}

function Forecasts({ section, facts }: { section: BriefingSection | undefined; facts: Facts }) {
  return (
    <Section id="forecasts-title" title="Forecasts, revisions and surprises" lead="What institutions expected, how that moved, and how results compared. The Reserve Bank and the Treasury are not part of any bank consensus.">
      {section ? (
        <>
          <ul className="max-w-[80ch] divide-y border-t">
            {section.statements.map((s) => <li key={s.text} className="py-3 leading-relaxed">{s.text}</li>)}
          </ul>
          <p className="text-sm"><Link className="text-accent-ink underline underline-offset-4" to="/forecasts">Charts, accuracy and every publication held</Link></p>
          <Evidence facts={pick(facts, section.statements.flatMap((s) => s.fact_ids))} what="the forecasts" />
        </>
      ) : <Thin>No institution's forecast is held that may be shown.</Thin>}
    </Section>
  );
}

function Upcoming({ page }: { page: BriefingPage }) {
  const feeds = page.upcoming.filter((u) => u.followed), others = page.upcoming.filter((u) => !u.followed);
  const list = (title: string, items: typeof feeds) => items.length > 0 && (
    <div>
      <h3 className="type-card">{title}</h3>
      <ul className="mt-2 divide-y">
        {items.map((u) => (
          <li key={u.title} className="flex flex-wrap justify-between gap-x-6 py-2 text-sm">
            <span>{u.title}</span>
            <span className="text-muted-foreground">{formatAklDateTime(u.published_at)}{u.state === "moved" && " (moved)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
  return (
    <Section id="upcoming-title" title="What comes next" lead="Dates as Stats NZ's release calendar states them. None is estimated. The Reserve Bank's decision dates are not held here.">
      {page.upcoming.length === 0 ? <Thin>The stored calendar lists no coming release.</Thin> : (
        <div className="grid gap-x-12 gap-y-8 md:grid-cols-2">{list("Feeds this briefing", feeds)}{list("Also worth watching", others)}</div>
      )}
    </Section>
  );
}

const NO_AI: Record<Exclude<ReadingState, "shown">, string> = {
  none_passed: "A local model answered, but nothing it wrote passed the automatic checks, so none of it is shown.",
  running: "A local model is reading these figures now. Its interpretation will appear when it has been checked.",
  not_run: "No AI interpretation has been written for this briefing.",
  not_configured: "No local AI model is set up, so there is no AI interpretation.",
  unavailable: "The local AI model did not answer, so there is no AI interpretation.",
  failed: "The local AI model failed on this briefing, so there is no AI interpretation.",
  nothing_permitted: "No source of these facts permits an AI model to read them, so there is no AI interpretation.",
};

function Method({ data, live }: { data: Briefing; live: boolean }) {
  const refused = Object.values(data.readings.refused).reduce((a, b) => a + b, 0);
  return (
    <Section id="method-title" title="Sources and method" lead="Every sentence outside “Reading them together” is calculated from stored figures, without AI. Each figure is read a second time from the database before a briefing is kept.">
      <div className="grid gap-x-12 gap-y-6 text-sm leading-relaxed md:grid-cols-2">
        <div>
          <h3 className="type-card">What is not here</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">{data.gaps.map((g) => <li key={g}>{g}</li>)}</ul>
        </div>
        <div className="max-w-[60ch] space-y-3 text-muted-foreground">
          <h3 className="type-card text-foreground">How it is judged</h3>
          <p>A move is large when it is further from usual than 90% of the same indicator's moves in the past twenty years, and moderate above 70%. That is about size, not statistical significance: survey figures also have sampling error.</p>
          <p>The summary leads with headline indicators that moved unusually, stand at a level not seen for years, or are newly published. There is no overall score.</p>
          <p>
            {data.readings.state === "shown" ? `AI interpretation: ${data.readings.items.length} shown.` : NO_AI[data.readings.state]}
            {live && data.readings.state === "failed" && " It is tried again later."}
            {refused > 0 && ` The checks refused what a model wrote for ${refused} ${refused === 1 ? "reason" : "reasons"}.`}
            {data.left_out > 0 && ` ${data.left_out} calculated ${data.left_out === 1 ? "item was" : "items were"} left out because an automatic check failed.`}
          </p>
          <p className="break-all text-xs">Briefing {data.id}, snapshot {data.snapshot_id.slice(0, 16)}, {data.template_version}.</p>
        </div>
      </div>
    </Section>
  );
}

/** Official, and true whether or not a briefing may be shown. */
function Ahead({ page }: { page: BriefingPage }) {
  return (
    <>
      <Upcoming page={page} />
      <LookBack current={page.briefing?.id ?? null} />
    </>
  );
}

function Body({ data, page }: { data: Briefing; page: BriefingPage | null }) {
  const facts: Facts = new Map(data.facts.map((f) => [f.id, f]));
  const areas = data.sections.filter((s) => s.key !== FORECASTS);
  return (
    <div className="space-y-16">
      <Summary data={data} facts={facts} />
      <Changes data={data} />
      <Readings data={data} facts={facts} />
      <Section id="areas-title" title="The economy, area by area" lead="Official figures first, then what they show together.">
        <div className="divide-y border-t">{areas.map((s) => <Area key={s.key} section={s} facts={facts} />)}</div>
      </Section>
      <Forecasts section={data.sections.find((s) => s.key === FORECASTS)} facts={facts} />
      <Banking data={data} facts={facts} />
      {page && <Ahead page={page} />}
      <Method data={data} live={page !== null} />
    </div>
  );
}

/** When this was written, whether it still holds, and what may be missing from it. */
function Standing({ page }: { page: BriefingPage }) {
  const { status, briefing } = page;
  return (
    <div className="space-y-2 text-sm text-muted-foreground">
      {briefing && (
        <p>
          Written {formatAklDateTime(briefing.as_of)}.
          {status.outcome !== "failed" && status.confirmed_at && status.confirmed_at !== briefing.as_of && ` Compared with the stored figures again ${formatAklDateTime(status.confirmed_at)}: nothing it states has changed.`}
        </p>
      )}
      <div role="status" className="space-y-2">
        {page.newer_hidden && (
          <p className="max-w-[70ch] border-l-2 border-rule-strong pl-3 text-foreground">A newer briefing is no longer shown, because a source it used was withdrawn. This is the last one that may be.</p>
        )}
        {status.building && <p>Comparing the stored figures with the last briefing.</p>}
        {status.outcome === "failed" && !status.building && (
          <p className="max-w-[70ch] border-l-2 border-destructive pl-3 text-foreground">The last attempt to update this briefing, on {formatAklDateTime(status.checked_at ?? "")}, failed. {briefing ? "The one shown is the last that worked, and newer information may be missing." : ""}</p>
        )}
        {page.missing.length > 0 && (
          <p className="max-w-[70ch] border-l-2 border-rule-strong pl-3 text-foreground">Published by Stats NZ but not stored here yet, so not in this briefing: {page.missing.join("; ")}.</p>
        )}
        {page.due.length > 0 && (
          <p className="max-w-[70ch] border-l-2 border-rule-strong pl-3 text-foreground">Due by now, but not yet seen as published: {page.due.join("; ")}.</p>
        )}
      </div>
    </div>
  );
}

function CheckNow() {
  const client = useQueryClient();
  const [state, setState] = useState<"idle" | "asking" | "failed" | "offline" | "waiting">("idle");
  const ask = async () => {
    if (state === "asking") return;
    setState("asking");
    try {
      const status = await requestRefresh(true);
      client.setQueryData(REFRESH_STATUS_KEY, status); // the header follows the check, which ends by writing the briefing
      if (!status.started && status.state !== "running") await requestBriefing();
      await client.invalidateQueries({ queryKey: ["briefing"] });
      setState(status.mode === "off" ? "offline" : !status.started && status.state === "failed" ? "waiting" : "idle");
    } catch {
      setState("failed");
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-3 print:hidden">
      <Button variant="outline" size="sm" className="min-h-11 sm:min-h-8" aria-disabled={state === "asking"} onClick={() => void ask()}>Check for updates</Button>
      {state === "failed" && <p role="alert" className="text-sm">The check could not be started. The briefing shown is unchanged.</p>}
      {state === "offline" && <p role="status" className="text-sm">This server is offline, so Stats NZ was not contacted. The stored figures were compared again.</p>}
      {state === "waiting" && <p role="status" className="text-sm">A check failed a short while ago, so Stats NZ was not contacted again yet. The stored figures were compared again.</p>}
    </div>
  );
}

/** Once for each visit: whatever is stored is shown at once, and the server compares it with the figures meanwhile. */
function useCompareOnOpen(enabled: boolean): boolean {
  const client = useQueryClient();
  const asked = useRef(false);
  const [asking, setAsking] = useState(true);
  useEffect(() => {
    if (!enabled || asked.current) return;
    asked.current = true;
    requestBriefing()
      .then(() => client.invalidateQueries({ queryKey: ["briefing", ""] }), () => undefined) // the stored briefing stands
      .finally(() => setAsking(false));
  }, [enabled, client]);
  return asking;
}

function Latest() {
  useDocumentTitle("Economic briefing");
  const query = useBriefing(true);
  const asking = useCompareOnOpen(query.data != null);
  return (
    <QueryBoundary query={query} keepLoaded>
      {(page) => (page === null ? (
        <p className="max-w-[65ch] text-sm text-muted-foreground">There is no briefing here. This page exists only on a local server with internal analysis switched on.</p>
      ) : (
        <div className="space-y-10">
          <div className="flex flex-wrap items-start justify-between gap-4"><Standing page={page} /><CheckNow /></div>
          {page.briefing ? <Body data={page.briefing} page={page} /> : (
            <div className="space-y-16">
              <Thin>{page.status.building || (asking && page.status.outcome === null) ? "The first briefing is being written from the stored figures."
                : page.status.outcome === null ? "No briefing has been written yet." : "No briefing can be shown."}</Thin>
              <Ahead page={page} />
            </div>
          )}
        </div>
      ))}
    </QueryBoundary>
  );
}

/** The words that say this is not the latest one take the focus: the page looks the same otherwise. */
function Notice({ as_of }: { as_of: string | null }) {
  const own = useRef<HTMLParagraphElement>(null);
  useDocumentTitle(as_of ? `Economic briefing of ${formatAklDate(as_of)}` : "Economic briefing");
  useEffect(() => own.current?.focus(), []);
  return (
    <p ref={own} tabIndex={-1} className="max-w-[70ch] border-l-2 border-rule-strong pl-3 text-sm outline-none">
      {as_of ? `An earlier briefing, exactly as written ${formatAklDateTime(as_of)}. ` : "This briefing does not exist, or may no longer be shown. "}
      <Link className="text-accent-ink underline underline-offset-4" to="/briefing">Go to the latest</Link>
    </p>
  );
}

function Earlier({ id }: { id: string }) {
  const query = useEarlierBriefing(id);
  return (
    <QueryBoundary query={query} keepLoaded>
      {(data) => (
        <div className="space-y-10">
          <Notice as_of={data?.as_of ?? null} />
          {data && <Body data={data} page={null} />}
        </div>
      )}
    </QueryBoundary>
  );
}

/** The economic briefing (Phase 5A). Local only: with internal analysis off it says so and asks for nothing. */
export default function EconomicBriefing() {
  const { id } = useParams();
  const heading = useRef<HTMLHeadingElement>(null);
  const before = useRef(id);
  useEffect(() => {
    if (before.current !== undefined && id === undefined) heading.current?.focus(); // the link that led here is gone
    before.current = id;
  }, [id]);
  return (
    <div className="space-y-8">
      <header className="border-b-2 border-rule-strong pb-7">
        <h1 ref={heading} tabIndex={-1} className="type-masthead outline-none">Economic briefing</h1>
        <p className="mt-4 max-w-[58ch] text-lg leading-relaxed text-muted-foreground">What is happening in the New Zealand economy, what has changed, why it matters and what comes next.</p>
      </header>
      {id === undefined ? <Latest /> : /^[1-9]\d*$/.test(id) ? <Earlier key={id} id={id} /> : <Notice as_of={null} />}
    </div>
  );
}
