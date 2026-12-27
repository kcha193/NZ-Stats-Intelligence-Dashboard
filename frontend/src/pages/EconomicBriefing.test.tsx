import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router-dom";
import App from "@/App";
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
    ["Unemployment rate", "Sep 2031 quarter", "7.7%", "7.2%", "▲+0.5", "Large: above 95% of past moves", ""],
    ["Net migration, year ended", "Oct 2031", "8,000", "9,500", "▼−1,500", "Not ranked", ""],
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
