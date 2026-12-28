import type { Nowcast, PastNowcast, Step } from "@/api/econometrics";
import { DataTable, NUM, ROW_HEAD, Section, TEXT } from "@/components/intelligence/Section";
import { formatAklDateTime, formatCivilDate } from "@/lib/format";
import { RELEASES, STATUS, TARGETS, nowcastName, pct, signed } from "./words";

const SMALLEST = 0.005; // below this the printed figure is the same
const names = (s: Step) =>
  [...s.releases.map((r) => RELEASES[r] ?? r), ...(s.corrected ?? []).map((r) => `${RELEASES[r] ?? r} (corrected)`)].join(", ") || "Quarter began";

function Path({ n }: { n: Nowcast }) {
  const title = TARGETS[n.target].title;
  const moved = n.path.filter((s) => s.change !== null && Math.abs(s.change) >= SMALLEST);
  if (moved.length === 0) return <p className="text-sm">{title}: no release has changed it yet.</p>;
  const quiet = n.path.length - 1 - moved.length;
  return (
    <div className="max-w-3xl space-y-2">
      <h3 className="type-card">{nowcastName(n)}</h3>
      <DataTable label={`${title}: changes`} caption={`Releases that changed the nowcast of ${nowcastName(n)}`} wide="30rem"
        columns={[{ label: "Day" }, { label: "Release" }, { label: "Nowcast", numeric: true }, { label: "Change (points)", numeric: true }]}>
        {[n.path[0], ...moved].map((s) => (
          <tr key={s.day} className="border-b">
            <th scope="row" className={ROW_HEAD}>{formatCivilDate(s.day)}</th><td className={TEXT}>{names(s)}</td><td className={NUM}>{pct(s.value, 2)}</td><td className={NUM}>{s.change === null ? "–" : signed(s.change)}</td>
          </tr>
        ))}
      </DataTable>
      {quiet > 0 && <p className="type-note">{quiet} other {quiet === 1 ? "release" : "releases"} changed nothing.</p>}
    </div>
  );
}

export function Revisions({ nowcasts, history }: { nowcasts: Nowcast[]; history: PastNowcast[] }) {
  return (
    <Section id="revisions-title" title="Nowcast revisions" lead="How the figure shown for each quarter moved as official releases came out. A simple rule moves only when its own series is published.">
      {nowcasts.map((n) => <Path key={`${n.target}${n.quarter}`} n={n} />)}
      <p className="type-note max-w-[80ch]">These paths were rebuilt from the copies of each release held now, with today's rule. They are not a record of what this page said on those days: that is below.</p>
      <details>
        <summary className="min-h-11 cursor-pointer py-3 text-sm text-accent-ink underline underline-offset-4 focus-visible:outline focus-visible:outline-2 sm:min-h-0 sm:py-1">What this page said, and when</summary>
        <div className="mt-3">
          <DataTable label="Stored nowcasts" caption="Every nowcast this page has shown, newest first" wide="44rem"
            columns={[{ label: "Stored" }, { label: "Of" }, { label: "From" }, { label: "Standing" }, { label: "Nowcast", numeric: true }]}>
            {history.map((h) => (
              <tr key={`${h.created_at}${h.target}${h.quarter}`} className="border-b">
                <th scope="row" className={ROW_HEAD}>{formatAklDateTime(h.created_at)}</th><td className={TEXT}>{nowcastName(h)}</td><td className={TEXT}>{h.title}</td><td className={TEXT}>{STATUS[h.status]}</td><td className={NUM}>{pct(h.value)}</td>
              </tr>
            ))}
          </DataTable>
        </div>
      </details>
    </Section>
  );
}
