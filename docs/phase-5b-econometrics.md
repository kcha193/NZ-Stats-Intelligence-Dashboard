# Phase 5B: econometrics and nowcasting (28 December 2026)

Branch `feat/phase-5b-econometrics` from main `63a0b6e`. Design, fixed before any model was run:
[2026-12-28-phase-5b-experimental-design.md](superpowers/specs/2026-12-28-phase-5b-experimental-design.md). Plan:
[2026-12-28-phase-5b-econometrics.md](superpowers/plans/2026-12-28-phase-5b-econometrics.md).

## 1. Verdict

**No model beats a simple benchmark, for GDP, CPI or unemployment, at any point in the quarter.** This is the main result, not a failure to find one.
The laboratory itself is a **CONDITIONAL GO for local, internal use**.

| Question | Answer |
|---|---|
| Does any model do better than the best simple benchmark, by the rule fixed beforehand? | **No.** 0 of 172 comparisons with the reference. The smallest adjusted p-value is 1.00 |
| Do card data help with GDP? | In 2020 and 2021, greatly: the factor model's error was 0.27 of the benchmark's over all development quarters. In ordinary quarters they hurt: 1.32 |
| Is anything worth following? | One lead: fuel card spending for CPI. See [section 6](#6-cpi) |
| Is any of this proven in real time? | **No.** 0 of 819 backtest days used only figures copied before the day. All are pseudo real time |
| What does the page show? | The benchmark, with the words "no model beat it", except GDP on the first day of a quarter, where an ensemble qualifies as a candidate by a margin of 1% |
| Is there a usable model of economic regimes? | **No.** A plain rule is shown instead |

## 2. Data and vintages

Coverage is good and history is not. `nzstats research econometrics --readiness` prints this for all 21 series.

| Group | Frequency | From | Gaps | Out after | Copies held | Figures revised between copies |
|---|---|---|---|---|---|---|
| GDP growth, production, seasonally adjusted | quarterly | 1986 | 0 | 79 days | 3 | 53 of 161, by 0.11 points on average |
| CPI: all groups, food, petrol, non-tradables | quarterly | 1925 to 1999 | 0 | 27 days | 4 | none |
| Employment, unemployment, wages | quarterly | 1986 to 1993 | 0 | 36 days | 3 | unemployment 2, employment 10, wages none |
| Card transactions, ten series | monthly | 2002-10 | 0 | 26 days | 4 | 55 to 116 of 290 months |
| Net migration, year ended | monthly | 2001-12 | 0 | 53 days | 3 | 16 months |
| Official Cash Rate, quarterly average | quarterly | 1999 | 0 | 0 days | 1 | never revised |

- **Copies start in 2026**, so revision history is a few months long. A test on what a forecaster truly saw is not possible yet. It becomes possible with time, because every release and nowcast is now kept.
- **Size of the problem**: GDP growth was revised by 0.11 points on average between two copies; the benchmark's holdout error is 0.80. Revisions blur results; they cannot explain them.
- **Seasonal adjustment** uses later figures. Card and GDP series carry this leak in every backtest here.
- **Breaks**: March 2020 to December 2021; the GST rise in the December 2010 quarter (removed); a migration definition from 2018 that nobody could observe earlier (diagnostic use only).
- **Permission**: Stats NZ figures (CC BY 4.0). The cash rate is the Reserve Bank's and enters only one diagnostic model that can never be shown as the nowcast.
- **Not held**: selected price indexes, retail trade, building consents, business surveys, house prices, credit. The first is the largest gap.

Stationarity over the development years, p-values with 2020 and 2021 and, in brackets, without them (`stationarity.py`). It describes the choice of transformation; it did not select anything.

| Series | ADF (null: unit root) | KPSS (null: stationary) | Reading, without 2020 and 2021 |
|---|---|---|---|
| GDP growth | 0.000 (0.000) | ≥0.10 (≥0.10) | stationary |
| CPI change, season removed | 0.000 (0.000) | ≥0.10 (≤0.01) | they disagree: the mean of inflation drifted down |
| Unemployment rate | 0.732 (0.545) | ≥0.10 (≥0.10) | they disagree: very persistent, so its change is modelled |
| Unemployment rate, change | 0.000 (0.001) | ≥0.10 (≥0.10) | stationary |
| Card spending growth | 0.000 (0.000) | 0.04 (0.07) | stationary |
| Fuel card spending growth | 0.000 (0.000) | 0.03 (0.02) | they disagree |

## 3. Method

```text
stored vintages ─ data.py (what was out on a day) ─ features.py (same gaps in every training row) ─ models.py ─ backtest.py
                                                                                                                  │
   /econometrics ─ api.py ─ store.py (migration 020, never rewritten) ─ nowcast.py ─ evaluate.py (status by rule) ┘
```

- `research/econometrics/`, NumPy only. No new server dependency, scheduler, approval or hosted model.
- **Information**: a figure counts from the longest release delay in the stored calendar, never from its period.
- **Ragged edge**: each training row is cut to the same pattern of missing months as the day being forecast.
- Penalties, scaling, seasonal means and the exclusion of extreme rows are all recalculated inside each training window.
- **Status is decided by code.** `candidate`: a lower error than the hardest benchmark in all three samples. `proven`: also in at least 8 stored forecasts made before the result. "Better" needs an adjusted p-value under 0.05.
- **On opening**, the stored run is shown at once. New figures lead to a new run in the background, in under a minute. Same figures, no run. Each nowcast is kept with its day.

## 4. Pre-specified design

Committed as `7b64ba6` before any model code. Development targets: March 2011 to December 2021 (44). Holdout: March 2022 to September 2026 (19), **run once, on commit `7789d88`**. It is now used:
a new model needs new quarters, not another look at these.

## 5. GDP

Error ratio to the reference (`mean`, the training average), as *all development / without March 2020 to December 2021 / holdout*. Below 1 is better. 44, 36 and 19 forecasts each.

| Model | Start of quarter | + month 1 cards | + month 2 | + month 3 | Day before release |
|---|---|---|---|---|---|
| `last` | 1.40 / 1.36 / 1.98 | 1.40 / 1.36 / 1.98 | 1.68 / 1.61 / 1.77 | 1.68 / 1.61 / 1.77 | 1.68 / 1.61 / 1.77 |
| `mean4` | 1.02 / 0.97 / 1.12 | 1.02 / 0.97 / 1.12 | 1.18 / 1.11 / 1.12 | 1.18 / 1.11 / 1.12 | 1.18 / 1.11 / 1.12 |
| `ar` | 1.03 / 1.00 / 0.97 | 1.03 / 1.00 / 0.97 | 1.10 / 1.17 / 0.95 | 1.10 / 1.17 / 0.95 | 1.10 / 1.17 / 0.95 |
| `bridge_cards` | 0.82 / 1.05 / 1.05 | 0.65 / 1.19 / 0.95 | 0.78 / 1.13 / 0.91 | 0.65 / 1.25 / 0.85 | 0.65 / 1.25 / 0.85 |
| `bridge_multi` | 0.81 / 0.98 / 1.07 | 0.63 / 1.20 / 0.91 | 0.76 / 1.14 / 0.87 | 0.62 / 1.26 / 0.81 | 0.67 / 1.19 / 0.77 |
| `midas` | 0.95 / 1.20 / 0.89 | 0.93 / 1.19 / 1.42 | 0.68 / 1.09 / 1.39 | 1.06 / 1.27 / 0.99 | 1.06 / 1.27 / 0.99 |
| `dfm` | 0.85 / 1.15 / 1.05 | 0.63 / 1.17 / 0.96 | 0.38 / 1.23 / 0.86 | **0.27 / 1.32 / 0.80** | 0.27 / 1.32 / 0.80 |
| `ridge` | 0.97 / 0.98 / 1.00 | 0.85 / 1.00 / 1.09 | 0.67 / 1.02 / 0.97 | 0.65 / 1.02 / 0.94 | 0.69 / 1.05 / 0.95 |
| `lasso` | 0.97 / 1.03 / 0.98 | 0.99 / 1.05 / 1.06 | 0.69 / 1.04 / 0.99 | 0.61 / 1.04 / 1.01 | 0.66 / 1.12 / 0.96 |
| `ens_mean` | 0.85 / 0.99 / 0.97 (candidate) | 0.75 / 1.03 / 1.00 | 0.70 / 1.06 / 0.95 | 0.70 / 1.09 / 0.90 | 0.72 / 1.10 / 0.89 |
| `ens_weighted` | 0.86 / 0.99 / 0.97 (candidate) | 0.77 / 1.03 / 0.98 | 0.63 / 1.06 / 0.94 | 0.60 / 1.08 / 0.86 | 0.61 / 1.09 / 0.84 |

- Reference RMSE: 2.82 in all development quarters, 0.49 to 0.50 without the exceptional ones, 0.80 in the holdout.
- **The gains come from a handful of quarters.** Card spending saw the lockdowns; an average could not. From 2011 to 2019 the average had the lowest error at month 3 of all 17 models.
- The holdout looks kinder to the card models (0.77 to 0.85 late in the quarter). It is 19 quarters, the difference is not distinguishable from chance, and the models had failed the test on calm quarters before.
- **The four ensembles that qualify at the start of the quarter do so by 1% to 3%.** With 172 comparisons some would by luck. The page calls the one it shows a candidate and says it has not been shown to be better.
- 23 of 85 model and origin pairs have a negative holdout R² against the training average.
- Robustness on development only: a rolling 40-quarter window helps the regularised models in calm quarters (0.87 to 0.91). It was not chosen, because the design had named the expanding window.

## 6. CPI

Reference: `ar` at the start of the quarter, `mean4` (the average of the last four quarters) after it.

| Model | Start of quarter | + month 1 cards | + month 2 | Day before release |
|---|---|---|---|---|
| `mean` | 1.02 / 1.02 / 1.29 | 1.11 / 1.06 / 1.61 | 1.11 / 1.06 / 1.61 | 1.11 / 1.06 / 1.61 |
| `ar` | 1.00 / 1.00 / 1.00 | 1.04 / 1.04 / 1.09 | 1.04 / 1.04 / 1.09 | 1.04 / 1.04 / 1.09 |
| **`bridge_fuel`** | 1.09 / 0.97 / 0.95 | **1.77 / 0.83 / 0.85** | **1.19 / 0.86 / 0.80** | **1.09 / 0.87 / 0.79** |
| `bridge_multi` | 1.03 / 0.86 / 1.11 | 1.75 / 0.91 / 1.09 | 1.22 / 0.87 / 1.10 | 1.08 / 0.85 / 1.08 |
| `phillips` | 1.02 / 1.02 / 0.95 | 1.03 / 1.00 / 0.94 | 1.03 / 1.00 / 0.94 | 1.03 / 1.00 / 0.94 |
| `midas` | 1.07 / 1.00 / 1.26 | 2.12 / 0.96 / 1.57 | 1.23 / 0.93 / 1.53 | 1.31 / 0.93 / 1.54 |
| `ridge` | 1.03 / 0.95 / 1.13 | 2.29 / 0.85 / 1.45 | 1.11 / 0.80 / 1.31 | 0.92 / 0.80 / 1.20 |
| `lasso` | 1.01 / 0.99 / 1.27 | 2.16 / 0.84 / 1.56 | 1.04 / 0.83 / 1.33 | 0.99 / 0.84 / 1.29 |
| `ens_mean` | 1.00 / 0.96 / 1.08 | 1.42 / 0.87 / 1.20 | 0.96 / 0.82 / 1.13 | 0.94 / 0.82 / 1.08 |

- Reference RMSE after the start: 0.47 development, 0.38 without the exceptional quarters, 0.43 holdout.
- **No candidate.** The regularised models and ensembles did well in calm quarters and then lost in the holdout, when inflation left the range they had learned.
- **`bridge_fuel` is the lead to follow.** It is the only model that wins in calm quarters and in the holdout at every origin. It fails on all development quarters because of June 2020, when nobody drove and fuel spending fell far more than prices.
  It stays `experimental`: the rule was fixed before, and dropping the quarter that hurts it would be choosing the answer. Its stored nowcasts will show, from January 2027.
- No monthly price data is held. That limits every CPI model here more than the choice of model does.

## 7. Comparison of families

| Family | Result |
|---|---|
| Benchmarks | Best or not distinguishable from the best everywhere. Unemployment: "no change" is the reference at every origin; no other model qualifies |
| Bridge | Best of the rest. Fuel for CPI is the lead |
| MIDAS | Weak and unstable: holdout ratios from 0.89 to 1.57 |
| Dynamic factor | Best in 2020 and 2021, worst of its peers in calm quarters |
| Ridge, lasso, elastic net | Never far from the average, because the penalty shrinks them to it |
| Ensembles | Safest choice among models; still not better than the reference |
| LightGBM, XGBoost, deep learning | **Not run.** 29 to 92 training rows cannot support them |

## 8. Regimes

- **Rule shown on the page**: December 2025 recovery, March and June 2026 expansion, September 2026 slowdown. "Contraction" is this project's word for falling output. New Zealand has no official recession dates.
- **No growth model qualifies.** Every model must beat a single average on fit and on prediction, and its call at the time must match its later view in 80% of quarters.

| Model, growth since 1987 | BIC | Predictive score | Agreement | Qualifies |
|---|---|---|---|---|
| One average | 445.3 | -1.458 | | |
| Two states | 430.9 | -1.426 | 0.67 | no |
| Three states | 439.4 | -1.613 | 0.71 | no |
| Two states with one lag | 427.1 | -1.405 | 0.76 | no |

- The two-state fit describes growth better, but what it separates is **turbulent from calm** (spread 2.3 against 0.7 points), not weak from strong growth. Its real-time calls were often reversed. In December 2024 it gave a 94% chance of the
  turbulent state; with later quarters in hand it says 4%. The page therefore shows no probability at all.
- **Inflation**: no model qualifies (agreement 0.43 to 0.66). By rule, annual inflation is above the 1% to 3% band and rising (3.7%).
- Change points in average growth: December 1992. In inflation: June 2021 and December 2023. These are retrospective.

## 9. Uncertainty

80% ranges come from each model's own past errors, one target at a time.

| Shown forecast | Ranges that held the result | Average width |
|---|---|---|
| GDP, `mean`, month 2 on | 32 of 43 (74%) | 1.72 points |
| GDP, `ens_median`, start of quarter | 31 of 42 (74%) | 1.69 |
| CPI, `mean4` | 34 of 43 (79%) | 1.04 |
| CPI, `ar`, start of quarter | 31 of 42 (74%) | 1.27 |
| Unemployment, `last` | 36 of 43 (84%) | 0.60 |

All are inside the band expected of a true 80% range with this few forecasts, which is wide: 29 to 39 of 43. A GDP range of about one point either way covers both a fall and strong growth, and the page says so.

## 10. Latest nowcasts

December 2026 quarter, as of 28 December 2026, with cards to November. All three are benchmarks, because no model qualified.

| Target | Nowcast | 80% range | Out on | Moved this quarter |
|---|---|---|---|---|
| GDP, quarterly change | 0.6% | -0.5% to 1.6% | 18 March 2027 | 0.59 to 0.58 with GDP on 17 December |
| CPI, quarterly change | 0.9% (4.0% annual) | 0.4% to 1.5% | 27 January 2027 | 1.00 to 0.92 with CPI on 22 October |
| Unemployment rate | 5.7% | 5.4% to 6.0% | 3 February 2027 | 5.6 to 5.7 with the labour release on 4 November |

Experimental models differ: the factor model gives 0.0% for GDP, and `bridge_fuel` 0.6% for CPI (3.8% annual). These are the first stored forecasts with an answer still to come.

## 11. The dashboard

- `/econometrics`, "Nowcasts" in the menu, on the local server only: overview, momentum, regimes, laboratory, revisions. It is behind the same loopback gate as `/briefing`, and in no snapshot or public route.
- `/briefing` gains a "Nowcasts" section. It states a nowcast only from a candidate or proven model; otherwise it says that no model passed, or that one passed and could not be used. The local language model never reads a nowcast. (The design allowed proven ones; the code is stricter.)
- Screenshots (light, dark, phone) are in `data/phase-5b/`, which git ignores. They were made on a copy with every institution's documents removed.

## 12. Independent verification

Separate environment and scripts: [benchmarks/econometrics](../benchmarks/econometrics/README.md).

| Check | Result |
|---|---|
| Second implementation from the design alone, no shared code (`reproduce.py`): benchmarks, `bridge_cards`, `bridge_fuel`, all ensembles, errors, tests, coverage | Every forecast equal, largest difference 1.4e-13 |
| statsmodels and scikit-learn in place of the package's estimators (`estimators.py`) | All 42 model and target pairs equal, largest difference 5.8e-10 |
| Every figure not yet out replaced by nonsense in the database (`leakage.py`) | 232 of 232 forecasts unchanged; changing one known figure was noticed in 22 of 22 |
| Regime likelihood and probabilities against statsmodels | Equal to 1e-13 at the same parameters |
| Regime search against statsmodels and random restarts | **Defect found and fixed**, below |
| Deliberate faults put in the code | 14 of 14 caught by the tests. The first round caught 11; the tests for penalty choice, the sign of an error and the language model's input were too weak and are now stricter |

**The defect.** The two-state growth model had stopped at a lower peak of its likelihood (-199.52; the best is -198.43), so the first run called it supported, with "slower" and "faster" growth states. The search now also uses 30 random
starts from a fixed seed. For two states it reaches the best known peak in every sample tried. **For three states it can still fall short by up to 0.9 in a few shorter samples.** That model is rejected by a wide margin, so no conclusion rests on it.
Regimes enter no forecast: the GDP, CPI and unemployment results are identical before and after. The page also used to show an unqualified model's probability in one place; it now gives none.

**Review.** Five automatic Codex reviews of PR #76 led to eight findings, all fixed; [section 13](#13-robustness-audit) covers the last two and what followed. The first four Codex reviews found six more faults, all fixed with tests. One was look-ahead: in the rebuilt revision path, two weighted ensembles used errors of results published later in the quarter. The backtests did not, and
neither ensemble was shown; the path values moved by less than 0.001 points. `leakage.py` had missed it because it tests the backtests, not that path. The others: a corrected release was missing from the revision path, and choosing "Untouched years" with no such results would
have stopped the page; and one card industry published a month behind the others would have stopped every new nowcast, leaving the last ones in place.
Two of the last ones were of that same kind (a gap or a short history in one series), so 77 damaged copies of the synthetic data were run: that found two more, now fixed, and all 77 finish. The held figures have no such damage, and the results are identical. No person has reviewed the phase. The second implementation has the same author as the first.

## 13. Robustness audit

Five review rounds in a row had found one kind of fault: a gap, a short history or a missing value in one optional series stopped everything. So the whole chain was audited, from the
figures read to the page, with 13 kinds of damage to each of 20 series, whole runs on 14 damaged or thin datasets, and three independent reviews, each by a separate agent without the author's context.

**Causes, and what changed**

| Cause | Change |
|---|---|
| Inputs were prepared together, so one bad series took all models with it | Each series is prepared when a model asks for it. A model that does not read a damaged series gives the same forecast to the last digit |
| "Not enough data" had several forms: `ValueError`, `KeyError`, division by zero, not-a-number | One exception, `NotEnoughData`, names the reason in the log. Anything else still fails loudly |
| A diagnostic could stop the nowcasts | Growth, inflation and card momentum fail one at a time, are logged in full, and the page says which one broke |
| A run was stored before its nowcasts | Both are stored in one transaction, or neither |
| Missing results were shown as bad ones, or as zero | "Cannot be compared" is a reason of its own. The command prints `n/a`, and JSON keeps `null` |
| An origin was judged by card months alone | It must also hold the target's last result, and each model the inputs its tests had |

**Faults that could have made a false statement**, all found on synthetic data, none in the stored results:

- For about a week each quarter, two months of cards are out and the last GDP is not. A GDP model that passed would have vanished, with a wrong reason.
- A passed model kept its standing and its range on inputs months older than any test had.
- When the leading candidate could not be worked out, the page and the briefing said that no model had passed.
- The page counted days with all copies held as "forecasts made from the figures as they stood". The backtest never reads those copies.
- A nowcast stored after its result was out could count as evidence if that release had been missed. So could one that read more, or less, than its origin's tests had.
- Fixed sentences ("nothing here is proven") would have stayed after a model was proven.

**Evidence**

| Check | Result |
|---|---|
| Complete figures, old code against new: 28,448 numbers on synthetic data and 29,522 on a copy of the held figures | All identical. One diagnostic model, never shown, loses its range in a January test case whose data lacks the December cash rate |
| Old faults put back one at a time | 40 of 40 backend and both page faults caught. On the way, tests that proved nothing were found and rewritten: the empty holdout, the run a new quarter is added to, inputs one period late, and the run the page asks for |
| `reproduce.py`, `estimators.py`, `leakage.py` on a run of the audited code | Same results as in section 12. The third review then changed only standings, ranges and evidence, not a forecast |
| Model selection | The holdout was not used to choose or tune anything |

**Known limits**: in that same week the unemployment models that read GDP (`ridge` and the ensembles) are not shown as passed, because their tests knew it; evidence at the origin with three months
of cards can only be made in the days between that release and the CPI, 1 to 15 a quarter; an ensemble disappears while one member cannot be worked out; the order in which copies were last put in use has no timestamp, so a path cannot show the day a correction was taken back.

## 14. Commands

```sh
cd /path/to/repo                                             # the data folder is relative to the repository root
nzstats research econometrics --readiness                    # data audit and development results; read only
nzstats research econometrics --target cpi --holdout         # with the quarters from March 2022
nzstats serve --no-scheduler                                 # then open /econometrics; the run is stored the first time
```

The checks are listed in the [benchmark's README](../benchmarks/econometrics/README.md).

## 15. Regression evidence

| Suite | Result |
|---|---|
| Backend | 8,993 passed (8,330 before this phase); lint and format clean |
| Frontend unit | 763 passed (727 before); types, lint and build clean; API types unchanged on regeneration |
| Dashboard in a browser, two workers | 246 passed, 9 skipped |
| Synthetic research page | 18 passed, 3 skipped |
| Public static site | 324 passed, 96 skipped |

With five parallel browsers on the same machine, 3 to 5 dashboard tests time out waiting for a page heading, different ones each time. Main at `63a0b6e` also fails one of them that way (three specs run), so this load limit is older than the phase.

While a nowcast run is working, the local server still answers: usually within 0.1 seconds, 1.3 seconds at worst.

**Before the first start on the owner's data**: the database is at schema 17 and new code moves it to 20 when it opens. Take a backup first:

```sh
nzstats backup --bundle ~/nzstats-before-5b && nzstats verify-backup ~/nzstats-before-5b
```

This phase ran on copies only. The owner's database was not opened with the new code.

## 16. Limits

1. Backtests are pseudo real time. Revised and seasonally adjusted figures flatter every model that uses them. The CPI is not revised, so its benchmarks gain nothing from this.
2. 19 holdout quarters detect only large differences. "Not distinguishable" is not "equal".
3. The author knew recent economic history, so the holdout was unseen by the models but not blind.
4. Release delays are the longest seen in 2026, applied to earlier years.
5. Ranges assume that past errors resemble future ones. Breaks violate that.

## 17. Phase 5C

In order of expected value:

1. **Selected price indexes** (monthly: food, fuel, rents, travel). The calendar lists them; no adapter reads them. They cover much of the CPI and arrive before it. ~~The monthly CPI starts with April 2027, out on 27 May 2027.~~ **Corrected 29 December 2026:** April and May 2027 are transitional, unofficial reports (28 May and 29 June 2027). The first official monthly CPI is June 2027, out on 29 July 2027. The prices are read since Phase 5C ([report](phase-5c-inflation-intelligence.md)).
2. **Let time pass.** Stored nowcasts make real-time evidence. Eight per origin need two years. Report them each quarter; do not refit to the holdout.
3. **Follow `bridge_fuel`** as it is. A version with price per litre, not spending, needs a new design version and new quarters.
4. **More copies**: older Stats NZ releases, if archived files can be had within the crawl rules, would turn part of the backtest into real time.
5. **Retail trade, building consents and business surveys** for GDP, only after 1.
6. Compare with Reserve Bank and bank forecasts when each has at least 8 results. Not before.
