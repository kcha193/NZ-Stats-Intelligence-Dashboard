import type { ReactNode } from "react";

export function Section({ id, title, lead, children }: { id: string; title: string; lead: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-6">
      <div>
        <h2 id={id} className="type-section">{title}</h2>
        <p className="mt-2 max-w-[70ch] text-sm text-muted-foreground">{lead}</p>
      </div>
      {children}
    </section>
  );
}

/** What a section says when the data are too thin: a plain sentence, never an empty chart. */
export function Thin({ children }: { children: ReactNode }) {
  return <p className="max-w-[70ch] border-l-2 border-rule-strong/40 pl-3 text-sm text-muted-foreground">{children}</p>;
}

export type Column = { label: string; numeric?: boolean };

export function DataTable({ label, caption, columns, children, wide = "40rem" }: {
  label: string; caption: string; columns: Column[]; children: ReactNode; wide?: string;
}) {
  return (
    <div role="region" aria-label={label} tabIndex={0} className="relative overflow-x-auto">
      <table className="w-full border-collapse text-sm tabular-nums" style={{ minWidth: wide }}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b-2 border-rule-strong text-left">
            {columns.map((c, i) => (
              <th key={c.label} scope="col" className={`py-2 font-medium ${i === 0 ? "pr-4" : "px-3"} ${c.numeric ? "text-right" : ""}`}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export const ROW_HEAD = "min-w-36 py-2 pr-4 text-left font-normal";
export const NUM = "whitespace-nowrap px-3 py-2 text-right";
export const TEXT = "px-3 py-2";
