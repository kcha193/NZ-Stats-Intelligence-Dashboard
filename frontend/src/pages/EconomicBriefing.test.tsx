import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router-dom";
import App from "@/App";
import { resetRefreshForTests } from "@/api/refresh";
import type { BriefingPage, ReadingState } from "@/api/briefing";
import { BRIEFING, EARLIER, LOOK_BACK, PAGE } from "@/components/briefing/testData";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import EconomicBriefing from "./EconomicBriefing";

afterEach(() => vi.unstubAllEnvs());
const ROOT = "/api/internal/briefing";
const IDLE = { mode: "on_open", state: "succeeded", started: false, failures: [], pending: [], latest: [] };

function show(page: unknown = PAGE, { route = "/briefing", on = true, extra = {} }: { route?: string; on?: boolean; extra?: Record<string, unknown> } = {}) {
  const fetch = mockApi({
    "/api/capabilities": { internal_drafts: on }, [ROOT]: page, [`${ROOT}/history`]: EARLIER, [`${ROOT}/developments`]: LOOK_BACK,
    [`${ROOT}/refresh`]: PAGE.status, "/api/refresh": IDLE, "/api/refresh/status": IDLE, ...extra,
  });
  renderWithProviders(<Routes><Route path="/briefing" element={<EconomicBriefing />} /><Route path="/briefing/:id" element={<EconomicBriefing />} /></Routes>, { route });
  return fetch;
}
const region = (name: string) => screen.findByRole("region", { name });
const asked = (fetch: ReturnType<typeof show>, method: string) =>
  (fetch.mock.calls as unknown as [RequestInfo, RequestInit?][]).filter(([, init]) => (init?.method ?? "GET") === method).map(([url]) => String(url));
const withPage = (over: Partial<BriefingPage>): BriefingPage => ({ ...PAGE, ...over });

it("leads with what matters, then what changed, the areas, forecasts, banking and what comes next", async () => {
  show();
  expect(within(await region("Executive summary")).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(BRIEFING.leads.map((l) => l.headline));
  const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(titles).toEqual(["Executive summary", "What has changed", "Reading them together", "The economy, area by area", "Forecasts, revisions and surprises",
    "What it could mean for retail banking", "What comes next", "Look back", "Sources and method"]);
});

it("shows latest, previous and change, and never ranks a move it cannot rank", async () => {
  show();
  const table = within(await region("What has changed")).getByRole("table");
  const rows = within(table).getAllByRole("row").slice(1).map((r) => Array.from(r.children, (c) => c.textContent));
  expect(rows).toEqual([
    ["Unemployment rate", "7.7%", "7.2%", "▲+0.5", "Sep 2031 quarter", "Large: above 95% of past moves", ""],
    ["Net migration, year ended", "8,000", "9,500", "▼−1,500", "Oct 2031", "Not ranked", ""],
  ]);
});

it("keeps ordinary figures in the evidence, with the source of each", async () => {
  show();
  const areas = await region("The economy, area by area");
  expect(within(areas).getByText("SYNTHETIC analysis: the labour market weakened.")).toBeInTheDocument();
  const evidence = within(areas).getByText(/^Evidence and 1 more figure/).closest("details")!;
  expect(evidence).not.toHaveAttribute("open");
  expect(evidence).toHaveTextContent("The participation rate was 71.0%");
  expect(evidence).toHaveTextContent("Official figure. Stats NZ, SYNTHETIC release, 5 Nov 2031. Stored as vintage 9.");
});

it("keeps facts, mechanisms, implications and speculation apart in the banking section", async () => {
  show();
  const banking = await region("What it could mean for retail banking");
  expect(within(banking).getAllByRole("term").map((t) => t.textContent)).toEqual(["Verified facts", "How it tends to work", "What could follow, if it does", "Speculative"]);
  expect(within(banking).getByRole("link", { name: "Example study (2030)" })).toHaveAttribute("href", "https://example.org/study");
  expect(banking).toHaveTextContent("Economic context only.");
});

it("labels AI text as interpretation and names its model", async () => {
  show();
  const ai = await region("Reading them together");
  expect(ai).toHaveTextContent("AI interpretation, not fact. Written on this computer by example-local-model");
  expect(await region("Sources and method")).toHaveTextContent("The checks refused what a model wrote for 1 reason.");
});

it.each<[ReadingState, string]>([
  ["not_configured", "No local AI model is set up"], ["unavailable", "did not answer"], ["failed", "failed on this briefing"],
  ["none_passed", "nothing it wrote passed"], ["running", "is reading these figures now"], ["nothing_permitted", "No source of these facts permits"],
])("is complete without AI and says why (%s)", async (state, words) => {
  show(withPage({ briefing: { ...BRIEFING, readings: { ...BRIEFING.readings, state, items: [], refused: {} } } }));
  expect(await region("Sources and method")).toHaveTextContent(words);
  expect(screen.queryByRole("region", { name: "Reading them together" })).not.toBeInTheDocument();
  expect(await region("Executive summary")).toHaveTextContent("Unemployment rate rose to 7.7%");
});

it("asks once for a comparison on opening, and shows the stored briefing meanwhile", async () => {
  const fetch = show();
  await region("Executive summary");
  await waitFor(() => expect(asked(fetch, "POST")).toEqual([`${ROOT}/refresh`]));
});

it("still shows the stored briefing when that request fails", async () => {
  const fetch = show(PAGE, { extra: { [`${ROOT}/refresh`]: () => { throw new Error("down"); } } });
  await waitFor(() => expect(asked(fetch, "POST")).toHaveLength(1));
  expect(await region("Executive summary")).toBeInTheDocument();
});

it("says when it was written, that a failed update may leave it out of date, and what is not in it", async () => {
  show(withPage({ status: { building: false, checked_at: "2031-12-12T08:00:00+13:00", outcome: "failed", confirmed_at: null }, missing: ["Gross domestic product: September 2031 quarter"] }));
  expect(await screen.findByText(/Written 11 Dec 2031, 09:00 NZDT/)).toBeInTheDocument();
  expect(screen.getByText(/failed\. The one shown is the last that worked, and newer information may be missing/)).toBeInTheDocument();
  expect(screen.getByText(/not in this briefing: Gross domestic product: September 2031 quarter/)).toBeInTheDocument();
});

it("checks for updates by hand through the same pipeline, with no approval", async () => {
  const fetch = show();
  await userEvent.setup().click(await screen.findByRole("button", { name: "Check for updates" }));
  await waitFor(() => expect(asked(fetch, "POST").some((u) => u.startsWith("/api/refresh"))).toBe(true));
  await waitFor(() => expect(asked(fetch, "POST").filter((u) => u === `${ROOT}/refresh`)).toHaveLength(2));
});

it("looks back over a chosen period, all or only what stood out", async () => {
  const fetch = show();
  const back = await region("Look back");
  expect(await within(back).findByText("The participation rate was 71.0% in the September 2031 quarter.")).toBeInTheDocument();
  const user = userEvent.setup();
  await user.click(within(back).getByRole("checkbox", { name: /Major developments only/ }));
  expect(within(back).queryByText(/participation rate/)).not.toBeInTheDocument();
  await user.click(within(back).getByRole("radio", { name: "Year" }));
  await waitFor(() => expect(asked(fetch, "GET")).toContain(`${ROOT}/developments?days=366`));
  await user.click(within(back).getByRole("radio", { name: "Choose dates" }));
  expect(back).toHaveTextContent("Choose a first and a last day, in order.");
  await user.type(within(back).getByLabelText("From"), "2031-10-01");
  await user.type(within(back).getByLabelText("to"), "2031-10-31");
  await waitFor(() => expect(asked(fetch, "GET")).toContain(`${ROOT}/developments?start=2031-10-01&end=2031-10-31`));
});

it("lists earlier briefings and opens one exactly as written, asking for nothing new", async () => {
  show();
  const back = await region("Look back");
  expect(await within(back).findByRole("link", { name: "SYNTHETIC earlier title" })).toHaveAttribute("href", "/briefing/11");
  expect(back).toHaveTextContent("No longer shown: a source it used was withdrawn.");
});

it("shows an earlier briefing with its date and no live parts", async () => {
  const fetch = show(PAGE, { route: "/briefing/11", extra: { [`${ROOT}/11`]: { ...BRIEFING, id: 11 } } });
  expect(await screen.findByText(/An earlier briefing, exactly as written 11 Dec 2031/)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "What comes next" })).not.toBeInTheDocument();
  expect(asked(fetch, "POST")).toEqual([]);
});

it("explains the first briefing and an empty database", async () => {
  show(withPage({ briefing: null, status: { building: true, checked_at: null, outcome: null, confirmed_at: null } }));
  expect(await screen.findByText("The first briefing is being written from the stored figures.")).toBeInTheDocument();
});

it("asks for nothing when internal analysis is off", async () => {
  const fetch = show(PAGE, { on: false });
  expect(await screen.findByText(/This page exists only on a local server/)).toBeInTheDocument();
  expect([...asked(fetch, "GET"), ...asked(fetch, "POST")].filter((u) => u.includes("/internal/"))).toEqual([]);
});

it("does not exist on the static site, in the route table or the menu", async () => {
  vi.stubEnv("VITE_DATA_MODE", "static");
  mockApi({});
  renderWithProviders(<App />, { route: "/briefing" });
  await waitFor(() => expect(screen.queryByRole("heading", { level: 1, name: "Economic briefing" })).not.toBeInTheDocument());
  expect(screen.queryByRole("link", { name: "Briefing" })).not.toBeInTheDocument();
});

const failing = (extra: Record<string, unknown>) => ({ extra });

it("keeps the briefing on the page when a later request fails, and removes it when it may no longer be shown", async () => {
  let answer: () => unknown = () => PAGE;
  const fetch = show(() => answer());
  await region("Executive summary");
  await waitFor(() => expect(asked(fetch, "GET").filter((u) => u === ROOT)).toHaveLength(2));
  answer = () => { throw new Error("down"); };
  await userEvent.setup().click(screen.getByRole("button", { name: "Check for updates" }));
  expect(await screen.findByText(/could not be updated just now/i)).toBeInTheDocument();
  expect(await region("Executive summary")).toBeInTheDocument();
});

it("says when a newer briefing may no longer be shown, and never that nothing has changed", async () => {
  show(withPage({ newer_hidden: true, status: { ...PAGE.status, confirmed_at: null } }));
  expect(await screen.findByText(/A newer briefing is no longer shown, because a source it used was withdrawn/)).toBeInTheDocument();
  expect(screen.queryByText(/nothing it states has changed/)).not.toBeInTheDocument();
});

it("tells a release that is due from one that is published", async () => {
  show(withPage({ missing: [], due: ["Consumers price index: September 2031 quarter"] }));
  expect(await screen.findByText(/Due by now, but not yet seen as published: Consumers price index: September 2031 quarter/)).toBeInTheDocument();
  expect(screen.queryByText(/Published by Stats NZ but not stored/)).not.toBeInTheDocument();
});

it("shows what is official and coming even where no briefing may be shown", async () => {
  show(withPage({ briefing: null, status: { ...PAGE.status, outcome: "failed" } }));
  expect(await region("What comes next")).toBeInTheDocument();
  expect(await within(await region("Look back")).findByText(/The participation rate was 71.0%/)).toBeInTheDocument();
  expect(screen.getByText("No briefing can be shown.")).toBeInTheDocument();
});

it("does not claim to be writing when nothing is being written", async () => {
  show(withPage({ briefing: null, status: { building: false, checked_at: null, outcome: null, confirmed_at: null } }), { extra: { [`${ROOT}/refresh`]: () => { throw new Error("down"); } } });
  expect(await screen.findByText("No briefing has been written yet.")).toBeInTheDocument();
  expect(screen.queryByText(/is being written/)).not.toBeInTheDocument();
});

it("does not call a briefing the first when its predecessor is gone", async () => {
  show(withPage({ briefing: { ...BRIEFING, changed_since: null } }));
  const changed = await region("What has changed");
  expect(changed).toHaveTextContent("There is no earlier briefing to compare this one with.");
  expect(changed).not.toHaveTextContent("first briefing");
});

it("does not say there are no earlier briefings when they could not be read", async () => {
  show(PAGE, failing({ [`${ROOT}/history`]: () => { throw new Error("down"); } }));
  const back = await region("Look back");
  expect(await within(back).findByText("This could not be loaded.")).toBeInTheDocument();
  expect(back).not.toHaveTextContent("There is no earlier briefing");
});

it("marks a figure stored after the day it was published", async () => {
  const late = { ...LOOK_BACK, items: LOOK_BACK.items.map((f, n) => (n === 0 ? { ...f, signal: { ...f.signal!, captured_late: true } } : f)) };
  show(PAGE, failing({ [`${ROOT}/developments`]: late }));
  expect(await within(await region("Look back")).findAllByText(/Stored here on a later day/)).toHaveLength(1);
});

it("asks only for dates that can be meant", async () => {
  const fetch = show();
  const back = await region("Look back");
  const user = userEvent.setup();
  await user.click(within(back).getByRole("radio", { name: "Choose dates" }));
  await user.type(within(back).getByLabelText("From"), "0002-10-01");
  await user.type(within(back).getByLabelText("to"), "2031-10-31");
  expect(back).toHaveTextContent("Choose a first and a last day, in order. They can be at most five years apart.");
  expect(asked(fetch, "GET").filter((u) => u.includes("start="))).toEqual([]);
});

it.each(["history", "abc", "0", "1e3"])("offers the way back from /briefing/%s without asking for it", async (id) => {
  const fetch = show(PAGE, { route: `/briefing/${id}` });
  expect(await screen.findByText(/This briefing does not exist/)).toBeInTheDocument();
  expect(asked(fetch, "GET").filter((u) => u.includes("/internal/"))).toEqual([]);
});

it("names an earlier briefing by its date, moves focus to the notice, and promises no retry", async () => {
  const old = { ...BRIEFING, id: 11, readings: { ...BRIEFING.readings, state: "failed", items: [], refused: {} } };
  show(PAGE, { route: "/briefing/11", extra: { [`${ROOT}/11`]: old } });
  expect((await screen.findByText(/An earlier briefing, exactly as written/)).closest("p")).toHaveFocus();
  expect(document.title).toMatch(/^Economic briefing of 11 Dec 2031/);
  expect(await region("Sources and method")).not.toHaveTextContent("tried again");
});

it("keeps the focus on the button while the check is asked for", async () => {
  show();
  const button = await screen.findByRole("button", { name: "Check for updates" });
  await userEvent.setup().click(button);
  await waitFor(() => expect(button).toHaveFocus());
  expect(button).not.toBeDisabled();
});

it("says that Stats NZ was not contacted when the server is offline", async () => {
  const off = { ...IDLE, mode: "off" };
  show(PAGE, { extra: { "/api/refresh": off, "/api/refresh/status": off } });
  await userEvent.setup().click(await screen.findByRole("button", { name: "Check for updates" }));
  expect(await screen.findByText(/Stats NZ was not contacted/)).toBeInTheDocument();
});

it("keeps the header in step when a check asked for on the page succeeds after a failed one", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const status = { ...IDLE, state: "completed", run_id: 1, finished_at: "2031-12-12T08:01:00+13:00", last_success_at: "2031-12-12T08:01:00+13:00", data_version: "a" };
  let up = false;
  resetRefreshForTests();
  mockApi({
    "/api/capabilities": { internal_drafts: true }, [ROOT]: PAGE, [`${ROOT}/history`]: EARLIER, [`${ROOT}/developments`]: LOOK_BACK, [`${ROOT}/refresh`]: PAGE.status,
    "/api/refresh": () => { if (!up) throw new Error("down"); return status; }, "/api/refresh/status": status,
  });
  renderWithProviders(<App />, { route: "/briefing" });
  const header = await screen.findByRole("button", { name: /data refresh/i });
  await waitFor(() => expect(header).toHaveAccessibleName(/Could not refresh/));
  up = true;
  await userEvent.setup().click(await screen.findByRole("button", { name: "Check for updates" }));
  await waitFor(() => expect(header).toHaveAccessibleName(/Data is up to date/));
});

it("names the page and moves focus on going from an earlier briefing to the latest", async () => {
  show(PAGE, { route: "/briefing/11", extra: { [`${ROOT}/11`]: { ...BRIEFING, id: 11 } } });
  await waitFor(() => expect(document.title).toMatch(/^Economic briefing of 11 Dec 2031/));
  await userEvent.setup().click(await screen.findByRole("link", { name: "Go to the latest" }));
  await region("What comes next");
  expect(document.title).toMatch(/^Economic briefing \|/);
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
});

it("asks for an earlier briefing again while a model is reading it, and then stops", async () => {
  let reads = 0;
  const readings = (state: ReadingState) => ({ ...BRIEFING, id: 11, readings: { ...BRIEFING.readings, state } });
  const fetch = show(PAGE, { route: "/briefing/11", extra: { [`${ROOT}/11`]: () => readings(++reads < 2 ? "running" : "shown") } });
  await waitFor(() => expect(asked(fetch, "GET").filter((u) => u === `${ROOT}/11`)).toHaveLength(2), { timeout: 4000 });
  await new Promise((r) => setTimeout(r, 2500));
  expect(reads).toBe(2);
}, 10_000);

it("says that Stats NZ was not contacted when the last check failed a moment ago", async () => {
  const failed = { ...IDLE, state: "failed", error_class: "network" };
  show(PAGE, { extra: { "/api/refresh": failed, "/api/refresh/status": failed } });
  await userEvent.setup().click(await screen.findByRole("button", { name: "Check for updates" }));
  expect(await screen.findByText(/A check failed a short while ago, so Stats NZ was not contacted again yet/)).toBeInTheDocument();
});

it("never takes a server that cannot be reached for one with internal analysis switched off", async () => {
  let up = true;
  const down = (body: unknown) => () => { if (!up) throw new Error("down"); return body; };
  mockApi({ "/api/capabilities": down({ internal_drafts: true }), [ROOT]: down(PAGE), [`${ROOT}/history`]: down(EARLIER), [`${ROOT}/developments`]: down(LOOK_BACK), [`${ROOT}/refresh`]: PAGE.status });
  const { client } = renderWithProviders(<EconomicBriefing />, { route: "/briefing" });
  await region("Executive summary");
  up = false;
  client.removeQueries({ queryKey: ["capabilities"] }); // as after five minutes
  await act(() => client.invalidateQueries({ queryKey: ["briefing", ""] }));
  expect(await screen.findByText(/could not be updated just now/)).toBeInTheDocument();
  expect(await region("Executive summary")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("radio", { name: "Week" }));
  expect(await within(await region("Look back")).findByRole("alert")).toHaveTextContent("This could not be loaded");
  expect(screen.queryByText(/There is no briefing here/)).not.toBeInTheDocument();
});

it("asks for the list of earlier briefings again when another one is shown, so a withdrawn title goes", async () => {
  let page: BriefingPage = PAGE, title: string | null = "WITHDRAWN HEADLINE";
  const extra = { [`${ROOT}/history`]: () => ({ items: [{ id: BRIEFING.id, as_of: BRIEFING.as_of, title }] }) };
  mockApi({ "/api/capabilities": { internal_drafts: true }, [ROOT]: () => page, [`${ROOT}/developments`]: LOOK_BACK, [`${ROOT}/refresh`]: PAGE.status, ...extra });
  const { client } = renderWithProviders(<EconomicBriefing />, { route: "/briefing" });
  await region("Executive summary");
  await screen.findByText(/There is no earlier briefing/);
  title = null;
  page = withPage({ newer_hidden: true, briefing: { ...BRIEFING, id: BRIEFING.id - 1 } });
  await act(() => client.invalidateQueries({ queryKey: ["briefing", ""] }));
  expect(await screen.findByText(/No longer shown: a source it used was withdrawn/)).toBeInTheDocument();
  expect(screen.queryByText("WITHDRAWN HEADLINE")).not.toBeInTheDocument();
});

it("says that stored figures were compared, never that Stats NZ was asked, when nothing changed", async () => {
  show(withPage({ status: { ...PAGE.status, outcome: "unchanged", confirmed_at: "2032-01-05T09:00:00+13:00" } }));
  expect(await screen.findByText(/Compared with the stored figures again .*5 Jan.* 2032.*: nothing it states has changed\./)).toBeInTheDocument();
  expect(screen.queryByText(/Checked again/)).not.toBeInTheDocument();
});
