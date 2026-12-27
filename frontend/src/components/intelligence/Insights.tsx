import type { FactKind, Intelligence } from "@/api/intelligence";
import { formatAklDate } from "@/lib/format";
import { Section, Thin } from "./Section";

const GROUPS: { title: string; kinds: FactKind[] }[] = [
  { title: "Results against forecasts", kinds: ["surprise"] },
  { title: "What forecasters changed", kinds: ["revision", "disagreement"] },
  { title: "Latest official figures", kinds: ["outcome", "official_revision"] },
  { title: "How uncertain this is", kinds: ["uncertainty"] },
];
const WHY_NO_AI: Record<Exclude<Intelligence["ai_state"], "shown">, string> = {
  not_permitted: "There is no AI interpretation: no source of these forecasts has given permission for a language model to read them. The sentences here are calculated, without a model.",
  not_run: "No AI interpretation has been written for the current figures yet. The sentences here are calculated, without a model.",
  none_passed: "The local model answered, but nothing it wrote about the current figures passed the automatic checks, so none of it is shown.",
};

export function Insights({ data }: { data: Intelligence }) {
  const byId = new Map(data.facts.map((f) => [f.id, f]));
  return (
    <Section id="insights-title" title="What the figures say"
      lead="Calculated from the stored releases and forecasts. Facts and interpretation are kept apart.">
      {data.ai_state === "shown" ? (
        <ul aria-label="AI economic insights" className="grid gap-x-10 gap-y-6 md:grid-cols-2">
          {data.insights.map((i) => (
            <li key={i.statement} className="border-t-2 border-rule-strong pt-3">
              <p className="text-base leading-snug">{i.statement}</p>
              <p className="mt-2 text-sm text-muted-foreground"><span className="font-medium text-foreground">AI interpretation: </span>{i.interpretation}</p>
              <p className="mt-2 text-xs text-muted-foreground">
                Source: {i.fact_ids.map((id) => byId.get(id)?.source).filter(Boolean).join("; ")}. The first sentence is calculated. Interpretation written by {i.model} on {formatAklDate(i.created_at)} and checked automatically.
              </p>
            </li>
          ))}
        </ul>
      ) : <Thin>{WHY_NO_AI[data.ai_state]}</Thin>}
      <div className="grid gap-x-10 gap-y-8 md:grid-cols-2">
        {GROUPS.map((g) => {
          const facts = data.facts.filter((f) => g.kinds.includes(f.kind));
          return facts.length > 0 && (
            <div key={g.title}>
              <h3 className="type-card">{g.title}</h3>
              <ul className="mt-2 divide-y">
                {facts.map((f) => (
                  <li key={f.id} className="py-2.5 text-sm leading-relaxed">
                    {f.text}
                    <span className="block text-xs text-muted-foreground">Source: {f.source}</span>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </Section>
  );
}
