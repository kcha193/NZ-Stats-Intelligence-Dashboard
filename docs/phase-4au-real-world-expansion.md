# Phase 4AU: real forecasts beside official results (27 December 2026)

Branch `feat/phase-4au-real-world-expansion` from main `e238b97`.

**Verdict: CONDITIONAL GO for local, internal use.** The dashboard can now show genuine, current forecasts of GDP, CPI,
unemployment and the Official Cash Rate beside the official results, and the cash rate itself. All of them come from one institution,
the Reserve Bank. No bank has a current forecast, so there is no bank consensus.

Two conditions:

1. **The owner's own database holds none of this yet.** Everything was proven on a verified copy, from genuine files saved on 27 December.
2. **Nothing new arrives by itself yet.** The collector is built and wired to the dashboard's opening check, but makes no
   request until the owner approves the Reserve Bank in `config/research_sources.toml`. It has never run against the live site.

## What changed

| Part | Where |
|---|---|
| Cash rate: read, reconcile, store, serve | `nzstats/ocr/source.py`, `store.py`, `collect.py`, migration 017, `GET /api/ocr`, `/ocr` page |
| Monetary Policy Statement projections, interpreter `xlsx-rbnz-1` | `research/rbnz_mps.py`, `rbnz_ingest.py` |
| Collection when the dashboard is opened (off until approved) | `research/on_open.py`, `RefreshCoordinator(extras=...)` |
| Forecasts beside official results, and what is held or missing | `research/bank_outlook.py`, `InstitutionOutlook.tsx`; internal gate only |
| Local model runtime check, bounded output, context check, diagnostics | `research/local_model.py`, `nzstats research tables runtime` |
| Model output tied to the workbook: citations only of cells with text, one verdict for each proposed series | `research/xlsx_llm_schema.py` (prompts 4), digest `anz-digest-3` |

The gate (`anz-gate-5`) and every validation threshold are unchanged. No permission flag was changed.

## Forecast coverage

Before, no institution had a current forecast of any indicator on the dashboard. After (on the copy):

| Institution | GDP | CPI | Unemployment | OCR | Why |
|---|---|---|---|---|---|
| Reserve Bank | **Current**, 28 figures | **Current**, 26 | **Current**, 13 | **Current**, 13 | Statement of 9 December 2026, quarters to December 2029 |
| ANZ | Held back, 20 | Held back, 27 | Held back, 9 | None | A newer ANZ report (11 November) could not be read, so older figures are not called current |
| Treasury | None | None | None | None | Stored reports are fortnightly updates without a forecast table |
| ASB, BNZ, Westpac, Kiwibank | No access | No access | No access | No access | Not permitted in the registry |

The Reserve Bank and the Treasury are references. They never count as a bank, enter a bank median or make a consensus.

## Source readiness

| Source | Import by hand | Automatic access | Model processing | Blocker |
|---|---|---|---|---|
| Reserve Bank | Approved | **Terms now allow it; registry not updated** | Not needed | Owner's decision |
| Treasury | Approved | Site refuses automated requests (HTTP 403) | Hosted, bounded policy only | The half-yearly update for 2026 was not found; its tables need a hand import |
| ANZ | Approved | No | Local model, workbook only | A workbook newer than 11 November |
| ASB | Denied | robots.txt blocks the report PDFs | Denied | Terms not read |
| BNZ, Kiwibank | Denied | Not examined | Denied | Robots and terms not examined |
| Westpac | Denied | Site refused the probe (HTTP 403) | Denied | Terms not read |
| NZIER, Infometrics, Deloitte | Denied | Not examined | Denied | Robots and terms not examined |

Public availability is not permission, so nothing was fetched from any bank.

## Evidence on genuine data

- **Projections.** 80 figures from the December 2026 Statement. A separate read of the original file with `openpyxl` found 80 of 80 equal.
- **Proof of identity.** A column is accepted only when its identifier, name, adjustment and unit match **and** its latest 40 quarters equal
  the stored Stats NZ history. Testing all 94 columns of the sheet against every official measure (1,692 comparisons) let
  through the 5 right ones and no others. That is evidence about this file, not a guarantee for every file.
- **Cash rate.** 215 decisions; all 27 steps since 2018 matched; 35 of 35 quarterly averages equal the Bank's own.
  Full table: [ocr.md](data-sources/ocr.md).
- **Repeat runs** add nothing. **Damaged files** (an altered rate, a cut-off page, a file that is not a workbook) are refused and the last
  good data stays.
- **Public snapshot** exported from the same database holds no Reserve Bank, cash rate or bank content.

A forecast is never overwritten by an outcome. The September quarter shows both: the Bank expected 0.6% GDP growth and Stats NZ
published 0.3%.

## ANZ

- **The PDF stays refused, correctly.** 49 rejections and 0 figures, for the reasons recorded in Phase 4AM: the tables do not mark which
  columns are forecasts, one gives no unit, and rows cannot be tied to one header. No rule or model can supply what is not printed. ANZ's
  PDFs may not be given to any model, so a hybrid reader was not tried on them.
- **The 56 workbook figures stay held back.** They predate the unread report. Showing them as current would be false.
- **The fix is a newer workbook**, saved by hand from ANZ's site. It is then read with no further step.

## Approaches compared

| Approach | Synthetic corpus (16 workbooks) | Genuine files |
|---|---|---|
| A. Layout rules only | 0 figures: the rules never guess what a column means | ANZ workbook: 0 |
| B. History proof | 0 figures: invented histories match nothing | ANZ workbook: 56. Reserve Bank file: 80 with its identifiers. 0 wrong |
| C. Local model with the gate (Qwen) | 31 series, 0 false, 57% of the scored series | ANZ workbook: 0 accepted; 4 of 4 proposals right |
| D. History first, then the model | Same as C | Same as B: the model is asked only when no history matches |

**D is what runs.** For the genuine files held today, B does all the work, at no model cost and in seconds.

## The local model, measured

MacBook Air M4, 24 GB, llama.cpp on `127.0.0.1`, 4-bit models, thinking off, no cost and nothing sent off the machine. The same model
identifies and verifies, in two separate calls.

**Synthetic corpus**, 16 invented workbooks, one run each:

| | Qwen3.5-9B | Gemma 4 E4B |
|---|---|---|
| Series accepted | 31 | 18 |
| **False acceptances** | **0** | **1** (see below) |
| Figures equal to the source cell | 91 of 91 | 54 of 54 |
| Scored series recovered | 57% (13 of 23) | 9% (2 of 23) |
| Replies that broke the contract | 0 | 0 |
| Mean time for a workbook | 147 s | 97 s |
| Mean time for a call | 71 s | 48 s |
| Output speed | 8.7 tokens a second | 15.1 |
| Peak resident memory of the server | 3.0 GB in this run, up to 6.9 GB seen earlier | 6.2 GB |

Results: `benchmarks/llm_series/results/2026-12-27-*.json`.

**The genuine ANZ workbook**, Qwen, read locally in memory and nothing stored. The history proof supplies an independent answer key:

| Measure | Result |
|---|---|
| Columns proposed that are the proven ones | 4 of 4 (three CPI bases, unemployment) |
| Wrong columns proposed | 0 |
| Proven series missed | GDP, quarterly and annual |
| **Accepted after verification** | **0**: the verifier answered "insufficient evidence" to all four |
| Time | 619 seconds, against seconds for the history proof |

So the model has **not** ingested any genuine institutional figure. It is a fallback that has been right but unhelpful on the one real file it has seen.

How to read these numbers:

- Zero false acceptances in 16 small invented workbooks and one real one is not proof of safety. By the rule of three, 0 in 31 still
  allows a true rate near 10%.
- Prompts were revised several times while looking at four of the synthetic cases (`clean`, `nominal_vs_real`, `mixed_boundaries`, `core_cpi`), so
  coverage on those is optimistic. They were then frozen for the runs above.
- Coverage moved a lot between prompt versions; false acceptances did not. The gate, not the model, is what keeps figures honest.
- The answer key was incomplete. It called five correct readings false, two of them in a workbook identical to `clean`. It was completed
  from how each workbook is built, before the final runs. A series whose workbook also prints a rival headline was left out on purpose.
  Gemma's one false acceptance is such a series (annual GDP where only the quarterly headline has a rival): arguably right, still counted.

**Recommended configuration:** Qwen3.5-9B for both roles, and only when a workbook's history proves nothing.

```sh
llama-server -m ~/.lmstudio/models/lmstudio-community/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8080 -c 40960 -np 1 --no-webui --alias qwen3.5-9b
export NZSTATS_TABLE_LLM_BASE_URL=http://127.0.0.1:8080/v1 NZSTATS_TABLE_LLM_MODEL=qwen3.5-9b
export NZSTATS_TABLE_LLM_MAX_OUTPUT_TOKENS=6000 NZSTATS_TABLE_LLM_TIMEOUT_SECONDS=590
nzstats research tables runtime
```

Two different models would be more independent. A mixed pair was not measured: one server holds one model here, and Gemma as verifier
refused nearly everything it was shown.

## Review remediation (PR #73)

Five review findings, over three rounds, were real and were fixed test-first. No threshold, permission, migration or dependency changed.

**1. A newer Statement that could not be read left the older one shown as current.** The view chose the newest document from those
with a stored extraction, and a Statement in which nothing is proven stores none. `table_view.newest_statements` now chooses from the
held documents alone (current, dated, permitted, and at the address of a Statement data file; the later version on one date). Only then
does it ask whether the current interpreter read it. If not, the Reserve Bank has no current figure, and the coverage says "none".
Older extractions stay stored.

The same choice now decides what is read, because the two had drifted:

- `read_pending_statement` took the Bank's newest workbook of any kind. An unrelated one stopped the genuine Statement from being read.
- The collector (still off) treated any workbook of the same date as the Statement and would not have fetched it.

**2. A decision not yet in force was drawn as if it were.** The chart left out `pending` by object identity, which never holds after JSON
parsing. Decisions are now compared by `announced_on`, the key of a decision in a snapshot. The chart, its CSV and "Last change took
effect" use effective decisions only. "Latest decision" and the table still show the pending one, marked "not yet in force". An old
decision without a held effective date now reads "Date not held" in the table, not "Not yet in force".

**3. A forecast in basis points could be drawn as a percentage.** A GDP or CPI growth basis is the same in any unit, and the outlook matched on
the basis alone. It now takes only figures stated in percent. The figures held today come from readers that give
percent only, so none was affected; a PDF table or a model claim could have been.

**4. The cash rate page kept its "not confirmed" warning after a successful check that found nothing new.** Such a check changes only when
the rate was last confirmed, which the data version does not carry. The page's query is now refetched when any check finishes.

**5. The outlook could keep superseded cash rate averages.** When the Bank goes back to figures it published before, the stored snapshot is
used again and no row is added. The data version followed the newest row, so nothing was refetched. It now follows the snapshot in use.

Regression tests: 15 cases in `tests/research/test_rbnz_ingest.py`, 8 in `OfficialCashRate.test.tsx`, 20 in
`tests/research/test_bank_outlook.py` 1 in `RefreshIndicator.test.tsx` and 1 in `tests/ocr/test_ocr_collect.py`.
13, 5, 20, 1 and 1 of them failed before the fixes; the rest pin behaviour that had to stay.

Verification on this machine: 7,810 backend and 655 frontend tests, 315 static browser tests (57 skipped), 18 synthetic research (3 skipped),
and 207 dashboard browser tests with two workers. With the default workers a few dashboard cases time out waiting for a page; the
reviewed commit does the same, so this is the machine's load and not the change.

Two limits remain:

- Only the data file counts as a Statement. A newer Statement held only as a PDF does not hide the older projections.
- The file is recognised by its `www.rbnz.govt.nz` address. A copy imported under the address without `www` is refused by the reader, as before,
  and does not hide the older one.

## Remaining blockers

1. The owner's approval for automatic Reserve Bank access.
2. A newer ANZ workbook.
3. Permission for any other bank. Until two banks have current figures there is no bank consensus.
4. A Treasury forecast table, imported by hand.

## Next: Phase 4AV

1. After approval, watch the first live collection and compare it with a hand import.
2. Import the next ANZ workbook. If its history does not match, that is the first genuine test of the model path.
3. Score the Reserve Bank's December 2026 forecasts as results arrive (CPI in January, labour in February, GDP in March).
4. Read the Treasury's half-yearly forecast tables once a file is held, using the same history proof.
5. Ask one more bank for permission; its reader should be built only after that.
