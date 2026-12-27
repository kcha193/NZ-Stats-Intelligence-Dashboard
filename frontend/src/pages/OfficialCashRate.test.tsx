import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { OfficialCashRate as Ocr } from "@/api/types";
import { decisionsSince, ocrOption } from "@/charts/ocr";
import { TEST_THEME } from "@/charts/theme";
import { mockApi, renderWithProviders } from "@/test/mockApi";
import OfficialCashRate from "./OfficialCashRate";

vi.mock("@/charts/EChart", () => ({ EChart: ({ ariaLabel }: { ariaLabel: string }) => <div role="img" aria-label={ariaLabel} /> }));

/** SYNTHETIC rates. */
const d = (announced_on: string, effective_on: string | null, rate: number, change_bp: number | null) => ({ announced_on, effective_on, rate, change_bp });
const DATA: Ocr = {
  rate: 9.25, announced_on: "2026-10-07", effective_on: "2026-10-08", pending: null,
  decisions: [d("2001-01-24", null, 8, null), d("2020-02-12", "2020-02-13", 9, 100), d("2026-10-07", "2026-10-08", 9.25, 25), d("2026-11-18", null, 9.25, 0)],
  quarters: [], series_id: "INM.DP1.N", rates_through: "2026-12-01", checked_at: "2026-12-02T09:00:00+13:00", stale: false, corrected: 0,
  source: "Reserve Bank of New Zealand", decisions_url: "https://www.rbnz.govt.nz/a", rates_url: "https://www.rbnz.govt.nz/b",
};

it("shows the rate in force, the latest decision and when the last change took effect", async () => {
  mockApi({ "/api/ocr": DATA });
  renderWithProviders(<OfficialCashRate />);
  expect(await screen.findByText("Rate in force")).toBeInTheDocument();
  expect(screen.getAllByText("9.25%").length).toBeGreaterThan(0);
  expect(screen.getAllByText("No change").length).toBeGreaterThan(0);
  expect(screen.getAllByText("8 Oct 2026").length).toBeGreaterThan(0);
  const table = screen.getByRole("region", { name: "Decisions table" });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent("18 Nov 2026");
  expect(screen.queryByText(/Not confirmed since/)).not.toBeInTheDocument();
});

it("says when the rate is unconfirmed, and when a decision is not in force yet", async () => {
  const pending = d("2026-12-02", null, 9.5, 25);
  mockApi({ "/api/ocr": { ...DATA, stale: true, pending, decisions: [...DATA.decisions, pending] } });
  renderWithProviders(<OfficialCashRate />);
  expect(await screen.findByText(/Not confirmed since/)).toBeInTheDocument();
  expect(screen.getByText(/It is not yet in force/)).toBeInTheDocument();
  expect(screen.getAllByText("9.25%").length).toBeGreaterThan(0);
});

it("a shorter history starts at the rate already in force", async () => {
  expect(decisionsSince(DATA, 5).map((x) => x.rate)).toEqual([9, 9.25, 9.25]);
  expect(decisionsSince(DATA, null)).toHaveLength(4);
  const o = ocrOption(DATA, 5, TEST_THEME) as { series: { step: string; data: [string, number][] }[] };
  expect(o.series).toHaveLength(1);
  expect(o.series[0].step).toBe("end");
  expect(o.series[0].data.at(-1)).toEqual(["2026-12-01", 9.25]);
  mockApi({ "/api/ocr": DATA });
  renderWithProviders(<OfficialCashRate />);
  await userEvent.setup().click(await screen.findByRole("radio", { name: "Since 1999" }));
  expect(screen.getByRole("img", { name: "Official Cash Rate history" })).toBeInTheDocument();
});

// PR #73 review: a decision announced but not yet in force is no part of the rate's history.
describe("a pending decision", () => {
  /** What the browser holds: `pending` and its entry in `decisions` are separate objects after JSON parsing. */
  const parsed = (over: Partial<Ocr>): Ocr => JSON.parse(JSON.stringify({ ...DATA, ...over }));
  const withPending = (rate: number, change_bp: number) => {
    const pending = d("2026-12-02", null, rate, change_bp);
    return parsed({ pending, decisions: [...DATA.decisions, pending] });
  };
  const drawn = (data: Ocr, years: number | null) =>
    (ocrOption(data, years, TEST_THEME) as { series: { data: [string, number][] }[] }).series[0].data;
  const END: [string, number] = ["2026-12-01", 9.25];
  const RECENT: [string, number][] = [["2020-02-13", 9], ["2026-10-08", 9.25], ["2026-11-18", 9.25], END];
  const ALL: [string, number][] = [["2001-01-24", 8], ...RECENT];

  it.each([["rise", 9.5, 25], ["cut", 9, -25]])("a %s is not drawn in any range", (_, rate, bp) => {
    const data = withPending(rate, bp);
    expect(data.pending).not.toBe(data.decisions.at(-1));
    expect(drawn(data, 5)).toEqual(RECENT);
    expect(drawn(data, 10)).toEqual(ALL); // the one decision before 2016 is the rate the range starts at
    expect(drawn(data, null)).toEqual(ALL);
  });

  it("a range holding only the pending decision starts at the rate in force", () => {
    const pending = d("2026-12-02", null, 9.5, 25);
    const data = parsed({ rate: 9, pending, decisions: [...DATA.decisions.slice(0, 2), pending] });
    expect(drawn(data, 5)).toEqual([["2020-02-13", 9], ["2026-12-01", 9]]);
  });

  it("without one, every decision is drawn, dated by announcement where no effective date is held", () => {
    expect(drawn(parsed({}), null)).toEqual(ALL);
    expect(drawn(parsed({}), 5)).toEqual(RECENT);
  });

  it("once in force it is drawn from its effective date", () => {
    const now = d("2026-12-02", "2026-12-03", 9.5, 25);
    const data = parsed({ rate: 9.5, rates_through: "2026-12-04", decisions: [...DATA.decisions, now] });
    expect(drawn(data, 5).slice(-2)).toEqual([["2026-12-03", 9.5], ["2026-12-04", 9.5]]);
  });

  it("leaves the response untouched", () => {
    const data = withPending(9.5, 25);
    const before = JSON.stringify(data);
    drawn(data, 5);
    drawn(data, null);
    expect(JSON.stringify(data)).toBe(before);
  });

  it("is announced and listed, but is not the last change to take effect", async () => {
    mockApi({ "/api/ocr": withPending(9.5, 25) });
    renderWithProviders(<OfficialCashRate />);
    const fact = async (label: string) => (await screen.findByText(label)).parentElement!;
    expect(await fact("Last change took effect")).toHaveTextContent("8 Oct 2026");
    expect(await fact("Last change took effect")).not.toHaveTextContent("2 Dec 2026");
    expect(await fact("Rate in force")).toHaveTextContent("9.25%");
    expect(await fact("Latest decision")).toHaveTextContent("Announced 2 Dec 2026, not yet in force");
    expect(screen.getByText(/It is not yet in force/)).toHaveTextContent("Announced on 2 Dec 2026: 9.50%");
    const rows = within(screen.getByRole("region", { name: "Decisions table" })).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("2 Dec 2026Not yet in force9.50%");
    expect(rows.slice(2).map((r) => r.textContent).join()).not.toContain("Not yet in force");
  });

  it("is left out of the downloaded history", async () => {
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const saved: Blob[] = [];
    URL.createObjectURL = vi.fn((b: Blob) => { saved.push(b); return "blob:x"; }) as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    mockApi({ "/api/ocr": withPending(9.5, 25) });
    renderWithProviders(<OfficialCashRate />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Since 1999" }));
    await user.click(screen.getByRole("button", { name: /download data/i }));
    const csv = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(saved[0]);
    });
    expect(csv.trim().split("\n").slice(1).map((line) => line.split(",")[0])).toEqual(DATA.decisions.map((x) => x.announced_on));
    expect(csv).not.toContain("9.5,");
  });
});
