import type { EChartsCoreOption } from "echarts/core";
import type { RevisionTable, Scored, Surprise } from "@/api/intelligence";
import { escapeHtml, formatNumber, monthLabel } from "@/lib/format";
import { quarterAxis } from "./cpi";
import type { ChartTheme } from "./theme";

const points = (v: number, decimals: number) => `${formatNumber(v, { signed: true, decimals })} points`;
const rate = (v: number, decimals: number) => `${formatNumber(v, { decimals })}%`;
const base = (theme: ChartTheme) => ({ aria: { enabled: true }, animation: false, textStyle: { color: theme.text } });
const valueAxis = (theme: ChartTheme, decimals: number, suffix: string) => ({
  type: "value", splitLine: { lineStyle: { color: theme.grid } },
  axisLabel: { color: theme.muted, formatter: (v: number) => `${formatNumber(v, { decimals })}${suffix}` },
});

/** One institution's projection as published on two days. The older is dashed and quieter; nothing is averaged. */
export function vintageOption(t: RevisionTable, from: string | null, to: string, decimals: number, theme: ChartTheme): EChartsCoreOption {
  const periods = quarterAxis(t.targets);
  const line = (day: string) => {
    const by = new Map(t.targets.map((q, i) => [q, t.values[t.vintages.indexOf(day)][i]]));
    return periods.map((p) => by.get(p) ?? null);
  };
  const lines = [
    ...(from ? [{ name: `Published ${day(from)}`, values: line(from), color: theme.muted, dash: "dashed", hollow: true }] : []),
    { name: `Published ${day(to)}`, values: line(to), color: theme.series[0], dash: "solid", hollow: false },
  ];
  return {
    ...base(theme),
    legend: { top: 0, left: 0, textStyle: { color: theme.text } },
    grid: { left: 8, right: 24, top: 40, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      formatter: (params: { dataIndex: number }[] | { dataIndex: number }) => {
        const i = (Array.isArray(params) ? params[0] : params).dataIndex;
        const held = lines.filter((l) => l.values[i] !== null);
        const [a, b] = held.map((l) => l.values[i]!);
        return [`${monthLabel(periods[i])} quarter`, ...held.map((l) => `${escapeHtml(l.name)}: <b>${rate(l.values[i]!, decimals)}</b>`),
          ...(held.length === 2 ? [`Change: <b>${points(b - a, decimals)}</b>`] : [])].join("<br/>");
      },
    },
    xAxis: {
      type: "category", data: periods, axisLine: { lineStyle: { color: theme.muted } },
      axisLabel: { color: theme.muted, hideOverlap: true, formatter: (p: string) => monthLabel(p) },
    },
    yAxis: { ...valueAxis(theme, 1, "%"), scale: true },
    series: lines.map((l) => ({
      name: l.name, type: "line", data: l.values, symbol: "circle", symbolSize: 8, showAllSymbol: true, connectNulls: false,
      lineStyle: { width: 2, type: l.dash, color: l.color }, itemStyle: l.hollow ? { color: theme.surface, borderColor: l.color, borderWidth: 2 } : { color: l.color },
    })),
  };
}
const day = (iso: string) => `${Number(iso.slice(8))} ${monthLabel(iso.slice(0, 7))}`;

/** Surprises by release, for one measure and source: bars up when the result was above the forecast, down when below. */
export function surpriseOption(items: Surprise[], decimals: number, theme: ChartTheme): EChartsCoreOption {
  return {
    ...base(theme),
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "item",
      formatter: ({ dataIndex }: { dataIndex: number }) => {
        const s = items[dataIndex];
        return `${monthLabel(s.target)} quarter<br/>Result ${rate(s.actual, decimals)}, forecast ${rate(s.forecast, decimals)}<br/><b>${points(s.surprise, decimals)}</b>`;
      },
    },
    xAxis: {
      type: "category", data: items.map((s) => s.target), axisLine: { onZero: true, lineStyle: { color: theme.muted } },
      axisLabel: { color: theme.muted, hideOverlap: true, formatter: (p: string) => monthLabel(p) },
    },
    yAxis: valueAxis(theme, decimals, ""),
    series: [{
      type: "bar", barMaxWidth: 24,
      data: items.map((s) => ({
        value: s.surprise,
        itemStyle: { color: theme.series[s.surprise < 0 ? 1 : 0], borderRadius: s.surprise < 0 ? [0, 0, 4, 4] : [4, 4, 0, 0] },
      })),
    }],
  };
}

/** Every scored error as a dot, one column for each horizon, so the spread is visible and horizons stay apart. */
export function errorsOption(
  items: Scored[], columns: { key: string; label: string }[], against: "error_first" | "error_latest", decimals: number, theme: ChartTheme,
): EChartsCoreOption {
  return {
    ...base(theme),
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "item",
      formatter: ({ dataIndex }: { dataIndex: number }) => {
        const s = items[dataIndex];
        return `${escapeHtml(s.institution_name)}<br/>${monthLabel(s.target)} quarter<br/>Error <b>${points(s[against], decimals)}</b>`;
      },
    },
    xAxis: { type: "category", data: columns.map((c) => c.label), axisLine: { onZero: true, lineStyle: { color: theme.muted } }, axisLabel: { color: theme.muted } },
    yAxis: valueAxis(theme, decimals, ""),
    series: [{
      type: "scatter", symbolSize: 10, itemStyle: { color: theme.series[0], opacity: 0.7, borderColor: theme.surface, borderWidth: 1 },
      data: items.map((s) => [columns.findIndex((c) => c.key === s.bucket), s[against]]),
    }],
  };
}
