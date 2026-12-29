# Phase 5C: monthly prices, probabilistic forecasts and a prospective test (29 December 2026)

Branch `feat/phase-5c-inflation-probabilistic` from main `0b2cd95`. Design, committed before any model code:
[2026-12-29-phase-5c-experimental-design.md](superpowers/specs/2026-12-29-phase-5c-experimental-design.md). Plan:
[2026-12-29-phase-5c-inflation-and-prospective.md](superpowers/plans/2026-12-29-phase-5c-inflation-and-prospective.md).
Source page: [selected-price-indexes.md](data-sources/selected-price-indexes.md).

## 1. Verdict

**Adding up official monthly prices looks much better than the simple rule for CPI. It is not proven, and nothing here can prove it yet.** Every past quarter had been
seen before this phase. The page therefore still shows the Phase 5B benchmark as the forecast, and shows the new estimate beside it, marked experimental.
**GO for local use.**

| Question | Answer |
|---|---|
| Do monthly prices help to forecast CPI? | On past quarters, yes. With two months known the error of `components` is 0.60 of the simple rule's, with three 0.51 (adjusted p 0.045 and 0.015, exploratory). It was closer in 33 and 34 of 40 quarters |
| Do fuel prices beat fuel spending, the Phase 5B lead? | Not established (adjusted p 0.44) |
| Do Bayesian models help? | A little. `bayes_prices` has 0.92 to 0.96 of the error of the same regression without a prior. The simple sum of prices beats both |
| Can we give honest ranges? | Yes at 50% and 80% for the figures shown, at 95% for three of them. These are past hit rates, not guarantees |
| Can we give chances of events? | Three of four. The chance that unemployment rises is withheld: it does no better than the past frequency |
| Has any model been tested on results nobody had seen? | **No.** 40 forecasts wait on the test copy. The first CPI result is due on 27 January 2027 |
| Did Phase 5B change? | No. Its stored run and nowcasts are identical to the last digit |

## 2. Monthly prices: coverage

Prices of November 2026, from the official release. Ten groups that do not overlap hold **46.5% of the CPI basket**. Together they fell 0.9% on the month and rose 5.4% on the year.

| Group | Month | Year | | Group | Month | Year |
|---|---|---|---|---|---|---|
| Petrol | -7.8% | 25.0% | | Electricity | 0.1% | 9.4% |
| Diesel | -7.3% | 54.1% | | Gas | 0.7% | 9.4% |
| Food | 0.5% | 3.2% | | Domestic flights | -6.7% | 16.9% |
| Alcohol and tobacco | -0.3% | 1.8% | | International flights | -3.2% | 9.0% |
| Rents | 0.1% | 0.1% | | Accommodation | -0.5% | 7.0% |

- **The other 53% is not measured by month.** It holds most services, household goods, health, education, insurance, rates and building costs. The page and every estimate show this share.
- **A trap in the file**: before 2020 to 2024 four groups repeat one quarterly figure for three months. Reading that as a month shows a model the future. The code refuses it.
- 34 releases were read, one request each 10 seconds or more. They showed three oddities that would have blocked the new adapter; see the source page. Only food can block a release.

### Monthly CPI

| Release | Date | Status |
|---|---|---|
| CPI, December 2026 quarter | 27 January 2027 | official, quarterly |
| CPI, March 2027 quarter | 23 April 2027 | official, quarterly |
| April 2027 | 28 May 2027 | transitional, **unofficial** |
| May 2027 | 29 June 2027 | transitional, **unofficial** |
| June 2027 month and quarter | 29 July 2027 | **first official monthly CPI**; the quarterly CPI continues |

This corrects the Phase 5B report. `adapters/cpi/releases.py` tells the three kinds apart. A transitional report is never read as a quarterly CPI, retried every day or raised as a fault.
The monthly file does not exist yet, so no adapter for it was written. No monthly CPI is estimated or interpolated.

## 3. Method for CPI

`components` estimates nothing by regression:

1. Take each group's official monthly prices for the quarter.
2. Fill the missing months: fuels stay where they are, other groups move as that calendar month usually did over five years.
3. Weight each group by its share of the basket, updated for price changes since the last official weights.
4. For the rest of the basket use its average of the last four quarters plus its usual seasonal deviation.

The page shows each group's contribution, the size and forecast of the rest, and how far the models disagree. The full list of 15 models is in section 5 of the design. Every model that reads a price is
left out, by name and with the reason, when that price is missing.

## 4. The pre-registered specification

`infl-design-1` was committed in `6da7074`, before the adapter and the models. It fixes five hypotheses, models, origins, ranges, events, minimum samples and reading rules. Three kinds of result are never mixed:
**A** exploratory (past quarters, all seen before), **B** the finished Phase 5B evaluation (its holdout is spent and was not used again as a test), **C** prospective (forecasts stored before a result). Only C can promote a model.

Departures, all logged there: seven clarifications before any result, and one change after the first run. That change makes the rule for chances of events stricter; it withheld one of them.

| Hypothesis | Result |
|---|---|
| H1 `components` beats `mean4` with two and three months known | Supported, exploratory: p 0.045 and 0.015 after Holm |
| H2 petrol prices beat fuel card spending | Not established: p 0.44 |
| H3 the prior helps | Yes, by 4 to 8% of the error. Not tested for significance |
| H4 ranges hold as often as stated | Yes for the figures shown, at 50% and 80% |
| H5 no chance of an event beats its past frequency | Rejected for three events, kept for unemployment |

## 5. Benchmarks and challengers

Class A, 40 quarters, December 2016 to September 2026. Each cell is the RMSE divided by that of the simple rule (`ar` with no month known, `mean4` after). In brackets: without March 2020 to December 2021, and since March 2022.

| Model | No month known | One | Two | Three |
|---|---|---|---|---|
| `components` | 0.94 (0.90, 0.93) | 0.67 (0.67, 0.75) | **0.60** (0.57, 0.59) | **0.51** (0.46, 0.47) |
| `comb_prices` | 0.99 (0.92, 0.95) | 0.72 (0.63, 0.68) | 0.66 (0.57, 0.58) | 0.56 (0.48, 0.49) |
| `bayes_prices` | 1.03 (0.98, 1.01) | 0.78 (0.66, 0.70) | 0.69 (0.59, 0.59) | 0.60 (0.52, 0.54) |
| `comb_bench` | **0.90** (0.83, 0.82) | 0.74 (0.70, 0.71) | 0.71 (0.69, 0.67) | 0.69 (0.66, 0.65) |
| `bridge_prices` | 1.07 (1.03, 1.06) | 0.81 (0.69, 0.73) | 0.74 (0.63, 0.65) | 0.65 (0.57, 0.61) |
| `ridge_prices` | 1.14 (1.18, 1.23) | 0.86 (0.73, 0.73) | 0.74 (0.68, 0.66) | 0.66 (0.65, 0.61) |
| `bridge_petrol` | 1.06 (1.03, 1.05) | 0.90 (0.80, 0.81) | 0.88 (0.81, 0.84) | 0.87 (0.81, 0.84) |
| `bayes_ar` | 1.10 (1.05, 1.05) | 1.08 (0.99, 0.95) | 1.08 (0.99, 0.95) | 1.08 (0.99, 0.95) |
| `dlm_level` | 1.04 (1.06, 1.07) | 1.16 (1.20, 1.28) | 1.16 (1.20, 1.28) | 1.16 (1.20, 1.28) |

- `components` with three months known: RMSE 0.250 points against 0.490, mean absolute error 0.181, bias -0.05. Without the quarter that matters most (June 2021) the ratio is 0.55, not 0.51.
- The gain comes from arithmetic, not estimation. More flexible models did worse. This is why no further model was tried.
- **What flatters these numbers.** The author knew the history. Eight of the ten groups were not public by month before October 2023. Regressions with fewer than 20 rows have no forecast in some early quarters, and each ratio uses the quarters both have.
- The frozen Phase 5B `bridge_fuel` was not changed. On these 40 quarters its ratio is 1.78, 1.17 and 1.07 with one, two and three months known.

### The December 2026 quarter, with prices to November

| | Quarter | Year | 80% range, quarter |
|---|---|---|---|
| Shown: `mean4`, the Phase 5B rule | 0.9% | 4.0% | 0.3 to 1.5% |
| Experimental: `components` | 1.5% | 4.6% | 1.1 to 1.9% |
| All models together | 0.3 to 1.5% | | |

The gap is a real disagreement. The result on 27 January 2027 is the first fair test.

## 6. Vintages

What a forecaster could have seen, by kind of evidence. *Captured* means copied within a week of its release.

| Series | Releases held | Captured | Change after first publication |
|---|---|---|---|
| GDP growth | 3 | 0 | 7 quarters seen: 0.19 points on average, 0.60 at most (December 2024) |
| CPI | 4 | 1 | none in 2 quarters |
| Unemployment | 3 | 1 | 13 quarters seen: 0.04 points on average, 0.10 at most |
| Card spending | 4 | 2 | see the ECT page |
| Monthly prices | 1 | 0 | nine of ten groups never changed in 34 releases |

The change column used older releases read into a copy. They are not in the owner's database.

- **All backtests are pseudo real time.** No past forecast is a real-time result, and none is called one.
- Older layouts stop a longer history: 23 older GDP and 21 older labour releases were refused by the present adapters. New adapters for them are on the roadmap.
- A stored forecast keeps the fingerprint of the figures it used. Later figures never change it.

## 7. The prospective test

Migration 021 adds an archive (`research_prospective_state`, `_forecast`, `_check`). Triggers refuse any change to a stored forecast.

```text
dashboard opened ─ on-open check ─ new figures? ─ one set of forecasts, stored once ─ result published ─ compared with the first figure
```

- **No approval, no scheduler, no button.** The step runs after the Phase 5B nowcasts, and does nothing when the figures are the same.
- Each forecast keeps its time, quarter, months known, model and version, value, quantiles, fingerprint of the inputs, and whether it counts with the reason if not.
- It counts only if made before the release time in the official calendar, with every price it reads as complete as in the tests. Otherwise it also states no range. The last one before a result counts; a quarter counts once.
- The error uses the first published figure. A correction or revision is shown beside it.

| Quarters at one origin | What may be said |
|---|---|
| under 8 | each result, and "too few to judge" |
| 8 | average errors; `supported` if both beat the simple rule |
| 20 | hit rate of the ranges |
| 30 | a formal test. Only then "better" |

Eight quarters at one origin take until about early 2029. **To count for the December 2026 quarter the dashboard must be opened with this version before 10:45 on 27 January 2027.**

## 8. Ranges

Seven ways of making a range were compared by replaying history, each forecast using only errors known on its day. Family shown: the best score among those whose hits fit both the 50% and 80% level.

| Figure | Family | 50% range held | 80% | 95% |
|---|---|---|---|---|
| CPI, simple rule, two months known | `robust` | 16 of 43 | 34 of 43 | 21 of 23 |
| CPI, `components`, one month | `gaussian` | 12 of 20 | 16 of 20 | no range |
| CPI, `components`, two months | `conformal` | 11 of 20 | 17 of 20 | no range |
| CPI, `components`, three months | `student_t` | 11 of 20 | 16 of 20 | no range |
| GDP, `mean` | `student_t` | 19 of 43 | 33 of 43 | 21 of 23 |
| Unemployment, `last` | `adaptive` | 25 of 43 | 36 of 43 | 23 of 23 |

- 20 checked quarters is a weak test: a range that truly holds 60% of the time would often pass as 80%. The page gives the counts, not only the word "supported".
- `bayes_prices` and `bridge_prices` have 17 to 19 checked quarters, one short of the minimum. They get **no range**, also not from their posterior.
- 95% needs 40 past errors. `components` has none.
- The family was chosen on the quarters it is judged on, which flatters it slightly. The archive will judge the stored ranges.
- **Kinds of uncertainty are kept apart**: past errors (shown as the range), one model's posterior, disagreement between models, and data revision. No conformal guarantee is claimed: the errors are not exchangeable.

### Chances of events

| Event, next result | Chance | Brier score | Past frequency's score |
|---|---|---|---|
| Annual inflation above 3% | 95% (the stated maximum) | 0.046 | 0.272 |
| Annual inflation eases | 25% | 0.171 | 0.263 |
| GDP falls | 21% | 0.150 | 0.161 |
| Unemployment rises | **withheld** | 0.255 | 0.262 |

The family used for the chances was picked on the same history, a small advantage. The unemployment thresholds use revised figures. A recession, a cash rate decision and any event over two quarters never get a chance here.

## 9. Bayesian models

| | `bayes_prices` | `bayes_ar` |
|---|---|---|
| Likelihood | Normal regression of the CPI change on five weighted price changes, `mean4`, a constant | Normal regression on the last four changes |
| Prior | Price coefficients N(1, 0.5²): a weighted price change passes through one for one | Lag `k` N(0, (0.3/k)²): shrink to the mean |
| Computation | Exact (conjugate); agrees with numerical integration to 8 × 10⁻¹³ | the same |
| 95% of the prior's quarters | -0.8 to 2.1%. Observed: -0.5 to 2.0% | -0.7 to 1.9%. Observed: -0.5 to 2.2% |
| Repeated histories: spread, largest rise, largest fall | fit | fit |
| Repeated histories: memory of the errors | **does not fit** (2% tail) | fits |
| Prior spread halved, doubled | error moves by 4% or less | by 5% or less |

- The prior is **narrower than the design asked for** (it wanted -3 to 5%). It holds every quarter seen since 2011 but would be surprised by a rise like that of the 1980s.
- `bayes_prices` leaves out that its errors follow each other. Its own ranges are therefore too sure of themselves. This is one more reason why no posterior range is shown.
- `dlm_level` is a drifting mean with fixed discounts. It lost to the simple rule.
- A Bayesian VAR was not built: 21 coefficients on 60 quarters, and its joint chances could not be tested.
- **Assessment:** the prior helps a small regression. It does not beat adding up prices. Keep it as a comparison only.

## 10. Dashboard and briefing

- `/econometrics` has two new tabs. **Inflation**: monthly prices, what drives the estimate, the unexplained part, all models, ranges and chances. **Track record**: forecasts waiting for a result, forecasts judged, what was left out and why, and how much history was seen as it stood.
- Local only, behind the same internal gate. Not in `netlify.toml`, `ROUTE_META` or any snapshot. A price release has no analysis page.
- The briefing (`briefing-3`) adds the month's prices, the stored forecast, the price-based estimate marked experimental, and how earlier forecasts did. Code writes every number, and each sentence is checked against the database again. The local model does not get price facts.
- Commands: `nzstats research inflation` (prices and comparison, read only) and `nzstats research track-record`.
- Screenshots (light, dark, phone) are in `data/phase-5c/`, which git ignores. They were made on a copy with every institution's documents removed.

## 11. Independent verification

Scripts and how to run them: [benchmarks/inflation/README.md](../benchmarks/inflation/README.md).

| Check | Result |
|---|---|
| Seven models written again from the design, 150 to 160 forecasts each | agree to 1.6 × 10⁻¹⁴ |
| Comparisons, adjusted p-values | 180 of 180 the same |
| Ranges: 49 sets of forecasts, 299 combinations | same hits, same scores, same choice |
| Figures not yet out replaced by nonsense, 14 origins | 210 of 210 forecasts and 474 of 474 ranges unchanged. A changed known figure was noticed every time |
| One price series removed or multiplied by ten | only models that read it change: petrol 7 of 15, other always-monthly groups 6, the rest 3, domestic air 0 |
| Faults put into the code on purpose | 21 of 21 caught by the tests. Three needed a new test first |
| Briefing sentences on a copy | 30 of 30 facts recalculated; 5 of 5 planted wrong sentences caught |

Not reproduced a second time: `ridge_prices`, `comb_bench` by itself, and the scores of the events.

**Found on the way**: the first comparison disagreed for `bayes_ar`. Phase 5B gives a missing lag (the December 2010 quarter, removed for the GST rise) the median of its column. That rule is in the code and was not in either design. It is recorded here.

This is a second implementation by the same author, not an outside review.

## 12. Regression evidence

| Suite, 29 December 2026 | Result |
|---|---|
| Backend tests | 9,197 passed, 0 failed (8,993 before this phase) |
| Frontend tests, type check, build | 778 passed (763 before); clean |
| Dashboard browser tests, two workers | 255 passed, 9 skipped |
| Synthetic research browser tests | 18 passed, 3 skipped |
| Public static site browser tests, with visual parity | 324 passed, 105 skipped |
| Phase 5B on a copy | stored run and nowcasts identical to the owner's database; second implementation agrees to 1.4 × 10⁻¹³ |
| Public snapshot exported from a copy with real official data | valid, 283 files; no monthly price series and no stored forecast in it |

Skipped browser tests are those written for another mode or screen size.

Defects found by these checks and fixed before this report:

- Collecting a price release blocked every export of the public site, because the release was announced as having an analysis. Collected and explained releases are now two sets.
- The full research rollback script left the new tables behind.

The Codex review of PR #77 found four more, all fixed test-first (`prosp-3`). None of the 40 forecasts on the test copy changed:

- A forecast made from late prices was marked as not counting, but still stated a range with the record of the tests.
- Only the five always-monthly groups were checked. A late electricity price, say, left `components` and its two averages counting.
- The briefing would have said that no forecast had a result yet when results existed for forecasts without a stated range. Results and ranges are now counted apart.
- If Phase 5B ever chooses a CPI model that this phase does not make again, such as `ridge`, its forecast would have been missing from the archive. It is now stored as Phase 5B made it, and the page names it.

One browser test failed once on GitHub: a forced click on a hidden input missed when the page moved. Three tests now click the visible label.

## 13. Delivery

Commits on the branch, each tested: design and plan; adapter; models; archive, ranges and events; routes, on-open step and commands; pages; briefing; fixes from real files; audit; publishing fix; this report.
One pull request. Not merged, not deployed. The owner's database was not opened with the new code. The first start after a merge applies migration 021 and reads the newest price release on its own.

There is no `AGENTS.md` in this repository, so only `CLAUDE.md` was updated.

## 14. Limits, and Phase 5D

1. One author, one country, 40 quarters, all seen before. Class A results are descriptions.
2. The weights are official at four dates; between them they are updated by price only. New weights stop the component models until they are entered.
3. Half of the basket is forecast by its own past. A shock there (local rates, insurance, health charges) is missed.
4. Domestic air transport is left in the rest until eight quarters on the 2024 weights are out.

Phase 5D, in order of expected value:

1. **Let results arrive.** Report the archive after each release. Do not tune to it. First: 27 January, 3 February and 18 March 2027.
2. **Read the monthly CPI** once its file exists (28 May 2027 unofficial, 29 July 2027 official). It measures the missing half and makes most of section 3 unnecessary. New design version.
3. **Quarterly-only groups**: insurance, local rates and construction change on known dates. Test a seasonal rule for each against the present single rule, on new quarters.
4. **Older layouts** of GDP and labour releases: 44 refused releases would turn part of the backtest into tests on published vintages.
5. **Activity data for GDP** (retail trade, building consents, business surveys). GDP has no model better than its mean.
6. Compare with Reserve Bank and bank forecasts when each has eight results.
