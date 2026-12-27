import type { EChartsCoreOption } from "echarts/core";
import type { OfficialCashRate } from "@/api/types";
import { formatCivilDate, formatNumber } from "@/lib/format";
import type { ChartTheme } from "./theme";

type Decision = OfficialCashRate["decisions"][number];
export const showOcr = (v: number) => `${formatNumber(v, { decimals: 2 })}%`;
/** The day the rate applied from; decisions older than the Bank's daily table have only an announcement date. */
export const appliesFrom = (d: Decision) => d.effective_on ?? d.announced_on;

/** Announced but not in force. Compared by date, the key of a decision: `pending` is a separate object in the response. */
export const isPending = (data: OfficialCashRate, d: Decision) => d.announced_on === data.pending?.announced_on;
/** The decisions whose rate has applied: the history of the rate, as opposed to everything the Bank has announced. */
export const effectiveDecisions = (data: OfficialCashRate) => data.decisions.filter((d) => !isPending(data, d));

/** The effective decisions of the last `years`, or all of them. */
export function decisionsSince(data: OfficialCashRate, years: number | null): Decision[] {
  const decisions = effectiveDecisions(data);
  if (years === null) return decisions;
  const from = `${Number(data.rates_through.slice(0, 4)) - years}${data.rates_through.slice(4)}`;
  const inside = decisions.findIndex((d) => appliesFrom(d) >= from);
  // One decision earlier, so the line starts at the rate already in force.
  return inside < 0 ? decisions.slice(-1) : decisions.slice(Math.max(0, inside - 1));
}

/** The rate as steps: it holds from one decision to the next and is never sloped between them. */
export function ocrOption(data: OfficialCashRate, years: number | null, theme: ChartTheme): EChartsCoreOption {
  const points = decisionsSince(data, years).map((d) => [appliesFrom(d), d.rate]);
  const drawn = [...points, [data.rates_through, data.rate]];
  return {
    aria: { enabled: true }, animation: false, textStyle: { color: theme.text },
    grid: { left: 8, right: 24, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      formatter: (params: { data: [string, number] }[] | { data: [string, number] }) => {
        const [day, rate] = (Array.isArray(params) ? params[0] : params).data;
        return `${formatCivilDate(day)}<br/>Official Cash Rate: <b>${showOcr(rate)}</b>`;
      },
    },
    xAxis: { type: "time", axisLabel: { color: theme.muted, hideOverlap: true }, axisLine: { lineStyle: { color: theme.muted } } },
    yAxis: {
      type: "value", axisLabel: { color: theme.muted, formatter: (v: number) => `${v}%` },
      splitLine: { lineStyle: { color: theme.grid } },
    },
    series: [{
      name: "Official Cash Rate", type: "line", step: "end", showSymbol: false, data: drawn,
      lineStyle: { width: 2, color: theme.series[0] }, itemStyle: { color: theme.series[0] },
    }],
  };
}
