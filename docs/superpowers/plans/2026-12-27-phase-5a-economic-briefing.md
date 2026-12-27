# Phase 5A Economic Briefing Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans) at the owner's request: "Do not stop after producing a plan."

**Goal:** an automatic, evidence-grounded NZ economic briefing that is built, checked, stored and shown without any approval step.

**Architecture:** `nzstats/signals/` (new, official figures only) turns stored vintages into signals. `nzstats/research/briefing/` freezes signals,
cash rate decisions and the Phase 4AV forecast facts into an immutable snapshot, writes a briefing from fixed sentences, checks every number against
the database, and stores both. A local model may add readings to facts whose source permits one. The on-open refresh calls the builder last.

**Tech stack:** existing only (Python, SQLite, FastAPI, React, ECharts). No new dependency, scheduler, approval or hosted model.

**Spec:** the owner's Phase 5A brief of 27 December 2026 (sections 1 to 18), summarised in `docs/phase-5a-economic-briefing.md`.

## Global constraints

- Existing rules in `CLAUDE.md` hold: loopback gate, no figure guessed, no threshold lowered, no session prints ANZ figures or requests rbnz.govt.nz.
- Forecast errors, revisions, surprises and consensus come from `research/intelligence/` only.
- A model never calculates, never sees a source whose registry entry denies it (the cash rate counts as the Reserve Bank's), and never writes a figure.
- Stored briefings are never rewritten. A purge of a source removes the text of the briefings that used it.
- `nzstats.signals` imports no research code; research may import it (added to the isolation test).

## Decisions

| Question | Decision |
|---|---|
| What identifies a snapshot? | SHA-256 of its facts and gaps. The time and the release calendar are stored but not hashed, so a day passing makes no new briefing |
| When is a briefing new? | A new (snapshot, template version) pair. Otherwise the stored one stands |
| How is importance decided? | A published rule in order: size against the indicator's own 20 years, editorial relevance, recency. No composite score |
| Size of a move | Distance from the median move, as a percentile of earlier moves; robust z (MAD) beside it. Large from the 90th, moderate from the 70th, unranked under 20 moves |
| What happens to a failed check? | The sentence is dropped and counted; a fact that does not reconcile is removed with every sentence citing it |
| Where does the model run? | Its own thread after the briefing is stored; one correction round; a second call verifies; failure changes nothing |

## Files and interfaces

- `signals/indicators.py`: `Indicator`, `INDICATORS`.
- `signals/measure.py`: `transform(indicator, points)`, `size_of(moves) -> Size`, `run_length`, `extreme_since`.
- `signals/engine.py`: `signals_at(conn, as_of) -> tuple[Signal, ...]`, `signals_between(conn, start, end)`.
- `research/briefing/facts.py`: `BriefFact`, `collect_facts(conn, as_of, analysis, registry)`.
- `research/briefing/snapshot.py`: `Snapshot`, `build_snapshot(...)`, `sha256`, JSON both ways.
- `research/briefing/compose.py`: `compose(snapshot, previous) -> Content`; `banking.py`: `retail_section(...)`.
- `research/briefing/check.py`: `check_text(text, facts)`, `reconcile(conn, fact)`.
- `research/briefing/analyst.py`: `read_facts(analyst, verifier, facts, ...)`.
- `research/briefing/store.py`, `builder.py` (`BriefingBuilder.build/start`), `models.py`, `api.py` (mounted by `drafts_api`).
- Migration `019_briefing.sql` with its rollback; `purge.py`; `pipeline/refresh.py` data version; `cli.py` wiring.
- Frontend: `api/briefing.ts`, `pages/Briefing.tsx`, `components/briefing/*`, navigation, tests, browser spec.

## Tasks (each: failing tests, code, green, commit)

- [ ] **1 Signals.** Hand-worked transforms; a volatile series does not outrank a calm one; sparse history is unranked; a release after `as_of` is invisible; a revised previous figure is reported.
- [ ] **2 Snapshots and storage.** Same data, same hash at another time; new vintage, new hash; stored rows refuse update; purge empties them.
- [ ] **3 Deterministic briefing.** Three to five headlines, fewer when little happened; every sentence cites facts and passes the check; changes since the last briefing; honest gaps.
- [ ] **4 Retail banking section.** Four labelled levels; conditional wording; no digits outside facts; gaps named.
- [ ] **5 Model readings.** Denied sources never reach the prompt; wrong number, unit, date, direction, cause or prediction refused; one correction; the verifier can only remove; failure leaves the briefing as it was.
- [ ] **6 On-open integration.** Built last in the refresh; idempotent; concurrent builds store one; failure keeps the last good one and says so; manual action works offline.
- [ ] **7 Page.** Hierarchy of section 12 of the brief; keyboard, phone and dark mode; absent from the static site.
- [ ] **8 Evaluation.** Fixed synthetic set with adversarial cases; real official facts separately; latency and memory.
- [ ] **9 Verification.** Real briefing reconciled by separate SQL; full suites; documents; pull request.

## Review focus

- A first run with an almost empty database gives a short, honest page, not an error.
- A release due but not held must read as missing, never as unchanged.
- Two tabs opening at once must give one briefing and one model run.
- A revision to an old quarter must not read as news about the newest quarter.
- A source withdrawn after a briefing was stored must take its sentences with it.
