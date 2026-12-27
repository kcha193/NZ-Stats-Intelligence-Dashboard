import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, getJson } from "./client";
import { isStaticMode } from "./mode";
import type { RefreshStatus } from "./types";

export const REFRESH_STATUS_KEY = ["refresh-status"] as const;
/** While a check runs, how often the header asks how it is going. */
export const POLL_MS = 1_500;
/** Coming back to a tab hidden this long asks again; the server reuses a recent result, so this is cheap. */
export const RECHECK_AFTER_MS = 5 * 60_000;
/** Views a finished check may have changed without committing data: the calendar, what is due, when the cash rate was last
 * confirmed, and the briefing, which shows all of these and is compared again as the check's last step. */
const CHECK_VIEWS = new Set(["calendar", "releases", "overview", "health", "ops-status", "ocr", "briefing"]);

/**
 * Ask the local server for a check. The custom header makes a cross-origin page need a CORS preflight, which the
 * server never grants; the server also checks Origin and Host (see `nzstats.api.refresh`).
 */
export async function requestRefresh(manual: boolean): Promise<RefreshStatus> {
  const res = await fetch("/api/refresh", {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json", "X-NZStats-Client": "dashboard" },
    body: JSON.stringify({ manual }),
  });
  if (!res.ok) throw new ApiError(res.status, res.statusText || `HTTP ${res.status}`);
  return (await res.json()) as RefreshStatus;
}

// One automatic check per page load, however often the header mounts: React StrictMode runs effects twice in
// development, and a remount must not start a second request. A reload is a new page load, and the server's
// single-flight and recent-check window decide whether that means a new check.
type Opening = { status: RefreshStatus; failed: boolean; beforeVersion: string | null; beforeCheck: string | null };
let opening: Promise<Opening> | null = null;
let openedAt = 0;
let openingPending = false;

// Keep loopback-only controls out of the published snapshot bundle as well as its runtime.
const localDashboard = () => import.meta.env.VITE_DATA_MODE !== "static" &&
  ["localhost", "127.0.0.1", "[::1]", "::1"].includes(window.location.hostname);

/** Which check a status says has ended, or null while one runs and before the first. */
const endedCheck = (s: RefreshStatus) => (s.state === "running" || !s.finished_at ? null : `${s.run_id}:${s.finished_at}`);

async function readThenRefresh(): Promise<Opening> {
  const status = await getJson<RefreshStatus>("/api/refresh/status");
  const before = { beforeVersion: status.data_version ?? null, beforeCheck: endedCheck(status) };
  if (status.mode !== "on_open" || !localDashboard() || status.state === "running") return { status, failed: false, ...before };
  try {
    return { status: await requestRefresh(false), failed: false, ...before };
  } catch {
    return { status, failed: true, ...before };
  }
}

async function coordinatedOpen(): Promise<Opening> {
  if (navigator.locks) return await navigator.locks.request("nzstats-refresh-open", readThenRefresh);
  return readThenRefresh();
}

function openOnce(force = false): Promise<Opening> {
  if (!opening || (force && !openingPending)) {
    openingPending = true;
    // Tabs serialise the status/read/start exchange where Web Locks is available. The backend's
    // durable single-flight and recent-result checks also protect browsers without Web Locks.
    opening = coordinatedOpen()
      .finally(() => { openingPending = false; });
    openedAt = Date.now();
    opening.catch(() => {
      /* reported by the caller; a later visit or "Check now" can try again */
    });
  }
  return opening;
}

/** Tests only: forget this page load's automatic check. */
export function resetRefreshForTests(): void {
  opening = null;
  openedAt = 0;
  openingPending = false;
}

export type RefreshView = {
  status: RefreshStatus | undefined;
  failed: boolean; // the POST failed after on-open mode was confirmed
  statusFailed: boolean;
  applicable: boolean;
  checkNow: () => void;
  requesting: boolean;
};

/**
 * The on-open refresh: ask once when the dashboard opens, follow the check while it runs, and refresh every other
 * query when new verified data has been committed. Never blocks rendering: pages show stored data throughout.
 */
export function useRefresh(): RefreshView {
  const client = useQueryClient();
  const live = !isStaticMode();
  const [failedAt, setFailedAt] = useState<number | null>(null);
  const [statusFailedAt, setStatusFailedAt] = useState<number | null>(null);
  const [requesting, setRequesting] = useState(false);
  const seenVersion = useRef<string | null | undefined>(undefined);
  const seenCheck = useRef<string | null>(null);
  const watching = useRef(false);

  const accept = useCallback(
    (s: RefreshStatus) => {
      client.setQueryData(REFRESH_STATUS_KEY, s);
      setFailedAt(null);
      setStatusFailedAt(null);
    },
    [client],
  );
  // A failure stands until a later status arrives, also one that another part of the page asked for.
  const failCheck = useCallback(() => {
    setFailedAt(client.getQueryState(REFRESH_STATUS_KEY)?.dataUpdatedAt ?? 0);
  }, [client]);
  const failStatus = useCallback(() => {
    setStatusFailedAt(client.getQueryState(REFRESH_STATUS_KEY)?.dataUpdatedAt ?? 0);
  }, [client]);

  useEffect(() => {
    if (!live) return;
    let active = true;
    const opened = (result: Opening) => {
      if (!active) return;
      if (seenVersion.current === undefined) {
        seenVersion.current = result.beforeVersion;
        seenCheck.current = result.beforeCheck;
      }
      accept(result.status);
      if (result.failed) failCheck();
    };
    const unavailable = () => {
      if (!active) return;
      // Nothing is known of the state this page was loaded in, so the first status that does arrive counts as new.
      if (seenVersion.current === undefined) seenVersion.current = "unknown";
      failStatus();
    };
    openOnce().then(opened, unavailable);
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - openedAt >= RECHECK_AFTER_MS) {
        openOnce(true).then(opened, unavailable);
      } else if (!openingPending && client.getQueryData<RefreshStatus>(REFRESH_STATUS_KEY)?.state !== "running") {
        // Too soon for another check, but another tab may have run one: one read, and nothing changes unless it says so.
        const asOf = client.getQueryState(REFRESH_STATUS_KEY)?.dataUpdatedAt;
        getJson<RefreshStatus>("/api/refresh/status").then((s) => {
          if (!active || client.getQueryState(REFRESH_STATUS_KEY)?.dataUpdatedAt !== asOf) return; // a newer one came first
          setStatusFailedAt(null);
          const held = client.getQueryData<RefreshStatus>(REFRESH_STATUS_KEY);
          if (!held || s.state === "running" || endedCheck(s) !== endedCheck(held) || s.data_version !== held.data_version) accept(s);
        }, unavailable);
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [live, client, accept, failStatus, failCheck]);

  const query = useQuery({
    queryKey: REFRESH_STATUS_KEY,
    queryFn: ({ signal }) => getJson<RefreshStatus>("/api/refresh/status", signal),
    enabled: live && client.getQueryData(REFRESH_STATUS_KEY) !== undefined,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.state === "running" ? POLL_MS : false),
  });
  const status = query.data;
  const failed = failedAt !== null && failedAt === query.dataUpdatedAt;
  const applicable = live && localDashboard() && status?.mode === "on_open";
  // A successful progress poll supersedes an earlier opening/visibility status error.
  const unavailable = (statusFailedAt !== null && statusFailedAt === query.dataUpdatedAt) || query.isError;

  // New verified data (from this check, another tab's or the CLI's): every other query refetches in the background.
  // A check has ended that this page has not yet answered to, watched or not: another tab may have run it, or it may have been
  // over before the server replied. The calendar it read may list new or rescheduled releases, even if it failed later.
  useEffect(() => {
    if (!status) return;
    const check = endedCheck(status);
    const finished = status.state !== "running" && (watching.current || (check !== null && check !== seenCheck.current));
    watching.current = status.state === "running";
    const version = status.data_version ?? null;
    if (seenVersion.current === undefined) {
      seenVersion.current = version;
      seenCheck.current = check;
      return;
    }
    if (check !== null) seenCheck.current = check;
    if (version !== seenVersion.current) {
      seenVersion.current = version;
      void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== REFRESH_STATUS_KEY[0] });
    } else if (finished) {
      void client.invalidateQueries({ predicate: (q) => CHECK_VIEWS.has(String(q.queryKey[0])) });
    }
  }, [status, client]);

  const checkNow = useCallback(() => {
    if (!applicable && !unavailable) return;
    if (requesting) return;
    setRequesting(true);
    const request = unavailable
      ? openOnce(true).then((result) => { accept(result.status); if (result.failed) failCheck(); }, failStatus)
      : requestRefresh(true).then(accept, failCheck);
    request
      .finally(() => setRequesting(false));
  }, [accept, applicable, unavailable, requesting, failStatus, failCheck]);

  return { status, failed, statusFailed: unavailable, applicable, checkNow, requesting };
}
