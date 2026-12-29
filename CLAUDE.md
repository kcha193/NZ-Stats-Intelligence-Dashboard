# NZ Stats Intelligence Dashboard: project instructions

Self-hosted dashboard that ingests Stats NZ releases and explains them. Migration, card spending and CPI are built;
Phase 4D integrates GDP, labour and the Outlook stack on main. Phase 4E has activated and reconciled the approved
seven-release official backfill; production deployment remains gated. Phase 4G replaces native scheduled collection with
a bounded on-open refresh (`docs/phase-4g-on-open-refresh.md`); `--offline` never contacts Stats NZ. Institutional research publishing remains permission-gated; Phase 4I adds research contract v2, verifier `verify-3`
and a disabled, loopback-only private research preview (`docs/phase-4i-research-quality.md`). Phase 4N remediated the
OpenRouter truncation failures without running inference (`docs/phase-4n-remediation.md`). Phase 4O ran one approved Treasury
request: complete JSON, rejected by the verifier; RBNZ is not authorised (`docs/phase-4o-treasury-pilot.md`). Phase 4Q imported the
29 October FEU as its own document, with no pipeline inference, and added offline gold checks (`docs/phase-4q-treasury-feu-refresh.md`), then prompt `outlook-v5`, verifier `verify-4` and human-gold scoring, also without inference (`docs/phase-4q-evidence-grounding.md`). Phase 4R reconciled the first real on-open ingestion (labour, 4 November), closed an outside-forecaster attribution gap in `verify-4` and added the owner review package, still with no inference (`docs/phase-4r-acceptance.md`). Phase 4S prepared one separately reviewed Treasury version 3 experiment (`phase-4s-treasury-v3`, one request, US$0.50 cap) behind the owner's gold and a fresh approval, still with no inference (`docs/phase-4s-treasury-v3-pilot-prep.md`). Phase 4T made human gold and per-summary naming optional for internal drafts only: an opt-in `auto_display` mode and a separate `InternalDraftApproval` (processing consent mandatory, gold optional), still with no inference (`docs/phase-4t-internal-ai-commentary.md`). Phase 4U recorded the one Treasury version 3 request (complete JSON, failed `verify-4` with 13 errors, US$0.118, 4 of 4 attempts used) and diagnosed the errors locally with no inference (`docs/phase-4u-treasury-v3-outcome.md`). Phase 4V added verifier `verify-5` (colon votes, comparison periods, foreign dollars; stored rows are re-checked by the verifier that produced them), the read-only `nzstats research diagnose` replay, a prepared and unadopted prompt `outlook-v6` and a future-inference policy proposal, with no inference (`docs/phase-4v-economic-accuracy.md`). Phase 4W added the operator-run inference policy (`research run-policy`: offline dry run, explicit confirmed execution, append-only audit, lifetime ceiling 8 for `policy-*` scopes only), still with no inference (`docs/phase-4w-policy-workflow.md`). Phase 4AA made the internal gate the normal local view: one "AI Economic Intelligence" section with no human-approval requirement or checklist, shown on a loopback start when `auto_display` is set, with no inference on open (`docs/phase-4aa-internal-ai-intelligence.md`). Phase 4AE added an internal-only multi-bank comparison (ANZ, ASB, BNZ, Westpac, Kiwibank): every bank is permission-denied, so there is no live ingestion and the capability is proven offline on synthetic documents (`docs/phase-4ae-bank-research.md`). Phase 4AF added deterministic extraction of forecast tables from stored text-layer PDFs (OCR, CPI, GDP, unemployment) with cell-level evidence, reconciled against checked model claims, plus the per-bank source-readiness matrix and first-pilot plan; still no live ingestion, model call or permission change (`docs/phase-4af-pdf-tables.md`). Phase 4AG replaced the `pypdf` word reader with a glyph-level `pdfminer.six` reader (`pdf-words-4`, interpreter `tables-13` after review) so real one-block-per-row PDFs read cell by cell, assessed ANZ's PDF against its forecasts workbook, and prepared the owner's ANZ permission package and a single-document pilot procedure; the pilot is BLOCKED, no permission field changed and nothing was fetched (`docs/phase-4ag-runbook.md`). Phase 4AH closed the staleness gap without a migration: a bank's older figure is dropped from the comparison and consensus (never the revisions) while a newer outlook report is not fully read and does not restate it, with no refused cell's identity guessed; ANZ is still not authorised and the pilot stays BLOCKED (`docs/phase-4ah-forecast-freshness.md`). Phase 4AJ ran the first real ANZ pilot under the Phase 4AI personal scope: one owner-saved Quarterly Economic Outlook imported (version 4), every cell refused by design, 0 figures, NO-GO; run CLI commands from the repository root (`NZSTATS_DATA_DIR=./data` is cwd-relative) (`docs/phase-4aj-anz-pilot.md`). Phase 4AK read ANZ's stacked page-8 header (interpreter `tables-14`; still 0 figures: no marker, no unit), kept every page-5 refusal by design and fixed a note walk that skipped source lines under a small-digit footnote marker; NO-GO, dry run only (`docs/phase-4ak-anz-pdf-compat.md`). Phase 4AL benchmarked pdfplumber (the official PDF skill's guidance) and Camelot 2.0 against `tables-14` on version 4 pages 5 and 8 through a counts-only harness (`benchmarks/pdf_tables/`, own venv, never imported by `backend/`): none improved structure, so production is unchanged (`docs/phase-4al-pdf-parser-benchmark.md`). Phase 4AM audited why version 4 yields no ANZ forecast, through masked probes (`benchmarks/pdf_tables/probes/phase_4am/`) and the dry-run tally: every refusal traces to printed facts or genuinely ambiguous evidence, no deterministic rule recovers an ANZ-attributed figure, and the 4AL label dispute is probably a footnote-marker encoding difference (owner check); NO-GO, no production code change (`docs/phase-4am-anz-root-cause.md`). Phase 4AN recorded the owner's conditional approval of one manually saved ANZ forecasts workbook (in effect only once condition C2W is met; registry unchanged) and added a counts-only workbook inspector (`benchmarks/xlsx_inspect/`, own venv, never imported by `backend/`); nothing from ANZ was fetched or read and no adapter is built until gates G1 to G5 hold (`docs/phase-4an-anz-workbook.md`). Phase 4AO inspected the owner's real ANZ forecasts workbook through masked probes only (new `xlsxinspect --layout`), recorded C2W and moved the ANZ registry note to cover the workbook route; GO for a narrow adapter (OCR ineligible: unit unverified), planned in `docs/superpowers/plans/2026-11-21-phase-4ao-anz-xlsx-adapter.md` and not yet built: no migration, import or figure (`docs/phase-4ao-anz-workbook.md`). Phase 4AP built it (migration 016, stdlib reader `xlsx-cells-1`, mapping `xlsx-anz-1`, storage only with the owner's `--confirm` reconciliation code, `history_unverified` in revisions and evaluation) and imported the real workbook as version 5: 0 candidates, nothing stored, NO-GO for figures pending owner decisions (`docs/phase-4ap-anz-xlsx-ingestion.md`). Phase 4AQ added the owner-only `research tables review V` (real terminal only: workbook structure, never a value) and designed, but did not build, an owner-reviewed canonical series manifest and interpreter `xlsx-anz-4`; PENDING OWNER MAPPING REVIEW (`docs/phase-4aq-anz-canonical-series.md`). Phase 4AR built that design after owner approval (manifest parser `research/xlsx_mapping.py`, interpreter `xlsx-anz-4` used only with a mapping, owner command `tables map`, `tables extract --mapping`); without a mapping the result is exactly `xlsx-anz-3`. The pilot waits for the owner's answers A to F; NO-GO for figures (`docs/phase-4ar-anz-canonical-mapping.md`). Phase 4AS replaced the owner steps with an autonomous path at the owner's request: a narrow `llm_local_workbook` permission (loopback model, hand-imported ANZ workbook only; `llm_processing` stays denied), a local identifier and a separate verifier model returning strict JSON over a figure-free digest, a deterministic gate (gate `anz-gate-3` after the Phase 4AT fixes) and automatic storage as `xlsx-anz-5-llm`, `history_unverified`, with no confirmation code. Phase 4AT's synthetic acceptance matrix (`tests/research/llm_golden.py`, `benchmarks/llm_series/`) shows 0 false acceptances in 208 scripted runs; no real model has run (no local runtime), so the real pilot is BLOCKED and no figure is stored (`docs/phase-4as-autonomous-llm-extraction.md`). The wider Phase 4AT (27 December) refreshed all official data, fixed the September GDP layout change and added interpreter `xlsx-anz-6-anchored`: a workbook column is accepted when its own past equals a stored Stats NZ vintage exactly, with no model and no owner step; 56 real ANZ figures are stored, held back from the comparison because ANZ's newer PDF is unread; model gate now `anz-gate-5`, real-model run still BLOCKED (`docs/phase-4at-autonomous-intelligence.md`). Phase 4AU added the first current forecasts: the Reserve Bank's projections (`xlsx-rbnz-1`, history-proven, a reference and never a bank) and the Official Cash Rate (`ocr/source.py`, migration 017, `/ocr`), shown beside official results by `bank_outlook.py`; automatic Reserve Bank collection is wired but off until the owner approves the registry entry, and an agent session never requests rbnz.govt.nz (its robots.txt names AI agents). The local model has now run on synthetic workbooks (`docs/phase-4au-real-world-expansion.md`). Phase 4AV added forecast evaluation in `research/intelligence/` (point-in-time panel, errors, revisions, surprises, consensus, calculated facts), migration 018, the previous Statement's projections as a second vintage (`xlsx-rbnz-tracks-1`) and the local-only page `/forecasts`; samples are still too small for any accuracy claim, and model readings of real figures stay blocked by the registry (`docs/phase-4av-forecast-intelligence.md`). Phase 5A added the economic briefing (`/briefing`, local only): official signals (`nzstats/signals/`), an immutable point-in-time snapshot, sentences checked against the database, migration 019 and optional readings by a loopback model over Stats NZ facts only; it is built as the last step of the on-open check, with no approval and no scheduler (`docs/phase-5a-economic-briefing.md`). Phase 5B added `research/econometrics/` and `/econometrics` (local only): nowcasts of GDP, CPI and unemployment under a design fixed before any model ran, migration 020 and a check against statsmodels; **no model beat a simple benchmark**, so the page shows the benchmark, and the holdout (March 2022 to September 2026) is spent (`docs/phase-5b-econometrics.md`). Phase 5C added the monthly Selected price indexes (`adapters/spi/`, part of the CPI basket, never "the CPI"), `research/inflation/` (price-based CPI models, exploratory only) and `research/prospective/` (migration 021: forecasts stored before their results, ranges, chances of events), shown as the Inflation and Track record tabs of `/econometrics` and in the briefing; `components` looks much better than the simple rule on past quarters and **is not proven**, so the page still shows the 5B benchmark, and the first result that counts is the CPI of 27 January 2027 (`docs/phase-5c-inflation-intelligence.md`). Resume from [docs/progress.md](docs/progress.md);
current release gates and evidence are in [docs/phase-4e-release.md](docs/phase-4e-release.md).

## Stack and layout

- `backend/src/nzstats/`: Python 3.12 (3.11+ works), FastAPI, Pydantic, pandas, httpx, SQLite (WAL), APScheduler.
  `sources/` (calendar, release page, throttled fetcher) · `adapters/` (file layouts, one per category: migration, ect, cpi,
  gdp, labour, spi) · `ocr/` (Official Cash Rate from the Reserve Bank's own files, see `docs/data-sources/ocr.md`) ·
  `signals/` (movements in official figures, Phase 5A) · `validate/` · `stats/` (pure number functions) · `insights/` (deterministic findings with evidence) ·
  `store/` (SQL migrations, repositories) · `pipeline/` (discover, ingest, backfill) · `scheduler/` ·
  `api/` (read-only, serves the built SPA) · `cli.py` · `research/` (Phase 3A institutional commentary and Phase 3B
  evidence-grounded LLM summaries; Phase 3C public research API, `api.py`, off unless `NZSTATS_PUBLIC_RESEARCH=1` and
  wired by `cli.py` only: a separate domain that no Stats NZ package imports; LLM processing and public display are
  disabled by default and gated per source; see `docs/data-sources/research.md`).
- `frontend/`: React 19, TypeScript, Vite, Tailwind 4, shadcn/ui (Base UI flavour), ECharts, TanStack Query.
  `src/charts/` holds option builders; pages in `src/pages/`; API types are generated.
- `config/sources.toml`: Stats NZ endpoints, polling offsets, backfill window. `scripts/`: seed, fixtures, backup.
- Spec: `docs/superpowers/specs/`. Plan: `docs/superpowers/plans/`. Source registry: `docs/data-sources.md`.

## Commands

```sh
cd backend && . .venv/bin/activate
pytest && ruff check . && ruff format --check .
nzstats serve --no-scheduler        # API + built UI (set NZSTATS_STATIC_DIR=../frontend/dist)
nzstats status [--json] [--deep]    # read-only operational health; exit 0 OK / 1 ATTENTION / 2 CRITICAL / 3 failed to run
nzstats alert-check                 # local alerts only (log + data/ops/alerts.jsonl); never a network channel
nzstats serve --no-scheduler --internal-drafts   # internal AI drafts (named in data/internal-drafts.json, or auto_display); loopback only
                                    # a loopback start without the flag shows them when auto_display is set; --no-internal-drafts: off
nzstats research bank-status [--json]   # read-only state of each bank source by report series; exit 0 ok / 1 attention / 3 cannot run
nzstats research tables auto VERSION_ID [--dry-run]   # history match first (no model); else loopback model, verifier and gate; stores; counts/codes/hashes only
nzstats ocr-import DECISIONS.html B2.xlsx   # the cash rate from saved Reserve Bank files; stored only when the two agree
nzstats research import rbnz FILE.xlsx --url URL --importer NAME --note TEXT --published-on YYYY-MM-DD   # also reads its projections, no model
nzstats research tables runtime     # is the local model server ready
nzstats research insights [--again]   # local model reads the calculated facts; every point checked without a person; prints states and counts only
nzstats research tables extract VERSION_ID [--dry-run]   # read one stored PDF's forecast tables locally (Phase 4AF); dry run prints the rejection tally; `tables show VERSION_ID` lists codes and numbers
nzstats research econometrics [--target gdp|cpi|unemployment] [--holdout] [--readiness]   # Phase 5B: backtests and data audit, read only
nzstats research inflation            # Phase 5C: monthly prices held and the exploratory comparison, read only
nzstats research track-record         # Phase 5C: stored forecasts and how they did, read only
nzstats research diagnose SUMMARY_ID [--out FILE]   # read-only replay of a stored summary under two verifiers; codes and counts only
nzstats research run-policy POLICY --version N --dry-run    # offline preflight; --confirm HASH8 runs ONE paid request, real terminal only
nzstats backup --bundle DEST        # database + raw files + checksum manifest; verify-backup DIR; restore-backup SRC NEWDIR
cd frontend
npm test && npm run typecheck && npm run build
npm run gen:api                     # regenerate src/api/schema.d.ts after any API model change
cd backend && python ../scripts/dump_frontend_fixtures.py   # regenerate frontend fixtures, review the diff
cd frontend && npx playwright test  # needs the venv on PATH and a fresh build
npx playwright test -c playwright.research.config.ts   # /economic-outlook with SYNTHETIC published research
scripts/e2e_static.sh               # public Netlify build: fixture snapshot, static site, browser specs incl. visual parity
nzstats export-snapshot ./snapshot && nzstats validate-snapshot ./snapshot --for-publish   # public JSON from the real DB
```

## Rules

- The 10 second crawl delay on stats.govt.nz is a hard constraint. Never lower it, never add parallel requests,
  and never run real-site checks except the deliberate, throttled integration check.
- No synthetic values in production code paths. Test fixtures are real excerpts from official files.
- Store timestamps in UTC; present them in Pacific/Auckland.
- Never plot or compare monthly and year-ended series on one axis. They are different series.
- Regions and "Not Stated" are not countries; the country ranking is a derived total and says so.
- Last-known-good data must survive any failed update. Success means downloaded, parsed, validated and
  committed in one transaction, not "the HTTP request returned 200".
- Never loosen a validation threshold without evidence from the real file, and add a regression test.
- Error text stored or served by the API must not include raw exception messages (log them instead).
- Anything built from upstream text (tooltips, CSV export) must escape it: see `escapeHtml` and `toCsv`.
- Public site: never publish fixture data (`FIXTURE_DATA` marker; the exporter refuses it), never put the database, the
  ingestion log or error text in a snapshot, and never deploy without `PUBLISH_ENABLED=1`. Static mode must render exactly
  what live mode does (the parity spec). See `docs/netlify-deployment.md`.
- Research is shown privately only through `research/private.py` (one gate, `serve --private-research`, loopback only, its
  own `private_display` permission). Never mount it anywhere else or relax its bind and request checks.
- Internal drafts are shown only through `research/drafts.py` (one gate, `serve --internal-drafts` or, since Phase 4AA, a loopback `serve`
  when the owner's file sets `auto_display`; `--no-internal-drafts` keeps it off; loopback only, each summary
  named by the owner in ignored `data/internal-drafts.json` with its output hash, or, when that file sets `auto_display`, every summary that
  passes the gate's integrity, permission and safety checks and is not withdrawn). Each claim must show its check result, and a draft
  must never carry a checked, reviewed or published label or reach the public or private gates, a snapshot or anyone else's
  machine. Never relax its bind and request checks. An unusable response never displays. See `docs/phase-4p-internal-drafts.md` and
  `docs/phase-4t-internal-ai-commentary.md`.
- Research is shown publicly only through `research/public.py` (one gate). Never change a source's access, LLM or
  `public_display` settings without a documented, authorised review, and never add research to a snapshot.
- Bank research (Phase 4AE) is shown only through `research/bank_view.py` and `bank_api.py`, mounted by `drafts_api.py` behind the internal
  draft gate (loopback). Never mount it elsewhere, add it to a snapshot or put a bank's text or forecast values in committed frontend
  data (tests use fictitious banks). Never change a bank's permission fields without a documented, authorised review
  (`docs/phase-4ae-permissions-matrix.md`).
- Table-derived bank figures (Phase 4AF) are read only by `research/table_*.py` (local, offline, no model, no request), stored in migration 015's
  immutable tables, and reach the analytics only through `table_view.py` under the same internal gate; never import them outside `research/`,
  guess a missing, bracketed, footnoted or unmarked cell, or treat agreement with a model claim as proof (`docs/phase-4af-pdf-tables.md`).
  PDF glyphs are read only by `table_words.py` (`pdfminer.six>=20251230`, child process); never merge two figures or two period headers into one cell,
  and never loosen a rule to extract more values (`docs/phase-4ag-runbook.md`).
- Workbook figures (Phase 4AP) are read only by `research/xlsx_*.py` (stdlib, child process, no formula or macro), for ANZ's
  forecasts workbook only, and stored automatically when a column's history proves it (`xlsx-anz-6-anchored`, Phase 4AT: exact
  match, never a tolerance), with the owner's `--confirm` code over exactly the candidates (`xlsx-anz-3`/`-4`)
  or by the autonomous gate (`xlsx-anz-5-llm`, Phase 4AS): a model sees only `xlsx_llm_digest` (no figures) over a literal
  loopback IP, never writes, and every pick passes `xlsx_llm._Gate`. Never send workbook text to a hosted model or print an
  audit file (`data/research/llm-runs/`) in a tool session. Never run
  `tables extract --list`, `tables review` or `tables show` on a workbook through a tool session: they print values (real terminal only).
  A canonical mapping (Phase 4AR) is written only by `tables map` from the owner's positions, lives under `data/`, is never
  overwritten, and its contents are never displayed in a tool session (the CLI parses it and prints only hashes and counts):
  it holds workbook text. An agent never chooses a block. Real ANZ figures are stored: never print or view the bank API, bank page or a
  screenshot of them in a tool session.
- Forecast evaluation (Phase 4AV, `research/intelligence/`): a forecast counts only when published on a day strictly before the result's release,
  a benchmark uses only figures out before the forecast, no first figure is rebuilt from later data, and horizons of one to four quarters are
  never pooled. Never lower a minimum sample to make a statistic appear, and never let a model calculate or correct a figure. `/forecasts` shows
  bank figures: the same rule as the bank page applies, and it stays out of `netlify.toml`, `ROUTE_META` and every snapshot.
- The economic briefing (Phase 5A, `research/briefing/`) shows forecasts, so the `/forecasts` rule applies to its page, API and screenshots. A stored
  briefing is never rewritten and is hidden while any forecast in it may no longer be shown. A sentence holds only numbers its facts print; run
  `benchmarks/briefing/audit.py` on a COPY after changing one. An AI reading may use only the closed forms in `forms.py` and words from the closed list in `analyst.py`: never add a word
  that carries a claim, and measure a changed check on new labelled sentences. Only facts `analyst.permitted` allows reach a model, and the cash rate is
  the Reserve Bank's. The banking section says nothing about any bank's prices, customers or results.
- Nowcasts (Phase 5B, `research/econometrics/`): the design document is frozen; a new model, feature or rule needs a new `DESIGN_VERSION`, an entry under its Changes
  and new quarters, never another look at the spent holdout. A model's status comes from `evaluate.py` alone: never write "better" or "proven" by hand, and never relax a bar
  because a model just missed it. One bad series may only take away the models that read it: say so with `errors.NotEnoughData`, never a broad `except`, and never fill a figure the forecast itself needs. Raise `store.CODE_VERSION` when a change can move a figure, and rerun `benchmarks/econometrics/` on a COPY. Stored nowcasts are never
  rewritten. The page's `reserve_bank` field holds projections: never print it from the real database.
- Monthly prices and stored forecasts (Phase 5C, `adapters/spi/`, `research/inflation/`, `research/prospective/`): the design `infl-design-1` is frozen under the nowcast rule above. Before the month in
  `MONTHLY_FROM` a series repeats one quarterly figure: never use it by month. Only food may block a price release. The weights are typed from official tables: when a release prints others the component models stop, never carry on.
  A result on past quarters is exploratory: never call it proven, and never let it change which forecast is shown; only `track.py` on forecasts stored before their results may. A range or chance below its minimum sample is withheld with
  the reason. Transitional monthly CPI reports (April and May 2027) are unofficial and are not a quarterly CPI. A release that is collected but not explained sets `explained = False` in its adapter. Rerun `benchmarks/inflation/` on a COPY after a change to a model or range.
- Operational monitoring (`nzstats/ops/`) is read-only and offline: `status` opens the database `mode=ro`, never builds a
  runtime or scheduler, and alert payloads are built only from structured fields (never upstream text). Spec and runbook:
  `docs/phase-4f-operational-health.md`, `docs/phase-4f-runbook.md`. A scheduler switched off by choice is not a fault.
- Prefer small, TDD-driven changes. Watch each new test fail first.

## Design

Frontend work follows the installed `design-taste-frontend` skill and the `dataviz` skill. The skill is
aimed at landing pages and declares dashboards out of scope, so spec §9 wins on conflicts: dials are
DESIGN_VARIANCE 5, MOTION_INTENSITY 2, VISUAL_DENSITY 7; one accent; neutral palette; dark mode follows
`prefers-color-scheme`. Chart colours are validated with the dataviz validator (record in `docs/progress.md`).
Never edit the skill's own files.
