import { useState } from "react";
import { useInflation, type Comparison, type Exploratory, type InflationPage, type MonthlyPrices, type OpenQuarter, type StoredForecast } from "@/api/inflation";
import type { Horizon } from "@/api/econometrics";
import { ChartCard } from "@/charts/ChartCard";
import { contributionsOption, forecastRangesOption, pastForecastsOption } from "@/charts/inflation";
import { useChartTheme } from "@/charts/theme";
import { DataTable, NUM, ROW_HEAD, Section, TEXT, Thin } from "@/components/intelligence/Section";
import { pValue } from "@/components/intelligence/words";
import { QueryBoundary } from "@/components/QueryBoundary";
import { Segmented } from "@/components/Segmented";
import { formatAklDate, formatNumber, monthLabel } from "@/lib/format";
import { EVENTS, LEFT_OUT, PRICE_HORIZONS, WITHHELD, chance } from "./inflationWords";
import { compared, pct, quarter, signed } from "./words";

const CARD = "h-full min-w-0 border-t-2 border-rule-strong pt-4 space-y-3";
const change = (v: number | null) => (v === null ? "–" : `${formatNumber(v, { signed: true, decimals: 1 })}%`);
const range = (f: StoredForecast, level: number) => f.ranges.find((r) => r.level === level);
const eighty = (f: StoredForecast) => range(f, 0.8);

function Monthly({ m }: { m: MonthlyPrices }) {
  const share = formatNumber(m.share, { decimals: 1 });
  return (
    <Section id="prices-title" title="Monthly prices" lead={`Stats NZ publishes some prices every month, ahead of the quarterly CPI. The ${m.groups.length} groups here are ${share}% of the basket, so this is not the CPI.`}>
      <p className="type-card max-w-[56ch] font-normal leading-snug">
        {m.together_monthly === null
          ? "The groups are not added together: one is missing, or the basket has been reweighted since this project's weights were set."
          : `Together these prices ${m.together_monthly < 0 ? "fell" : "rose"} ${pct(Math.abs(m.together_monthly))} in ${monthLabel(m.month)}${m.together_annual === null ? "" : ` and are ${pct(Math.abs(m.together_annual))} ${m.together_annual < 0 ? "lower" : "higher"} than a year earlier`}.`}
      </p>
      <DataTable label="Monthly prices by group" caption={`Change in monthly prices by group, ${monthLabel(m.month)}`} wide="40rem"
        columns={[{ label: "Group" }, { label: "Share of the basket", numeric: true }, { label: "On the month", numeric: true }, { label: "On the year", numeric: true }, { label: "Adds to the month, points", numeric: true }]}>
        {m.groups.map((g) => (
          <tr key={g.slug} className="border-b">
            <th scope="row" className={ROW_HEAD}>{g.name}{g.month !== m.month && <span className="block text-xs text-muted-foreground">Last figure {monthLabel(g.month)}</span>}</th>
            <td className={NUM}>{pct(g.share, 2)}</td><td className={NUM}>{change(g.monthly)}</td><td className={NUM}>{change(g.annual)}</td><td className={NUM}>{g.points === null ? "–" : signed(g.points)}</td>
          </tr>
        ))}
      </DataTable>
      <p className="type-note">Stats NZ, Selected price indexes, published {formatAklDate(m.published_at)}. Not adjusted for the season. The sum is this project's own calculation with the official weights.{m.missing.length > 0 && ` Not held: ${m.missing.join(", ")}.`}</p>
    </Section>
  );
}

function Figure({ f, name }: { f: StoredForecast; name: string }) {
  const r = eighty(f);
  return (
    <article aria-label={name} className={CARD}>
      <h3 className="type-card">{name}</h3>
      <p className="type-figure text-5xl">{pct(f.value)}</p>
      {f.annual !== null && <p className="text-sm">Annual inflation would be {pct(f.annual)}.</p>}
      <p className="text-sm">
        {r ? <><span className="font-medium tabular-nums">{pct(r.low)} to {pct(r.high)}</span><span className="block text-muted-foreground">The 80% range. Ranges made this way held about as often as they should on past quarters.</span></>
          : <span className="text-muted-foreground">No range is given: {f.reason ? "this forecast read other figures than the tests did." : "too few past errors, or past ranges did not hold as often as they should."}</span>}
      </p>
      <p className="text-sm text-muted-foreground">{f.title}. Judged on {f.judged} {f.judged === 1 ? "quarter" : "quarters"} forecast in advance.</p>
    </article>
  );
}

function Open({ q, made }: { q: OpenQuarter; made: string }) {
  const theme = useChartTheme();
  const shown = q.forecasts.find((f) => f.shown), prices = q.forecasts.find((f) => f.model === "components");
  const drawn = [...q.forecasts].sort((a, b) => Number(b.shown) - Number(a.shown) || Number(a.benchmark) - Number(b.benchmark) || a.title.localeCompare(b.title));
  const outside = q.forecasts.filter((f) => f.reason);
  const parts = q.parts && [...q.parts.parts.map((p) => ({ name: p.name, points: p.points, share: p.share, change: p.change, known: p.known_months as number | null })),
    { name: "Rest of the basket", points: q.parts.rest_points, share: q.parts.rest_share, change: q.parts.rest_change, known: null }].sort((a, b) => b.points - a.points);
  return (
    <Section id={`open-${q.quarter}`} title={`Consumer prices, ${quarter(q.quarter)}`}
      lead={`Forecasts of the change over the quarter, made ${PRICE_HORIZONS[q.horizon].long}.${q.due ? ` The result is due ${formatAklDate(q.due)}.` : ""}`}>
      <div className="grid gap-x-10 gap-y-10 md:grid-cols-2">
        {shown && <Figure f={shown} name={shown.benchmark ? "This page's figure: the simple rule" : `This page's figure: ${shown.title}`} />}
        {prices && prices !== shown && <Figure f={prices} name="What monthly prices suggest: an experiment" />}
      </div>
      {shown && prices && prices !== shown && (
        <p className="max-w-[70ch] text-sm">
          Monthly prices point to a figure {compared(prices.value - shown.value)}. On past quarters they were the better guide, but those quarters were already known when the method was built. {shown.benchmark ? "The simple rule" : shown.title} stays until forecasts made in advance show the same.
        </p>
      )}
      <ChartCard title="What each model says" question="How far apart are they?" unit="percent on the quarter before" height={Math.max(220, 36 * drawn.length)}
        source={{ label: "Own calculation from Stats NZ figures", calculated: made }} option={forecastRangesOption(drawn, theme)}
        caveat="Thick line: 50% range. Thin line: 80% range. A model without lines has not earned a range."
        ariaLabel={`Forecasts of ${drawn.length} models for the ${quarter(q.quarter)}, from ${pct(q.lowest)} to ${pct(q.highest)}`} csvFilename={`cpi-forecasts-${q.quarter}.csv`}
        csvRows={drawn.map((f) => ({ model: f.title, forecast: Number(f.value.toFixed(3)), annual: f.annual === null ? null : Number(f.annual.toFixed(3)), low_80: eighty(f)?.low.toFixed(2) ?? null, high_80: eighty(f)?.high.toFixed(2) ?? null, low_95: range(f, 0.95)?.low.toFixed(2) ?? null, high_95: range(f, 0.95)?.high.toFixed(2) ?? null }))}
        tableColumns={[{ key: "model", label: "Model" }, { key: "forecast", label: "Forecast", numeric: true }, { key: "annual", label: "Annual inflation", numeric: true }, { key: "low_80", label: "80% from", numeric: true }, { key: "high_80", label: "80% to", numeric: true }, { key: "low_95", label: "95% from", numeric: true }, { key: "high_95", label: "95% to", numeric: true }]} />
      {outside.length > 0 && <Thin>{outside.length} of these forecasts will not be judged: {outside.some((f) => f.reason === "already_published") ? "the result was already out when they were made." : "they read other figures than the tests did."}</Thin>}
      {parts && q.parts && (
        <>
          <ChartCard title="How the price estimate adds up" question="Which prices move it?" unit="percentage points" height={Math.max(220, 34 * parts.length)}
            source={{ label: "Own calculation from Stats NZ figures", calculated: made }} option={contributionsOption(parts, theme)}
            caveat={`Prices measured every month are ${formatNumber(100 - q.parts.rest_share, { decimals: 0 })}% of the basket. The rest is an estimate from its own past, not a measurement.`}
            ariaLabel={`Points added to the change over the quarter by ${parts.length} groups; the largest is ${parts[0].name} at ${signed(parts[0].points)}`} csvFilename={`cpi-parts-${q.quarter}.csv`}
            csvRows={parts.map((p) => ({ group: p.name, share: Number(p.share.toFixed(2)), change: Number(p.change.toFixed(2)), points: Number(p.points.toFixed(3)), months: p.known }))}
            tableColumns={[{ key: "group", label: "Group" }, { key: "share", label: "Share, %", numeric: true }, { key: "change", label: "Change, %", numeric: true }, { key: "points", label: "Points", numeric: true }, { key: "months", label: "Months already published", numeric: true }]} />
          {Object.keys(q.parts.left_out).length > 0 && (
            <p className="type-note">Counted in the rest: {Object.entries(q.parts.left_out).map(([name, why]) => `${name} (${LEFT_OUT[why] ?? "not usable yet"})`).join(", ")}.</p>
          )}
        </>
      )}
      <Moves q={q} />
    </Section>
  );
}

function Moves({ q }: { q: OpenQuarter }) {
  const moved = q.paths.filter((p) => p.steps.length > 1);
  if (moved.length === 0) return <Thin>Only one set of forecasts of this quarter is stored, so there is no change to show yet.</Thin>;
  const width = (s: { low: number | null; high: number | null }) => (s.low === null || s.high === null ? "–" : formatNumber(s.high - s.low, { decimals: 1 }));
  return (
    <DataTable label="How the forecasts moved" caption={`Forecasts of the ${quarter(q.quarter)} in the order they were stored`} wide="36rem"
      columns={[{ label: "Model" }, { label: "Stored" }, { label: "Prices held" }, { label: "Forecast", numeric: true }, { label: "Width of the 80% range, points", numeric: true }]}>
      {moved.flatMap((p) => p.steps.map((s) => (
        <tr key={`${p.model}${s.created_at}`} className="border-b">
          <th scope="row" className={ROW_HEAD}>{p.title}</th><td className={TEXT}>{formatAklDate(s.created_at)}</td><td className={TEXT}>{PRICE_HORIZONS[s.horizon].short}</td><td className={NUM}>{pct(s.value)}</td><td className={NUM}>{width(s)}</td>
        </tr>
      )))}
    </DataTable>
  );
}

function Chances({ page }: { page: InflationPage }) {
  if (page.events.length === 0) return null;
  return (
    <Section id="chances-title" title="Chances of events" lead="Each is about one quarter and comes from one model's past errors. A chance is given only where such chances did clearly better than how often the event happened before.">
      <DataTable label="Chance of each event" caption="Probability of each event, with the model and the evidence" wide="44rem"
        columns={[{ label: "Event" }, { label: "Chance", numeric: true }, { label: "From" }, { label: "Tested on", numeric: true }]}>
        {page.events.map((e) => (
          <tr key={`${e.event}${e.quarter}`} className="border-b align-top">
            <th scope="row" className={ROW_HEAD}>{EVENTS[e.event]}<span className="block text-xs text-muted-foreground">{quarter(e.quarter)}</span></th>
            <td className={NUM}>{e.probability === null ? "Not given" : <span className="font-medium">{chance(e.probability)}</span>}</td>
            <td className={TEXT}>{e.title}{e.withheld && <span className="block text-xs text-muted-foreground">{WITHHELD[e.withheld] ?? "Not supported by the tests."}</span>}</td>
            <td className={NUM}>{e.n} quarters, {e.events} with the event</td>
          </tr>
        ))}
      </DataTable>
      <p className="type-note">One quarter of falling output is not a recession, and no chance of one is given. No chance is given of any Reserve Bank decision.</p>
    </Section>
  );
}

const SAMPLES = [["all", "All quarters"], ["calm", "Outside 2020 and 2021"], ["recent", "Since March 2022"]] as const;

function Past({ x, made }: { x: Exploratory; made: string }) {
  const theme = useChartTheme();
  const horizons = (["h0", "h1", "h2", "h3"] as Horizon[]).filter((h) => x.points[h]?.length);
  const [wanted, setHorizon] = useState<Horizon>("h2");
  const horizon = horizons.includes(wanted) ? wanted : horizons[0];
  if (!horizon) return null;
  const points = x.points[horizon]!;
  const of = (sample: Comparison["sample"]) => new Map(x.rows.filter((r) => r.horizon === horizon && r.sample === sample).map((r) => [r.model, r]));
  const by = { all: of("all"), calm: of("calm"), recent: of("recent") };
  const models = [...by.all.values()].filter((r) => r.model !== x.references[horizon]).sort((a, b) => a.rmse_ratio - b.rmse_ratio);
  const rule = by.all.get(x.references[horizon])?.title ?? "the simple rule";
  const names = { components: by.all.get("components")?.title ?? "Sum of components", mean4: by.all.get("mean4")?.title ?? "Mean of the last four quarters" };
  const two = (v: number | undefined) => (v === undefined ? "–" : formatNumber(v, { decimals: 2 }));
  const tests = x.primary.filter((p) => p.horizon === horizon);
  return (
    <Section id="past-title" title="On past quarters" lead="Exploratory: every one of these quarters had been seen before the models were chosen, so this shows promise, not proof. Each forecast used only figures released by its day, in their latest form.">
      <div><Segmented<Horizon> label="How much was known" value={horizon} onChange={setHorizon} options={horizons.map((h) => ({ value: h, label: PRICE_HORIZONS[h].short }))} /></div>
      <ChartCard title="Consumer prices: forecast against result" question={`How close was each, ${PRICE_HORIZONS[horizon].long}?`} unit="percent on the quarter before" height={320}
        source={{ label: "Stats NZ, own calculation", calculated: made }} option={pastForecastsOption(points, names, theme)}
        ariaLabel={`${names.components} and ${names.mean4} against the published result, ${monthLabel(points[0].quarter)} to ${monthLabel(points.at(-1)!.quarter)}`} csvFilename={`cpi-past-${horizon}.csv`}
        csvRows={points.map((p) => ({ period: p.quarter, published: Number(p.actual.toFixed(3)), components: p.components === null ? null : Number(p.components.toFixed(3)), mean4: p.mean4 === null ? null : Number(p.mean4.toFixed(3)) }))}
        tableColumns={[{ key: "period", label: "Quarter" }, { key: "published", label: "Published", numeric: true }, { key: "components", label: names.components, numeric: true }, { key: "mean4", label: names.mean4, numeric: true }]} />
      <DataTable label="Errors on past quarters" caption={`Typical error of each model relative to ${rule}. Below 1.00 is smaller.`} wide="52rem"
        columns={[{ label: `Error relative to: ${rule}` }, ...SAMPLES.map(([, label]) => ({ label, numeric: true })), { label: "Without the most unusual quarter", numeric: true }, { label: "Quarters closer than the rule", numeric: true }]}>
        {models.map((r) => (
          <tr key={r.model} className="border-b">
            <th scope="row" className={ROW_HEAD}>{r.title}</th>
            {SAMPLES.map(([s]) => <td key={s} className={NUM}>{two(by[s].get(r.model)?.rmse_ratio)}</td>)}
            <td className={NUM}>{two(r.ratio_without_worst)}</td><td className={NUM}>{r.wins} of {r.n}</td>
          </tr>
        ))}
      </DataTable>
      {tests.length > 0 && (
        <ul className="max-w-[75ch] space-y-1 text-sm text-muted-foreground">
          {tests.map((t) => (
            <li key={`${t.model}${t.reference}`}>
              {by.all.get(t.model)?.title ?? t.model} against {by.all.get(t.reference)?.title ?? t.reference}: error {two(t.rmse_ratio ?? undefined)} of the other's on {t.n} quarters, {t.p_value === null ? "too few quarters for a test" : `adjusted p ${pValue(t.p_value)}`}.
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function Timetable() {
  return (
    <Section id="monthly-cpi-title" title="A monthly CPI from 2027" lead="Stats NZ is moving the CPI to every month. Dates as announced by December 2026. This page never fills in a monthly CPI that was not published.">
      <ul className="max-w-[70ch] list-disc space-y-2 pl-5 text-sm">
        <li>28 May and 29 June 2027: first monthly reports, for April and May. Stats NZ does not count these as official statistics.</li>
        <li>29 July 2027: the first official monthly CPI, for June, on the same day as the June quarter.</li>
        <li>The quarterly CPI continues, and stays the figure these forecasts are judged against.</li>
      </ul>
    </Section>
  );
}

function Body({ page }: { page: InflationPage }) {
  const { state } = page;
  return (
    <div className="space-y-16">
      {page.status.outcome === "failed" && <p role="status" className="max-w-[70ch] border-l-2 border-destructive pl-3 text-sm">The last check failed, so these forecasts may be behind the figures.</p>}
      {state && state.weights_changed.length > 0 && <Thin>Stats NZ has changed the weight of {state.weights_changed.join(", ")}. Models that need the weights give no forecast until the new ones are entered here.</Thin>}
      {page.monthly ? <Monthly m={page.monthly} /> : <Thin>No monthly prices are held yet. They arrive with the next check for new releases.</Thin>}
      {state && page.quarters.map((q) => <Open key={q.quarter} q={q} made={state.created_at} />)}
      {!state && <Thin>No forecasts are stored yet. They are made after the nowcasts, without any step for you.</Thin>}
      <Chances page={page} />
      {state && page.exploratory && <Past x={page.exploratory} made={state.created_at} />}
      <Timetable />
      {state && <p className="type-note break-all">Archive {state.id}, {state.design_version}, {state.code_version}, figures up to {formatAklDate(state.cutoff)}, {state.fingerprint}.</p>}
    </div>
  );
}

export function InflationView() {
  const query = useInflation();
  return <QueryBoundary query={query} keepLoaded>{(page) => (page === null ? <Thin>The inflation view exists only on a local server with internal analysis switched on.</Thin> : <Body page={page} />)}</QueryBoundary>;
}
