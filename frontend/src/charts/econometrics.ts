import type { EChartsCoreOption } from "echarts/core";
import type { Backtest, GrowthPoint, ModelRow } from "@/api/econometrics";
import { escapeHtml, formatNumber, monthLabel } from "@/lib/format";
import { quarterAxis } from "./cpi";
import type { ChartTheme } from "./theme";

type Hover = { dataIndex: number }[] | { dataIndex: number };
type Line = { name: string; values: (number | null)[]; color: string; dash?: "dashed" | "solid"; width?: number };
const at = (p: Hover) => (Array.isArray(p) ? p[0] : p).dataIndex;

/** No `aria` option: the library would replace the label the page writes with a list of raw points. The card has a table. */
export function lines(periods: string[], drawn: Line[], show: (v: number) => string, theme: ChartTheme, over: { axis?: object; mark?: object } = {}): EChartsCoreOption {
  return {
    animation: false, textStyle: { color: theme.text },
    ...(drawn.length > 1 && { legend: { top: 0, left: 0, itemWidth: 28, textStyle: { color: theme.text } } }),
    grid: { left: 8, right: 24, top: drawn.length > 2 ? 72 : drawn.length > 1 ? 56 : 16, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      formatter: (p: Hover) => [monthLabel(periods[at(p)]), ...drawn.filter((l) => l.values[at(p)] !== null)
        .map((l) => `${escapeHtml(l.name)}: <b>${show(l.values[at(p)]!)}</b>`)].join("<br/>"),
    },
    xAxis: { type: "category", data: periods, axisLine: { onZero: false, lineStyle: { color: theme.muted } }, axisLabel: { color: theme.muted, hideOverlap: true, formatter: (p: string) => monthLabel(p) } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: theme.grid } }, axisLabel: { color: theme.muted, formatter: show }, ...over.axis },
    series: drawn.map((l, i) => ({
      name: l.name, type: "line", data: l.values, showSymbol: false, symbol: "circle", symbolSize: 8, connectNulls: false,
      lineStyle: { width: l.width ?? 2, type: l.dash ?? "solid", color: l.color }, itemStyle: { color: l.color }, ...(i === 0 && over.mark),
    })),
  };
}

/** The common factor of card spending, in its own standard deviations. Zero is the usual growth, not no growth. */
export function momentumOption(points: { month: string; value: number }[], theme: ChartTheme): EChartsCoreOption {
  const mark = { markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: theme.muted, type: "solid", width: 1 }, data: [{ yAxis: 0 }] } };
  return lines(points.map((p) => p.month), [{ name: "Card spending factor", values: points.map((p) => p.value), color: theme.series[0] }],
    (v) => formatNumber(v, { decimals: 1 }), theme, { mark });
}

/** The probability of the slower state: solid for what could be said at the time, dashed for hindsight. */
export function regimeOption(points: GrowthPoint[], theme: ChartTheme): EChartsCoreOption {
  const whole = (v: number | null) => (v === null ? null : Math.round(v * 100));
  return lines(points.map((p) => p.quarter), [
    { name: "Said at the time", values: points.map((p) => whole(p.filtered)), color: theme.series[0] },
    { name: "With hindsight", values: points.map((p) => whole(p.smoothed)), color: theme.muted, dash: "dashed", width: 1.5 },
  ], (v) => `${v}%`, theme, { axis: { min: 0, max: 100 } });
}

/** Forecasts of past quarters beside what was published. Shaded: the quarters no choice was made on. */
export function backtestOption(b: Backtest, models: Pick<ModelRow, "model" | "title">[], theme: ChartTheme): EChartsCoreOption {
  const by = new Map(b.points.map((p) => [p.quarter, p]));
  const quarters = quarterAxis(b.points.map((p) => p.quarter));
  const from = quarters.find((q) => q >= b.holdout_from);
  const mark = from ? { markArea: { silent: true, itemStyle: { color: theme.provisionalBand }, data: [[{ xAxis: from }, { xAxis: quarters.at(-1)! }]] } } : {};
  return lines(quarters, [
    { name: "Published result", values: quarters.map((q) => by.get(q)?.actual ?? null), color: theme.text },
    ...models.map((m, i) => ({
      name: m.title, values: quarters.map((q) => by.get(q)?.values[m.model] ?? null), color: i === 0 ? theme.series[0] : theme.muted,
      dash: i === 0 ? "solid" as const : "dashed" as const,
    })),
  ], (v) => `${formatNumber(v, { decimals: 1 })}%`, theme, { mark });
}
