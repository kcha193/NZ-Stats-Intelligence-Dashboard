"""Stored evaluations and nowcasts (Phase 5B). Rows are written once. Reads never compute anything."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from nzstats.clock import to_utc_iso
from nzstats.research.econometrics import design, run
from nzstats.research.econometrics.data import Dataset
from nzstats.research.econometrics.evaluate import Cell, Key
from nzstats.research.econometrics.features import target_values
from nzstats.research.econometrics.nowcast import Nowcast
from nzstats.store.db import transaction

log = logging.getLogger(__name__)
CODE_VERSION = "econ-4"  # raise it when a change to the code can change a figure
Outcome = Literal["stored", "unchanged", "no_data", "failed"]


@dataclass(frozen=True)
class Run:
    id: int
    fingerprint: str
    design_version: str
    code_version: str
    created_at: str
    seconds: float
    cells: Mapping[Key, Cell]
    regimes: Mapping[str, object]
    data: Mapping[str, object]  # the audit of the figures read
    nowcasts: tuple[Nowcast, ...]


@dataclass(frozen=True)
class Past:
    """A nowcast as it was stored, for the list of earlier ones."""

    created_at: str
    run_id: int
    target: str
    quarter: str
    horizon: str
    model: str
    status: str
    value: float


def record_check(conn: sqlite3.Connection, now: datetime, outcome: Outcome) -> None:
    conn.execute(
        "INSERT INTO research_econ_check(id, checked_at, outcome) VALUES (1, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET checked_at = excluded.checked_at, outcome = excluded.outcome",
        (to_utc_iso(now), outcome),
    )


def find(conn: sqlite3.Connection, fingerprint: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM research_econ_run WHERE fingerprint = ? AND design_version = ? AND code_version = ?",
        (fingerprint, design.DESIGN_VERSION, CODE_VERSION),
    ).fetchone()  # fmt: skip
    return row["id"] if row else None


def save_run(conn: sqlite3.Connection, fingerprint: str, cells: Mapping[Key, Cell], regimes: Mapping, data: Mapping,
             seconds: float, now: datetime) -> int:  # fmt: skip
    payload = json.dumps({"cells": run.to_payload(cells), "regimes": regimes, "data": data}, allow_nan=False)  # fmt: skip
    with transaction(conn):
        conn.execute(
            "INSERT OR IGNORE INTO research_econ_run(fingerprint, design_version, code_version, created_at, seconds, payload)"
            " VALUES (?,?,?,?,?,?)",
            (fingerprint, design.DESIGN_VERSION, CODE_VERSION, to_utc_iso(now), round(seconds, 1), payload),
        )  # fmt: skip
    found = find(conn, fingerprint)
    assert found is not None
    return found


def held_quarters(conn: sqlite3.Connection, run_id: int) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in conn.execute("SELECT DISTINCT target, quarter FROM research_econ_nowcast WHERE run_id = ?", (run_id,))}  # fmt: skip


def save_nowcasts(conn: sqlite3.Connection, run_id: int, rows: Sequence[Nowcast], now: datetime) -> int:  # fmt: skip
    """Adds the quarters this run has no nowcast for; returns how many rows were added."""
    with transaction(conn):
        have = held_quarters(conn, run_id)
        fresh = [n for n in rows if (n.target, n.quarter) not in have]
        conn.executemany(
            "INSERT INTO research_econ_nowcast(run_id, created_at, target, quarter, horizon, model, status, headline, value, half_width,"
            " annual, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(run_id, to_utc_iso(now), n.target, n.quarter, n.horizon, n.model, n.status, int(n.headline), n.value, n.half_width,
              n.annual, json.dumps(n.detail, allow_nan=False)) for n in fresh],
        )  # fmt: skip
    return len(fresh)


def _nowcast(r: sqlite3.Row) -> Nowcast:
    return Nowcast(r["target"], r["quarter"], r["horizon"], r["model"], r["status"], bool(r["headline"]), r["value"],
                   r["half_width"], r["annual"], json.loads(r["detail"]))  # fmt: skip


def latest(conn: sqlite3.Connection) -> Run | None:
    """The newest run that this version of the program can read."""
    for r in conn.execute("SELECT * FROM research_econ_run ORDER BY id DESC"):
        try:
            body = json.loads(r["payload"])
            rows = conn.execute("SELECT * FROM research_econ_nowcast WHERE run_id = ? ORDER BY id", (r["id"],)).fetchall()  # fmt: skip
            return Run(r["id"], r["fingerprint"], r["design_version"], r["code_version"], r["created_at"], r["seconds"],
                       run.from_payload(body["cells"]), body["regimes"], body["data"], tuple(_nowcast(x) for x in rows))  # fmt: skip
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            log.error("stored evaluation %s cannot be read: %s", r["id"], type(exc).__name__)
    return None


def shown_history(conn: sqlite3.Connection, limit: int = 60) -> list[Past]:
    """What was shown for each quarter, newest first."""
    rows = conn.execute("SELECT * FROM research_econ_nowcast WHERE headline = 1 ORDER BY id DESC LIMIT ?", (limit,))  # fmt: skip
    return [Past(r["created_at"], r["run_id"], r["target"], r["quarter"], r["horizon"], r["model"], r["status"], r["value"]) for r in rows]  # fmt: skip


def last_check(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM research_econ_check").fetchone()


def prospective(conn: sqlite3.Connection, data: Dataset) -> dict[tuple[str, str, str], dict[str, float]]:  # fmt: skip
    """Errors of nowcasts stored before their result came out: for each origin, the last one made there.

    The result is the first figure published, because that is what was unknown."""
    out: dict[tuple[str, str, str], dict[str, float]] = {}
    for target, key in design.TARGETS.items():
        first: dict[str, tuple[str, float]] = {}
        for c in data.copies.get(key, ()):
            for q, v in target_values(target, c.points).items():
                first.setdefault(q, (c.published_at, v))
        rows = conn.execute(
            "SELECT quarter, horizon, model, value, created_at FROM research_econ_nowcast WHERE target = ? ORDER BY id", (target,)
        )  # fmt: skip
        for r in rows:
            result = first.get(r["quarter"])
            if result is not None and r["created_at"] < result[0]:
                out.setdefault((target, r["horizon"], r["model"]), {})[r["quarter"]] = r["value"] - result[1]  # fmt: skip
    return out
