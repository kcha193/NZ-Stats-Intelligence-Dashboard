import { useState } from "react";
import {
  useBankConsensus, useBankEvaluation, useBankForecasts, useBankFreshness, useBankRevisions, useBankSummary,
  type BankForecast, type BankForecasts, type BankSummary,
} from "@/api/bank";
import type { ExcludedForecast } from "@/api/types";
import { Evaluation } from "@/components/outlook/ForecastTrack";
import { DRAFT_NOTICE } from "@/components/outlook/InternalDrafts";
import { ErrorState } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { BankCards } from "./BankCards";
import { BankConsensusChart } from "./BankConsensusChart";
import { BankDivergence } from "./BankDivergence";
import { BankEarlier, earlierForecasts } from "./BankEarlier";
import { BankEvidence } from "./BankEvidence";
import { BankForecastTable } from "./BankForecastTable";
import { BankHealth } from "./BankHealth";
import { BankLeftOut } from "./BankLeftOut";
import { BankRevisions } from "./BankRevisions";
import { INDICATORS } from "./labels";

/** Why there is nothing to read, in plain words (null when there is something). */
function emptyReason(summary: BankSummary, forecasts: BankForecasts | null | undefined): string | null {
  const cards = summary.cards;
  if (cards.length > 0 && cards.every((c) => c.state === "permission_denied")) {
    return "No bank source has been granted access yet, so there is nothing to collect or show.";
  }
  if (cards.length > 0 && cards.every((c) => c.state === "permission_denied" || c.state === "missing") && !cards.some((c) => c.stance)) {
    return "No bank documents have been imported yet.";
  }
  if (forecasts && forecasts.forecasts.length === 0) {
    return "Bank documents are held, but no forecast is eligible yet: claims are left out until they pass the automated checks.";
  }
  return null;
}

/** An analysis's own exclusions as left-out items: the bank and the server's fixed reason, never document text. */
const unusable = (items: ExcludedForecast[]) => items.map((e) => ({ institution_key: e.forecast.institution.key, reason: e.reason }));

/**
 * Bank outlooks: what each tracked New Zealand bank says and forecasts, from reports held on this machine. Shown only
 * when the server has internal AI analysis on; the static site never asks for it. Bank names come from the server, so
 * no real bank name is written into the committed frontend.
 */
export function BankOutlook() {
  const summary = useBankSummary();
  const forecasts = useBankForecasts();
  const consensus = useBankConsensus();
  const revisions = useBankRevisions();
  const freshness = useBankFreshness();
  const [indicator, setIndicator] = useState("cpi_inflation");
  const [bank, setBank] = useState("all");
  const evaluation = useBankEvaluation(indicator);
  const [selected, setSelected] = useState<BankForecast | null>(null);

  if (summary.isPending) {
    return <div role="status" aria-label="Loading bank outlooks" className="space-y-3"><Skeleton className="h-24 w-full" /></div>;
  }
  if (summary.isError) {
    return (
      <section aria-labelledby="bank-outlook-title">
        <h2 id="bank-outlook-title" className="type-section">Bank outlooks</h2>
        <div className="mt-4"><ErrorState error={summary.error} onRetry={() => void summary.refetch()} /></div>
      </section>
    );
  }
  if (!summary.data) return null;

  const cards = bank === "all" ? summary.data.cards : summary.data.cards.filter((c) => c.key === bank);
  const banks = (forecasts.data?.banks ?? summary.data.cards).filter((b) => bank === "all" || b.key === bank);
  const empty = emptyReason(summary.data, forecasts.data);
  const names = Object.fromEntries(summary.data.cards.map((c) => [c.key, c.name]));
  // Claims the bank view kept but the comparison or the history could not use carry their fixed reason in the analysis.
  const forecastsLeftOut = forecasts.data
    ? [...forecasts.data.excluded, ...forecasts.data.comparison.flatMap((c) => unusable(c.comparison.excluded))]
    : [];
  const revisionsLeftOut = revisions.data
    ? [...revisions.data.excluded, ...revisions.data.histories.flatMap((h) => unusable(h.history.excluded))]
    : [];
  return (
    <section aria-labelledby="bank-outlook-title" className="space-y-10">
      <div>
        <h2 id="bank-outlook-title" className="type-section">Bank outlooks</h2>
        <p className="mt-2 max-w-[70ch] text-sm text-muted-foreground">{DRAFT_NOTICE}</p>
      </div>
      <div className="flex flex-wrap gap-4">
        <Segmented
          label="Bank"
          value={bank}
          onChange={setBank}
          options={[{ value: "all", label: "All banks" }, ...summary.data.cards.map((c) => ({ value: c.key, label: c.name }))]}
        />
        <Segmented label="Indicator" value={indicator} onChange={setIndicator} options={INDICATORS} />
      </div>
      {empty && <p role="note" className="max-w-[70ch] rounded-md border p-4 text-sm">{empty}</p>}
      <BankCards cards={cards} />
      {forecasts.isError && <ErrorState error={forecasts.error} onRetry={() => void forecasts.refetch()} />}
      {forecasts.data && (forecasts.data.forecasts.length > 0 || forecastsLeftOut.length > 0) && (
        <div className="space-y-3">
          <h3 className="type-card">Forecasts by bank</h3>
          {forecasts.data.forecasts.length > 0 && (
            <BankForecastTable data={forecasts.data} banks={banks} indicator={indicator} onSelect={setSelected} />
          )}
          <BankEarlier
            items={earlierForecasts(forecasts.data, indicator).filter((f) => bank === "all" || f.forecast.institution.key === bank)}
            indicator={indicator}
            onSelect={setSelected}
          />
          <BankLeftOut items={forecastsLeftOut} names={names} />
        </div>
      )}
      {consensus.data && (
        <>
          <div className="space-y-4">
            <h3 className="type-card">Where banks stand</h3>
            <BankConsensusChart groups={consensus.data.consensus.groups} indicator={indicator} />
            <BankLeftOut items={consensus.data.consensus.excluded} names={names} />
          </div>
          <div className="space-y-4">
            <h3 className="type-card">Where banks disagree</h3>
            <BankDivergence items={consensus.data.divergence} indicator={indicator} />
          </div>
        </>
      )}
      {revisions.data && (
        <div className="space-y-4">
          <h3 className="type-card">Revisions</h3>
          <BankRevisions data={revisions.data} indicator={indicator} />
          <BankLeftOut items={revisionsLeftOut} names={names} />
        </div>
      )}
      {evaluation.data && (
        <div>
          <h3 className="type-card">Against official figures</h3>
          <Evaluation data={evaluation.data} indicator={indicator} />
        </div>
      )}
      {freshness.data && (
        <div className="space-y-3">
          <h3 className="type-card">Source health</h3>
          <BankHealth rows={freshness.data.banks} />
        </div>
      )}
      {selected && <BankEvidence item={selected} onClose={() => setSelected(null)} />}
    </section>
  );
}
