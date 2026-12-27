import type { Briefing, BriefingFact, BriefingPage, BriefingSignal, Developments } from "@/api/briefing";

/** SYNTHETIC: every figure, date and institution below is made up. */
const signal = (over: Partial<BriefingSignal>): BriefingSignal => ({
  title: "Unemployment rate", note: "SYNTHETIC note.", unit: "percent", decimals: 1, step: 3, polarity: -1, period: "2031-09", value: 7.7,
  previous_period: "2031-06", previous: 7.2, revised_from: null, change: 0.5, relative_change: null, year_ago: 7.0, size: "large", size_percentile: 95.4,
  robust_z: 2.4, compared_with: 79, value_percentile: 97, run: 3, history: [["2031-03", 7.0], ["2031-06", 7.2], ["2031-09", 7.7]], captured_late: false, ...over,
});
const fact = (id: string, headline: string, text: string, over: Partial<BriefingFact> = {}): BriefingFact => ({
  id, domain: "labour", status: "observed", headline, text, direction: "up", notable: true, source_name: "Stats NZ", source_title: "SYNTHETIC release",
  published_on: "2031-11-05", path: "/labour-market", reference: "vintage 9", signal: null, ...over,
});

export const FACTS: BriefingFact[] = [
  fact("unemployment", "Unemployment rate rose to 7.7%", "The unemployment rate was 7.7% in the September 2031 quarter, up from 7.2% in the June 2031 quarter.", { signal: signal({}) }),
  fact("participation", "Participation unchanged at 71.0%", "The participation rate was 71.0% in the September 2031 quarter.", { notable: false, signal: signal({ title: "Labour force participation rate", size: "ordinary", size_percentile: 12 }) }),
  fact("net_migration", "Net migration gain of 8,000 in a year", "Net migration was a gain of 8,000 people in the year ended October 2031, down from 9,500 a year earlier.", {
    domain: "population", direction: "down", path: "/migration", published_on: "2031-12-10",
    signal: signal({ title: "Net migration, year ended", unit: "people", decimals: 0, step: 1, period: "2031-10", value: 8000, previous: 9500, change: -1500, size: "unranked", size_percentile: null, compared_with: 0, value_percentile: null }),
  }),
  fact("ocr_decision", "Official Cash Rate held at 6.00%", "The Example Central Bank held the cash rate at 6.00% on 3 December 2031.", { domain: "policy", status: "decision", direction: null, source_name: "Example Central Bank", published_on: "2031-12-03", path: "/ocr" }),
  fact("surprise", "Unemployment above forecast", "The result was 0.4 points above the forecast of 7.3%.", { domain: "forecasts", status: "comparison", path: "/forecasts", source_name: "Example Central Bank" }),
];

export const BRIEFING: Briefing = {
  id: 12, as_of: "2031-12-11T09:00:00+13:00", title: "Unemployment rate rose to 7.7%", snapshot_id: "ab".repeat(32), template_version: "briefing-2",
  leads: [
    { headline: "Unemployment rate rose to 7.7%", text: FACTS[0].text, why: "Jobs are most households' main income.", fact_id: "unemployment" },
    { headline: "Official Cash Rate held at 6.00%", text: FACTS[3].text, why: "The cash rate feeds into mortgage rates.", fact_id: "ocr_decision" },
    { headline: "Net migration gain of 8,000 in a year", text: FACTS[2].text, why: "Migration adds to the demand for housing.", fact_id: "net_migration" },
  ],
  changed_since: "2031-12-04T09:00:00+13:00",
  changes: [
    { kind: "new", fact_id: "net_migration", text: "Net migration gain of 8,000 in a year" },
    { kind: "revised", fact_id: "unemployment", text: "SYNTHETIC restatement of unemployment" },
  ],
  unchanged: 4,
  sections: [
    { key: "labour", title: "Labour market", statements: [
      { text: FACTS[0].text, level: "fact", fact_ids: ["unemployment"], references: [] },
      { text: FACTS[1].text, level: "fact", fact_ids: ["participation"], references: [] },
      { text: "SYNTHETIC analysis: the labour market weakened.", level: "analysis", fact_ids: ["unemployment"], references: [] },
    ] },
    { key: "forecasts", title: "Forecasts", statements: [{ text: FACTS[4].text, level: "fact", fact_ids: ["surprise"], references: [] }] },
  ],
  banking: [{ key: "credit", title: "Credit environment", statements: [
    { text: FACTS[0].text, level: "fact", fact_ids: ["unemployment"], references: [] },
    { text: "Arrears are more likely where unemployment is higher.", level: "mechanism", fact_ids: ["unemployment"], references: [{ title: "Example study (2030)", url: "https://example.org/study" }] },
    { text: "If unemployment keeps rising, more borrowers could miss repayments.", level: "implication", fact_ids: ["unemployment"], references: [] },
    { text: "Budgets could tighten even for households in work.", level: "speculative", fact_ids: ["unemployment"], references: [] },
  ] }],
  banking_notice: "Economic context only. SYNTHETIC notice.", facts: FACTS, gaps: ["Mortgage rates are not held."], left_out: 0,
  readings: {
    state: "shown", items: [{ text: "SYNTHETIC reading: a weaker labour market may weigh on spending.", fact_ids: ["unemployment"] }], model: "example-local-model",
    verifier_model: "example-local-model", created_at: "2031-12-11T09:02:00+13:00", seconds: 41, refused: { number_in_reading: 1 },
  },
};

export const PAGE: BriefingPage = {
  briefing: BRIEFING,
  status: { building: false, checked_at: "2031-12-12T08:00:00+13:00", outcome: "unchanged", confirmed_at: "2031-12-12T08:00:00+13:00" },
  upcoming: [
    { title: "Consumers price index: December 2031 quarter", published_at: "2032-01-20T10:45:00+13:00", state: "scheduled", followed: true },
    { title: "Building consents issued: November 2031", published_at: "2032-01-12T10:45:00+13:00", state: "moved", followed: false },
  ],
  missing: [], due: [], newer_hidden: false,
};

export const LOOK_BACK: Developments = { start: "2031-11-11", end: "2031-12-12", held_from: "2030-01-10T10:45:00+13:00", items: [FACTS[2], FACTS[3], FACTS[1]] };
export const EARLIER = { items: [{ id: 12, as_of: BRIEFING.as_of, title: BRIEFING.title }, { id: 11, as_of: "2031-12-04T09:00:00+13:00", title: "SYNTHETIC earlier title" }, { id: 10, as_of: "2031-11-04T09:00:00+13:00", title: null }] };
