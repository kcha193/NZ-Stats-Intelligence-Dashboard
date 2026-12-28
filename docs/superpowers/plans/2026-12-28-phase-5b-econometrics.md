# Phase 5B Econometrics Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans) at the owner's request: "Begin now."

**Goal:** a reproducible New Zealand nowcasting laboratory whose claims cannot exceed its evidence, shown in the local dashboard.

**Architecture:** `research/econometrics/` reads stored vintages into an information set, builds rows by availability pattern, runs small NumPy models through one
backtest loop, applies the fixed status rules, and stores immutable runs. The on-open check calls it before the briefing. A page and the briefing read what is stored.

**Tech stack:** existing (Python, NumPy through pandas, SQLite, FastAPI, React, ECharts). statsmodels, SciPy and scikit-learn only in `benchmarks/econometrics/`, own venv.

**Spec:** [2026-12-28-phase-5b-experimental-design.md](../specs/2026-12-28-phase-5b-experimental-design.md)

## Global constraints

- Every number in the spec is copied as a constant into `design.py`. No constant changes after the holdout is run.
- No Stats NZ package imports `research`. No new runtime dependency beyond declaring `numpy`.
- Loopback gate only; nothing in a snapshot, `netlify.toml` or `ROUTE_META`. No request to rbnz.govt.nz. No bank or Reserve Bank projection printed in a tool session.
- Work on a copy of the database until the owner's backup is made. Stored runs are immutable.

## Files and interfaces

- `design.py`: `DESIGN_VERSION`, `LAGS`, `TARGETS`, `HORIZONS`, `origin_day(target, quarter, horizon) -> date`, sample bounds.
- `data.py`: `Series(key, step, points, release)`, `load(conn, now) -> Dataset`, `Dataset.known(day) -> Info`, `Dataset.live(now) -> Info`, `Dataset.fingerprint`. `Info.last[key]`, `Info.values(key)`.
- `features.py`: `Pattern`, `pattern(info, quarter)`, `rows(info, target, quarter) -> Design(X, y, x_new, names, quarters)`.
- `linear.py`: `ols`, `ridge`, `elastic_net`, `choose_penalty`, `outlier_mask`. `factor.py`: `fit_factor(panel) -> Factor`, Kalman filter. `markov.py`: `fit_hmm(y, k, ar) -> Hmm`, `filter_probabilities`, `smooth`.
- `models.py`: `MODELS[target]`, `forecast(model, info, target, quarter) -> Forecast(value, contributions, detail)`.
- `ensemble.py`: `combine(kind, forecasts, past_errors)`. `backtest.py`: `run(dataset, targets, holdout) -> list[Record]`. `evaluate.py`: tables, tests, status, intervals. `regimes.py`.
- `nowcast.py`: live nowcasts, revision path. `store.py`, migration `020_econometrics.sql` and rollback. `builder.py`: `EconometricsBuilder.source`. `api_models.py`, `api.py`.
- Frontend: `api/econometrics.ts`, `pages/Econometrics.tsx`, `components/econometrics/*`, `charts/econometrics.ts`.
- CLI: `nzstats research econometrics [--holdout] [--json FILE]`, `nzstats research econometrics --readiness`.

## Tasks (each: failing tests, code, green, commit)

- [x] **1 Dataset and patterns.** An origin sees nothing released later; planted future values change nothing; calendar delays never exceed `LAGS`; the ragged edge has the same shape in every training row.
- [x] **2 Estimators.** Hand-worked OLS and ridge; elastic net meets its optimality conditions; penalty choice never sees a later row; Kalman filter equals the exact Gaussian conditional; HMM filter equals brute force.
- [x] **3 Models and backtest.** Every model gives a finite forecast at each origin; poisoned future and revised rows change no earlier forecast; ensembles use past errors only.
- [x] **4 Evaluation.** Hand-worked metrics, Holm, Clark-West, conformal rank; status rules at each boundary.
- [x] **5 Development run, commit, then the holdout once.**
- [x] **6 Regimes.**
- [x] **7 Storage, live nowcast, revisions, on-open.** Same data, no new row; new release, new row; stored rows refuse a change; failure keeps the last run.
- [x] **8 API and page.** Labels for evidence and status; charts hidden without data; phone, dark mode, keyboard.
- [x] **9 Briefing.** Nowcast facts only from a candidate; never in the model's input; reconciled again from the store.
- [x] **10 Independent verification**, documents, full suites, pull request.

## Review focus

- A release missing from the store for months: the origin falls back to the earlier pattern and says which data it had.
- Two unpublished quarters at once (January to March): one nowcast for each, never mixed up.
- A corrected release for the same period: a new nowcast vintage, the old one kept.
- An empty or half-filled database: the page explains, nothing raises.
- A singular regression (a constant predictor in a short window): a finite forecast or a recorded failure, never NaN on the page.
