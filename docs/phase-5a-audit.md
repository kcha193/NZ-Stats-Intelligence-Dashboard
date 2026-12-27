# Phase 5A: pre-merge audit and findings register

Six independent audits of the whole pull request against `main` (28 December 2026): A backend correctness, B state and integration, C security and
permissions, D database and reliability, E statistics and model checks, F page behaviour. Each used synthetic data only, and none could edit the
repository. A finding is listed once, with every audit that reported it. "Seen" says how it was shown before any change.

Status: all 35 findings are fixed, each with a regression test (R34 with planted errors). Review rounds after the fixes are in [Independent reviews](#independent-reviews).

## What the findings have in common

- **Two reads of one thing.** Facts, state and content were read at different moments (R1, R2, R7, R8, R10). Each is now one read transaction, or
  a second look before "finished" is said.
- **Unknown treated as a value.** No earlier figure became "no change", no predecessor became "first", never before became "not known" (R18, R21, R27).
- **A sentence joined facts that were never compared.** Dates of two documents, figures of two quarters, a year and a last decision (R3, R16, R22, R23).
- **A list of words asked to judge meaning** (R5). The check now accepts closed sentence forms and compares every direction with the cited fact.
- **"Finished" inferred from having watched** (R6, R12, R33). The page now follows the identity of the last finished check.

## Register

| ID | Sev. | Component | Finding and what a reader saw | Seen | Root cause | Fix | Regression test | Status |
|---|---|---|---|---|---|---|---|---|
| R1 (D1) | P1 | `briefing/builder.py` | A release stored while the facts were being read gave one sentence about two quarters | Forced | No read transaction | All facts are read in one transaction (`one_moment`) | `test_lifecycle`: a release stored while the facts are read | Fixed |
| R2 (B1) | P1 | `briefing/api.py` | The page kept the old briefing, said it had been checked again, and stopped asking | Forced, and 6 of 120 synthetic runs | Content read before the state that says it is final | The state is read first, then the content, in one transaction | `test_lifecycle`: a poll that meets the end of a build, and of a reading | Fixed |
| R3 (A1, E2) | P1 | `briefing/facts.py` | A forecast was given the publication date of another document | Synthetic, whole build | One date taken for figures of several documents | Each figure carries the date of its own document | `test_wording`: two documents keep their own dates | Fixed |
| R4 (E3) | P1 | `briefing/facts.py`, `banking.py` | "a loss of 5,000 people, down from 3,000" when the loss grew | Synthetic | Wording for gains used for losses | Both sides are worded as a gain or a loss | `test_wording`: migration names a gain or a loss on both sides | Fixed |
| R5 (E1) | P1 | `briefing/analyst.py` | 28 of 56 adversarial wrong readings passed the fixed check, e.g. "Inflation may be rising" when it fell | Synthetic, scripted models | A list of words cannot say which combinations are true | Closed sentence forms (`forms.py`): only taught patterns, with every direction compared with the cited fact | `test_analyst`: four tests on the forms, and all 174 labelled sentences | Fixed |
| R6 (F2, B2) | P2 | `api/refresh.ts` | A check that ended unseen by this tab left old releases and times on the page | Component test | "Finished" needed this tab to have seen it running | The page follows the identity of the last finished check and reads again once for each | `RefreshIndicator.test.tsx`: three tests on finished checks | Fixed |
| R7 (D2, B3) | P2 | `briefing/builder.py` | New figures left out until the next build, under "nothing has changed" | Forced | A build that began before the release answered for the one after it | The check's own build waits for an older one, then looks again | `test_lifecycle`: the check's own build waits | Fixed |
| R8 (D3, B4) | P2 | `briefing/builder.py` | A new briefing got no AI reading while an older one was being read | Forced | One reader, and later requests dropped | The reader looks for a newer briefing before it stops | `test_lifecycle`: a briefing stored while an older one is read | Fixed |
| R9 (D4) | P2 | `briefing/store.py` | One unreadable stored row broke the page, the list and every later build | Damaged row | Decoding unguarded | A row that cannot be read is skipped and logged | `test_lifecycle`: one unreadable row costs only itself | Fixed |
| R10 (C2, D6, F9) | P2 | `briefing/api.py` | After a withdrawal an older briefing read "checked again, nothing has changed" | Synthetic | The check's time belongs to the newest row, not to the one shown | The answer says that a newer briefing is hidden, and confirms only the newest | `test_lifecycle`: an older briefing shown in place of a withdrawn one; page test | Fixed |
| R11 (C1) | P2 | `briefing/analyst.py` | A Treasury forecast could be sent to the local model; the document said it could not | Real registry, synthetic facts | Registry permission given for another purpose accepted here | Only official Stats NZ figures may be sent, whatever the registry allows | `test_analyst`: only official figures are sent | Fixed |
| R12 (B5) | P2 | `pipeline/refresh.py` | One failed connection left a check "running" until a restart | Injected fault | Recording the end shared a `try` with the extra sources | Recording the end stands alone and is tried again | `test_refresh_coordinator`: one failed connection | Fixed |
| R13 (F1, B6) | P2 | `QueryBoundary.tsx` | One failed refetch replaced a good briefing with an error | Component test | An error hid data that was still held | Data already held stays, with a notice and "Try again", on the briefing page only (see V1) | `EconomicBriefing.test.tsx`: a later request fails | Fixed |
| R14 (F3, A10) | P2 | `briefing/api.py`, `facts.py` | The look back left out releases and decisions on its first day | Real API, synthetic data | Started at the present time of day, not at midnight | A period starts at midnight in Auckland | `test_api`: the last days are whole days | Fixed |
| R15 (A2) | P2 | `intelligence/facts.py`, `briefing/facts.py` | "from 2.2% to 2.2%"; a forecast of 2.25% dropped | Synthetic | Two ways of rounding | One rounding rule; a small change gets more decimals | `test_wording`: a small change of forecast; a half is rounded one way | Fixed |
| R16 (A3, E11) | P2 | `briefing/compose.py` | Figures of different quarters compared; "mixed" when nothing moved; a flat measure left out of "agree" | Synthetic | Joint sentences did not compare periods or allow for no change | Joint sentences compare periods and need every measure to have moved | `test_wording`: three tests on joined figures | Fixed |
| R17 (A4, E5) | P2 | `briefing/compose.py` | "Stronger than in most quarters of the past twenty years" when it was not, or with five years held | Synthetic | Ties and the quarter itself were counted; the span was assumed | Strict shares without the quarter itself; the span held is stated | `test_wording`: most quarters means more than half | Fixed |
| R18 (A5, E11) | P2 | `signals/measure.py` | A record was unremarkable where a six-year high was notable | Synthetic | "Never before" was treated as "not known" | A record in the figures held is notable and dated by what is held | `test_wording`: a record stands out | Fixed |
| R19 (A6) | P2 | `signals/engine.py` | An optional price series that ended, or that a correction dropped, was stated as current | Synthetic | The newest period of the series was not compared with the release | A series that ends before its release, or was dropped, is not current | `test_engine`: two tests | Fixed |
| R20 (A7) | P2 | `signals/engine.py`, `LookBack.tsx` | The look back did not mark figures stored after release day | Synthetic | The mark was always on, so the page left it out | Only a copy stored on a later day is marked, and the page shows it | `test_wording`, page test | Fixed |
| R21 (A8, E10) | P2 | `briefing/facts.py` | "held at 5.3%" with nothing to compare | Synthetic | Unknown change treated as no change | Without an earlier figure the level is stated alone | `test_wording`: nothing before it | Fixed |
| R22 (E4) | P2 | `briefing/banking.py` | "If the fall reaches fixed mortgage rates" just after a rise | Synthetic | The change over a year overrode the last decision | No direction is given when the last decision and the year disagree | `test_wording`: banking never contradicts the last decision | Fixed |
| R23 (E6, A9) | P2 | `briefing/compose.py`, `facts.py` | An anniversary reported as a revision; a decision late in a month missed for the year before | Synthetic | A derived figure treated as published; the day cut to the 28th | The yearly rate change is never a revision; only 29 February is moved | `test_wording`: two tests | Fixed |
| R24 (E7) | P2 | `briefing/compose.py` | An old cash rate change led for years | Synthetic | No age limit for notable facts | A notable fact leads for 200 days at most | `test_wording`: an old change does not lead | Fixed |
| R25 (E8, A11) | P2 | `briefing/check.py` | The second read covered less than the page and document said | Altered facts; no real path found | It read the signal, not what was printed | The second read works from what is printed | `test_wording`: three tests on the second read | Fixed |
| R26 (E9, D5) | P2 | `briefing/analyst.py`, `builder.py` | A broken model reply was never recorded, so every opening tried again | Scripted model | Some exceptions were not caught | Any failure of a build or a reply is recorded | `test_lifecycle`: four tests | Fixed |
| R27 (C4, D6, F8) | P3 | page | "This is the first briefing" after a purge | Synthetic | No predecessor was read as no history | The page says that the earlier briefing is no longer held | page test | Fixed |
| R28 (A12) | P3 | `signals/calendar.py` | A postponed release listed as published | Synthetic | The state of the release was ignored | A release that is only due is listed apart | `test_engine`, `test_api`, page test | Fixed |
| R29 (F4, F7) | P3 | page, `briefing/api.py` | `/briefing/history` blanked the application; years 0001 and 9999 gave a server error | Component test, API | Unchecked identifiers and dates | Identifiers and dates are checked at both ends | `test_lifecycle`, page test | Fixed |
| R30 (F5, F6, F10, F11) | P3 | page | False "no earlier briefing" and "being written"; official sections hidden with the briefing; an old briefing hard to tell apart | Component test | States merged | Each state has its own words; coming releases show without a briefing | four page tests | Fixed |
| R31 (C3) | P3 | `briefing/api.py` | Error replies had no `Cache-Control`; they hold no content | API | Headers lost when an error is raised | One route class sets the header on refusals too | `test_lifecycle`: two tests | Fixed |
| R32 (D7) | P3 | `briefing/builder.py` | A clock that moved back stopped the model being tried again | Synthetic | Negative age counted as recent | A negative age no longer counts as recent | `test_lifecycle`: a clock that moved back | Fixed |
| R33 (B7, B8) | P3 | `api/refresh`, header | Offline after a killed check the page polled for ever; a failed briefing read as failed statistics | API | States merged | A dead check is `interrupted` where none can run; a failed briefing has its own words | `test_refresh_coordinator`, `RefreshIndicator.test.tsx` | Fixed |
| R34 (E, audit script) | P3 | `benchmarks/briefing/audit.py` | Did not check direction words; stopped on a missing previous figure | Synthetic |  | The script checks directions, records, titles and changes | 68 planted errors on each of two copies, none missed | Fixed |
| R35 (D8) | P3 | `scripts/rollback/004` | Rollback 004 then migrate loses the `xlsx` format. Already on `main` | Synthetic | Version 16 left marked as applied | Rollback 004 also clears version 16 | `test_migration`: rolled back and migrated again | Fixed |

Two existing tests changed on purpose, both to something stricter. `test_only_permitted_sources_are_sent` became
`test_only_official_figures_are_sent_whatever_a_registry_allows` (R11), and the example on rent inflation must now cite a rent fact (R5). No test was
removed, skipped or weakened.

## States tested

| State | Where | Outcome |
|---|---|---|
| Empty, partial and full database | `test_builder`, `test_api`, `EconomicBriefing.test.tsx` | Gaps are named; nothing is invented |
| Provenance missing; earlier snapshot format | `test_provenance` | Hidden if it holds a forecast, readable if not, never rewritten |
| Permission withdrawn, display switched off, document purged | `test_withdrawal` (PDF table, Reserve Bank Statement), `test_provenance` (model claims) | Hidden at once, also in the history; the next one goes without |
| Calendar changed, figures unchanged | `RefreshIndicator.test.tsx`, `test_api` | The page reads again once; no new briefing |
| Release only due, postponed or missing | `test_engine`, `test_api` | Listed apart |
| Failed ingestion, failed build, locked database | `test_lifecycle`, `test_refresh_coordinator` | The last briefing stays, with a warning |
| Two releases at one moment; a dropped or ended series | `test_engine` | The newer period counts; a dropped figure goes |
| A release stored during a build; builds at the same time | `test_lifecycle`, `test_builder` | Wholly in or wholly out; one row |
| Server stopped during a check | `test_refresh_coordinator` | Recorded as interrupted |
| Browser out of touch while a check ends | `RefreshIndicator.test.tsx` | One read of each view when it returns |
| Model absent, broken, slow or hostile | `test_builder`, `test_analyst`, `test_lifecycle` | The calculated briefing is complete without it |

## Suspicions rejected with evidence

- Choice of signals: equal to a separate recalculation on 60 random databases.
- Comparing timestamps as text: safe, all are UTC in one format.
- A crash at any statement of a store: all or nothing. Four processes at once store one row.
- Migration 019 applied twice, and rolled back: clean. Backup, verify and restore: clean.
- The gate, static build, export, purge and every route: no path from a briefing to a public surface was found.
- The calculated briefing with and without a model: identical in 22 scenarios.
- Look-alike letters, markup and instructions in a model's answer: refused.
- A briefing stored just before its check is recorded as finished; the refresh hook mounted twice; types that differ from the server's: not the case.

## Left as it is

| ID | Item | Why |
|---|---|---|
| B1 | Two server processes, or a clock set back, can store an older view as the newest briefing | One server is the supported setup, and the next build corrects it. A plain refusal would let one bad clock reading block every build |
| B2 | `INSERT OR REPLACE` gets past the triggers that make a briefing immutable | No code does it. The cure is a connection setting that affects every older table |
| B3 | `nzstats status` does not mention a failed briefing | The page does. Monitoring has its own specification |
| B4 | Phase 4AV's own model step still follows the registry, so it could read a Treasury fact | Another feature, off without a local model. The owner should decide |
| B5 | The closed forms refuse 36 of 53 fair sentences | The price of refusing all known wrong ones |
| B6 | The second read does not work out medians, "the largest change" or the official figure in a forecast comparison again | The first two rest on stored figures it does confirm; the third has a fact of its own |
| B7 | A price series missing from the newest release is still taken from the release before | The sentence names its own quarter, so it is not false |
| B8 | When a correction removes a figure, "What has changed" does not say so | The figure itself goes at once. Saying it needs a new stored field |
| B9 | What may lead is decided when a briefing is written, so an unchanged one can lead with figures older than 200 days | Needs more than six months without any new figure. The evidence under the summary gives each date |

## Independent reviews

Fresh reviewers, who had not seen the work, read the complete change against `main` in a frozen copy without data or secrets.

### Round 1: correctness, security, page

Three verdicts of CONDITIONAL GO. No P0. **V1 was a fault of my own fix R13**, which changed a component that every public page uses; the full frontend
suite and the reviewer found it independently.

| ID | Sev. | Finding | Fix | Regression test |
|---|---|---|---|---|
| V1 | P2 | R13 kept old data on every page: "Story not found" in place of an error, and on the public site figures of two deploys side by side | Opt-in (`keepLoaded`), used by the briefing only. Every other page is as on `main` | `QueryBoundary.test.tsx`, `Stories.test.tsx` (existing) |
| V2 | P1, rare | After a corrected copy of a release, a comparison said "was 3.7%" beside "was 3.9%" | "Was first published at 3.7% … It has since been revised to 3.9%". A result that was taken back is not compared | `test_wording`, `test_facts` |
| V3 | P2 | A decision to hold hid the cut before it: "If the rise reaches …" | The last move counts, not the last decision | `test_wording` |
| V4 | P2 | Three banks "from 2.2% to 2.2%, with a median of 2.22%" | As many decimals as the lowest and highest have | `test_facts` |
| V5 | P2 | "Steady unemployment" accepted from a figure with nothing before it | No direction can be read from it | `test_analyst` |
| V6 | P2 | A stored row that decodes but cannot be shown broke the page for good | The page is made from it before it counts as readable; an unreadable reading costs the readings only | `test_lifecycle`: 21 cases |
| V7 | P2 | After a failed first status read, the page stayed old under "up to date" | The first status that arrives counts as new | `RefreshIndicator.test.tsx` |
| V8 | P2 | The header kept "could not refresh" after a check that succeeded from the page | A failure ends with the next status, whoever asked for it | `EconomicBriefing.test.tsx` |
| V9 | P2 | The latest briefing kept the title of an earlier one, and focus was lost | Title and focus follow the address | `EconomicBriefing.test.tsx` |
| V10 | P2 | One failed background read threw away the dates typed and moved focus | One tree in both states | `QueryBoundary.test.tsx` |
| V11 | P2 | Another tab's check was not seen on returning within five minutes | One read of the status on return, no new check | `RefreshIndicator.test.tsx` |
| V12 | P3 | A period in the future came back reversed | Refused | `test_api` |
| V13 | P3 | An earlier briefing being read by the model was never asked for again | Asked again while that lasts | `EconomicBriefing.test.tsx` |
| V14 | P3 | Nothing said that Stats NZ was not contacted just after a failed check | It is said | `EconomicBriefing.test.tsx` |
| V15 | P3 | A model's words could reach the log, and endless ids the database | Only the type of a fault is logged; ids are cut | `test_lifecycle` |
| V16 | P3 | A true record was dropped where the period before is missing | The second read counts the periods printed | `test_wording` |
| V17 | P3 | A release whose title names no period stopped every build | An unknown period is before every other | `test_wording` |

Left as they are, with reasons above: B1, B2, B7. Fourteen deliberate faults put into these fixes were all caught by the tests.

### Round 2: backend; security and page

Two verdicts of CONDITIONAL GO. No P0 or P1, no leak; the fixes of round 1 held except where listed.

| ID | Sev. | Finding | Fix | Regression test |
|---|---|---|---|---|
| W1 | P2 | With the server stopped for five minutes, a good briefing became "There is no briefing here", and stayed so | A server that cannot be reached is an error, no longer the same as "switched off" | `EconomicBriefing.test.tsx` |
| W2 | P2 | Two documents of one institution dated 1 and 11 November: a true sentence was dropped, because one day's words lie inside the other's | Days are matched whole | `test_wording` |
| W3 | P3 | A status read on returning could replace a newer one, and the check was no longer followed | An answer older than what is held is ignored | `RefreshIndicator.test.tsx` |
| W4 | P3 | The list could show the title of a briefing withdrawn a moment ago | The list is asked for again when another briefing is shown | `EconomicBriefing.test.tsx` |
| W5 | P3 | A release looked for and not found was listed as published | Listed as due | `test_engine` |
| W6 | P3 | Two more kinds of damaged row broke the page | The whole answer is built before a row counts as readable | `test_lifecycle` |

Left: B8.

### Round 3, the last: the complete change

CONDITIONAL GO, on X1. No P0 or P1, no leak and no wrong figure. X1, X2 and X4 were then fixed; no reviewer has read those three fixes.

| ID | Sev. | Finding | Fix | Regression test |
|---|---|---|---|---|
| X1 | P2 | "Before revision, the June quarter showed 1.3%. That was weaker than in most quarters": "that" reads as June | The sentence names its own quarter | `test_wording` |
| X2 | P3 | "Checked again" was shown when Stats NZ could not be reached and only stored figures were compared | "Compared with the stored figures again" | `EconomicBriefing.test.tsx` |
| X4 | P3 | A damaged row with a word for its order still broke the page | The step that failed is part of the reading of the row | `test_lifecycle` |
| X5 | P3 | Two sentences of the phase document were wrong | Corrected | None: a document |

Left: B9 (X3). Two older tests that spelt out "That was" and "That is" were changed with the wording, because that wording was the fault.
