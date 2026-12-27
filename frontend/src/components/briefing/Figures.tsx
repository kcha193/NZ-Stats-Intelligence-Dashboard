import { Link } from "react-router-dom";
import type { BriefingFact, BriefingSignal } from "@/api/briefing";
import { DataTable, NUM, ROW_HEAD, TEXT } from "@/components/intelligence/Section";
import { formatNumber, monthLabel } from "@/lib/format";

const W = 112, H = 28, PAD = 4;

/** Shape only: the figures are in the cells beside it, and the full chart is one link away. */
export function Sparkline({ points }: { points: [string, number][] }) {
  if (points.length < 2) return null;
  const values = points.map((p) => p[1]);
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  const at = (v: number, i: number): [number, number] => [PAD + (i * (W - 2 * PAD)) / (values.length - 1), H - PAD - ((v - low) / span) * (H - 2 * PAD)];
  const [x, y] = at(values[values.length - 1], values.length - 1);
  return (
    <svg aria-hidden viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="inline-block align-middle">
      <polyline points={values.map((v, i) => at(v, i).map((n) => n.toFixed(1)).join(",")).join(" ")} fill="none" stroke="var(--chart-1)" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x} cy={y} r="3" fill="var(--chart-1)" stroke="var(--background)" strokeWidth="1.5" />
    </svg>
  );
}

export const figure = (s: BriefingSignal, value: number | null, signed = false): string =>
  value === null ? "n/a" : `${formatNumber(value, { signed, decimals: s.decimals })}${s.unit === "percent" && !signed ? "%" : ""}`;

/** The size of a movement in words. It compares an indicator only with its own past. */
export function sizeWords(s: BriefingSignal): string {
  if (s.size === "unranked" || s.size_percentile === null) return "Not ranked";
  const share = `${Math.floor(s.size_percentile)}% of past moves`;
  return { large: `Large: above ${share}`, moderate: `Moderate: above ${share}`, ordinary: "Within the usual range" }[s.size];
}

const KEY = ["gdp_quarterly", "gdp_per_person", "cpi_annual", "cpi_non_tradables", "unemployment", "employment", "wages", "cards_three_months", "net_migration"];

/** Latest against previous, one row for each headline indicator. */
export function KeyFigures({ facts }: { facts: BriefingFact[] }) {
  const byId = new Map(facts.map((f) => [f.id, f]));
  const rows = KEY.flatMap((k) => { const f = byId.get(k); return f?.signal ? [{ f, s: f.signal }] : []; });
  if (rows.length === 0) return null;
  return (
    <DataTable label="Key figures" caption="Latest and previous figure, change and recent path for each headline indicator" wide="56rem"
      columns={[{ label: "Indicator" }, { label: "Period" }, { label: "Latest", numeric: true }, { label: "Before", numeric: true }, { label: "Change", numeric: true }, { label: "Size of the move" }, { label: "Recent path" }]}>
      {rows.map(({ f, s }) => (
        <tr key={f.id} className="border-b">
          <th scope="row" className={ROW_HEAD}>{f.path ? <Link className="underline-offset-4 hover:underline" to={f.path}>{s.title}</Link> : s.title}</th>
          <td className={`${TEXT} whitespace-nowrap`}>{monthLabel(s.period)}{s.step === 3 && " quarter"}</td>
          <td className={`${NUM} font-semibold`}>{figure(s, s.value)}</td>
          <td className={NUM}>{figure(s, s.previous)}</td>
          <td className={NUM}>
            {f.direction !== null || s.change ? <span aria-hidden className="mr-1 text-xs text-muted-foreground">{(s.change ?? 0) > 0 ? "▲" : (s.change ?? 0) < 0 ? "▼" : ""}</span> : null}
            {figure(s, s.change, true)}
          </td>
          <td className={`${TEXT} text-muted-foreground`}>{sizeWords(s)}</td>
          <td className={TEXT}><Sparkline points={s.history} /></td>
        </tr>
      ))}
    </DataTable>
  );
}
