# Phase 4AS: Autonomous LLM Forecast Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Identify, verify, extract and store ANZ forecasts-workbook figures with no owner step: a local model
proposes and a second pass verifies the canonical series, and deterministic code accepts or refuses every figure.

**Architecture:** The model takes the place of the owner's Phase 4AQ answers A to F, and nothing else. A local
identifier model reads a structural digest of the workbook. The digest holds titles, headers, notes, coordinates and
bold boundaries, but no numbers. The model returns positions and fixed choices as strict JSON. A separate verifier
pass judges each proposal and makes its own independent choice. Only proposals that both passes agree on, and whose
citations match the cells exactly, become an in-memory `xlsx-anz-4` mapping with reviewer `model`. The unchanged
`xlsx-anz-4` rules then decide every figure, and so does a post-filter: only columns the model verified may emit.
Accepted figures are stored automatically as `xlsx-anz-5-llm`. No owner confirmation code is involved.

**Tech Stack:** Python 3.12, httpx (loopback only), SQLite. No new dependency.

**Spec:** the owner's Phase 4AS brief (22 November 2026), recorded in `docs/phase-4as-autonomous-llm-extraction.md` §0.

## Global Constraints

- ANZ content never reaches a hosted model. The inference URL must be `http://127.0.0.1:PORT` or `http://[::1]:PORT`. No hostname (not even `localhost`), no proxy (`trust_env=False`), no redirects.
- The permission is narrow: `llm_local_workbook = "approved"` applies only to manually imported ANZ forecasts workbooks. `llm_processing` stays `denied`, so PDFs, summaries and private or public display are unchanged.
- `llm_refusal` is extended, never bypassed. Every existing caller passes no `document`, so its behaviour is unchanged.
- No new crawler, scheduler, snapshot or public API path. No migration.
- A model never supplies a value, unit or word the workbook does not print. Its output is positions and enumerated choices. Every quote it makes is checked against the cell.
- The tool session never sees workbook text. The CLI prints counts, codes, model ids and hashes only. The audit file lives under `data/` (mode 0600).
- Legacy `xlsx-anz-3` and `xlsx-anz-4` paths and goldens are unchanged.

## Review Focus

- A model returning valid JSON that cites a real cell with a paraphrased quote must be refused (`citation_mismatch`), not accepted as approximately right.
- A model that picks the same column for two indicators, or two columns for one (indicator, basis), must refuse both picks (`mapping_duplicate`), not keep the first.
- A verifier that says `supported` but names a different column must count as `model_disagreement`.
- A run where the endpoint is down, times out or returns non-JSON must store nothing and leave the previous extraction current.
- Withdrawing `llm_local_workbook` must remove stored `xlsx-anz-5-llm` figures from the internal view immediately, without deleting rows.

---

### Task 1: Narrow source permission

**Files:** Modify `backend/src/nzstats/research/registry.py`, `config/research_sources.toml` (`[institutions.anz]`),
`backend/tests/research/bank_support.py`. Test: `backend/tests/research/test_llm_local_workbook_permission.py`.

**Produces:** `FORECASTS_WORKBOOK = "forecasts_workbook"`, an enum `LlmLocalWorkbook(DENIED, APPROVED)`, the fields
`llm_local_workbook`, `llm_local_workbook_approved_by`, `_approved_on` and `_note`, and
`Institution.llm_refusal(*, hosted, acquisition=None, document=None)`.

- [ ] Tests:
  - ANZ `llm_refusal(hosted=False, acquisition="manual", document=FORECASTS_WORKBOOK)` is None.
  - The same call with `hosted=True` gives `"source permits local models only for its forecasts workbook"`.
  - With `acquisition="crawl"`, or with `document=None`, it is refused.
  - Each `display_level` and `private_display_level` is still `none`.
  - Approval without its by, on and note fails registry load. Approval without `manual_import = "approved"` fails registry load too.
  - Every other institution keeps `denied`.
- [ ] Watch them fail, implement, update the ANZ pin (model allowed only for the workbook, locally), then run the bank, registry and llm tests.

### Task 2: Loopback JSON model client

**Files:** Create `backend/src/nzstats/research/local_model.py`. Test: `backend/tests/research/test_local_model.py`.

**Produces:** `LocalModelSettings(base_url, model, verifier_model, timeout_seconds, max_output_tokens, max_input_chars,
structured)`, `load_local_model_settings(env) -> LocalModelSettings | None` (reads `NZSTATS_TABLE_LLM_*`; None when
unset), the Protocol `JsonModel { model: str; hosted: bool; complete(system: str, user: str, schema: dict) -> str }`,
`LocalJsonModel(_HttpProvider)`, and `FakeJsonModel(responses)`.

- [ ] Tests:
  - `http://localhost:1234/v1`, a LAN IP, https, credentials or a path with a query are each refused, with fixed `LocalModelError` codes.
  - `http://127.0.0.1:1234/v1` and `http://[::1]:1234/v1` are accepted.
  - A 3xx gives `http_error`.
  - Input over `max_input_chars` is refused before any request.
  - `finish_reason == "length"` gives `output_truncated`.
  - The body sends `temperature: 0`, `seed: 0` and `response_format` `json_schema` when `structured` is set.
  - The client is built with `trust_env=False` and `follow_redirects=False`.

### Task 3: Structural digest

**Files:** Create `backend/src/nzstats/research/xlsx_llm_digest.py`. Test: `backend/tests/research/test_xlsx_llm_digest.py`.

**Produces:** `workbook_digest(wb: WorkbookCells) -> dict`. Each sheet gives its position, name and state, plus:

- `columns[]` (sheet, block, column, title cell and text, header cell and text, first bold date, last date, count);
- `notes[]` (cell, text);
- `other_text[]` (cell, text; cover sheets);
- `dates` (first, last, count).

The digest holds no numeric cell value. It is capped at 400 text cells of at most 500 characters each.

- [ ] Tests:
  - No numeric value from the synthetic workbook appears in `json.dumps(digest)`.
  - Coordinates and texts round-trip.
  - The bold boundary date is correct.
  - Hidden sheets are listed as hidden with no cells.

### Task 4: Strict output schemas and prompts

**Files:** Create `backend/src/nzstats/research/xlsx_llm_schema.py`. Test: `backend/tests/research/test_xlsx_llm_schema.py`.

**Produces:**

- the constants `IDENTIFIER_PROMPT_VERSION = "anz-series-identify-1"`, `VERIFIER_PROMPT_VERSION = "anz-series-verify-1"` and `INDICATORS = ("gdp", "cpi_inflation", "unemployment", "ocr")`;
- `parse_proposal(text) -> Proposal` and `parse_verdict(text) -> Verdicts`, which raise `ModelOutputInvalid(code)`;
- `identifier_prompt(digest) -> (system, user)` and `verifier_prompt(digest, proposal_json) -> (system, user)`;
- `PROPOSAL_SCHEMA` and `VERDICT_SCHEMA` (JSON Schema dicts sent as `response_format`).

Shape rules:

- Exact key sets. No numeric value fields. Enums only.
- A citation is `{sheet:int, cell:A1, quote:str}`.
- `status` is one of `selected`, `not_found` or `ambiguous`. `basis` is one of `quarterly`, `annual` or `annual_average`. GDP `price_basis` is one of `real`, `nominal` or `not_stated`.
- Verdict values are `supported`, `contradicted` or `insufficient_evidence`. Check values are `pass`, `fail` or `unclear`.

- [ ] Tests:
  - Each of these gives `model_output_invalid`: an unknown key, a bool as a position, a value field, a duplicate key, an oversize response (over 64 KiB) and non-JSON.
  - A fenced ```json block is accepted only when it is the whole response.

### Task 5: Deterministic acceptance and the autonomous interpreter

**Files:** Create `backend/src/nzstats/research/xlsx_llm.py`. Modify `xlsx_mapping.py` (reviewer `model`; OCR only
for reviewer `model`, and only with unit evidence on its own sheet that names OCR and percent alone) and `xlsx_anz.py`
(the OCR evidence rule). Test: `backend/tests/research/test_xlsx_llm.py`.

**Produces:** `AUTONOMOUS_INTERPRETER_VERSION = "xlsx-anz-5-llm"`, and `interpret_autonomously(wb, *, publisher_names,
document_title, workbook_sha256, identifier: JsonModel, verifier: JsonModel, run_on: date) -> AutonomousResult(forecasts,
rejections, audit: dict, mapping_sha256: str | None)`.

Pipeline:

1. Build the digest.
2. Run the identifier, then parse its output.
3. Check the citations. Every quote must equal its cell text after whitespace normalisation (`citation_mismatch`, `citation_position_invalid`). The selection's title and header cells must be cited (`evidence_incomplete`).
4. Run the verifier on the proposal.
5. Gate each indicator:
   - `verifier_contradicted` or `verifier_insufficient_evidence`;
   - any check other than `pass` gives `verifier_check_failed`;
   - an independent choice that differs gives `model_disagreement`;
   - competing series that are not empty give `competing_series`;
   - a model unit different from the deterministic unit gives `unit_mismatch`;
   - a model boundary date different from the bold tail start gives `boundary_mismatch`;
   - GDP `price_basis` other than `real`, or a label naming nominal, gives `gdp_not_real`;
   - attribution other than the publisher gives `attribution_contradicted`.
6. Build the mapping with `mapping_from_positions(..., reviewer="model")`. It refuses duplicates.
7. Run `interpret_anz_workbook(mapping=...)`.
8. Turn any forecast without `mapping_entry` into `not_model_verified`, once per column.
9. Verify the publication date. The quote must match and the date must parse from the cell text, or the run records `publication_date_unverified` (not stated).
10. Any model failure gives one whole-run refusal code (`model_unavailable`, `model_output_invalid`, `model_output_truncated`). No forecasts.

Each forecast's evidence adds `model_run` (identifier and verifier model ids, prompt versions, response SHA-256s,
the verdict, the audit SHA-256).

- [ ] Golden cases (one test each, with scripted fake model responses):
  - headline beside component GDP; nominal GDP picked;
  - quarterly basis claimed for an annual column;
  - core CPI picked as headline; unemployment with no unit note; OCR with a unit note that does not name OCR;
  - different boundaries by series; a model boundary that is wrong;
  - an incorrect publication date; a contradictory note; third-party attribution;
  - a prompt-injection cell (the injected instruction makes the identifier pick a variant, and the verifier or the gate refuses it);
  - a fabricated quote; a wrong coordinate; a number in the model output (schema refuses it);
  - a layout drift (the second vintage moves a column, and fresh identification maps the new place);
  - verifier disagreement; a verifier that rubber-stamps a contradiction it should catch (the deterministic gate still refuses it).
  Each test asserts the exact codes and that no false figure is emitted.

### Task 6: Automatic storage and consumers

**Files:** Modify `table_ingest.py` (add `auto_extract_version_tables`), `table_view.py` and `bank_analytics.py`
(the interpreter lists; `table_view` withdraws `xlsx-anz-5-llm` figures when `llm_refusal(..., document=...)` refuses).
Test: `backend/tests/research/test_xlsx_llm_pipeline.py`.

**Produces:** `auto_extract_version_tables(conn, version_id, artifacts, registry, now, *, identifier, verifier,
run_dir: Path, dry_run=False, isolate=None) -> TableIngestResult`. It checks permission through
`llm_refusal(hosted=identifier.hosted or verifier.hosted, acquisition, document=FORECASTS_WORKBOOK)`. It stores under
the digest `sha256(cells_sha256 : mapping_sha256 : models : prompts)` and writes the audit JSON with mode 0600.

- [ ] Tests:
  - Stores with no confirm; a second identical run is `unchanged`.
  - A hosted model is refused before any request (the fake records zero calls).
  - A PDF version is refused. A revoked permission stores nothing and hides the stored figures.
  - A model failure stores nothing and the earlier extraction stays latest.
  - Rollback: re-applying the `xlsx-anz-4` extraction afterwards is refused as superseded, so restore a backup.
  - The bank analytics mark the figures `history_unverified`. There is no single-bank consensus.
  - The audit file is 0600 under `run_dir`.

### Task 7: CLI and import hook

**Files:** Modify `research/cli.py`. Test: in `test_xlsx_llm_pipeline.py`.

- [ ] `nzstats research tables auto VERSION_ID [--dry-run]` prints: status, figures by indicator, rejection codes, the
  identifier and verifier model ids, the prompt versions and the audit SHA-256. It prints no workbook text.
- [ ] `nzstats research import ... --format xlsx` runs `auto` after a successful import when `NZSTATS_TABLE_LLM_*` is
  set, and prints `autonomous extraction not configured` otherwise. No prompt.
- [ ] The test runs the CLI with a fake model through an injection seam and checks that stdout contains no fixture text.

### Task 8: Local model benchmark (synthetic only)

**Files:** Create `benchmarks/llm_series/run.py` and `README.md`. It is not imported by `backend/`.

- [ ] For each model at the loopback endpoint: run the Task 5 golden workbooks end to end, and record structured-output
  validity, accepted series, false acceptances (accepted but not the gold column), refusals, latency and peak RSS of the
  server process. Results go in the phase doc.

### Task 9: Real run, verification, report

- [ ] Back up and verify the backup. Check that the version 5 SHA-256 begins `4c2d4b47cdf2`.
- [ ] Run `tables auto 5 --dry-run`, then `tables auto 5`, recording counts and codes only.
- [ ] Check the internal view through the API: counts, units, periods, no duplicates, no consensus from a single bank, `history_unverified`.
- [ ] Check that the snapshot is byte-identical. Rehearse revocation and rollback.
- [ ] Run the full suite and ruff. Get independent Superpowers and Caveman reviews. Write the phase doc, update `CLAUDE.md` and progress, and open a PR without merging it.
