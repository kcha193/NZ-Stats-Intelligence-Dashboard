import { useState } from "react";
import { Link } from "react-router-dom";
import { useBriefingHistory, useDevelopments, type BriefingFact, type BriefingHistory } from "@/api/briefing";
import { Section, Thin } from "@/components/intelligence/Section";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatAklDate, formatAklDateTime, formatCivilDate } from "@/lib/format";

const WINDOWS = [{ value: "7", label: "Week" }, { value: "31", label: "Month" }, { value: "92", label: "Quarter" }, { value: "366", label: "Year" }, { value: "dates", label: "Choose dates" }];
const FIELD = "min-h-11 rounded-md border bg-background px-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent-ink sm:min-h-8";

function byDay(items: BriefingFact[]): [string, BriefingFact[]][] {
  const days = new Map<string, BriefingFact[]>();
  for (const f of items) days.set(f.published_on, [...(days.get(f.published_on) ?? []), f]);
  return [...days];
}

function Developments({ query, notable }: { query: string; notable: boolean }) {
  const found = useDevelopments(query);
  return (
    <QueryBoundary query={found} keepLoaded>
      {(data) => {
        if (!data) return null;
        const items = notable ? data.items.filter((f) => f.notable) : data.items;
        const span = `${formatCivilDate(data.start)} to ${formatCivilDate(data.end)}`;
        return (
          <>
            <p className="text-xs text-muted-foreground">
              {span}. Each figure is shown as it was first published here{data.held_from && `; the first release held is from ${formatAklDate(data.held_from)}`}.
            </p>
            {items.length === 0 ? <Thin>{notable && data.items.length > 0 ? "Nothing out of the ordinary was published in these dates." : "Nothing was published in these dates."}</Thin> : (
              <ol className="divide-y border-t">
                {byDay(items).map(([day, facts]) => (
                  <li key={day} className="grid gap-x-10 gap-y-2 py-4 sm:grid-cols-[14rem_1fr]">
                    <div>
                      <p className="text-sm font-medium">{formatCivilDate(day)}</p>
                      <p className="text-xs text-muted-foreground">{[...new Set(facts.map((f) => f.source_title))].join("; ")}</p>
                    </div>
                    <ul className="max-w-[75ch] space-y-1.5 text-sm leading-relaxed">
                      {facts.map((f) => <li key={f.id} className={f.notable && !notable ? "font-medium" : undefined}>{f.text}{f.signal?.captured_late && <span className="font-normal text-muted-foreground"> Stored here on a later day, so Stats NZ may have corrected it since.</span>}</li>)}
                    </ul>
                  </li>
                ))}
              </ol>
            )}
          </>
        );
      }}
    </QueryBoundary>
  );
}

function Earlier({ current }: { current: number | null }) {
  const query = useBriefingHistory(current);
  return <QueryBoundary query={query} keepLoaded>{(data) => <EarlierList items={data?.items.filter((i) => i.id !== current) ?? []} />}</QueryBoundary>;
}

function EarlierList({ items }: { items: BriefingHistory["items"] }) {
  if (items.length === 0) return <Thin>There is no earlier briefing. A new one is kept each time something it states has changed.</Thin>;
  return (
    <ul className="divide-y border-t">
      {items.map((i) => (
        <li key={i.id} className="gap-x-10 py-3 text-sm sm:grid sm:grid-cols-[14rem_1fr]">
          <span className="text-muted-foreground">{formatAklDateTime(i.as_of)}</span>
          {i.title ? <Link className="underline-offset-4 hover:underline" to={`/briefing/${i.id}`}>{i.title}</Link> : <span className="text-muted-foreground">No longer shown: a source it used was withdrawn.</span>}
        </li>
      ))}
    </ul>
  );
}

const FIRST = "1900-01-01", LAST = "2999-12-31", MOST_DAYS = 366 * 5;

/** The server takes at most five years. A year half typed ("0002") is a date too, and is not asked for. */
function isPeriod(start: string, end: string): boolean {
  if (start < FIRST || end > LAST || start.length !== 10 || end.length !== 10 || start > end) return false;
  return (Date.parse(end) - Date.parse(start)) / 86_400_000 <= MOST_DAYS;
}

/** What was published in a chosen period, and the briefings written before the one shown, if any is. */
export function LookBack({ current }: { current: number | null }) {
  const [chosen, setChosen] = useState("31");
  const [dates, setDates] = useState({ start: "", end: "" });
  const [notable, setNotable] = useState(false);
  const own = chosen === "dates";
  const ready = !own || isPeriod(dates.start, dates.end);
  return (
    <Section id="lookback-title" title="Look back" lead="What official releases and cash rate decisions said on the day, for any period since records here begin.">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
        <Segmented label="Period" value={chosen} onChange={setChosen} options={WINDOWS} />
        {own && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-2">From <input type="date" min={FIRST} max={LAST} className={FIELD} value={dates.start} onChange={(e) => setDates({ ...dates, start: e.target.value })} /></label>
            <label className="flex items-center gap-2">to <input type="date" min={FIRST} max={LAST} className={FIELD} value={dates.end} onChange={(e) => setDates({ ...dates, end: e.target.value })} /></label>
          </div>
        )}
        <label className="flex min-h-11 items-center gap-2 text-sm sm:min-h-8">
          <input type="checkbox" className="size-4 accent-[var(--accent-ink)]" checked={notable} onChange={(e) => setNotable(e.target.checked)} /> Major developments only
        </label>
      </div>
      {ready ? <Developments query={own ? `start=${dates.start}&end=${dates.end}` : `days=${chosen}`} notable={notable} /> : <Thin>Choose a first and a last day, in order. They can be at most five years apart.</Thin>}
      <div>
        <h3 className="type-card mb-3">Earlier briefings</h3>
        <Earlier current={current} />
      </div>
    </Section>
  );
}
