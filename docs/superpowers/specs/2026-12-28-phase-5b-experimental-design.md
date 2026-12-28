# Phase 5B experimental design, fixed before any model was run

Design version `econ-design-1`, 28 December 2026. Source: the owner's Phase 5B brief. This file was committed before any model code existed, so git
shows that the choices below came first. A later change needs a new design version and an entry under [Changes](#changes).

**What was already known.** Phase 4AV had published the error of two simple rules for GDP and CPI over 2006 to 2026. The author also knows New Zealand's
recent economic history. The holdout is therefore unseen for every model below, but not a blind sample.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| Add statsmodels, scikit-learn and LightGBM to the server | Fast to write; about 300 MB of new dependencies in a local server and its container | No |
| Small NumPy estimators in the server, checked against statsmodels and scikit-learn in a separate environment | More code to own; gives an independent implementation to compare with | **Chosen** |
| Offline notebook with results pasted into the page | Simple; results go stale and cannot be recalculated | No |

The code lives in `research/econometrics/`, behind the existing loopback gate. No scheduler, approval step, hosted model or new source.

## Targets

| Key | Definition | Unit |
|---|---|---|
| `gdp` | Production GDP, chain volume, seasonally adjusted, change on the previous quarter as Stats NZ publishes it | percent, 1 decimal |
| `cpi` | Change of the unadjusted all groups index on the previous quarter, unrounded | percent |
| `cpi_annual` | Not modelled. Derived: the forecast quarters extend the published index, then the index is compared with four quarters earlier | percent |
| `unemployment` | Unemployment rate, seasonally adjusted. Modelled as the change from the last published rate. Secondary | percent |

## What is known when

Actual historical release dates are not held before 2026. A period counts as known this many days after it ends: the **longest** delay in the stored
calendar (Auckland dates), so an origin knows no more than a forecaster did if past releases were at least as quick.

| Release | Days | Release | Days |
|---|---|---|---|
| Card transactions | 26 | Labour market | 36 |
| CPI | 27 | GDP | 79 |
| Migration | 53 | Cash rate decisions | 0, exact dates held |

Origins for target quarter T, ending on day E. Information counts up to and including the origin day; the target must come out later.

| Origin | Day | GDP | CPI | Unemployment |
|---|---|---|---|---|
| `h0` start of the quarter | first day of T | yes | yes | yes |
| `h1`, `h2`, `h3` after card data for month 1, 2, 3 | month end + 26 | yes | yes (`h3` is the day before the CPI) | yes |
| `h4` just before the release | E + 78 | yes | | |

The **pattern** of an origin is, for each series, how far its last known period lies from T. Every training row is built with the same pattern, so the
model is fitted on data as incomplete as the data it is used on. A missing month is never filled from data released later. In a bridge it takes the last
known monthly level, in training rows too.

## Three kinds of evidence, never mixed

1. **Real time**: every input comes from a copy captured by the origin day. Its number is reported whatever it is.
2. **Pseudo real time**: the newest figures, cut by the delays above. Revisions leak in, and so do two-sided seasonal filters. All backtests here are this.
3. **Retrospective**: full-sample estimates such as smoothed regime probabilities. Shown only under that name.

## Samples

- Training starts in the September 2003 quarter, the first with a card-spending growth rate and one lag to spare. Same start for every model.
- First target: March 2011 quarter. **Development: March 2011 to December 2021 (44). Holdout: March 2022 to September 2026 (19).**
- Expanding window. A rolling window of 40 quarters is a robustness check on development targets only.
- Development runs come first. The holdout is run once, after the code is tested and committed. Fixing a defect found later is allowed and is logged.

**Exceptional quarters.** Every target counts in the headline table. A second table leaves out March 2020 to December 2021. In estimation, a training row
is left out when its target is more than 5 scaled median absolute deviations from the training median. The rule is applied inside each training window, to
every model alike, and never removes a target from evaluation. Sensitivity: the same models without that rule.
The December 2010 CPI is treated as missing, because GST rose from 12.5% to 15% on 1 October 2010, a change announced in May 2010.

## Models

"Known" means known at the origin. Growth rates are log changes times 100.

| Family | GDP | CPI (all but `last` and `mean4` remove the training mean of the same season) | Unemployment |
|---|---|---|---|
| Benchmarks | `mean` training mean; `last` last known figure; `mean4` mean of the last four known; `ar` direct autoregression, 1 to 4 lags by BIC | `mean` seasonal mean; `last`; `mean4`; `seasonal_last` same quarter a year before; `ar` | `last` no change; `ar` on changes |
| Bridge | `bridge_cards` total card spending growth in T; `bridge_lag` the same and last known GDP; `bridge_multi` cards, employment growth, change in unemployment | `bridge_fuel` fuel card spending, last four quarters' inflation; `bridge_multi` fuel, consumables, last food, non-tradable inflation; `phillips` last four quarters' inflation, unemployment gap | `bridge_cards` cards and last change |
| MIDAS | `midas` six last known monthly growth rates of total cards, quadratic Almon weights | `midas` the same with fuel cards | |
| Factor | `dfm` one factor from eight card industries: principal components, VAR(1), Kalman filter over missing months, then a bridge | Not run: no monthly price panel is held | |
| Regularised | `ridge`, `lasso`, `enet` (mixing 0.5) on ten predictors | The same on ten predictors | `ridge` |
| Diagnostic only | `ridge_wide`: ridge plus the cash rate and migration | The same | |

- Penalties are chosen inside each training window by expanding one-step validation over its last 12 rows, from a fixed grid of 12 values.
- Scaling uses the training rows only.
- `ridge_wide` can never be promoted. The migration series before 2018 follows a definition nobody could observe then, and the cash rate is the Reserve
  Bank's content.
- **Not run: LightGBM, XGBoost, deep learning.** 29 to 92 training rows cannot support them. This is a decision about sample size, not a result.
- **Reserve Bank forecasts** are shown beside the results. Two vintages are held, so no accuracy comparison is possible.

**Ensembles** of every model except `last`, `mean4`, `seasonal_last` and `ridge_wide`: `ens_mean`, `ens_median`, `ens_weighted` (inverse mean squared past error)
and `ens_shrunk` (half of that, half equal). Weights use only errors of targets published by the origin, at least 8 of them; before that they are equal.

## Evaluation

- Paired: all models on the same targets. MAE, RMSE, bias, median absolute error, direction, RMSE ratio, out-of-sample R² against `mean`,
  share of targets won, rolling 12-target RMSE.
- **Reference**: for each target and origin, the benchmark with the lowest RMSE over all development targets. This is the hardest one to beat.
- Diebold-Mariano on squared errors with the Harvey-Leybourne-Newbold correction, from 30 pairs, with lags for the quarters between the last known figure
  and T. Clark-West, one-sided, where the model nests `mean`. 95% block bootstrap interval for the RMSE ratio, from 20 pairs.
- p-values are adjusted by Holm over all challengers of one target and origin. **"Better than the reference" is written only when the adjusted
  two-sided Diebold-Mariano p-value is below 0.05.** Anything else is "not distinguishable".
- Splits, by fixed rules: 2011 to 2019; March 2020 to December 2021; GDP falling; annual CPI above 3%; cash rate above its level a year before. A split
  under 8 targets shows its count and no average.

## Status of a model, decided by the code

| Status | Rule |
|---|---|
| `experimental` | Any test below fails |
| `candidate` | At one origin: RMSE ratio to the reference below 1 on (a) all development targets, (b) those without the exceptional quarters and (c) the holdout; at least 30 development and 8 holdout forecasts; no failed numerical check |
| `proven` | A candidate with at least 8 **stored** nowcasts made before their result came out, and an RMSE ratio below 1 on them. Impossible today |

A candidate has not been shown to be better. It has only not failed. The nowcast shown is the candidate with the lowest development RMSE without the exceptional
quarters. `ens_weighted` and `ens_shrunk` can be chosen only if that RMSE is at least 2% below that of `ens_mean`. **With no candidate, the reference
benchmark is shown, and the page says that no model beat it.** The briefing states a nowcast only if it comes from a candidate or a proven model. The local language model gets nowcasts only from
proven models.

## Uncertainty

80% intervals from the absolute past errors of the same model at the same origin, by the split conformal rank `ceil((n + 1) × 0.8)`, from 20 past errors.
Evaluated one target at a time, using earlier errors only. An interval is shown only if its coverage over at least 20 targets lies inside the central 95%
range of a binomial with rate 0.8. No distribution is assumed; exchangeability is, and structural breaks violate it.

## Regimes

- **Rule** (baseline), on GDP growth known at the date. `g` is the mean of the last two quarters, `trend` the median of the forty quarters before.
  Contraction: `g` below 0. Recovery: `g` at least 0 while GDP is below its earlier peak. Slowdown: `g` at least 0 and below half the trend. Expansion: the rest.
- **Models** on GDP growth since 1987, limited to 5 scaled MADs around the median: Gaussian hidden Markov models with 1, 2 and 3 states, and a
  two-state Markov-switching AR(1). States are ordered by mean and named only by it.
- **Choice of the number of states**: BIC; one-step predictive log score from the March 2005 quarter; agreement of filtered with later smoothed states; the same with the start moved to 1999.
  A model is shown as more than an experiment only if it beats one state on BIC **and** on the predictive score, and agrees at 80% of dates.
- Real-time states are filtered, from parameters estimated on data up to that date. Smoothed probabilities appear only as retrospective.
- **Diagnostics**: sign of the card factor; least-squares change points in mean growth, number by BIC.
- **Inflation**, separately. Rule: annual CPI below, inside or above 1% to 3%, and rising or falling against two quarters before. The same models on seasonally demeaned quarterly inflation since 1992.
- New Zealand has no official recession dates. "Contraction" is this project's rule, and the page says so.

## Changes

The design is unchanged. Defects fixed after the holdout was run:

- **28 December 2026, `econ-2`: search for the regime models.** The check against statsmodels found that the two-state growth model had stopped at a lower
  peak of its likelihood (-199.52; the best is -198.43). The search now also starts from 30 fixed random points. No growth model then agrees with its own later
  view in 80% of quarters, so none is used, where the first run had used `hmm2`. Regimes enter no forecast, so no GDP, CPI or unemployment result changed.
- **28 December 2026, `econ-3`: corrected releases in the revision path** (found by the Codex review of PR #76). A correction keeps its release's date, so the path left it out
  and could end at another figure than the nowcast. It is now a step of its own. The stored figures hold no correction yet, so nothing shown has changed.
- **28 December 2026, `econ-4`: look-ahead in the rebuilt revision path** (second Codex review of PR #76). Earlier steps of `ens_weighted` and `ens_shrunk` weighed the models by errors of results
  published later in the quarter. The backtest never did this. Neither ensemble was shown. Those path values move by less than 0.001 points; no nowcast or result changes.
- **28 December 2026, `econ-5`: thin, damaged and late figures** (fifth Codex review of PR #76, a systematic audit and three independent reviews). No model, feature, bar or
  sample changed, and on the held figures every forecast, error, test and nowcast is identical to the last digit. What a model may claim is stricter in three cases:
  a nowcast is judged at an earlier origin while a result that origin knew is not out; a model that reads a series older than its tests had is not shown as passed and has no range;
  and a stored nowcast counts as evidence only if every input ended exactly where it did in the tests and the quarter's own release was stored.

Details the text above left open, and what the code does:

- In CPI models the mean of the season is removed from lagged inflation as well as from the target.
- "Last four quarters" skips a missing quarter instead of reaching back to a fifth.
- A figure missing in at most four training rows of the target's own past takes that column's median, as for the quarter of the tax rise. The forecast's own row may not lack a figure.
- An ensemble needs every member. If one cannot be worked out, there is no ensemble for that quarter.
- When the candidate with the smallest error cannot be worked out, the next candidate is shown, and the benchmark only if there is none.
