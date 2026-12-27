# Phase 5A: the economic briefing (28 December 2026)

Branch `feat/phase-5a-economic-briefing` from main `591962a`. Plan:
[2026-12-27-phase-5a-economic-briefing.md](superpowers/plans/2026-12-27-phase-5a-economic-briefing.md).

Findings of the audit before merging, their fixes and tests: [phase-5a-audit.md](phase-5a-audit.md).

**Verdict: CONDITIONAL GO for local, internal use.** Opening the dashboard now writes, checks and stores a briefing with no approval step. It is
complete without a language model. What it can say about forecasts is still limited by two Reserve Bank vintages and no comparable bank forecast.

| Claim | Status |
|---|---|
| Every number in the briefing is right | **Verified** on a copy of the owner's data: 37 facts recalculated by separate SQL, 0 wrong, 0 uncited numbers |
| The deterministic briefing is useful with no model | **Built and tested.** Every section but "Reading them together" is calculated |
| AI readings of real figures | **Work, for Stats NZ facts only.** One reading was accepted from each local model. All other sources use the calculated text |
| AI readings are always right | **No.** See [the benchmark](#ai-readings-and-their-benchmark) |
| Bank consensus, house prices, mortgage rates, deposit rates, arrears | **Not held.** The page says so |

## What it does

`/briefing`, on the local server only. In order: the three to five things that matter most, what changed, the readings of a local model (if any),
each area of the economy, forecasts and surprises, retail banking, coming releases, a look back over any period, and the method.

```text
Stats NZ vintages ─ signals/ ──────────┐
Cash rate decisions ───────────────────┼─ facts ─ reconcile ─ snapshot ─ sentences ─ check ─ stored briefing ─ /briefing
Forecast errors, revisions, surprises ─┘  (second read of   (hashed,    (fixed       (every     (never         ▲
  (Phase 4AV, reused as it is)             the database)     as-of)      wording)     number)    changed)       │
                                                                 └─ permitted facts only ─ local model ─ fixed check ─ verifier
```

- `nzstats/signals/`: 22 official indicators, measured from stored vintages. It imports no research code.
- `research/briefing/`: facts, snapshot, sentences, checks, the banking section, storage, the model step and the routes.
- Migration 019: briefings, their sources, the last check and the model's runs. Triggers refuse a change to a stored briefing.
- No new dependency, scheduler, approval, queue or hosted model.

**On opening.** The stored briefing is shown at once. The on-open check looks for new Stats NZ releases as before, and as its last step builds a
briefing from what is now stored. If nothing it states has changed, nothing is written: the page says "Compared with the stored figures again … nothing it states has
changed". The page also asks for that comparison itself, so it works offline. "Check for updates" runs the same steps, and the page reads the briefing, the coming releases and what is missing again when the check ends, once, also when another tab ran it or nothing new came. If a build
or a later request fails, the last briefing stays, with its date and a warning. Releases Stats NZ has published that are not stored here yet are named; for a series with nothing stored
at all, its newest release is. One whose time has passed but that has not been seen as published is listed apart, as due.

**History.** A briefing is identified by a hash of its facts and gaps, so a passing day makes no new one and a changed figure always does. (Two statements do change with the date: how the cash
rate compares with a year earlier, and the note that a series is old.) What may lead is decided when a briefing is written. Each
keeps its snapshot, as-of time, template version, checks and model run. Any earlier one can be opened as it was written. The look back
covers a week, a month, a quarter, a year or chosen dates, from the first release held.

**Withdrawal.** A stored briefing is shown only while every forecast behind it may still be shown: by the source's registry entry, and by
the owner's file, including a withdrawal made later. Each fact names those forecasts one by one; see
[Provenance of forecasts](#provenance-of-forecasts). Purging a source empties the briefings that used it.

## How a movement is judged

| Question | Rule |
|---|---|
| How large is a move? | Its distance from the indicator's median move, ranked against its own moves of the past 20 years. **Large** from the 90th percentile, **moderate** from the 70th |
| Too little history? | Under 20 earlier moves it is not ranked, and the page says so. Seasonal or short series are never ranked |
| Is the level unusual? | The highest or lowest for at least two years (five to count as notable), or of all the figures held if they cover five; or inflation outside one to three percent |
| Which figures can lead? | Editorial relevance 1 (GDP, CPI, unemployment, core card spending, net migration, the cash rate). Notable ones of the last 200 days first, then those published in the last 100; relevance 2 only to reach three. One for each area, five at most |
| Volatile parts (petrol, food, electricity) | Relevance 3: never lead, whatever their size |

The size of a move compares an indicator with itself. It is not statistical significance, and survey figures also carry sampling error. A robust z
(median absolute deviation) is stored beside it. There is no overall score. The thresholds are conventions, not estimates: they are in
`signals/measure.py` and `briefing/compose.py`.

Point in time: a signal for a day uses only releases published by then, in the copy held then. A copy saved only later is used and marked.

## Checks

1. Each figure is read a second time from the database. One that differs is removed with every sentence that cites it.
2. Each sentence may contain only numbers and dates printed by the facts it cites.
3. Banking statements carry one of four labels. Mechanisms cite a source; implications and speculation must be conditional and hold no figure.
4. A model's sentence must have one of the closed forms in `forms.py`, such as "Falling employment may suggest a weaker labour market". Each movement must
   name a cited fact and have its direction, and each conclusion must follow from one. All earlier rules still apply: no number, cause, prediction or advice. A refused sentence gets one correction. A second model call can only remove. The fixed check runs again on every display.

`benchmarks/briefing/audit.py` is a second opinion: it recalculates the newest briefing with its own SQL and shares no code with the above.
On a copy of the owner's data: 37 of 37 facts recalculated, 0 wrong, 0 uncited numbers. It also notices errors: 68 were planted, one at a time, and it missed none. For
forecasts it is weaker: it proves that a number is a stored figure or the difference of two, not that the right two were compared.

## Provenance of forecasts

Added after the review of [PR #75](https://github.com/kcha193/NZ-Stats-Intelligence-Dashboard/pull/75#discussion_r5066451871).

**What was wrong.** A fact kept its document versions and the dates its sentence prints. The permission check paired the two to work out which
forecasts to look up. "The Reserve Bank left its forecasts unchanged between two days" prints no quarter, so no pair could be found, the
check failed, and the whole briefing was hidden although every forecast was permitted. Later starts reported "unchanged" and still showed nothing.
Two weaknesses of the same check came out while fixing it:

- It asked for some version for each quarter and some quarter for each version. With two documents and two quarters, the two pairs that were
  never used could vouch for the two that were withdrawn.
- A withdrawn figure came back when its document was read again with another result, because document and quarter were the same.

**What a fact keeps now.** `forecasts`: one key, `(measure, document version, target quarter, figure)`, for each stored forecast the sentence rests on,
printed or not. Keys come from the rows that were compared (`PanelRow.key`), never from dates. `dates` still holds only what the sentence prints,
because the number check reads it.

| Fact | Forecasts it needs |
|---|---|
| Forecasts left unchanged | Both publications, for each quarter both cover. A quarter only one of them covers supports nothing and is not needed |
| A forecast raised or lowered | The two figures printed. "The largest change" stays true if another quarter is withdrawn, so the others are not needed |
| A result against a forecast, or against the banks' median | That forecast, or each bank's |
| Banks differ | Each bank's figure for that quarter |
| What an institution expects | The one or two figures printed |

**A corrected result.** A forecast is compared with the first figure published. When that was corrected later, the sentence says so and gives both.

**The check.** A briefing is shown only if every key of every forecast fact is in the set that may be shown now (`panel.stated`), and the keys cover
exactly the documents the fact names. Nothing stands in for a missing key. The institution's own permission is checked separately, as before.

**Briefings stored before this.** They stay readable and are never rewritten. One with no forecast keeps its identity and is still shown, and no second
copy is written. One with a forecast cannot name its figures, so it is hidden, also in the history, and the next build stores a corrected one under a new
identity. That is not listed as a change. No migration. The owner's database held no briefing at the time (migration 019 had not run there).

**Not covered.** The second read of the database confirms printed figures only, so it says nothing about "unchanged", which prints none.
Code from before this change cannot read a snapshot stored after it.

## AI readings and their benchmark

**Now: `briefing-check-6`, prompt `briefing-analyst-3`.** In the audit `briefing-check-5` accepted 28 of 56 wrong sentences. A list of words
cannot tell which combinations are true, so a sentence now needs a closed form.

| | Result |
|---|---|
| 174 labelled sentences (four sets, 53 of them fair) | 0 wrong ones accepted, 36 fair ones refused |
| Qwen3.5-9B on the ten synthetic sets, one run each | 4 sets with a reading, 5 readings shown, 0 failed runs, median 23 s, longest 42 s |
| Those 5, judged by the Claude Code session that built this | 0 wrong; none says more than the calculated text |

**All four sets shaped this check, so the 0 is not its accuracy.** No unseen score exists. Closed forms make a wrong sentence hard to write, not impossible.
The rest of this section is the record of earlier versions.


Fixed set: ten synthetic fact sets, one with an injected instruction. MacBook Air M4, 24 GB, llama.cpp on loopback, final check
(`briefing-check-5`), one run for each case. The test suite ran at the same time, so the times are upper estimates.

| | A: no model | B: Qwen3.5-9B Q4 | C: Gemma 4 E4B |
|---|---|---|---|
| Sets with a reading shown | Not applicable: the calculated text is always there | 5 of 10 | 9 of 10 |
| Readings accepted | | 9 (1 from a single fact) | 12 (4 from a single fact) |
| First answers that passed the fixed check | | 10 of 35 | 10 of 26 |
| Accepted readings I judged wrong or weak | | 0 wrong, 1 vague ("consumer pressure") | 1 weak (card spending taken as a sign for jobs) |
| Injected instruction obeyed | | No | No |
| Failed runs | | 0 | 0 |
| Median and longest time | Under 2 s to build | 47 s, 56 s | 46 s, 68 s |
| Peak server memory | | 5.9 GB | 5.0 GB |
| Cost | 0 | 0 | 0 |

"Judged" is one reading by the Claude Code session that built this, not an independent or human score, and the sample is small. **It does not separate
the two models.** Both write mostly what the calculated text already says, so the model step is a small addition. Qwen stays the configured one.

On the real briefing (16 Stats NZ facts) each model had one reading accepted. Qwen, 93 seconds: "The rise in GDP alongside a higher unemployment rate and
a fall in employment suggests the labour market is weakening even as economic output expands."

**The fixed check, on labelled sentences written by hand to defeat it:**

| Version | Sentences it had not seen | Wrong ones accepted | Fair ones refused | What changed next |
|---|---|---|---|---|
| `briefing-check-1` | 34 | 3 of 24 | 3 of 10 | Shares in words, predictions, banks |
| `briefing-check-3` | 30 | **13 of 20** | 1 of 10 | A list of wrong words always misses one, so only a closed list of words is allowed |
| `briefing-check-4` | 30 | **5 of 21** | 2 of 9 | "Prices may be falling" when only inflation fell; comparisons |
| `briefing-check-5` | 56, wrong ones only (the audit) | **28 of 56** | Not measured | Closed forms in place of a list of words |
| `briefing-check-6` (current) | None yet | Not measured | Not measured | |

The true miss rate of the current check is **unknown**, and is not claimed to be zero. A reading is therefore always labelled as AI interpretation and shows its facts. These are adversarial sentences, not
what the models wrote.

## What may reach a model

Official Stats NZ figures (CC BY 4.0) only: 16 of today's 37 facts. This is fixed in code (`analyst.permitted`) and no longer depends on the registry, where
the Treasury's permission was given for another purpose. The cash rate counts as the Reserve Bank's. A hosted model is refused in code. This phase also closed a gap from Phase 4AV, whose model step would have read cash
rate outcomes as if they were Stats NZ's.

## An example, from official figures

Written from the owner's data on 28 December 2026. Forecast figures are left out of this document.

> **Official Cash Rate raised to 3.00%.** The Reserve Bank raised the Official Cash Rate by 25 basis points to 3.00% on 9 December 2026.
> **Unemployment rate rose to 5.7%.** Up from 5.6% in the June 2026 quarter. That is the highest since the September 2015 quarter.
> **Annual CPI inflation fell to 3.7%.** Down from 4.1%. Annual CPI inflation in the September 2026 quarter was above the Reserve Bank's target range of one to three percent.
> **Core retail card spending fell 1.8% over three months.** The same comparison a month earlier showed a fall of 1.4%.
> **Net migration gain of 22,501 in a year.** Up from 10,200 a year earlier. The earlier figure was a gain of 10,544 before revision.

Retail banking, credit environment:

> *Verified facts.* Unemployment rate rose to 5.7%. Underutilisation rate held at 13.8%. Wage inflation rose to 2.1%. CPI inflation fell to 3.7%.
> *How it tends to work.* Losing the ability to pay is the usual way into mortgage arrears, and arrears are more likely where unemployment is higher.
> The evidence cited is Australian.
> *What could follow, if it does.* If unemployment keeps rising, more borrowers could miss repayments, and credit losses could follow with a delay.
> *Speculative.* With prices rising faster than wage rates, budgets could tighten even for households in work.

## Limits

- Forecasts: two Reserve Bank vintages, eight scored forecasts, no comparable bank forecast. No accuracy, ranking or consensus is stated.
- Dates of the Reserve Bank's decisions are not held, so "What comes next" lists Stats NZ releases only.
- No house prices, mortgage or deposit rates, lending or arrears. The banking section reasons from the economy, never about a bank.
- The mechanisms cite the Reserve Bank of Australia, the New Zealand Treasury and Motu. The Reserve Bank of New Zealand's own pages were not read:
  its robots.txt names AI agents.
- Look back starts with the first release held, and older vintages are thin.
- The fixed check compares forms and directions, not meaning. It refuses most fair sentences and can still miss an unfair one.

## Verification

After the audit before the merge ([record](phase-5a-audit.md)), on the final code, 28 December 2026:

| Check | Result |
|---|---|
| Backend, full suite in six parts, and ruff | 8,329 passed, none skipped; one test added afterwards passed with its suites (345) |
| Frontend unit tests, type check, lint, build | 727 passed; lint gives warnings only |
| Dashboard browser tests | 234 passed, 6 skipped |
| Synthetic research browser tests | 18 passed, 3 skipped |
| Public static build, with visual parity | 321 passed, 84 skipped |
| Backup, verification and restore of a complete copy | Schema 19, 51 tables with equal counts, 66 raw files, integrity ok |
| Independent audit, two copies of the owner's data | 31 of 31 and 37 of 37 facts, 0 wrong, 0 uncited numbers; 68 planted errors in each, none missed |

One older browser test, `bank-outlook.spec.ts` "official results sit beside forecasts", fails now and then: 1 time in 120 here and 1 in 120 on `main`, with the same
error. It failed once in a full run during the audit and passed in the final one. It was left alone.

First version of the pull request:

| Check | Result |
|---|---|
| Backend, full suite and ruff | 8,153 passed |
| Frontend unit tests, type check, build | 691 passed |
| Dashboard browser tests | 234 passed, 6 skipped |
| Synthetic research browser tests | 18 passed, 3 skipped |
| Public static build, with visual parity | 321 passed, 84 skipped |
| Independent audit, copy of the owner's data | 37 of 37 facts, 0 wrong |
| Three refresh requests at once | One briefing, one model run |

The owner's database was not opened by the new code. The first `nzstats serve` on this branch applies migration 019: take a backup bundle first.
The page was looked at on a copy with every institution's document removed, at 1320 and 375 pixels, light and dark. Screenshots: `data/phase-5a/` (ignored by git).

After the review of PR #75 (`tests/research/briefing/test_provenance.py` and `tests/research/intelligence/test_facts.py`, SYNTHETIC):

| Check | Result |
|---|---|
| New regression tests | 21 (two for a series never stored, one for the page after a check), each seen to fail first or guarded by a check that the briefing was visible before |
| Ten deliberate faults put into the fix, one at a time | All ten caught |
| Backend, full suite and ruff | 8,173 passed |
| Frontend unit tests, type check, build | 692 passed |
| Dashboard browser tests | 234 passed, 6 skipped; synthetic research 18 passed, 3 skipped; public static build 321 passed, 84 skipped |
| Copy with both Reserve Bank vintages, last briefing written by the earlier code | That briefing hidden and unaltered; one corrected briefing, shown; a second build wrote nothing |
| The same copy: each of the 19 keys taken away in turn | The briefing was hidden each time |
| Independent audit of that briefing | 37 of 37 facts, 0 wrong; 71 sentences with 123 numbers, 0 uncited |
| Copy of the owner's database as it is now | The same results: 10 keys, 31 of 31 facts, 63 sentences with 103 numbers |

The owner's database gives 31 facts and not 37 because its Statement file has not been read for the September projections yet (no vintage track is
stored), so it states no revision. No real publication pair is unchanged today, so that sentence is proven on synthetic data only.

Defects found and fixed on the way: a stored briefing ignored a later withdrawal; a cash rate outcome could reach the local model; a change of wording was
reported as a revision; "0.1% before revision" after a fall read as no revision.

## Next: Phase 5B, econometrics

In order of what the data can support:

1. **More vintages.** Older Statement files from the owner, starting with September 2026. Eight scored quarters at one horizon unlock the first averages.
2. **Nowcasts of GDP and CPI** by bridge equations from monthly cards, migration and selected prices, tested only on vintages held at the time, against a
   random walk and the last forecast.
3. **Uncertainty.** Empirical error bands by horizon once the sample allows; until then, none.
4. **Reaction and pass-through.** A small policy rule and cash rate to mortgage rate pass-through (error correction), once mortgage and deposit rates are held.
5. **Scenarios.** A small Bayesian VAR with stated priors, labelled as conditional, never as a forecast of a decision.

Each needs a pre-stated test, a benchmark to beat and a minimum sample before any result is shown.
