import type { RefreshStatus } from "@/api/types";

export type Tone = "busy" | "current" | "updated" | "pending" | "problem";

const PHASE = {
  checking: "Checking for updates…",
  downloading: "Downloading latest release…",
  validating: "Validating statistics…",
} as const;
export const COULD_NOT_REFRESH = "Could not refresh — showing last verified data";

const releases = (n: number) => `${n} release${n === 1 ? "" : "s"}`;

/** One line for the header. Pending releases are always said, never folded into "up to date". */
export function describeRefresh(s: RefreshStatus | undefined, failed: boolean): { tone: Tone; message: string } {
  if (failed) return { tone: "problem", message: COULD_NOT_REFRESH };
  if (!s || s.state === "never") return { tone: "busy", message: PHASE.checking };
  if (s.state === "running") return { tone: "busy", message: PHASE[s.phase ?? "checking"] };
  if (s.state !== "completed") return { tone: "problem", message: COULD_NOT_REFRESH };
  const pending = s.pending.length;
  // The briefing is written from the statistics after they are stored: its failure says nothing about them.
  const unverified = s.failures.filter((f) => f.key !== "briefing").length;
  const noBriefing = unverified < s.failures.length ? "the briefing could not be updated" : "";
  if (s.ingested > 0) {
    const notes = [
      unverified ? `${unverified} could not be verified` : "",
      pending ? `${releases(pending)} still pending` : "",
      noBriefing,
    ].filter(Boolean);
    return {
      tone: s.failures.length ? "problem" : "updated",
      message: ["Updated with new data", ...notes].join(" · "),
    };
  }
  if (unverified > 0) return { tone: "problem", message: COULD_NOT_REFRESH };
  if (noBriefing) return { tone: "problem", message: `${pending ? `${releases(pending)} still pending` : "Data is up to date"} · ${noBriefing}` };
  if (pending) return { tone: "pending", message: `${releases(pending)} still pending` };
  return { tone: "current", message: "Data is up to date" };
}
