"""Stored briefings (Phase 5A). A briefing is written once and never changed; the same snapshot is never stored twice in a row."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from nzstats.clock import from_utc_iso, to_utc_iso
from nzstats.research.briefing import compose, snapshot
from nzstats.research.briefing.compose import Content
from nzstats.research.briefing.snapshot import Snapshot
from nzstats.research.intelligence.panel import ForecastKey
from nzstats.research.registry import ContentPolicy, Institution
from nzstats.store.db import transaction

log = logging.getLogger(__name__)
Outcome = Literal["stored", "unchanged", "failed"]
Stated = Collection[ForecastKey]  # `panel.stated`: the forecasts that may be shown now


@dataclass(frozen=True)
class Stored:
    id: int
    as_of: str
    created_at: str
    previous_id: int | None
    snapshot: Snapshot
    content: Content
    unreconciled: int
    template_version: str


@dataclass(frozen=True)
class Entry:
    """A line in the list of earlier briefings. `title` is None when its content may no longer be shown."""

    id: int
    as_of: str
    title: str | None


@dataclass(frozen=True)
class Reading:
    fact_ids: tuple[str, ...]
    text: str
    codes: tuple[str, ...]


@dataclass(frozen=True)
class ReadingRun:
    id: int
    briefing_id: int
    status: Literal["stored", "analyst_failed", "verifier_failed"]
    model: str
    verifier_model: str
    prompt_version: str
    checker_version: str
    created_at: str
    seconds: float
    readings: tuple[Reading, ...]

    @property
    def rejected(self) -> Mapping[str, int]:
        return Counter(c for r in self.readings for c in r.codes)


def _latest(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM research_briefing ORDER BY id DESC LIMIT 1").fetchone()


def _decoded(row: sqlite3.Row | None) -> Stored | None:
    """What a row holds. None once purged, or when no page can be made from it: damaged, or written by another version of the program.

    One such row costs itself and nothing else: not the page, not the list, not the next build."""
    if row is None or row["snapshot"] is None or row["content"] is None:
        return None
    from nzstats.research.briefing.models import check_shown  # here: models reads this module

    try:
        held = Stored(row["id"], row["as_of"], row["created_at"], row["previous_id"], snapshot.from_json(row["snapshot"]),
                      compose.from_json(row["content"]), row["unreconciled"], row["template_version"])  # fmt: skip
        check_shown(held)
        return held
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError) as exc:
        log.error("stored briefing %s cannot be read: %s", row["id"], type(exc).__name__)
        return None


def newest_id(conn: sqlite3.Connection) -> int | None:
    return conn.execute("SELECT MAX(id) FROM research_briefing").fetchone()[0]


def record_check(conn: sqlite3.Connection, now: datetime, outcome: Outcome) -> None:
    at = to_utc_iso(now)
    conn.execute(
        "INSERT INTO research_briefing_check(id, checked_at, outcome, confirmed_at) VALUES (1, ?, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET checked_at = excluded.checked_at, outcome = excluded.outcome,"
        " confirmed_at = COALESCE(excluded.confirmed_at, confirmed_at)",
        (at, outcome, None if outcome == "failed" else at),
    )


def store(conn: sqlite3.Connection, now_held: Snapshot, unreconciled: int, now: datetime) -> tuple[int, bool]:  # fmt: skip
    """(briefing id, whether it is new). Compared and written under one lock, so two starts cannot store it twice."""
    with transaction(conn):
        last = _latest(conn)
        before = _decoded(last)
        same = last is not None and before is not None and (
            (last["snapshot_sha256"], last["template_version"]) == (now_held.sha256, compose.TEMPLATE_VERSION)
        )  # fmt: skip
        if same:
            record_check(conn, now, "unchanged")
            return int(last["id"]), False
        content = compose.compose(now_held, before.snapshot if before else None)
        briefing = conn.execute(
            "INSERT INTO research_briefing(snapshot_sha256, template_version, as_of, created_at, previous_id, snapshot, content,"
            " facts, unreconciled, rejected) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (now_held.sha256, compose.TEMPLATE_VERSION, now_held.as_of, to_utc_iso(now), last["id"] if last else None,
             snapshot.to_json(now_held), compose.to_json(content), len(now_held.facts), unreconciled,
             json.dumps(dict(content.rejected), sort_keys=True)),
        ).lastrowid  # fmt: skip
        conn.executemany("INSERT INTO research_briefing_source(briefing_id, version_id) VALUES (?,?)",
                         [(briefing, v) for v in now_held.versions])  # fmt: skip
        record_check(conn, now, "stored")
        return int(briefing), True


def _permitted(
    conn: sqlite3.Connection, briefing_id: int, registry: Mapping[str, Institution]
) -> bool:
    """Whether every document behind a stored briefing may still be used, by the route it came in by."""
    rows = conn.execute(
        "SELECT DISTINCT i.key, v.acquisition FROM research_briefing_source s JOIN research_document_version v ON v.id = s.version_id"
        " JOIN research_publication p ON p.id = v.publication_id JOIN research_institution i ON i.id = p.institution_id"
        " WHERE s.briefing_id = ?",
        (briefing_id,),
    ).fetchall()  # fmt: skip
    return all(
        (inst := registry.get(r["key"])) is not None
        and inst.holds(r["acquisition"])
        and inst.content_policy is ContentPolicy.FULL_TEXT
        for r in rows
    )


def _still_stated(held: Snapshot, stated: Stated) -> bool:
    """Whether every forecast behind a stored briefing may still be shown: the owner can withdraw one, or switch all of them off.

    Each figure is looked up as it was read, and none stands in for another. A forecast that does not name a figure for each of
    its documents (one stored before they were kept) cannot be judged, so it is not shown; the next build replaces it."""
    for f in held.facts:
        if f.domain != "forecasts" and not f.versions:
            continue
        if not f.forecasts or {version for _, version, _, _ in f.forecasts} != set(f.versions):
            return False
        if not all(key in stated for key in f.forecasts):
            return False
    return True


def _read(conn: sqlite3.Connection, row: sqlite3.Row | None, registry: Mapping[str, Institution], stated: Stated) -> Stored | None:  # fmt: skip
    if row is None or not _permitted(conn, row["id"], registry) or (found := _decoded(row)) is None:
        return None
    return found if _still_stated(found.snapshot, stated) else None


def load(conn: sqlite3.Connection, registry: Mapping[str, Institution], stated: Stated,
         briefing_id: int | None = None) -> Stored | None:  # fmt: skip
    """One briefing, or the newest that may be shown; None when there is none."""
    if briefing_id is not None:
        return _read(conn, conn.execute("SELECT * FROM research_briefing WHERE id = ?", (briefing_id,)).fetchone(), registry, stated)  # fmt: skip
    rows = conn.execute("SELECT * FROM research_briefing ORDER BY id DESC")
    return next((s for r in rows if (s := _read(conn, r, registry, stated)) is not None), None)


def history(conn: sqlite3.Connection, registry: Mapping[str, Institution], stated: Stated, limit: int = 60) -> list[Entry]:  # fmt: skip
    out = []
    for r in conn.execute("SELECT * FROM research_briefing ORDER BY id DESC LIMIT ?", (limit,)):
        held = _read(conn, r, registry, stated)
        try:
            from_utc_iso(r["as_of"])
        except ValueError:
            continue  # a line without a time says nothing
        out.append(Entry(r["id"], r["as_of"], held.content.title if held else None))
    return out


def last_check(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM research_briefing_check").fetchone()


def store_run(conn: sqlite3.Connection, briefing_id: int, input_sha256: str, status: str, *, model: str, verifier_model: str,
              prompt_version: str, checker_version: str, now: datetime, seconds: float, readings: Sequence[Reading],
              error: str | None = None) -> int:  # fmt: skip
    with transaction(conn):
        run = conn.execute(
            "INSERT INTO research_briefing_reading_run(briefing_id, input_sha256, status, model, verifier_model, prompt_version,"
            " checker_version, created_at, seconds, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (briefing_id, input_sha256, status, model, verifier_model, prompt_version, checker_version, to_utc_iso(now),
             round(seconds, 1), error),
        ).lastrowid  # fmt: skip
        conn.executemany(
            "INSERT INTO research_briefing_reading(run_id, ordinal, fact_ids, reading, codes) VALUES (?,?,?,?,?)",
            [
                (run, i, json.dumps(r.fact_ids), r.text, json.dumps(r.codes))
                for i, r in enumerate(readings)
            ],
        )
    return int(run)


def _strings(text: str) -> tuple[str, ...]:
    found = json.loads(text)
    if not isinstance(found, list) or not all(isinstance(x, str) for x in found):
        raise ValueError("not a list of strings")
    return tuple(found)


def latest_run(conn: sqlite3.Connection, briefing_id: int) -> ReadingRun | None:
    """The newest finished run of a briefing; a failed one only when none succeeded. None too when it cannot be read."""
    r = conn.execute(
        "SELECT * FROM research_briefing_reading_run WHERE briefing_id = ? ORDER BY status = 'stored' DESC, id DESC LIMIT 1",
        (briefing_id,),
    ).fetchone()  # fmt: skip
    if r is None:
        return None
    try:
        readings = tuple(
            Reading(_strings(x["fact_ids"]), x["reading"], _strings(x["codes"]))
            for x in conn.execute("SELECT * FROM research_briefing_reading WHERE run_id = ? ORDER BY ordinal", (r["id"],))
        )  # fmt: skip
    except (ValueError, RecursionError) as exc:
        log.error("the readings of briefing %s cannot be read: %s", briefing_id, type(exc).__name__)
        return None
    return ReadingRun(r["id"], r["briefing_id"], r["status"], r["model"], r["verifier_model"], r["prompt_version"],
                      r["checker_version"], r["created_at"], r["seconds"], readings)  # fmt: skip
