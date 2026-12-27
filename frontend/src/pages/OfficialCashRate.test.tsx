import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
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
