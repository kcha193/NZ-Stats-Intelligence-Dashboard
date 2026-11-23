# Phase 4AS: autonomous LLM forecast extraction, with the Phase 4AT acceptance audit

23 November 2026, Pacific/Auckland. Branch `feat/phase-4as-autonomous-llm-extraction` from main `37f3243` (Phase 4AR,
PR #71 merged). This is a personal research project, run on the owner's own computer, with no connection to the owner's
employer.

**Status: BUILT AND SYNTHETICALLY ACCEPTED; REAL PILOT BLOCKED (no local inference runtime). NO-GO for real figures
until a loopback model runs.** The autonomous pipeline, its permission, storage, view and CLI are built and tested. A
synthetic acceptance matrix of 168 scripted runs found one false-acceptance class, which is now closed (§5). No real model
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
| C | Deterministic evidence validation | IMPLEMENTED | `_Gate` in `xlsx_llm.py`: exact quotes, cited title and header, headline words, real GDP, stated unit, bold boundary, attribution, duplicates, twins (§5); then the unchanged `xlsx-anz-4` cell rules |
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
| Correct canonical indicator | Identifier pick, verifier independent choice (`model_disagreement`), headline words (`not_headline`), twin check (`competing_series`) |
| Explicitly supported unit | `unit_unstated`, `unit_evidence_not_allowed`; OCR needs a note on its own sheet naming OCR and percent |
| Correct statistical basis | `mapping_basis_mismatch` from the column's own header; GDP must be real (`gdp_not_real`) |
| Valid target period, verified boundary | Quarter-month dates; the model's start must equal the bold tail (`boundary_mismatch`) |
| Valid attribution | Legend must name the publisher (`attribution_not_publisher`, `attribution_contradicted`) |
| Printed value, exact cell provenance | Figures come from cells only, rounded as printed; formulas, percent formats, words refused |
| No contradiction, no duplicate | `verifier_contradicted`, `mapping_duplicate`, one column per (indicator, basis) |
| Independent verification | `verifier_*` codes; every check must be `pass` |
| LLM never writes | `interpret_autonomously` returns data; only `auto_extract_version_tables` stores |

## 5. Phase 4AT: synthetic acceptance audit

`backend/tests/research/llm_golden.py` holds 13 invented workbooks with gold answers and decoys, 15 scripted model
behaviours and a scorer that checks each emitted figure against the source cell. `test_xlsx_llm_acceptance.py`
asserts the results on every CI run. `benchmarks/llm_series/run.py --scripted` prints them.

Cases: headline GDP beside a component; real versus nominal; an annual column claimed as quarterly; headline versus
core CPI; unemployment with no unit; OCR with an ambiguous unit; different forecast boundaries; twin headline columns;
conflicting legends; a revised layout; third-party attribution; a prompt-injection note; adversarial number formats
(percent format, number stored as text, float artefact). Behaviours: honest; both models colluding on each decoy, or on
all; a decoy with an honest verifier; fabricated quotes; wrong coordinates; an early boundary; a wrong vintage; one
column for two indicators; a number in the output; non-JSON; identifier down; truncated; verifier down. A wrong
publication vintage and duplicated forecasts are covered by behaviours rather than cases.

**Finding (confirmed, fixed test-first):** with a second "Real GDP / % q/q" column on another sheet, two colluding models
that kept quiet about the twin got one of them accepted (2 false acceptances in 168 runs). The gate now refuses any pick
whose block title and unit header are printed by another forecast column (`competing_series`), whatever the models say.
Gate version `anz-gate-1` became `anz-gate-2`. A same-titled block with a different unit header is not a twin.

| Metric (scripted, 168 runs, gate `anz-gate-2`) | Result |
|---|---|
| False acceptance rate (accepted series not in gold) | 0 of 32 (was 2 of 34 with `anz-gate-1`) |
| Selection precision | 1.0 |
| Supported coverage, honest models | 16 of 17 (0.94). The miss: the injected note makes its sheet's context unsupported, so its GDP is refused. Precision first, by design |
| Numerical fidelity (printed value of a bold forecast cell, percent, publisher's) | 92 of 92 |
| Unit and period correctness | 92 of 92 (part of fidelity) |
| Citation validity | Every fabricated quote or wrong cell refused (`citation_mismatch`, `citation_position_invalid`) |
| Wrong vintage recorded as verified | 0 |
| Model failure or invalid output | Whole run refused, nothing accepted, in every case |
| Reproducibility | 168 of 168 replays give the identical audit hash and figures |
| Gate latency | mean 0.38 ms, max 3.3 ms per run (scripted; excludes model time) |

These measure the deterministic gate against adversarial models. They say nothing yet about a real model's coverage,
structured-output validity, latency or memory: that needs §7. A finite corpus cannot prove a zero false-acceptance rate
in general. Known limits: a decoy whose printed words are indistinguishable from the headline and that has no twin
column cannot be told apart by the gate, so it rests on the verifier; and the verifier sees the proposal.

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

Focused Phase 4AS and 4AT tests (permission, client, schema, digest, gate golden set, pipeline, acceptance): 156 pass.
`ruff check` and `ruff format --check` clean. Full backend suite, frontend, review: recorded in the PR.
