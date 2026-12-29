# Phase 5C Implementation Plan

> Executed inline (superpowers:executing-plans). The owner's brief says not to stop after the plan.

**Goal:** monthly official price data, price-based CPI nowcasts, an immutable archive of forecasts judged only by later results, and tested forecast ranges.

**Architecture:** a new Stats NZ adapter (`adapters/spi/`) feeds the existing vintage store. Two new research packages read it: `research/inflation/` (price data, models, exploratory
backtest) and `research/prospective/` (distributions, scoring, events, archive, track record). `research/econometrics/` is imported, never changed in a way that moves a figure.

**Tech stack:** Python 3.12, NumPy, SQLite, FastAPI, React, ECharts. No new dependency.

**Spec:** [2026-12-29-phase-5c-experimental-design.md](../specs/2026-12-29-phase-5c-experimental-design.md)

## Global constraints

- 10 s between requests to stats.govt.nz; one process; older releases are collected into a copy only.
- No approval step, scheduler, hosted model or new source. Loopback only for research pages; nothing in a snapshot.
- 5B forecasts, errors and nowcasts stay identical to the last digit. Migration 021 only adds tables.
- Expected failures raise `NotEnoughData`; no broad `except`. One damaged series removes only the models that read it.

## Review focus

1. A repeated quarterly figure read as a month: must be refused before the "measured monthly from" date.
2. New basket weights in a release: component models stop and say so.
3. The transitional "Consumers price index: April 2027" report: must not be read as a quarterly CPI, retried daily, or raise an alert.
4. A forecast made after the release but before this program read it: stored, never counted.
5. A database that has never held the new series: the newest release is read on the next open, with no owner step.

## Tasks

- [x] **1. Adapter** `adapters/spi/{series,adapter,workbook}.py`, `sources/release_page.py`, `runtime.py`. CSV required, workbook optional (weights as `spi.weight.*`). Real excerpts as fixtures.
      Tests: identity, duplicates, missing month, changed metadata, base moved, percentages reconcile, weights read, unsafe workbook.
- [x] **2. First read of a new series** `pipeline/refresh.py`: a supported series with no stored release takes its newest published one.
- [x] **3. Monthly CPI readiness** `adapters/cpi/releases.py`: kind of a CPI release from title and period; refresh, planner and alerts leave out kinds that no adapter reads.
- [x] **4. Price data for models** `research/inflation/{design,prices,weights}.py`: copies, `known(day)`, measured-monthly rule, shares by origin, check against printed weights.
- [x] **5. Models** `research/inflation/{components,models,bayes}.py`, `backtest.py`: section 5 and 6 of the spec, contributions, coverage.
- [x] **6. Exploratory run**, only after 1 to 5 are tested and committed.
- [x] **7. Distributions and scoring** `research/prospective/{distribution,scoring,calibration,events}.py`.
- [x] **8. Archive** migration 021, `research/prospective/{archive,track}.py`: rows of spec section 9, triggers against change, outcomes from vintages.
- [x] **9. Builder, API, CLI**: a step of the on-open check after the 5B nowcasts; routes behind the internal gate; `nzstats research inflation|track-record`.
- [x] **10. Pages**: "Inflation" and "Track record" tabs of `/econometrics`.
- [x] **11. Briefing**: monthly prices, component moves, track record; numbers from code; Stats NZ facts only to the local model.
- [x] **12. Audit** `benchmarks/inflation/`: second implementation, statsmodels/SciPy checks, leakage, damage matrix, put-back faults. Report, README, progress, PR.
