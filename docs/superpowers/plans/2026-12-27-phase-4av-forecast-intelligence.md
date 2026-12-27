# Phase 4AV Forecast Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evaluate forecasts, not only display them: a point-in-time forecast panel, scored against first-published and latest
outcomes, with revisions, surprises, consensus and checked AI interpretation on one internal page.

**Architecture:** A new subpackage `backend/src/nzstats/research/intelligence/` of small modules over what is already stored.
Pure arithmetic lives in `metrics.py`; everything that touches time goes through `panel.py` (what was forecast, when) and
`outcomes.py` (what was known, when). One read-only route behind the existing internal draft gate serves one page.

**Tech stack:** Python 3.12, numpy (already installed with pandas), SQLite, FastAPI, React 19, ECharts. No new dependency.

**Spec:** the owner's Phase 4AV brief (27 December 2026), summarised with the decisions taken in `docs/phase-4av-forecast-intelligence.md`.

## What the evidence allows (checked before planning)

- The active database was at schema 16 without the Reserve Bank's figures or the cash rate; it is now at 17 with both.
- The December 2026 Statement file also prints the September 2026 projections (figures 2.5, 2.7, 2.13, 5.1). That is the only
  second vintage obtainable without a request to rbnz.govt.nz, whose robots.txt names Claude.
- Older Statement files have held a projections table since November 2018, but only the owner can save them.
- Stats NZ vintages are stored from the December 2025 quarter (CPI) and March 2026 quarter (GDP, labour). Only September
  2026 CPI and unemployment were captured on their release day.
- `llm_processing` is denied for the Reserve Bank, so no model may read its figures until the owner changes the registry.

## Global constraints

- No request to rbnz.govt.nz or any bank. No permission field changed. No scheduler. No human approval step.
- Real ANZ values are never printed, logged or screenshotted in a tool session: counts and hashes only.
- Never overwrite a vintage; new tables are immutable and purge with their document.
- A forecast is scored only if published strictly before the outcome's release. Benchmarks use only data published strictly
  before the forecast.
- Minimum samples: 8 targets for a metric, 20 for an interval, 30 for a Diebold-Mariano test, 8 earlier surprises for a
  percentile, 12 for a standardised surprise. Below them the individual results are shown and the metric is not.
- Consensus needs 3 banks; 2 is a comparison; 1 is that bank's forecast. Reference institutions never count.
- Existing thresholds, gates and interpreters stay as they are. Never import `research/` from a Stats NZ package.
- Ruff line length 100, tests first.

## Review Focus

1. A Statement published on the same day as an official release: the forecast must not be scored against that release.
2. A quarter whose own release was captured late: shown as such, never called "first published".
3. A new Statement that restates an older vintage with a different value: the original document wins and the conflict is listed.
4. An outcome equal to the forecast: "in line", never a direction; excluded from directional accuracy.
5. Facts change after an AI text was written: the text disappears instead of describing old numbers.

---

### Task 1: The previous Statement's projections (4AV.2)

**Files:** create `research/rbnz_tracks.py`, `store/migrations/018_forecast_vintages.sql`, `scripts/rollback/018_forecast_vintages_down.sql`;
modify `research/rbnz_ingest.py` (read tracks with the Statement), `research/purge.py`; tests `tests/research/test_rbnz_tracks.py`;
fixture `tests/fixtures/rbnz/mps_2026-12_tracks_excerpt.xlsx` (real cells of the title and six figure sheets).

**Interfaces, produces:**
- `Track(measure: str, role: Literal["own","previous"], published_on: date, points: dict[str, Decimal], cells: dict[str, str], evidence: dict)`
- `read_tracks(wb, *, published_on, previous_on, own, official_now, official_then, ocr_quarters) -> TrackResult(tracks, decisions)`
- `store_tracks(conn, version_id, result, now) -> int`, `load_tracks(conn, version_id) -> list[StoredTrack]`

Acceptance rules: title and subtitle exact; both headers name the expected months; duplicate figures agree; the current column
equals the `Projections` sheet (or, for annual average GDP, 24+ quarters of Stats NZ history); the previous column equals the Stats NZ
vintage of its own day over every quarter shown (at least 12). Refusal codes: `figure_missing`, `figures_disagree`,
`header_mismatch`, `current_column_unproven`, `previous_statement_unknown`, `official_history_missing`, `official_history_stale`, `no_history_match`, `gap_in_projection`.

- [ ] Tests: September values from the real file (OCR December 2026 2.96? read from cells, not typed from memory); first projected quarter per measure; each refusal; immutability; purge; idempotence.
- [ ] Implement, run, commit `feat(research): read the previous Statement's projections as their own vintage`.

### Task 2: The panel and bulk import (4AV.2)

**Files:** create `research/intelligence/{__init__,measures,panel}.py`, `research/statement_import.py`; CLI `research import-statements DIR`;
tests `tests/research/intelligence/test_panel.py`, `tests/research/test_statement_import.py`.

**Produces:** `PanelRow(institution, institution_name, kind, measure, published_on: date, target: str, horizon: int, value: Decimal, basis: "own_document"|"restated", version_id, source_cell, date_basis)`;
`Panel(rows, conflicts)`; `build_panel(conn, registry, view, allowlist) -> Panel`; `horizon_bucket(h) -> str` in
`("backcast","nowcast","h1","h2","h3","h4","h5_8","h9")`.

- [ ] Tests: every held Statement contributes, not only the newest; own document beats a restatement and a difference is a conflict; bank figures only through `bank_analytics` history rules; target identity includes measure; horizons across year ends; re-reading adds nothing.
- [ ] Implement, run, commit.

### Task 3: Outcomes with vintages (4AV.3)

**Files:** create `intelligence/outcomes.py`; test `test_outcomes_pit.py`.

**Produces:** `Observed(value, released_on: date, release: str, basis: "first_release"|"own_release_captured_late"|"later_release"|"latest")`;
`Outcomes(conn)` with `first(measure, target)`, `latest(measure, target)`, `release_day(measure, target)`,
`known_before(measure, day) -> Known(points, basis: "as_published"|"revised_data", through)`, `history(measure)`.

- [ ] Tests: first against latest on a revised GDP quarter; late capture; same-day release is not "before"; fallback to revised data cuts at the publication lag and says so; the cash rate counts only complete quarters.
- [ ] Implement, run, commit.

### Task 4: Metrics (4AV.4)

**Files:** create `intelligence/metrics.py`; test `test_metrics.py`.

**Produces:** `summary(errors) -> ErrorSummary(n,bias,mae,rmse,median_ae)`; `directional(pairs) -> Direction(n, hits, share)`;
`block_length(n, overlap)`; `bootstrap_interval(errors, stat, block, reps=2000, seed=…) -> (lo, hi)`;
`diebold_mariano(d, h) -> DmTest(statistic, p_value, n, lags) | None`; `student_t_sf`.

- [ ] Tests: hand-worked example; t-distribution against published table values; DM against scipy and a hand-coded HAC in a throwaway environment (values pinned); interval deterministic and wider for correlated errors; `None` below minimum or at zero variance.
- [ ] Implement, run, commit.

### Task 5: Scoring and benchmarks (4AV.4)

**Files:** create `intelligence/scoring.py`, `intelligence/benchmarks.py`; tests.

**Produces:** `score(panel, outcomes) -> Scores(scored, pending, excluded)`; `accuracy(scores, basis) -> list[AccuracyCell]` keyed by
institution, measure and horizon bucket; `segments(...)` by period and inflation regime (official annual CPI known at publication: below 1%, 1 to 3%, above 3%);
`simple_rule_record(measure, points) -> list[RuleRecord]` for no-change and ten-year-mean rules on the full official history.

- [ ] Tests: no look-ahead in any benchmark input; one target counted once in a bucket; metrics withheld below 8; relative error on matched targets only; no ranking with one institution or fewer than 8 shared cells.
- [ ] Implement, run, commit.

### Task 6: Revisions and surprises (4AV.5)

**Files:** create `intelligence/revisions.py`, `intelligence/surprises.py`; tests.

**Produces:** `revision_tables(panel, thresholds) -> list[RevisionTable]`; `surprises(panel, outcomes) -> list[Surprise]`;
`surprise_index(surprises) -> SurpriseIndex`.

Material threshold: 0.25 points for the cash rate (the Bank's usual step); otherwise the median absolute quarterly change of the official
series over its latest 40 quarters, never below two rounding steps. Surprise index: activity only (GDP plus, unemployment minus), equal
weights, needs two standardised indicators; prices reported apart.

- [ ] Tests: change, cumulative, frequency, largest; a shifted target or measure is never a revision; latest forecast strictly before release; percentile and z use only earlier surprises; index absent with its reason.
- [ ] Implement, run, commit.

### Task 7: Consensus and dispersion (4AV.6)

**Files:** create `intelligence/dispersion.py`; tests. **Produces:** `consensus_at(rows, as_of) -> list[ConsensusCell]` with median, mean, quartiles (4+), range, standard deviation (3+), n, ages, state and reference markers.

- [ ] Tests: one forecast per bank, stale after 180 days, future forecast ignored, reference never counted, one bank is not a consensus.
- [ ] Implement, run, commit. Accuracy weighting is not built: no bank has an eligible track record, so it could not be tested out of sample.

### Task 8: Interpretation (4AV.7)

**Files:** create `intelligence/facts.py`, `intelligence/interpret.py`; CLI `research insights`; migration 018 also holds `research_insight`; tests.

**Produces:** `build_facts(...) -> list[Fact]`; `check(statement, facts) -> tuple[str, ...]` (codes); `generate(conn, model, facts, registry, now)`; `current_insights(conn, facts)`.

- [ ] Tests: each rejection code with a wrong number, date, indicator, direction, institution, cause and unhedged prediction; permission refusal before any model call; stale facts hide text; malformed JSON stores nothing.
- [ ] Implement; run the real local model on synthetic facts; commit.

### Task 9: API and page (4AV.8)

**Files:** create `intelligence/models.py`, `intelligence/service.py`; modify `bank_api.py` (one route `/internal/bank-intelligence/intelligence`); frontend `src/api/intelligence.ts`,
`src/pages/ForecastIntelligence.tsx`, `src/components/intelligence/*`, `src/charts/{revisions,surprises}.ts`; route `/forecasts`, hidden on the public site.

- [ ] Tests: gate, no values outside the gate, every insufficient state in words, heatmap cells readable without colour, phone width, no request in static mode.
- [ ] Implement, commit.

### Task 10: Verification and documents

- [ ] Independent reconciliation script on the real copy, full suites, Playwright, screenshots without ANZ values, code review, `docs/phase-4av-forecast-intelligence.md`, `docs/progress.md`, `CLAUDE.md`, PR.
