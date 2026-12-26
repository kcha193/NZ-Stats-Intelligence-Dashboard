# Phase 4AU: work in progress (27 December 2026)

Not finished and not ready to merge. Nothing here has touched the real database or changed a source permission.

## Built
- Local model runtime: `nzstats research tables runtime`, a readiness check before `tables auto`, a context check, bounded
  output, per-call diagnostics, prompts version 2.
- OCR (`nzstats/ocr/source.py`, `store.py`, `collect.py`, migration 017): reads the Reserve Bank's decisions page and table
  B2, stores only when the two agree. `RefreshCoordinator(extras=...)` can run it on open. **Not wired into `cli.py`**, so
  the dashboard makes no Reserve Bank request yet, and there is no API or page for it.

## Evidence so far
- Real inference, one synthetic case only (`clean`), Qwen3.5-9B Q4 on llama.cpp: about 13 tokens a second. With the final
  prompt all 4 series had the right position and basis (87 s), but unit, sheet type, publication date and attribution
  were still wrong, so the gate would accept none. The full benchmark, and Gemma, have not been run.
- OCR, real files: 215 decisions since 1999; all 27 changes since 2018 took effect one day after the announcement; the
  Bank's own quarterly averages equalled ours in 35 of 35 quarters.
- December 2026 Monetary Policy Statement data file: its GDP, CPI and unemployment history equals the stored Stats NZ
  figures over at least the latest 40 quarters. A proven source of GDP, CPI, unemployment and OCR forecasts, not yet built.

## Decision for the owner
The Bank's terms (updated 26 November 2026) now permit automated access: at most 120 requests an hour and a User-Agent of
the form `RBNZ-Automated-Agent/<organisation>/<application>`. The registry still records the old prohibition. Its
robots.txt disallows AI agents such as `Claude-User`, so an agent session should make no further requests there; the
dashboard's own collector may. Confirm this reading before the collector is wired in.

## Next
1. Wire `collect_ocr` in `cli.py`; add `/api/ocr` and the `/ocr` page; update `docs/data-sources/ocr.md`.
2. Read the Statement's projections (interpreter `xlsx-rbnz-1`) and show them as a reference, never as a bank.
3. Clarify the unit, sheet, date and attribution wording, then run the whole benchmark on Qwen, Gemma and the pair.
4. Bank Outlooks improvements, source readiness matrix, full regression, documentation, pull request.
