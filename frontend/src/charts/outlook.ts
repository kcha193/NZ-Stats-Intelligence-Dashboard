import type { EChartsCoreOption } from "echarts/core";
import type { OutlookMeasure, OutlookPath } from "@/api/bank";
import { quarterAxis } from "./cpi";
import { escapeHtml, formatNumber, monthLabel } from "@/lib/format";
import type { ChartTheme } from "./theme";

const SHAPES = ["circle", "triangle", "rect", "diamond", "pin"] as const;
/** Colour says what kind of institution a line is and never changes with how many are shown; shape tells banks apart. */
const hue = (kind: OutlookPath["kind"], theme: ChartTheme) => theme.series[{ bank: 0, central_bank: 1, government: 3 }[kind]];

export const showRate = (v: number, decimals: number) => `${formatNumber(v, { decimals })}%`;

/** Official results as one solid line, then each institution's own path, dashed. Nothing joins or averages them. */
export function outlookOption(m: OutlookMeasure, theme: ChartTheme): EChartsCoreOption {
  const periods = quarterAxis([...m.actuals, ...m.paths.flatMap((p) => p.points)].map((p) => p.period));
  const at = (points: { period: string; value: number }[]) => {
    const by = new Map(points.map((p) => [p.period, p.value]));
    return periods.map((p) => by.get(p) ?? null);
  };
  const lines = [
    { name: "Official", color: theme.text, symbol: "none", dash: "solid" as const, values: at(m.actuals) },
    ...m.paths.map((p) => ({
      name: p.name, color: hue(p.kind, theme), dash: "dashed" as const, values: at(p.points),
      symbol: SHAPES[m.paths.filter((x) => x.kind === p.kind).indexOf(p) % SHAPES.length],
    })),
  ];
  return {
    aria: { enabled: true }, animation: false, textStyle: { color: theme.text },
    legend: { top: 0, left: 0, textStyle: { color: theme.text }, data: lines.map((l) => ({
      name: l.name, lineStyle: { type: l.dash }, ...(l.symbol === "none" ? { itemStyle: { opacity: 0 } } : {}),
    })) },
    grid: { left: 8, right: 28, top: 40, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      formatter: (params: { dataIndex: number }[] | { dataIndex: number }) => {
        const i = (Array.isArray(params) ? params[0] : params).dataIndex;
        const rows = lines.filter((l) => l.values[i] !== null)
          .map((l) => `${escapeHtml(l.name)}${l.dash === "dashed" ? " forecast" : ""}: <b>${showRate(l.values[i]!, m.decimals)}</b>`);
        return [`${monthLabel(periods[i])} quarter`, ...rows].join("<br/>");
      },
    },
    xAxis: {
      type: "category", data: periods, axisLine: { lineStyle: { color: theme.muted } },
      axisLabel: { color: theme.muted, hideOverlap: true, formatter: (p: string) => monthLabel(p) },
    },
    yAxis: {
      type: "value", scale: true, splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: { color: theme.muted, formatter: (v: number) => showRate(v, 1) },
    },
    series: lines.map((l) => ({
      name: l.name, type: "line", data: l.values, connectNulls: false, symbol: l.symbol, symbolSize: 8, showAllSymbol: true,
      lineStyle: { width: 2, color: l.color, type: l.dash }, itemStyle: { color: l.color, borderColor: theme.surface, borderWidth: 1 },
    })),
  };
}
