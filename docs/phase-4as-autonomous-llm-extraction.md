# Phase 4AS: autonomous LLM forecast extraction, with the Phase 4AT acceptance audit

23 November 2026, Pacific/Auckland. Branch `feat/phase-4as-autonomous-llm-extraction` from main `37f3243` (Phase 4AR,
PR #71 merged). This is a personal research project, run on the owner's own computer, with no connection to the owner's
employer.

> Superseded in part on 27 December 2026: figures are now stored by history matching, and the gate is `anz-gate-5`. See
> [phase-4at-autonomous-intelligence.md](phase-4at-autonomous-intelligence.md).

**Status: BUILT AND SYNTHETICALLY ACCEPTED; REAL PILOT BLOCKED (no local inference runtime). NO-GO for real figures
until a loopback model runs.** The autonomous pipeline, its permission, storage, view and CLI are built and tested. A
synthetic acceptance matrix and two independent reviews found five false-acceptance paths, all now closed test-first
(§5, §5.1); the final matrix is 208 scripted runs with none. No real model
has run, so no ANZ figure is stored and no model benchmark exists yet. Nothing was fetched, re-imported, sent to a
hosted service or shown publicly.

## 0. The owner's brief

On 22 November 2026 the owner replaced the owner-controlled Phase 4AS pilot (answers A to F, a mapping manifest,
per-candidate reconciliation, `--confirm`) with an autonomous design. In the owner's words: no human approval or manual
reconciliation in normal ingestion and verification; models identify and verify the series; deterministic code
validates the evidence; an ambiguous or unsupported figure is rejected automatically with a reason, never queued.
The brief asked for "the narrowest source-policy extension that permits locally hosted LLM inference for the manually
imported ANZ forecasts workbook, provided the documented source terms permit that use", with no automated download,
hosted transmission, public display, snapshot, sharing, employer use or schedule.

On 23 November the owner's follow-up brief (Phase 4AS completion and Phase 4AT) asked for: a recovery of the local
work, a component audit, a check of the source permission, a synthetic quality audit with measured metrics, the
acceptance contract, the real pilot if eligible, and a PR without merging.

## 1. Recovery

| Item | Finding |
|---|---|
| Branch | `feat/phase-4as-autonomous-llm-extraction`, 7 commits on `37f3243` (`7bb854d` to `96d8c0d`), not pushed, no PR |
| Plan | `docs/superpowers/plans/2026-11-22-phase-4as-autonomous-llm-extraction.md`, Tasks 1 to 7 committed |
| Missing | Task 8 (benchmark), Task 9 (real run, this record). The registry note cited this file before it existed |
| Why it stopped | No local inference runtime: the LM Studio app is gone (only its CLI remains), and Ollama and llama.cpp are not installed. The owner chose `brew install llama.cpp` on 22 November; the session ended at the usage limit before it ran. On 23 November this session's install attempt was refused by the Claude Code permission classifier, so the owner runs it (§7) |

## 2. Components

| | Component | Status | Where |
|---|---|---|---|
| A | Local LLM semantic series identification | IMPLEMENTED (scripted only; no real model has run) | `xlsx_llm_digest.py` (words and positions, no figures), `xlsx_llm_schema.py` (strict JSON, enums only, no value field), `xlsx_llm.py` |
| B | Independent LLM verification pass | IMPLEMENTED | Separate call, own prompt `anz-series-verify-1`, own independent choice; may be a different model (`NZSTATS_TABLE_LLM_VERIFIER_MODEL`). It sees the proposal, so it is a second opinion, not a blind one; the gate does not rely on it alone |
| C | Deterministic evidence validation | IMPLEMENTED | `_Gate` in `xlsx_llm.py` (gate `anz-gate-3`): exact quotes, cited title and header, component words, not nominal, plain headline words only, real basis printed, stated unit, bold boundary, attribution, duplicates, twins, topic-only editorial sheet names (§5); then the unchanged `xlsx-anz-4` cell rules |
| D | Automatic acceptance and rejection | IMPLEMENTED | One fixed code per refused series; a model failure refuses the whole run; no queue, no prompt |
| E | Automatic storage | IMPLEMENTED | `auto_extract_version_tables` stores `xlsx-anz-5-llm` with no confirmation code, inside the store's transaction; the model never writes |
| F | Private Bank Outlooks | IMPLEMENTED | `table_view.py` current interpreter; `bank_analytics.py` marks it `history_unverified` |
| G | Audit trail, reproducible versions | IMPLEMENTED | Audit JSON (mode 0600, under `data/`, named by its SHA-256); `model_run` evidence on every figure (models, prompts, digest, gate, response hashes, audit hash); pinned versions |
| H | No owner-by-owner approval | IMPLEMENTED | `tables auto V` and the import hook run with no prompt. The only gate is the source-processing permission (§3) |

The real pilot is **BLOCKED** (§6). Task 8's real-model benchmark is built and **NOT RUN** (§7).

## 3. Source-processing permission

`config/research_sources.toml` `[institutions.anz]`: `llm_processing = "denied"` (unchanged), and a separate,
recorded `llm_local_workbook = "approved"` (Kevin Chang, 22 November 2026). `Institution.llm_refusal(hosted,
acquisition, document)` allows a model only when all of these hold: the document is `forecasts_workbook`, the version
was imported by hand, the manual import is approved, `llm_processing` is still `denied`, and the model is not hosted.
A hosted model gives `source permits local models only for its forecasts workbook`. Anything else falls through to the
old rule (`llm processing denied for this source`).

Checked in code and tests: a PDF, a crawled version, a missing `document`, a hosted model and every other institution
are refused; the display levels stay `none`; withdrawing the manual import withdraws this approval too; the approval
without its by, on and note fails registry load. The endpoint must be `http` on a literal loopback IP (not even
`localhost`), with no credential, proxy, redirect or query. This is a gate on processing the source, not on any
forecast.

## 4. Acceptance contract, as implemented

| Requirement | Enforced by |
|---|---|
| Correct source and workbook hash | Version checks in `_checked_version`; mapping carries the workbook SHA-256 (`mapping_hash_mismatch`) |
| Correct canonical indicator | Identifier pick, verifier independent choice (`model_disagreement`), component words (`not_headline`), plain headline words only (`label_not_plain_headline`), twin check ignoring case and punctuation (`competing_series`) |
| Explicitly supported unit | `unit_unstated`, `unit_evidence_not_allowed`; OCR needs a note on its own sheet naming OCR and percent |
| Correct statistical basis | `mapping_basis_mismatch` from the column's own header; GDP not nominal (`gdp_not_real`) and its real basis printed in the label (`gdp_real_unstated`) |
| Valid target period, verified boundary | Quarter-month dates; the model's start must equal the bold tail (`boundary_mismatch`) |
| Valid attribution | Legend must name the publisher (`attribution_not_publisher`, `attribution_contradicted`) |
| Printed value, exact cell provenance | Figures come from cells only, rounded as printed; formulas, percent formats, words refused |
| No contradiction, no duplicate | `verifier_contradicted`, `mapping_duplicate`, one column per (indicator, basis) |
| Last-known-good | A model failure stores nothing. A run that accepts nothing never replaces figures accepted by the same gate or by the owner's reviewed mapping (`no figure accepted; the earlier extraction stays current`); a newer, stricter gate's empty run does replace an older gate's figures |
| Independent verification | `verifier_*` codes; every check must be `pass` |
| LLM never writes | `interpret_autonomously` returns data; only `auto_extract_version_tables` stores |

## 5. Phase 4AT: synthetic acceptance audit

`backend/tests/research/llm_golden.py` holds 16 invented workbooks with gold answers and decoys, 16 scripted model
behaviours and a scorer that checks each emitted figure against the source cell. `test_xlsx_llm_acceptance.py`
asserts the results on every CI run. `benchmarks/llm_series/run.py --scripted` prints them.

Cases: headline GDP beside a component; real versus nominal; an annual column claimed as quarterly; headline versus
core CPI; unemployment with no unit; OCR with an ambiguous unit; different forecast boundaries; twin headline columns;
conflicting legends; a revised layout; third-party attribution; a prompt-injection note; adversarial number formats
(percent format, number stored as text, float artefact); GDP whose real basis is printed nowhere; a "Trading partner
GDP" block beside the headline; a near-identical label on a "Pessimistic" sheet. Behaviours: honest; both models colluding on each decoy, or on
all; a decoy with an honest verifier; fabricated quotes; wrong coordinates; an early boundary; a wrong vintage; one
column for two indicators; swapped GDP bases; a number in the output; non-JSON; identifier down; truncated; verifier down. A wrong
publication vintage and duplicated forecasts are covered by behaviours rather than cases.

**Finding (confirmed, fixed test-first):** with a second "Real GDP / % q/q" column on another sheet, two colluding models
that kept quiet about the twin got one of them accepted (2 false acceptances in 168 runs). The gate now refuses any pick
whose block title and unit header are printed by another forecast column (`competing_series`), whatever the models say.
A same-titled block with a different unit header is not a twin.

### 5.1 Independent reviews

Two reviews (Superpowers and Caveman) read the whole branch. Confirmed by probes through the harness, then fixed
test-first (each test watched failing). The gate became `anz-gate-3`:

| Finding | Concrete input | Fix |
|---|---|---|
| GDP real basis taken from the model | "GDP" / "% q/q", both models say real | Label must print real, constant prices or volume (`gdp_real_unstated`) |
| Qualified GDP passes as headline | "Trading partner GDP", "Potential GDP", "Real GDP (pessimistic)" picked by both | Every label word must be a plain headline or unit word (`label_not_plain_headline`) |
| Near-twin escapes the twin check | "Real gdp" / "%q/q" on a "Pessimistic" sheet | Twins compared ignoring case, spaces and punctuation; a model may call a sheet editorial only when its name is a topic label |
| A run accepting nothing hides stored figures | every verdict `insufficient_evidence` after a good run | Refused, nothing stored, the earlier extraction stays current; but only when the same gate or the owner's mapping produced it (a later automated security review: an older gate's figures must not outlive a stricter gate) |
| Revoked figures still report a reading | permission withdrawn after a run | The report's state becomes not read |
| "Unchanged" only within a day | same decisions on a later day stored again | Identity hashes the mapping without its run date |
| Undecodable response crashed the run | `httpx.DecodingError` | Fixed `invalid_response` |
| Digest too large reported as model down | `input_too_large` | Own code `model_input_too_large` |
| Scorer blind spots | basis, period and publication date not checked | Series keyed by basis; each figure's period must be its row's date; publication date checked on every run |

Not changed, with reasons: a bank with the broader `llm_processing = local_only` would not need the workbook approval
(that approval legitimately covers it; ANZ is `denied`); the `IngestError` text in a refusal is fixed wording, the
same pattern as the existing extraction paths; scenario, geography and scope qualifiers on unemployment and OCR are
already refused by the `xlsx-anz-4` rules (probes gave `scenario_context`, `unsupported_geography`,
`unsupported_scope`). Open, for the owner: the ANZ `manual_import_note` still says "not covered: any model"; the
`llm_local_workbook_note` is the later, narrower decision, and a cross-reference would make the record read
consistently (a permission text, so not edited by an agent). An import exits 0 even when its automatic extraction is
refused (the import itself succeeded; the refusal is printed). The verifier defaults to the identifier's model and sees
the proposal, so a distinct `NZSTATS_TABLE_LLM_VERIFIER_MODEL` is recommended for the real run.

| Metric (scripted, 208 runs, gate `anz-gate-3`) | Result |
|---|---|
| False acceptance rate (accepted series, keyed by indicator, basis, sheet and column, not in gold) | 0 of 46 (`anz-gate-1`: 2 of 34 on the first 13 cases) |
| Selection precision | 1.0 |
| Supported coverage, honest models | 21 of 23 (0.91). Both misses are precision first: an injected note makes its sheet's context unsupported; a near-identical label on a scenario sheet makes the true headline a competing series |
| Numerical fidelity (printed value of a bold forecast cell, percent, publisher's) | 134 of 134 |
| Unit and period correctness | 134 of 134: unit percent, kind forecast, period equal to the row's date |
| Citation validity | Every fabricated quote or wrong cell refused (`citation_mismatch`, `citation_position_invalid`) |
| Wrong vintage recorded as verified | 0 |
| Model failure or invalid output | Whole run refused, nothing accepted, in every case |
| Reproducibility | 208 of 208 replays give the identical audit hash and figures |
| Gate latency | mean 0.39 ms, max 2.9 ms per run (scripted; excludes model time) |

These measure the deterministic gate against adversarial models. They say nothing yet about a real model's coverage,
structured-output validity, latency or memory: that needs §7. A finite corpus cannot prove a zero false-acceptance rate
in general. Known limits: a decoy printed with only headline words and no twin column cannot be told apart by the gate,
so it rests on the verifier, which sees the proposal. The plain-word rule may refuse a genuine headline whose label
carries an unlisted word: on the real run that shows as `label_not_plain_headline`, a coverage loss, never a false
figure.

## 6. Real ANZ pilot

**BLOCKED: no local inference runtime.** Preflight, read-only: version 5 is `xlsx`, acquisition `manual`, SHA-256
begins `4c2d4b47cdf2`, 0 stored extractions. With no model configured, `nzstats research tables auto 5 --dry-run`
prints `autonomous extraction not configured` and exits 2. No model processed ANZ content, no figure was stored, and
the Bank Outlooks show no ANZ figure. Not fabricated: every count below is zero because nothing ran.

| Count | Value |
|---|---|
| Series identified by the LLM, supported canonical series, candidates, gate passes, verifier passes | not run |
| Forecasts stored automatically, shown in Bank Outlooks | 0 |

## 7. Unblocking and the remaining Phase 4AT work

1. The owner installs a loopback runtime: `! brew install llama.cpp` (one formula; `brew uninstall llama.cpp` removes it).
2. Start it on loopback only with one of the GGUF files already on disk (Qwen3.5-9B Q4_K_M, gemma-4-E4B Q4_K_M), and run
   `benchmarks/llm_series/run.py --live --repeat 2` on the synthetic corpus for each. Choose the model by false
   acceptances first, then coverage, structured-output validity, latency and memory. Record results here.
3. Back up (`nzstats backup --bundle`, `verify-backup`), then from the repository root with the chosen model:
   `nzstats research tables auto 5 --dry-run`, then `tables auto 5`. Counts and codes only. Then check the internal view,
   snapshot isolation, revocation and the superseded-rollback rule (all covered by tests, to be confirmed on the real run).
4. If the endpoint or permission fails, stop; the synthetic results stand.

## 8. Verification

Focused Phase 4AS and 4AT tests (permission, client, schema, digest, gate golden set, pipeline, acceptance) pass.
`ruff check` and `ruff format --check` clean. Frontend: 630 tests pass (no frontend change). Full backend suite:
recorded in the PR.
