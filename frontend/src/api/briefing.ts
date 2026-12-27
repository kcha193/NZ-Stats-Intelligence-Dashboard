/**
 * The economic briefing (Phase 5A), hand-written like `bank.ts`: internal routes, mounted only on loopback with internal
 * analysis on. It mirrors `research/briefing/models.py`. Never requested on the static site.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, getJson } from "./client";
import { DASHBOARD_CLIENT, internalIsOn, orUnpublished } from "./hooks";

export type Size = "large" | "moderate" | "ordinary" | "unranked";
export type BriefingSignal = {
  title: string; note: string; unit: "percent" | "people"; decimals: number; step: number; polarity: number; period: string;
  value: number; previous_period: string | null; previous: number | null; revised_from: number | null; change: number | null;
  relative_change: number | null; year_ago: number | null; size: Size; size_percentile: number | null; robust_z: number | null;
  compared_with: number; value_percentile: number | null; run: number; history: [string, number][]; captured_late: boolean;
};
export type BriefingFact = {
  id: string; domain: string; status: "observed" | "revised" | "decision" | "forecast" | "comparison"; headline: string; text: string;
  direction: "up" | "down" | null; notable: boolean; source_name: string; source_title: string; published_on: string;
  path: string | null; reference: string; signal: BriefingSignal | null;
};
export type Level = "fact" | "analysis" | "mechanism" | "implication" | "speculative";
export type BriefingStatement = { text: string; level: Level; fact_ids: string[]; references: { title: string; url: string }[] };
export type BriefingSection = { key: string; title: string; statements: BriefingStatement[] };
export type ReadingState = "shown" | "none_passed" | "running" | "not_run" | "not_configured" | "unavailable" | "failed" | "nothing_permitted";
export type BriefingReadings = {
  state: ReadingState; items: { text: string; fact_ids: string[] }[]; model: string | null; verifier_model: string | null;
  created_at: string | null; seconds: number | null; refused: Record<string, number>;
};
export type Briefing = {
  id: number; as_of: string; title: string; snapshot_id: string; template_version: string;
  leads: { headline: string; text: string; why: string; fact_id: string }[];
  changed_since: string | null; changes: { kind: "new" | "revised"; fact_id: string; text: string }[]; unchanged: number;
  sections: BriefingSection[]; banking: BriefingSection[]; banking_notice: string; facts: BriefingFact[]; gaps: string[];
  left_out: number; readings: BriefingReadings;
};
export type BriefingStatus = {
  building: boolean; checked_at: string | null; outcome: "stored" | "unchanged" | "failed" | null; confirmed_at: string | null;
};
export type Upcoming = { title: string; published_at: string; state: "scheduled" | "moved"; followed: boolean };
/** `newer_hidden`: a later briefing is stored that may no longer be shown. `due`: past its time, not yet seen as published. */
export type BriefingPage = { briefing: Briefing | null; status: BriefingStatus; newer_hidden: boolean; upcoming: Upcoming[]; missing: string[]; due: string[] };
export type BriefingHistory = { items: { id: number; as_of: string; title: string | null }[] };
export type Developments = { start: string; end: string; held_from: string | null; items: BriefingFact[] };

const ROOT = "/api/internal/briefing";
const POLL_MS = 2_000;

/** One internal route, only when the server says internal analysis is on. Off, 404 or static: null. No answer: an error. */
function useBriefingRoute<T>(path: string, enabled = true, poll?: (data: T | null | undefined) => boolean, shown?: number | null) {
  const client = useQueryClient();
  return useQuery({
    queryKey: shown === undefined ? ["briefing", path] : ["briefing", path, shown],
    queryFn: async ({ signal }) => ((await internalIsOn(client)) ? orUnpublished(getJson<T>(`${ROOT}${path}`, signal, DASHBOARD_CLIENT)) : null),
    enabled,
    refetchInterval: (q) => (poll?.(q.state.data as T | null | undefined) ? POLL_MS : false),
  });
}

/** The newest briefing. Asked again only while one is being written or read. */
export const useBriefing = (enabled: boolean) =>
  useBriefingRoute<BriefingPage>("", enabled, (d) => d?.status.building === true || d?.briefing?.readings.state === "running");
export const useEarlierBriefing = (id: string | undefined) => useBriefingRoute<Briefing>(`/${encodeURIComponent(id ?? "")}`, id !== undefined, (d) => d?.readings.state === "running");
/** Asked again when another briefing is shown (`current`): one may have been withdrawn since. */
export const useBriefingHistory = (current: number | null) => useBriefingRoute<BriefingHistory>("/history", true, undefined, current);
export const useDevelopments = (query: string) => useBriefingRoute<Developments>(`/developments?${query}`);

/** Ask the server to compare what is stored with the last briefing. It answers at once and writes only if something changed. */
export async function requestBriefing(): Promise<void> {
  const res = await fetch(`${ROOT}/refresh`, {
    method: "POST", credentials: "same-origin", headers: { Accept: "application/json", ...DASHBOARD_CLIENT },
  });
  if (!res.ok) throw new ApiError(res.status, res.statusText || `HTTP ${res.status}`);
}
