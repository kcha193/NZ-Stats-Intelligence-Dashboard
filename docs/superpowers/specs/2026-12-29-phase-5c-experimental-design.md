# Phase 5C research design, fixed before any model was run

Design version `infl-design-1`, 29 December 2026. Source: the owner's Phase 5C brief. Committed before any 5C model code existed. A later change needs a
new version and an entry under [Changes](#changes). The Phase 5B design (`econ-design-1`) stays as it is and is not edited.

**What was already known.** All Phase 5B results, including its holdout (March 2022 to September 2026). The author has read them. Before this file was
written, only the new files' structure was inspected: coverage, repeated figures, weights and the arithmetic of aggregation. No 5C forecast had been made.

## 1. Three kinds of result, never mixed

| Class | What it is | What it can support |
|---|---|---|
| **A. Exploratory** | Every 5C model on past quarters, all of which had been inspected | A description. No model is promoted by it |
| **B. Phase 5B evaluation** | The stored 5B backtest and its spent holdout | What 5B said. It is not run again as a test |
| **C. Prospective** | Forecasts stored before the result was published, from 28 December 2026 on | The only evidence that can promote a 5C model |

## 2. Hypotheses

- **H1** Directly observed prices beat the simple rule: `components` has a lower squared error than `mean4` for quarterly CPI at `h2` and `h3`.
- **H2** Fuel prices beat fuel spending: `bridge_petrol` has a lower squared error than the frozen 5B `bridge_fuel` at `h1`, `h2`, `h3`.
- **H3** A prior taken from the accounting identity helps in a short sample: `bayes_prices` beats `bridge_prices`.
- **H4** Ranges from past errors hold the result as often as stated, for the benchmarks shown, at 50% and 80%.
- **H5** No probability of an economic event beats the event's own past frequency. (The null. A probability is shown only where this fails.)

H1 and H2 are the primary family: five comparisons, adjusted by Holm. Everything else is secondary.

## 3. Targets and origins

Main target: change of the unadjusted all groups CPI on the previous quarter. Annual inflation is derived from it, never modelled. GDP and unemployment keep
their 5B models; they enter only sections 7 to 9. Origins `h0` to `h3` are those of 5B, counted by months of the quarter known.

A selected price index counts as known **19 days** after its month (the longest delay in the stored calendar). Card data takes 26, so at every 5B origin the
price months are known too, and 5B and 5C forecasts can be compared pair by pair.

## 4. Price data

Ten components that do not overlap, from *Selected price indexes*, with the class weight of the official CPI workbook, table 8:

| Component | Monthly series | Monthly from | Measured monthly from | Weight, Dec 2024 |
|---|---|---|---|---|
| Food | `SE901` | 1960-01 | 1960-01 | 18.45 |
| Alcohol and tobacco | `SE902` | 2011-06 | 2011-06 | 5.31 |
| Rents (stock) | `SE9041S` | 2006-12 | 2006-12 | 11.21 (class `SE9041`; the monthly series leaves out part of it) |
| Electricity | `SE904501` | 2011-06 | **2024-10** | 2.66 |
| Gas | `SE904502` | 2011-06 | **2021-04** | 0.35 |
| Petrol | `SE9072020000` | 2011-06 | 2011-06 | 3.50 |
| Diesel | `SE9072030001` | 2011-06 | 2011-06 | 0.44 (class of other vehicle fuels) |
| Domestic air transport | `SE907303` | 2015-06 | 2015-06 | 0.51 |
| International air transport | `SE907304` | 2015-06 | **2020-10** | 1.90 |
| Accommodation services | `SE9096` | 2017-06 | **2022-01** | 2.68 |

- **Repeated figures.** Before the dates in bold, the file repeats one quarterly figure for all three months in many quarters. Month 1 then already holds the
  whole quarter. A model that used it would see the future. Such a component is used by month only from the date shown; before it, only its complete quarters.
- **Weights** exist for June 2014, September 2017, June 2020 and December 2024. A base counts from the quarter after it, and an origin may use it only once the CPI
  of that first quarter was out. Between reviews a share is price-updated: `share = weight × (component / component at base) / (all groups / all groups at base)`.
- Checked before this design: the 11 official groups with these weights give the published headline to 0.03 points on average and 0.10 at most.
- Before the first *Selected price indexes* release (October 2023) most of these series were not public by month. Rents and food were. **All history here is
  pseudo real time**, and for the other eight components no forecaster could have used it before then.
- If the shares printed in a new release differ from the ones held here, the component models stop until the new base is entered. They never use old weights in silence.

## 5. CPI models

Training rows from the September 2011 quarter. At least 20 rows. First target December 2016, last September 2026: 40 quarters. Row removal, seasonal means and the missing
December 2010 quarter as in 5B. Every row is cut to the same pattern of known months as the forecast.

| Model | Definition |
|---|---|
| Frozen from 5B | `mean`, `mean4`, `ar`, `last`, `seasonal_last`, `bridge_fuel`. Same code, same training start (2003). Nothing is refitted or renamed |
| `bridge_petrol` | Least squares on petrol price change and `mean4`. A missing month keeps the last known level |
| `bridge_prices` | Least squares on `covered` and `mean4`. `covered` = sum of share × change over the five components measured monthly throughout (food, alcohol and tobacco, rents, petrol, diesel), less its seasonal mean |
| `components` | No estimated coefficient. Known months as published; missing months projected (fuels: unchanged; others: average change of that calendar month over the last 5 years held, else unchanged). The rest of the basket: mean of its last four quarters plus its usual seasonal deviation over up to 5 years. A component enters with 8 complete quarters and monthly measurement |
| `ridge_prices` | Ridge, 5B grid and validation, on petrol, diesel, food, rents, alcohol and tobacco, `mean4`, `last`, last non-tradable inflation |
| `bayes_prices` | Section 6 |
| `bayes_ar`, `dlm_level` | Section 6 |
| `comb_prices` | Equal average of `components`, `bridge_prices`, `bayes_prices` |
| `comb_bench` | Equal average of `components` and `mean4` |

**The unexplained part** is the rest of the basket: 53% of the weight in 2026. Its size, its forecast and its error are reported apart. An estimate that covers part of the basket is
labelled with its coverage and is never called CPI.

Not run: MIDAS and factor models on prices (a component's monthly path is already used directly), LightGBM, XGBoost and deep learning (at most 60 rows).

## 6. Bayesian models

All are conjugate, so the posterior and the predictive distribution are exact. No sampling is used; R-hat, effective sample size and divergences do not apply.

| Model | Likelihood | Prior and reason |
|---|---|---|
| `bayes_prices` | Normal regression of seasonally demeaned CPI on the five share-weighted price changes, `mean4` and a constant | Each price coefficient N(1, 0.5²): by the arithmetic of the index a share-weighted change passes through one for one. `mean4` N(0.3, 0.3²): inflation persists in part. Constant N(0, 0.5²). Error variance inverse gamma with 6 degrees of freedom and mean 0.3² |
| `bayes_ar` | Normal regression on the last four known demeaned figures and a constant | Coefficient of lag `k` N(0, (0.3/k)²), Minnesota shrinkage of a stationary series to its mean. Same error prior |
| `dlm_level` | Local level model of the demeaned series | Discount 0.9 for the level and 0.95 for the variance: a memory of about ten quarters. Start: mean 0, variance 0.3², 6 degrees of freedom |

- Checks: prior predictive (does 95% of the prior's range cover -3 to 5% a quarter without being absurd), posterior predictive (spread, largest move, first
  autocorrelation), and prior scale halved and doubled.
- **Deferred**: a Bayesian VAR. With 60 quarters and 3 variables at 2 lags it has 21 coefficients, and its joint distribution could not be tested. No event over two
  quarters, such as a technical recession, is therefore given a probability.

## 7. Distributions and ranges

From errors of the same model at the same origin whose results were out at the origin. Seven quantiles: 2.5, 10, 25, 50, 75, 90, 97.5%. Families:

| Family | Definition |
|---|---|
| `empirical` | Quantiles of past errors, added to the forecast |
| `gaussian` | Mean zero, spread = root mean squared past error |
| `student_t` | Mean zero, 5 degrees of freedom, scale by maximum likelihood |
| `robust` | Normal with 1.4826 × median absolute error |
| `conformal` | Absolute errors, rank `ceil((n + 1) × level)`, as in 5B |
| `adaptive` | The same with the level moved by 0.05 × (miss - target) after each result (Gibbs and Candès). For dependent data |
| `posterior` | The Bayesian models' own predictive distribution |

- Past errors needed: 20 for the 50% and 80% ranges, 40 for 95%. Fewer: no range.
- **Kinds of uncertainty.** Past errors contain innovation, parameter and part of revision uncertainty, mixed. The posterior holds innovation and parameter uncertainty of one model
  only. The spread between models is shown apart and called disagreement. Data revision is measured from stored vintages.
- **Measures**: coverage, width, interval score, weighted interval score (WIS), pinball loss, CRPS (`empirical`, `gaussian`, `student_t`, `posterior`), PIT histogram from 20 values. Each by
  target, origin, and in calm quarters, March 2020 to December 2021, and annual inflation above 3%, where a group has 8 quarters.
- A level is **supported** when it has 20 evaluated quarters and the number of hits is inside the central 95% of a binomial. This is unconditional historical coverage. It is not a guarantee
  and says nothing about a given regime. Conformal guarantees need exchangeable errors; these are not, so none is claimed.
- **Family shown**: the lowest mean WIS among families supported at 50% and 80%. It is chosen on the sample it is judged on, so its WIS flatters it a little. No supported family: no range.
- A 95% range is shown only if it is supported itself. Quantiles that cross are an error: the distribution is dropped.

## 8. Event probabilities

| Event | Definition |
|---|---|
| `gdp_falls` | Quarterly GDP change below 0 in the target quarter |
| `inflation_above_3` | Annual CPI above 3% in the target quarter |
| `inflation_eases` | Annual CPI below the last published annual figure |
| `unemployment_rises` | Unemployment rate above the last published rate |

A probability comes from the full distribution (`empirical`, `gaussian` or `student_t`, lowest CRPS) of the model shown. It is published only if **all** hold on past forecasts: at least
20 of them, at least 5 with the event and 5 without, Brier score below that of the expanding past frequency, and average probability within two standard errors of the observed frequency.
Values are stated between 5% and 95% only. Otherwise the page says why there is none. Never given: a recession, an OCR decision, any event over more than one quarter.

## 9. The prospective experiment

- Every new state of the figures makes one set of forecasts, stored once, never changed: 5B models at 5B origins, 5C models and their comparators at the origin given by the price months held.
- Each row holds: time made, information cutoff, target, quarter, origin, model, model version, point, quantiles by family, input vintages, fingerprint of the training figures, specification, and whether it may count and why not.
- **It counts** only if it was made before the quarter's release came out (the stored calendar decides, even if this program read the result later), and every input ended where it did in the tests.
- For each model, quarter and origin the **last** such forecast counts. A quarter counts once, however many forecasts were made of it.
- Outcomes: first published, corrected under the same release, latest revised. The error uses the **first**; the others are shown.
- **Reference**, frozen now from 5B: CPI `ar` at `h0`, `mean4` after; GDP `mean`; unemployment `last`.

| Distinct quarters at one origin | What may be said |
|---|---|
| under 8 | The individual results and "too few to judge" |
| 8 or more | Average errors. A model with both RMSE and MAE below the reference is `supported` |
| 20 or more | Coverage of stored ranges |
| 30 or more | A Diebold-Mariano test, Holm-adjusted. Only then may a model be called better |

A 5C model is `experimental` until it is `supported`. Until then the page's nowcast stays the one Phase 5B shows. Eight quarters take until early 2029 at one origin.

## 10. Measures and reading rules

- Paired RMSE and MAE ratios, bias, wins, on all 40 quarters, without March 2020 to December 2021, and from March 2022. Fewer than 8 pairs: no average.
- Exploratory p-values are printed only for H1 and H2, Holm-adjusted, with the words "exploratory, on inspected data".
- **Breaks**: March 2020 to December 2021 stays in, and is also shown apart. No other quarter may be dropped after results are seen.
- A result that depends on one quarter is reported with that quarter named.
- A model is not changed because it lost. A defect is fixed, logged below, and the numbers before and after are given.

## 11. Vintages

Each copy has a time of publication and of capture. Evidence for a past day is **captured** (copied by then), **published** (the file of a release out by then, copied later) or
**revised** (only later figures exist). Only captured copies make a real-time result. An older release fetched now is never used to change a stored forecast.

## Changes

**Clarifications, 29 December 2026, before any model was run.** The text above left these open; no result had been seen.

1. The eight series that begin in June 2011 have their first complete quarter in September 2011, so their first change, and the first training row of a model that reads them, is December 2011.
   With the minimum of 20 rows the regressions start at `h0` one quarter later (March 2017).
2. Quarters before the first weight base (June 2014) use that base, price-updated backwards. Every origin tested is after it was public.
3. In the regressions a month not yet known takes the last known level, in training rows too. Only `components` projects a seasonal change.
4. Changes in food, rents, alcohol and tobacco and `covered` have their seasonal mean removed, from the training window. Fuel prices do not.
5. A component enters `components` when its first month after the last known CPI quarter is measured monthly and its last 8 quarters are complete.
   A quarter with a missing month keeps it out for two years. Domestic air transport has no prices for June 2020, the base of the 2020 weights,
   so its share is unknown until the December 2024 base: it stays in the rest (0.5% of the basket) until eight quarters on that base are out, in January 2027.
6. The Bayesian prior variances are stated at the prior mean of the error variance; the conjugate form scales them with it.
7. At `h0` the last CPI known is two quarters back. The shares of that quarter are used.

**Change 1, 29 December 2026, after the first exploratory run.** A probability must also beat the event's past frequency by more than one standard error of the difference in Brier score.
Seen before the change: under the first rule all four events would have been shown, one of them (`unemployment_rises`) on a gain of 0.007 with a score of 0.255. The change can only withhold more.
