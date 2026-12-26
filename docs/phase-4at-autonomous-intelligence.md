# Phase 4AT: recovery, autonomous bank forecasts and operational readiness

27 December 2026, Pacific/Auckland. Branch `feat/phase-4at-autonomous-intelligence`, on top of the local Phase 4AS
branch (head `3ab62bb`), from main `37f3243`. This is a personal research project on the owner's own computer.

**Verdict: GO WITH CONDITIONS for local, internal use.** Official data is current and self-updating. The first real bank
figures (56, ANZ) are stored with no owner step and no model. Conditions: those figures are shown as *not confirmed as
current*, no real language model has run on the bank path, and four of five banks remain permission-denied.

The earlier "Phase 4AT" (23 November) was the synthetic acceptance audit recorded in
[phase-4as-autonomous-llm-extraction.md](phase-4as-autonomous-llm-extraction.md). This record covers the wider brief.

## 1. Recovery

| Item | Finding |
|---|---|
| Last merged phase | 4AR (PR #71), `main` = `origin/main` = `37f3243` |
| Local only | Phase 4AS and its audit, 13 commits, never pushed. Kept in full and built upon |
| Database | Schema 16, integrity check clean, 5 hand-imported research documents |
| State found | `nzstats status` CRITICAL: three releases overdue, calendar 34 days old, backup 35 days old |
| Other work | Worktree `.worktrees/phase-4b-dashboard-ux` has 11 uncommitted changes. Not touched |

Three verified backups were taken before any write (`data/backups/pre-4at-*`, `pre-refresh-*`).

## 2. Defects found and fixed

| Defect | Evidence | Fix |
|---|---|---|
| September GDP could not be ingested | `layout_changed`: Stats NZ retitled the page's charts | Charts are found by row label; real excerpt added as a fixture |
| Three policy tests failed after a date passed | A synthetic policy's fixed expiry met the real clock | The command passes its clock to the executor |
| No bank figure without a model or an owner | 0 figures stored since Phase 4AP | Columns are proven by their own history (§3) |
| The model could never have read the real workbook | The digest was cut off by long cover paragraphs, which refuses the run | Paragraphs are bounded; the real digest is 50,711 characters, uncut |
| A disagreement ended the series at once | No retry existed | One bounded retry, then quarantine |
| The retry could lift an unrelated refusal | Automated review of the commit; reproduced by five tests | The retry settles only the disputed series (`anz-gate-5`) |
| An overlong title could crash an import | Self-review; reproduced by a test | Fixed refusal code |
| A sheet name contradicting the proven series could crash an import | Codex review of PR #72; reproduced by a test | Only that column is refused, with the rule's own code |
| A later correction of a release could hide the figures that prove a column | Codex review of PR #72; reproduced by a test | Every stored bundle of the latest three releases is a candidate |
| The "not confirmed as current" table would list superseded vintages once a bank has several reports | Codex review of PR #72; reproduced by a test | Only the newest figure for each measure and period is listed |
| A figure whose column a model chose would have said "No AI was used" | Codex review of PR #72; reproduced by a test. No such figure is stored yet | The evidence panel says that models chose the column |
| Known vulnerabilities in `vite`, `react-router` and `parse5` | `npm audit` failed in CI on newly published advisories | Lockfile updated within the existing version ranges; the audit is clean |
| Held-back figures were invisible, with no check against outcomes | The page showed nothing for 56 stored figures | A separate "not confirmed as current" table and an "Against official figures" section |

## 3. Columns proven by their own history (`xlsx-anz-6-anchored`)

A bank's forecast column also prints the published past. `research/xlsx_anchor.py` accepts a column only when:

1. its latest 40 historical quarters (at least 24) equal one stored Stats NZ vintage exactly, at one decimal;
2. no other column on any sheet, hidden sheets included, has the same past and runs beyond it;
3. the printed words name the same indicator and basis, and no variant such as a scenario;
4. the legend or the document title says the forecasts are the publisher's.

This proves the indicator, basis, unit and period from the numbers. It needs no model and no owner, sends nothing, and
is stronger evidence than two models agreeing. It runs on import and first in `research tables auto`; the models are
asked only when it proves nothing. No fixed block, column or person's choice is involved.

Result on the real workbook (version 5):

| Measure | Result |
|---|---|
| Stored | 56 figures: CPI 27, GDP 20, unemployment 9 |
| Series accepted | 6 of 7. GDP annual average refused: 31 of 40 quarters match, and all must |
| Other forecast columns | 89 refused as `not_history_anchored` |
| Fidelity | 56 of 56 equal to the cells in an independent `openpyxl` read, bold flags and dates included |
| Rerun | `unchanged` |
| Model calls and cost | 0 |

**Why they are not in the comparison or consensus.** ANZ's Quarterly Economic Outlook PDF (11 November) is newer than
the workbook's own "as at" dates, and its figures were refused. A probe showed that it does not repeat the workbook's
numbers. The Phase 4AH freshness rule therefore holds the workbook figures back, correctly. They are shown apart, dated
"as at", and are compared with official outcomes: one quarterly GDP figure has an outcome so far.

## 4. Owner approval

| Step | Now |
|---|---|
| Choosing blocks (`tables map`), reconciliation code (`--confirm`) | Not needed. Kept as optional manual tools |
| Approving a forecast or an internal summary | Not needed (Phase 4AA), and no queue exists |
| Publishing research outside this machine | Still a separate gate. It is not content validation |
| `research run-policy` (paid, hosted inference) | Still confirmed at a terminal. It spends money and sends text to a third party |
| Source permissions | Unchanged. No permission field was edited |

## 5. Official data

| Release | Latest held | Published | Next | Headline check |
|---|---|---|---|---|
| CPI | September 2026 quarter | 22 October | 27 January | Annual 3.7%, quarterly 0.7%: match |
| GDP | September 2026 quarter | 17 December | 18 March | Quarterly 0.3%: match |
| Labour market | September 2026 quarter | 4 November | 3 February | Unemployment 5.7%: match |
| Card transactions | November 2026 | 14 December | 26 January | Current |
| Migration | October 2026 | 10 December | 22 January | Net equals arrivals less departures in 310 of 310 months |

There are no gaps in CPI, labour, GDP or card series. Migration has 719 gaps, all in monthly arrivals by country: 152
small countries with a median of 12 or fewer arrivals a month have no source row in some months. Nothing is filled in.

Not ingested: the retail trade survey, population estimates and selected price indexes (no adapter), and the OCR and
other interest rates (no approved source).

## 6. Institutional coverage

| Institution | State |
|---|---|
| ANZ | Workbook: 56 figures. Outlook PDF: 0 figures, 49 refusals, by design. No automated download; hosted models denied |
| ASB, BNZ, Westpac, Kiwibank | `permission_denied`. Nothing fetched or read |
| Reserve Bank | One OCR document imported by hand. No figures |
| Treasury | Two forecast updates imported by hand; the PDF reader refuses them (`ambiguous_glyph_overlap`). Four earlier hosted summaries: two provider errors, two failed verification |

Open question for the owner: a web search on 27 December suggested that the Reserve Bank's terms of use now allow
automated access under conditions, while the registry records it as prohibited. The page itself was not fetched and no
setting was changed. If the terms have changed, the OCR could be collected.

## 7. The model path

Synthetic matrix (16 invented workbooks, 208 scripted runs, rerun on the final gate): 0 false acceptances, precision
1.0, fidelity 134 of 134, coverage 21 of 23, every replay identical. These use scripted models. **A real-model run is
BLOCKED, not passed**: no local inference runtime is installed. Hosted models may not read ANZ's content.

## 8. Operation and tests

| Check | Result |
|---|---|
| Opening the dashboard (real) | Rendered without waiting; found three releases, 11 requests 10 seconds apart. Two ingested; GDP after its fix |
| Second opening (real) | 4 requests, 38 seconds, nothing new, no failure |
| Forced kill and restart, twice | Page and bank data identical (only assessment timestamps differ), row counts unchanged, up in under 2 seconds |
| Backend tests | 7,658 passed locally; two more tests were added in review |
| Frontend tests | 637 passed; type check and build clean |
| Browser tests | Desktop 68, tablet 68, mobile 68 passed; synthetic research 18 passed, 3 skipped |
| Public static build | 314 passed, 54 skipped, 1 failed, then 6 of 6 on repeat; passed in full in CI |

The one static failure was a screenshot comparison of the migration page. Only the text drawn inside charts differed:
one page drew its charts before the web font had loaded. No figure or shape differed. The race is older than this
branch and is not fixed here.

The two forced kills leave an "unclean stop" notice in `nzstats status` for seven days. It is expected.

## 9. Next three phases

1. **Real local model.** Install a loopback runtime, run `benchmarks/llm_series/run.py --live`, and use it only for
   workbooks that history cannot prove.
2. **Current bank figures.** Import ANZ's next workbook when it appears, which removes the freshness hold. Support
   "year to" horizons so that the 10 annual GDP figures can be compared with outcomes. Seek permission for a second bank;
   the history reader then needs only that bank's layout.
3. **Wider official data.** Settle the Reserve Bank terms and add the OCR; add the retail trade survey; make Treasury's
   published forecast spreadsheets readable once imported; redraw charts when the web font arrives.
