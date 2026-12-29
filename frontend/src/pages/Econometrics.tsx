import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { requestNowcasts, useEconometrics, type EconometricsPage, type EconRun } from "@/api/econometrics";
import { InflationView } from "@/components/econometrics/InflationView";
import { Laboratory } from "@/components/econometrics/Laboratory";
import { Momentum } from "@/components/econometrics/Momentum";
import { Overview } from "@/components/econometrics/Overview";
import { RegimeSection } from "@/components/econometrics/RegimeSection";
import { Revisions } from "@/components/econometrics/Revisions";
import { TrackView } from "@/components/econometrics/TrackView";
import { passed } from "@/components/econometrics/words";
import { Thin } from "@/components/intelligence/Section";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatAklDateTime } from "@/lib/format";
import { useDocumentTitle } from "@/seo/useDocumentTitle";

const COUNT = ["no", "one", "two", "three", "four", "five", "six"];

/** The finding first: whether anything beat the simple rules. */
function Verdict({ run }: { run: EconRun }) {
  const all = run.nowcasts.length, better = run.nowcasts.filter((n) => passed(n.status)).length;
  const proven = run.nowcasts.some((n) => n.status === "proven");
  if (all === 0) return <p className="type-card max-w-[48ch] font-normal leading-snug">The figures held do not support a nowcast yet.</p>;
  // A model can pass its tests and still need a figure that is not held.
  const unused = run.nowcasts.some((n) => run.cells.some((c) => c.target === n.target && c.horizon === n.horizon && c.models.some((m) => passed(m.status))));
  return (
    <p className="type-card max-w-[48ch] font-normal leading-snug">
      {better === 0
        ? `${unused ? "A model has passed every test, but it needs figures not held or adds too little to a plain average" : "No model has passed every test at this point in the quarter"}, so the ${COUNT[all] ?? all} ${all === 1 ? "figure" : "figures"} below ${all === 1 ? "comes" : "come"} from simple rules.`
        : `${better} of the ${all} figures below ${better === 1 ? "comes" : "come"} from a model that passed every test on past data.${proven ? "" : " None is proven on new data yet."}`}
    </p>
  );
}

function Standing({ page }: { page: EconometricsPage }) {
  const { run, status } = page;
  return (
    <div className="space-y-2 text-sm text-muted-foreground">
      {run && <p>Worked out {formatAklDateTime(run.created_at)} from Stats NZ figures and the cash rate. No language model takes part.</p>}
      <div role="status">
        {status.building && run && <p>Comparing the stored figures with the last run. New figures take about a minute to work through.</p>}
        {!status.building && status.outcome === "failed" && (
          <p className="max-w-[70ch] border-l-2 border-destructive pl-3 text-foreground">The last check failed, so these nowcasts may be behind the figures.</p>
        )}
      </div>
    </div>
  );
}

/** Once for each visit: what is stored is shown at once, and the server compares it with the figures meanwhile. */
function useCompareOnOpen(enabled: boolean): boolean {
  const client = useQueryClient();
  const asked = useRef(false);
  const [asking, setAsking] = useState(true);
  useEffect(() => {
    if (!enabled || asked.current) return;
    asked.current = true;
    requestNowcasts()
      .then(() => client.invalidateQueries({ queryKey: ["econometrics"] }), () => undefined) // the stored run stands
      .finally(() => setAsking(false));
  }, [enabled, client]);
  return asking;
}

function Body({ page, asking }: { page: EconometricsPage; asking: boolean }) {
  const { run, status } = page;
  if (!run) {
    return (
      <Thin>
        {status.building || (asking && status.outcome === null) ? "The first nowcasts are being worked out from the stored figures. This takes about a minute, and the page updates by itself."
          : status.outcome === "failed" ? "The nowcasts could not be worked out. The official figures on the other pages are not affected."
            : "Too few official figures are held to work out a nowcast."}
      </Thin>
    );
  }
  return (
    <div className="space-y-16">
      <Verdict run={run} />
      <Overview nowcasts={run.nowcasts} />
      <Momentum run={run} />
      <RegimeSection growth={run.growth} inflation={run.inflation} failed={run.failed} at={run.created_at} />
      {run.cells.length > 0 && <Laboratory run={run} />}
      <Revisions nowcasts={run.nowcasts} history={page.history} />
      <p className="type-note break-all">Run {run.id}, {run.design_version}, {run.code_version}, figures {run.fingerprint}.</p>
    </div>
  );
}

type View = "nowcasts" | "inflation" | "track";
const VIEWS: { value: View; label: string }[] = [{ value: "nowcasts", label: "Nowcasts" }, { value: "inflation", label: "Inflation" }, { value: "track", label: "Track record" }];

/** The archive of forecasts is made after the nowcasts, so its views are read again when the server has finished. */
function useReadAgainWhenDone(building: boolean) {
  const client = useQueryClient(), before = useRef(building);
  useEffect(() => {
    if (before.current && !building) for (const view of ["inflation", "track"]) void client.invalidateQueries({ queryKey: ["econometrics", view] });
    before.current = building;
  }, [building, client]);
}

/** Econometrics and nowcasting (Phase 5B), with inflation and the track record (Phase 5C). Local only: with internal analysis off it says so and asks for nothing. */
export default function Econometrics() {
  useDocumentTitle("Econometrics and nowcasting");
  const query = useEconometrics();
  const asking = useCompareOnOpen(query.data != null);
  useReadAgainWhenDone(query.data?.status.building ?? false);
  const [params, setParams] = useSearchParams();
  const view = VIEWS.find((v) => v.value === params.get("view"))?.value ?? "nowcasts";
  return (
    <div className="space-y-10">
      <header className="border-b-2 border-rule-strong pb-7">
        <h1 className="type-masthead">Econometrics and nowcasting</h1>
        <p className="mt-4 max-w-[58ch] text-lg leading-relaxed text-muted-foreground">Where the economy probably is now, and how far to trust that.</p>
      </header>
      <QueryBoundary query={query} keepLoaded>
        {(page) => (page === null ? (
          <p className="max-w-[65ch] text-sm text-muted-foreground">There are no nowcasts here. This page exists only on a local server with internal analysis switched on.</p>
        ) : (
          <div className="space-y-10">
            <div><Segmented<View> label="View" value={view} options={VIEWS} onChange={(v) => setParams(v === "nowcasts" ? {} : { view: v }, { replace: true })} /></div>
            {view === "nowcasts" && <><Standing page={page} /><Body page={page} asking={asking} /></>}
            {view === "inflation" && <InflationView />}
            {view === "track" && <TrackView />}
          </div>
        ))}
      </QueryBoundary>
    </div>
  );
}
