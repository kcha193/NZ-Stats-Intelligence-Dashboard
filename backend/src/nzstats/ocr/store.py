"""Storage for the Official Cash Rate (migration 017): immutable snapshots, and one row saying which is current.

A snapshot is added only when the Bank's decisions or quarter averages differ from the current one. `corrected` counts
the earlier decisions a snapshot restates (another date, rate or effective date, or gone); a new decision, or an
effective date filled in once the rate table reaches it, is not a correction.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from nzstats.clock import to_utc_iso
from nzstats.ocr.source import SERIES_ID, OcrSnapshot, QuarterAverage, SnapshotDecision
from nzstats.store.db import transaction


@dataclass(frozen=True)
class CurrentOcr:
    snapshot_id: int
    rate: Decimal  # in force on `rates_through`
    announced_on: date  # the decision that set this rate, or last confirmed it before the table shows a change
    effective_on: date | None
    pending: SnapshotDecision | None  # announced, not yet seen in force
    decisions: tuple[SnapshotDecision, ...]  # oldest first
    quarters: tuple[QuarterAverage, ...]
    series_id: str
    rates_through: date
    corrected: int
    last_attempt_at: str
    last_success_at: str
    error_class: str | None


def _identity(s: OcrSnapshot) -> str:
    body = [
        SERIES_ID,
        [[d.announced_on.isoformat(), d.effective_on.isoformat() if d.effective_on else None,
          str(d.rate.normalize()), d.statement_url] for d in s.decisions],
        [[q.quarter, str(q.average), q.days] for q in s.quarters],
    ]  # fmt: skip
    return hashlib.sha256(json.dumps(body).encode()).hexdigest()


def _decisions(conn: sqlite3.Connection, snapshot_id: int) -> tuple[SnapshotDecision, ...]:
    return tuple(
        SnapshotDecision(
            date.fromisoformat(r["announced_on"]),
            date.fromisoformat(r["effective_on"]) if r["effective_on"] else None,
            Decimal(r["rate"]), r["change_bp"], r["statement_url"],
        )
        for r in conn.execute(
            "SELECT * FROM ocr_decision WHERE snapshot_id=? ORDER BY announced_on", (snapshot_id,)
        )
    )  # fmt: skip


def _corrections(old: tuple[SnapshotDecision, ...], new: tuple[SnapshotDecision, ...]) -> int:
    now = {d.announced_on: d for d in new}
    return sum(
        1
        for d in old
        if (n := now.get(d.announced_on)) is None
        or n.rate != d.rate
        or (d.effective_on is not None and n.effective_on != d.effective_on)
    )


def _check_row(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM ocr_check WHERE id = 1").fetchone()


def record_failure(conn: sqlite3.Connection, now: datetime, error_class: str) -> None:
    """Remember that a check failed. The current snapshot, and when it was last confirmed, are untouched."""
    with transaction(conn):
        conn.execute(
            "INSERT INTO ocr_check(id, last_attempt_at, error_class) VALUES (1, ?, ?) ON CONFLICT (id) DO UPDATE"
            " SET last_attempt_at = excluded.last_attempt_at, error_class = excluded.error_class",
            (to_utc_iso(now), error_class),
        )  # fmt: skip


def record_unchanged(conn: sqlite3.Connection, now: datetime) -> None:
    with transaction(conn):
        conn.execute(
            "UPDATE ocr_check SET last_attempt_at = ?, last_success_at = ?, error_class = NULL WHERE id = 1",
            (to_utc_iso(now), to_utc_iso(now)),
        )


def store_snapshot(
    conn: sqlite3.Connection,
    s: OcrSnapshot,
    now: datetime,
    *,
    artifacts: tuple[int, int],
) -> bool:
    """Make `s` current. True when it was new. The caller holds the transaction."""
    sha = _identity(s)
    row = conn.execute("SELECT id FROM ocr_snapshot WHERE content_sha256 = ?", (sha,)).fetchone()
    snapshot_id = row[0] if row else None
    if snapshot_id is None:
        check = _check_row(conn)
        before = _decisions(conn, check["snapshot_id"]) if check and check["snapshot_id"] else ()
        snapshot_id = conn.execute(
            "INSERT INTO ocr_snapshot(content_sha256, created_at, series_id, rates_published_on, corrected,"
            " decisions_artifact_id, rates_artifact_id) VALUES (?,?,?,?,?,?,?)",
            (sha, to_utc_iso(now), SERIES_ID, s.rates_published_on.isoformat(),
             _corrections(before, s.decisions), *artifacts),
        ).lastrowid  # fmt: skip
        conn.executemany(
            "INSERT INTO ocr_decision(snapshot_id, announced_on, effective_on, rate, change_bp, statement_url)"
            " VALUES (?,?,?,?,?,?)",
            [(snapshot_id, d.announced_on.isoformat(), d.effective_on.isoformat() if d.effective_on else None,
              str(d.rate), d.change_bp, d.statement_url) for d in s.decisions],
        )  # fmt: skip
        conn.executemany(
            "INSERT INTO ocr_quarter(snapshot_id, quarter, average, days) VALUES (?,?,?,?)",
            [(snapshot_id, q.quarter, str(q.average), q.days) for q in s.quarters],
        )
    stamp = to_utc_iso(now)
    conn.execute(
        "INSERT INTO ocr_check(id, snapshot_id, rates_through, last_attempt_at, last_success_at) VALUES (1,?,?,?,?)"
        " ON CONFLICT (id) DO UPDATE SET snapshot_id = excluded.snapshot_id, rates_through = excluded.rates_through,"
        " last_attempt_at = excluded.last_attempt_at, last_success_at = excluded.last_success_at, error_class = NULL",
        (snapshot_id, s.rates_through.isoformat(), stamp, stamp),
    )  # fmt: skip
    return row is None


def current_ocr(conn: sqlite3.Connection) -> CurrentOcr | None:
    """The current snapshot, or None when no check has ever succeeded. Read-only."""
    check = _check_row(conn)
    if check is None or check["snapshot_id"] is None:
        return None
    sid = check["snapshot_id"]
    snap = conn.execute("SELECT * FROM ocr_snapshot WHERE id = ?", (sid,)).fetchone()
    decisions = _decisions(conn, sid)
    through = date.fromisoformat(check["rates_through"])
    newest = decisions[-1]
    pending = newest if newest.change_bp and newest.effective_on is None and newest.announced_on.year >= 2018 else None  # fmt: skip
    in_force = decisions[-2] if pending else newest
    # The rate has held since the last change; its effective date is stated where the rate table showed it.
    set_by = next((d for d in reversed(decisions[: decisions.index(in_force) + 1]) if d.change_bp), in_force)  # fmt: skip
    return CurrentOcr(
        sid, in_force.rate, set_by.announced_on, set_by.effective_on, pending, decisions,
        tuple(QuarterAverage(r["quarter"], Decimal(r["average"]), r["days"]) for r in conn.execute(
            "SELECT * FROM ocr_quarter WHERE snapshot_id=? ORDER BY quarter", (sid,))),
        snap["series_id"], through, snap["corrected"], check["last_attempt_at"], check["last_success_at"],
        check["error_class"],
    )  # fmt: skip
