import { Link } from "react-router-dom";
import type { BriefingFact } from "@/api/briefing";
import { formatCivilDate, formatNumber } from "@/lib/format";

const KIND: Record<BriefingFact["status"], string> = {
  observed: "Official figure", revised: "Revised official figure", decision: "Official decision", forecast: "Forecast", comparison: "Result against forecast",
};

function Measured({ f }: { f: BriefingFact }) {
  const s = f.signal;
  if (!s) return null;
  const parts = [s.note];
  if (s.size_percentile !== null) parts.push(`The move is further from usual than ${Math.floor(s.size_percentile)}% of ${formatNumber(s.compared_with)} earlier ones, over at most twenty years.`);
  else parts.push("Not ranked against its past: the history is too short, or seasonal.");
  if (s.value_percentile !== null) parts.push(`The level is at or above ${Math.floor(s.value_percentile)}% of that period.`);
  if (s.captured_late) parts.push("This copy of the release was saved after the date asked about, so it may hold a later correction.");
  return <p className="mt-1">{parts.join(" ")}</p>;
}

/** Closed by default: where each statement comes from, for a reader who wants to check it. `more` counts figures shown only here. */
export function Evidence({ facts, what, more = 0 }: { facts: BriefingFact[]; what: string; more?: number }) {
  if (facts.length === 0) return null;
  return (
    <details className="group mt-3 text-xs text-muted-foreground">
      <summary className="inline-flex min-h-8 cursor-pointer items-center rounded-sm font-medium text-accent-ink underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent-ink">
        Evidence{more > 0 && ` and ${more} more ${more === 1 ? "figure" : "figures"}`}<span className="sr-only"> for {what}</span>
      </summary>
      <ul className="mt-2 max-w-[80ch] space-y-3 border-l-2 pl-4 leading-relaxed">
        {facts.map((f) => (
          <li key={f.id}>
            <p className="text-foreground">{f.text}</p>
            <p className="mt-1">
              {KIND[f.status]}. {f.source_name}, {f.source_title}, {formatCivilDate(f.published_on)}. Stored as {f.reference}.
              {f.path && <> <Link className="underline underline-offset-2" to={f.path}>See the data</Link></>}
            </p>
            <Measured f={f} />
          </li>
        ))}
      </ul>
    </details>
  );
}

export function pick(facts: Map<string, BriefingFact>, ids: Iterable<string>): BriefingFact[] {
  return [...new Set(ids)].flatMap((id) => facts.get(id) ?? []);
}
