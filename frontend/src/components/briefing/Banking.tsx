import type { Briefing, BriefingFact, Level } from "@/api/briefing";
import { Section } from "@/components/intelligence/Section";
import { Evidence, pick } from "./Evidence";

const LEVELS: { level: Level; title: string }[] = [
  { level: "fact", title: "Verified facts" },
  { level: "mechanism", title: "How it tends to work" },
  { level: "implication", title: "What could follow, if it does" },
  { level: "speculative", title: "Speculative" },
];

export function Banking({ data, facts }: { data: Briefing; facts: Map<string, BriefingFact> }) {
  if (data.banking.length === 0) return null;
  return (
    <Section id="banking-title" title="What it could mean for retail banking" lead={data.banking_notice}>
      <div className="divide-y border-t">
        {data.banking.map((t) => (
          <article key={t.key} className="grid gap-x-10 gap-y-4 py-7 lg:grid-cols-[14rem_1fr]">
            <h3 className="type-card">{t.title}</h3>
            <div>
              <dl className="space-y-4 text-sm leading-relaxed">
                {LEVELS.map(({ level, title }) => {
                  const said = t.statements.filter((s) => s.level === level);
                  return said.length > 0 && (
                    <div key={level} className="gap-x-6 sm:grid sm:grid-cols-[11rem_1fr]">
                      <dt className="font-medium">{title}</dt>
                      <dd className="mt-1 max-w-[70ch] space-y-2 sm:mt-0">
                        {level === "fact" ? <p>{pick(facts, said.flatMap((s) => s.fact_ids)).map((f) => f.headline).join(". ")}.</p> : said.map((s) => (
                          <p key={s.text}>
                            {s.text}
                            {s.references.map((r) => (
                              <a key={r.url} href={r.url} target="_blank" rel="noreferrer" className="mt-0.5 block text-xs text-muted-foreground underline underline-offset-2">{r.title}</a>
                            ))}
                          </p>
                        ))}
                      </dd>
                    </div>
                  );
                })}
              </dl>
              <Evidence facts={pick(facts, t.statements.flatMap((s) => s.fact_ids))} what={t.title.toLowerCase()} />
            </div>
          </article>
        ))}
      </div>
    </Section>
  );
}
