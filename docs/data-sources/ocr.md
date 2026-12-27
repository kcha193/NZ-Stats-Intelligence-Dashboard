# Official Cash Rate: source, access and reconciliation

Status on 27 December 2026 (Phase 4AU): **built and proven on genuine files; automatic collection is off.** The rate can be
imported from saved copies today. Fetching it when the dashboard opens waits for the owner's decision below.

## Source

The Reserve Bank of New Zealand (RBNZ) sets the rate. Two of its publications are read, and a set is stored only when they agree:

| Publication | What it gives |
|---|---|
| Monetary policy decisions page | Every decision since 17 March 1999: announcement date, new rate, change |
| Statistical table B2, daily (`.xlsx`), series `INM.DP1.N` | The rate in force on each day since 2018, so the effective date, plus quarterly averages |

Wholesale rates, swap rates and market pricing in table B2 are never read. The series is found by its identifier and its printed
name and unit are checked as well, so another rate cannot stand in for it.

## What is stored

Migration 017 adds four tables, `ocr_snapshot`, `ocr_decision`, `ocr_quarter` and `ocr_check`. Snapshots are immutable. An
unchanged file adds nothing; a changed history is stored as a new snapshot and counted as a correction. A failed or inconsistent read
leaves the last good snapshot in place, and the page says when it was last confirmed (stale after 7 days).

- **Announced** and **in force from** are separate. Before 2018 only the announcement date is known, and the page says so.
- **Pending** is a decision that has been announced but is not yet in force. The rate shown stays the one in force.
- **Quarterly average** is the outcome that a quarterly-average forecast is compared with. It is not the rate on any day.
- Forecasts of the rate are held separately, under the institution that made them, and never appear on `/ocr`.

## Reconciliation on the genuine files (retrieved 27 December 2026)

| Check | Result |
|---|---|
| Decisions read | 215, from 17 March 1999 to 9 December 2026 |
| Rate steps in the daily table since 2018 matched to a decision | 27 of 27, each one day after its announcement |
| Quarterly averages equal to the Bank's own printed quarterly averages | 35 of 35 |
| Rate in force | 3.00%, announced 9 December 2026, effective 10 December 2026 |
| Second import of the same files | `unchanged`, no new rows |

## Access

RBNZ's [terms of use](https://www.rbnz.govt.nz/about-our-site/terms-of-use), read directly on 27 December 2026 and marked updated on 26 November 2026, allow
automated access on conditions: at most 120 requests an hour, and a User-Agent of the form
`RBNZ-Automated-Agent/<organisation>/<application>`. They allow reproduction with acknowledgement. This replaces the October
assessment, which recorded a prohibition it had seen only in a search summary.

Its `robots.txt` separately disallows AI agents by name, including `Claude-User` and `ClaudeBot`. The session that built this made 7
requests to the site before stopping, and makes no more. The collector identifies itself as the Bank asks and has never been run
against the live site.

**Owner decision.** `config/research_sources.toml` still records `review_status = "needs_review"` for `rbnz`, so the collector makes
no request. Approving it, with the date and this evidence, is all that is needed: the dashboard then checks when it is opened.

## Commands

```sh
nzstats ocr-import DECISIONS.html B2.xlsx                      # saved copies of the two publications
nzstats research import rbnz FILE.xlsx --url URL --published-on YYYY-MM-DD   # a Monetary Policy Statement's data file
```
