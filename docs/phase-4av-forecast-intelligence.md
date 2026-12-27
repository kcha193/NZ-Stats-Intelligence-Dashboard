# Phase 4AV: forecast evaluation, revisions and surprises (27 December 2026)

Branch `feat/phase-4av-forecast-intelligence` from main `058c57a`. Plan:
[2026-12-27-phase-4av-forecast-intelligence.md](superpowers/plans/2026-12-27-phase-4av-forecast-intelligence.md).

**Verdict: CONDITIONAL GO for local, internal use.** The engine is built, tested and reconciled, and it runs on real data. What it can
say today is limited by the data, not the code: two forecast vintages from one institution, and at most three results for any measure.

| Claim | Status |
|---|---|
| The calculations are right | **Verified**: tests with hand-worked numbers, SciPy, and an independent read of the source files |
| Revisions between the September and December Statements | **Real result** |
| Eight forecast errors and their surprises | **Real result**, each one observation |
| How accurate the Reserve Bank is; which institution is better | **Not known.** No average, interval, test or ranking is shown: no measure has more than 2 scored quarters at one horizon, and 8 are needed |
| Consensus and disagreement between banks | **Not available.** No bank has a current forecast that may be compared |
| AI interpretation of real figures | **Blocked** by the sources' recorded permissions; measured on synthetic figures only |

Conditions: the owner saves older Statement files (see [Next](#next-phase-5a)), and decides whether a local model may read the Reserve
Bank's figures.

## The owner's database

Updated on 27 December and checked directly. A bundle backup was taken first (`data/backups/pre-4av-20261227T070758Z/`).

| Check | Result |
|---|---|
| Migration | 16 to 17, applied and recorded. Migration 018 of this phase applies when the merged version first opens the database, and the September projections are read from the stored file on the first opening without `--offline` |
| Cash rate | 215 decisions and 35 quarterly averages |
| Reserve Bank projections | 80 figures, equal to the copy verified in Phase 4AU |
| Existing data | Integrity check passes; 136,308 observations and 56 ANZ figures unchanged |
| Running application (main, offline) | Outlook answers with all 80 figures in 6 measures; the cash rate page with 215 decisions; no page error |
| Opening | Heading visible after 0.9 s; the outlook query took 0.18 s |

## Historical coverage

Source for every forecast below: Reserve Bank of New Zealand, Monetary Policy Statement data file, December 2026.

| Measure | Vintages | Published | Quarters forecast | Forecasts | Met a result |
|---|---|---|---|---|---|
| Annual CPI inflation | 2 | 2 Sep, 9 Dec 2026 | Sep 2026 to Dec 2029 | 26 | 1 |
| Annual average GDP growth, seasonally adjusted levels | 2 | 2 Sep, 9 Dec 2026 | Jun 2026 to Dec 2029 | 28 | 3 |
| Unemployment rate | 2 | 2 Sep, 9 Dec 2026 | Sep 2026 to Dec 2029 | 26 | 1 |
| Official Cash Rate, quarterly average | 2 | 2 Sep, 9 Dec 2026 | Sep 2026 to Dec 2029 | 26 | 1 |
| Quarterly GDP growth | 1 | 9 Dec 2026 | Sep 2026 to Dec 2029 | 14 | 1 |
| GDP growth on a year earlier | 1 | 9 Dec 2026 | Sep 2026 to Dec 2029 | 14 | 1 |
| Quarterly CPI inflation | 1 | 9 Dec 2026 | Dec 2026 to Dec 2029 | 13 | 0 |

147 forecasts: 8 scored, 139 waiting for a result, none excluded, no conflict between documents.

**Where the September vintage comes from.** Figures 2.5, 2.7, 2.13 and 5.1 of the December file print the previous Statement's projection
beside the new one. `research/rbnz_tracks.py` accepts such a column only when its headers name the two Statements in the Bank's own list of
decisions, its new column equals the projections already proven, and its past equals the Stats NZ figures **as they stood on
2 September**. A past since revised would not match, which is what makes it a vintage and not a reconstruction. These rows are marked
`restated`. If the original document is imported later, it wins, and any difference is listed as a conflict.

**What was not obtained.** The Bank has published these data files with each Statement since November 2018. Its robots.txt names AI agents, so this session made
no request to the site, and nothing was invented in place of the missing vintages. Older official vintages are thin too: Stats NZ releases are
held from the December 2025 quarter (CPI) and the March 2026 quarter (GDP, labour).

## Methodology

### Point in time

| Question | Rule |
|---|---|
| Which forecasts count against a result? | Those published on a day strictly before the result's release day. The same day does not count |
| What did a simple rule know? | The official figures released strictly before the forecast's day, from the earliest copy held of that release. If that copy was taken on or after the forecast's day, the figures are marked `revised_data` |
| No vintage that old is held? | The newest data, cut where the publication lag says they ended, marked `revised_data` and counted beside the metric |
| Which figure is the result? | The earliest figure held by default; the latest on request. Both are kept |

One result has up to four different figures, and the page says which it shows:

- **first published**: the quarter's own release, captured on its release day (September 2026 CPI and unemployment);
- **earliest held**: the same release, captured later. Stats NZ may have corrected it in between, so it is not called the first publication;
- **from a later release**: the quarter's own release is not held;
- **latest**: the newest release held. Nothing is called final, because these files do not mark a figure final.

Measures are compared only on the same definition, unit, adjustment and period. The Bank's annual average GDP growth uses seasonally
adjusted levels and does not equal the Stats NZ headline, so it is a measure of its own, computed from the adjusted levels of each vintage.

### Horizons

Calendar quarters from the quarter of publication to the target. Never pooled between one and four.

| Label | Meaning |
|---|---|
| Quarter already over | Published after the quarter ended and before its result (a backcast) |
| Same quarter | Published inside the quarter it targets (a nowcast) |
| 1, 2, 3, 4 quarters ahead | Each on its own |
| 5 to 8; 9 or more | Grouped. Each target counts once, by the last forecast made in the window |

A cash rate forecast inside its own quarter is nearly an announcement: the Bank sets the rate, and most of the quarter's average is
already settled. The page says so.

### Accuracy

An error is forecast minus result. Bias, mean absolute error, root mean square error, median absolute error and directional accuracy
(against the last known figure, leaving out cases without a move) come with their sample size. MAPE is not offered: growth and inflation pass through zero.

| Statistic | Fewest quarters | Method |
|---|---|---|
| Any average, direction, comparison with a rule | 8 | |
| Ranking of institutions | 8 shared | Only quarters every ranked institution forecast |
| 95% interval | 20 | Circular block bootstrap, 2,000 draws, fixed seed, block at least as long as the forecasts overlap |
| Diebold-Mariano test | 30 | Absolute loss, Harvey-Leybourne-Newbold correction, Student t |

These minimums are judgements, chosen before the results were seen. Below them the page lists the individual results. The same statistics exist by period (before 2020,
2020 and 2021, 2022 onwards) and by inflation when the forecast was made (below, inside or above 1% to 3%), under the same minimums.

Benchmarks: **no change** (the last published figure) for every measure, and the **ten-year average** for GDP and CPI.

### Revisions, surprises, consensus

- **Revision**: the change between two consecutive forecasts by one institution of one measure for one quarter. A quarter that enters a
  projection is new, not revised. A change is marked when it is at least the median quarterly move of the official figure over ten years, and never less than
  twice its rounding. For the cash rate the mark is 0.25 points.
- **Surprise**: the earliest figure held minus the last forecast published before the release day. It is described against earlier surprises only, so a later
  result never changes what was said. A rank needs 8 earlier ones, a standardised size 12. The activity index averages the standardised growth surprise and the unemployment
  surprise with its sign turned round. Nothing is said about markets or policy.
- **Consensus**: one forecast per bank, the latest, no more than 180 days old. Three banks give an equal-weight median with mean, range and standard deviation; quartiles
  need four. Two are a comparison. One is that bank's forecast. The Reserve Bank and the Treasury never count. Weights by past accuracy were not
  built: no bank has a scored history, so they could not be tested out of sample.

## Results on real data

Sources: Reserve Bank of New Zealand (forecasts, cash rate) and Stats NZ (results, CC BY 4.0). In percentage points.

### Forecasts that met a result

| Measure | Quarter | Published | Forecast | Earliest result | Error | No change would have erred |
|---|---|---|---|---|---|---|
| Annual CPI inflation | Sep 2026 | 2 Sep | 3.9 | 3.7 | +0.2 | +0.4 |
| Unemployment rate | Sep 2026 | 2 Sep | 5.5 | 5.7 | −0.2 | −0.1 |
| Cash rate, average | Sep 2026 | 2 Sep | 2.55 | 2.55 | 0.00 | −0.30 |
| Annual average GDP | Jun 2026 | 2 Sep | 1.6 | 1.8 (since revised to 1.5) | −0.2 | −1.0 |
| Annual average GDP | Sep 2026 | 2 Sep | 1.7 | 1.7 | 0.0 | −0.9 |
| Annual average GDP | Sep 2026 | 9 Dec | 2.0 | 1.7 | +0.3 | +0.1 |
| Quarterly GDP | Sep 2026 | 9 Dec | 0.6 | 0.3 | +0.3 | −0.1 |
| GDP on a year earlier | Sep 2026 | 9 Dec | 2.3 | 1.7 | +0.6 | +0.9 |

These are single observations, several of them about the same release. They support no statement about the Bank's skill. The surprise is the same number with the sign
turned round, and is stated once per measure and quarter, from the last forecast before the release.

The June quarter shows why the choice of result matters: the error is −0.2 against the figure first held and +0.1 against the latest.

### What changed between September and December

| Measure | Compared | Up | Down | Same | Mean change | Largest | Marked as large |
|---|---|---|---|---|---|---|---|
| Annual CPI inflation | 12 | 8 | 0 | 4 | +0.18 | +0.6, Sep 2027 (2.4 to 3.0) | 3 (at least 0.4) |
| Unemployment rate | 12 | 12 | 0 | 0 | +0.38 | +0.5, Mar 2029 (4.6 to 5.1) | 12 (at least 0.2) |
| Cash rate, average | 12 | 11 | 0 | 1 | +0.21 | +0.29, Mar 2028 (3.18 to 3.47) | 5 (at least 0.25) |
| Annual average GDP | 13 | 5 | 8 | 0 | −0.12 | −0.6, Sep 2028 (2.9 to 2.3) | 4 (at least 0.45) |

The Bank raised its paths for inflation, unemployment and the cash rate. It raised annual average growth for the
quarters to June 2027 and lowered it from September 2027 to June 2029.

### How hard these series are to forecast

Simple rules over 80 quarters, December 2006 to September 2026. Mean absolute error for the next unpublished quarter:

| Measure | No change [95% interval] | Ten-year average | Difference |
|---|---|---|---|
| Annual CPI inflation | 0.52 [0.39, 0.65] | 1.38 [0.85, 2.04] | No change is better (p < 0.01) |
| Quarterly GDP growth | 1.44 [0.59, 2.65] | 0.96 [0.52, 1.60] | The average looks better (p 0.04) |
| Unemployment rate | 0.24 [0.17, 0.30] | not used | |

Five quarters on, the two inflation rules cannot be told apart (1.53 and 1.46, p 0.84). The page shows 20 such tests, so about one would fall below 0.05 by chance: 0.04 for GDP is weak evidence.
 These rules use today's revised figures, which flatters them a little, and the 2020
quarters dominate the GDP averages: the median error is 0.60 for no change and 0.48 for the average.

## AI interpretation

The page states 15 calculated facts in fixed sentences, with their sources. No model writes them.

A local model may add a reading. It gets only those sentences and calculates nothing. Every point is then checked without a model: each number, unit, date, indicator,
institution and direction must be in the facts it cites. Causes, predictions, advice and superlatives are refused. A reading must be hedged, hold
no figure, name no quarter but the one its fact is about, and not contradict that fact. The sentence above a reading is always the calculated one, never the model's
restatement of it. A point that fails is dropped and counted; nobody is asked to approve anything. Stored text disappears when its facts change.

`nzstats research insights` runs it, never the opening of a page.

**On real data: BLOCKED.** `llm_processing` is denied for the Reserve Bank and for ANZ. The command stops before calling a model, and the page says there is no interpretation. The recorded
terms do not mention models at all, so this is the owner's decision.

**On synthetic data**, Qwen3.5-9B on this machine, no cost:

| | First prompt | After the fix, new unseen cases |
|---|---|---|
| Invented worlds | 7 | 7 of 12 planned (stopped to free the machine) |
| Points checked | not counted; many refused | 33: 30 passed when run; 29 pass the final, stricter check |
| Wrong readings among those that passed | not measured | none found on reading all 30 |
| Time for a call | | 35 to 59 s |

The first run found a real error: the model read rising unemployment as a *tightening* labour market. It was refused only by luck, because the American
spelling "labor market" tripped the rule against market advice. The check now compares every directional word with the fact it reads, and the prompt was corrected.

One of the first three refusals was a true sentence. The check prefers that error. Thirty accepted points with no error found, judged by one reader, still allow a true error rate near 10%.

## Verification

| Check | Result |
|---|---|
| Independent read of the workbook (`openpyxl`, separate code) | 171 comparisons, 0 differences |
| Official figures by separate SQL | 9 comparisons, 0 differences |
| Metrics, bootstrap and Diebold-Mariano against SciPy | Equal to 1e-12 |
| Backend tests | 7,989 passed |
| Frontend tests | 670 passed |
| Browser tests | 219 dashboard browser tests (3 skipped), 18 synthetic research (3 skipped), 318 static (69 skipped). One dashboard case timed out once under load and passed in 4 repeats and the final run |
| Speed on the real data | Whole analysis under 1 s, answer about 77 KB |

A review of the whole branch, by its author and not by a second reader, found and fixed test-first:

- `known_before` read each release's current copy, so a correction captured later could reach a benchmark for an earlier forecast. No figure above was affected.
- A surprise against the median of several banks read as if one bank had published it, and recorded only one document.
- The pull request review (Codex) found three more, all confirmed by failing tests: a copy captured after the forecast's day was still labelled as published;
  the check of AI text ignored a reversed sign (−3.7% for 3.7%); and two publications without a shared quarter could be called unchanged.
  No figure or sentence on the real page changed. Its second round found that a restatement could swap two right figures (from 2.6% to 2.1% for 2.1% to 2.6%). The
  page no longer shows restatements at all, so the error cannot reach a reader. Its third round found
  that a reading could negate its direction ("may not suggest stronger growth"); any such reading is now refused. Checker `insight-check-5`.
- An automated security review found that a revision recorded only the newer of its two documents, so purging the older would have kept its figure.

## Limits

1. One institution, two vintages. No accuracy, ranking, index or consensus can be shown yet, and the page says so.
2. Only September 2026 CPI and unemployment were captured on their release day.
3. The latest figure moves with every revision, so errors against it will change.
4. The September vintage is the December file's restatement of it, to the rounding printed there.
5. A Treasury forecast for a "year to June" is not turned into a quarter, so it is not scored.
6. The Diebold-Mariano test assumes no gap between target quarters. None can run yet; check this when 30 are held.
7. The block bootstrap is known to be a little too narrow in samples near its minimum of 20.
8. The real pages hold research that is not for public display. Screenshots stay on the owner's machine (`data/phase-4av/`), and `/forecasts` does not exist on the public site.

## Next: Phase 5A

In order of what each adds:

1. **Save the older Statement data files** (owner, about a minute each). Start with September 2026, which also carries the Statement before it. Then:

   ```sh
   nzstats research import rbnz FILE.xlsx --url URL --importer NAME --note TEXT --published-on YYYY-MM-DD
   ```

   A file is read only as far as the stored Stats NZ releases prove its past. Those reach back to the December 2025 quarter for CPI and March 2026 for GDP and labour, so files
   before 2026 need step 2.
2. **Older Stats NZ releases.** A bounded backfill under the 10 second delay would give first figures from 2018 on and let older Statements be proven. With about eight years of Statements, one to four quarters ahead
   would pass the minimums for averages and intervals, and just reach the one for tests.
3. **Decide on a local model for the Reserve Bank's figures.** One registry field; then `nzstats research insights`.
4. **Score each result as it arrives**: CPI in January, labour in February, GDP in March. No step is needed: the page recalculates.
5. **A second source.** The Treasury's half-yearly tables by hand import first, then permission for one bank.
6. Only with at least 30 scored quarters: test combinations and accuracy weights out of sample against the equal-weight median.
