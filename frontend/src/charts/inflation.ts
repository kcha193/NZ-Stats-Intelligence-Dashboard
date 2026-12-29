import type { EChartsCoreOption } from "echarts/core";
import type { PastPoint, StoredForecast } from "@/api/inflation";
import { escapeHtml, formatNumber } from "@/lib/format";
import { quarterAxis } from "./cpi";
import { lines } from "./econometrics";
import type { ChartTheme } from "./theme";

const show = (v: number) => `${formatNumber(v, { decimals: 1 })}%`;
const rows = (names: string[], theme: ChartTheme) => ({
  type: "category" as const, data: names, inverse: true, axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: theme.text, width: 130, overflow: "break" as const },
});

/** One row for each model: a dot for the forecast, a thick line for the 50% range and a thin one for the 80% range where they were earned. */
export function forecastRangesOption(forecasts: StoredForecast[], theme: ChartTheme): EChartsCoreOption {
  const span = (level: number, width: number) => forecasts.flatMap((f, i) => {
    const r = f.ranges.find((x) => x.level === level);
    return r ? [[{ coord: [r.low, i], lineStyle: { width, color: f.shown ? theme.series[0] : theme.muted, type: "solid" } }, { coord: [r.high, i] }]] : [];
  });
  const all = forecasts.flatMap((f) => [f.value, ...f.ranges.filter((r) => r.level <= 0.8).flatMap((r) => [r.low, r.high])]);
  const step = 0.5;
  return {
    animation: false, textStyle: { color: theme.text },
    grid: { left: 8, right: 24, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "item",
      formatter: (p: { dataIndex: number }) => {
        const f = forecasts[p.dataIndex];
        return [escapeHtml(f.title), `Forecast: <b>${show(f.value)}</b>`, ...f.ranges.map((r) => `${Math.round(r.level * 100)}% range: ${show(r.low)} to ${show(r.high)}`)].join("<br/>");
      },
    },
    xAxis: { type: "value", min: Math.min(0, Math.floor(Math.min(...all) / step) * step), max: Math.ceil(Math.max(...all) / step) * step,
      splitLine: { lineStyle: { color: theme.grid } }, axisLabel: { color: theme.muted, hideOverlap: true, formatter: show } },
    yAxis: rows(forecasts.map((f) => f.title), theme),
    series: [{
      type: "scatter", symbolSize: 12, data: forecasts.map((f, i) => ({ value: [f.value, i], itemStyle: { color: f.shown ? theme.series[0] : theme.muted, borderColor: theme.surface, borderWidth: 2 } })),
      markLine: { silent: true, symbol: "none", label: { show: false }, data: [...span(0.8, 2), ...span(0.5, 6)] },
    }],
  };
}

/** What each price group adds to the change over the quarter, in percentage points. */
export function contributionsOption(parts: { name: string; points: number }[], theme: ChartTheme): EChartsCoreOption {
  const points = (v: number) => formatNumber(v, { signed: true, decimals: 2 });
  return {
    animation: false, textStyle: { color: theme.text },
    grid: { left: 8, right: 48, top: 8, bottom: 8, containLabel: true },
    tooltip: { trigger: "item", formatter: (p: { dataIndex: number }) => `${escapeHtml(parts[p.dataIndex].name)}: <b>${points(parts[p.dataIndex].points)}</b> points` },
    xAxis: { type: "value", splitLine: { lineStyle: { color: theme.grid } }, axisLabel: { color: theme.muted, hideOverlap: true, formatter: (v: number) => formatNumber(v, { decimals: 1 }) } },
    yAxis: rows(parts.map((p) => p.name), theme),
    series: [{
      type: "bar", barMaxWidth: 18, itemStyle: { color: theme.series[0], borderRadius: 2 },
      label: { show: true, position: "right", color: theme.text, formatter: (p: { dataIndex: number }) => points(parts[p.dataIndex].points) },
      data: parts.map((p) => p.points),
    }],
  };
}

/** Past quarters: the published change, the sum of components and the simple rule. */
export function pastForecastsOption(points: PastPoint[], names: { components: string; mean4: string }, theme: ChartTheme): EChartsCoreOption {
  const by = new Map(points.map((p) => [p.quarter, p]));
  const quarters = quarterAxis(points.map((p) => p.quarter));
  return lines(quarters, [
    { name: "Published result", values: quarters.map((q) => by.get(q)?.actual ?? null), color: theme.text },
    { name: names.components, values: quarters.map((q) => by.get(q)?.components ?? null), color: theme.series[0] },
    { name: names.mean4, values: quarters.map((q) => by.get(q)?.mean4 ?? null), color: theme.muted, dash: "dashed" },
  ], show, theme);
}
