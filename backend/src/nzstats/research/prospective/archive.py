"""The archive of forecasts (Phase 5C). Rows are written once and never changed; the database refuses it too (migration 021)."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from nzstats.clock import to_utc_iso
from nzstats.research.econometrics import store as econ_store
from nzstats.research.econometrics.data import Dataset
from nzstats.research.inflation import design
from nzstats.research.inflation.prices import PriceData
from nzstats.research.prospective.live import CODE_VERSION, Made
from nzstats.store.db import transaction

log = logging.getLogger(__name__)
Outcome = Literal["stored", "unchanged", "no_data", "failed"]


@dataclass(frozen=True)
class State:
    id: int
    fingerprint: str
    created_at: str
    cutoff: str
    econ_run_id: int
    design_version: str
    code_version: str
    seconds: float
    inputs: Mapping[str, dict]
    payload: Mapping


@dataclass(frozen=True)
class Stored:
    id: int
    state_id: int
    created_at: str
    target: str
    quarter: str
    horizon: str
    model: str
    model_version: str
    shown: bool
    value: float
    annual: float | None
    family: str | None
    levels: tuple[float, ...]
    quantiles: Mapping[str, Mapping[float, float]]
    errors: int
    counts: bool
    reason: str | None
    extra: Mapping[str, Any]


def fingerprint(data: Dataset, prices: PriceData) -> str:
    return hashlib.sha256(json.dumps([data.fingerprint, prices.fingerprint, econ_store.CODE_VERSION]).encode()).hexdigest()  # fmt: skip


def find(conn: sqlite3.Connection, print_: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM research_prospective_state WHERE fingerprint = ? AND design_version = ? AND code_version = ?",
        (print_, design.DESIGN_VERSION, CODE_VERSION),
    ).fetchone()
    return row[0] if row else None


def save(conn: sqlite3.Connection, print_: str, *, cutoff: str, econ_run_id: int, inputs: Mapping, payload: Mapping,
         seconds: float, made: Sequence[Made], now: datetime) -> int:  # fmt: skip
    """The state and its forecasts together or not at all."""
    body = json.dumps(payload, allow_nan=False)
    with transaction(conn):
        conn.execute(
            "INSERT OR IGNORE INTO research_prospective_state(fingerprint, design_version, code_version, created_at, cutoff, econ_run_id, inputs,"
            " seconds, payload) VALUES (?,?,?,?,?,?,?,?,?)",
            (print_, design.DESIGN_VERSION, CODE_VERSION, to_utc_iso(now), cutoff, econ_run_id, json.dumps(inputs), round(seconds, 1), body),
        )  # fmt: skip
        found = find(conn, print_)
        assert found is not None
        _add(conn, found, made, now)
    return found


def held_quarters(conn: sqlite3.Connection, state_id: int) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in conn.execute("SELECT DISTINCT target, quarter FROM research_prospective_forecast WHERE state_id = ?", (state_id,))}  # fmt: skip


def add(conn: sqlite3.Connection, state_id: int, made: Sequence[Made], now: datetime) -> int:
    """Quarters that began since the state was stored; returns how many rows were added."""
    with transaction(conn):
        return _add(conn, state_id, made, now)


def _add(conn: sqlite3.Connection, state_id: int, made: Sequence[Made], now: datetime) -> int:
    have = held_quarters(conn, state_id)
    fresh = [m for m in made if (m.target, m.quarter) not in have]
    conn.executemany(
        "INSERT INTO research_prospective_forecast(state_id, created_at, target, quarter, horizon, model, model_version, shown, value, annual, family,"
        " quantiles, detail, counts, reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(state_id, to_utc_iso(now), m.target, m.quarter, m.horizon, m.model, m.model_version, int(m.shown), m.value, m.annual, m.family,
          json.dumps({f: {str(p): v for p, v in q.items()} for f, q in m.quantiles.items()}, allow_nan=False),
          json.dumps({**m.extra, "errors": m.errors, "levels": m.levels}, allow_nan=False), int(m.counts), m.reason) for m in fresh],
    )  # fmt: skip
    return len(fresh)


def _state(r: sqlite3.Row) -> State:
    return State(r["id"], r["fingerprint"], r["created_at"], r["cutoff"], r["econ_run_id"], r["design_version"], r["code_version"], r["seconds"],
                 json.loads(r["inputs"]), json.loads(r["payload"]))  # fmt: skip


def read_state(conn: sqlite3.Connection, state_id: int) -> State | None:
    r = conn.execute(
        "SELECT * FROM research_prospective_state WHERE id = ?", (state_id,)
    ).fetchone()
    try:
        return _state(r) if r else None
    except ValueError:
        log.error("stored forecast state %s cannot be read", state_id)
        return None


def current(conn: sqlite3.Connection, print_: str) -> State | None:
    """The state of the figures held now; until there is one, the newest that can be read."""
    found = find(conn, print_)
    if found is not None and (state := read_state(conn, found)) is not None:
        return state
    for r in conn.execute("SELECT id FROM research_prospective_state ORDER BY id DESC"):
        if (state := read_state(conn, r[0])) is not None:
            return state
    return None


def _stored(r: sqlite3.Row) -> Stored | None:
    try:
        detail = json.loads(r["detail"])
        quantiles = {f: {float(p): float(v) for p, v in q.items()} for f, q in json.loads(r["quantiles"]).items()}  # fmt: skip
        return Stored(r["id"], r["state_id"], r["created_at"], r["target"], r["quarter"], r["horizon"], r["model"], r["model_version"],
                      bool(r["shown"]), r["value"], r["annual"], r["family"], tuple(detail["levels"]), quantiles, detail["errors"],
                      bool(r["counts"]), r["reason"], {k: v for k, v in detail.items() if k not in ("errors", "levels")})  # fmt: skip
    except (ValueError, KeyError, TypeError, AttributeError):
        log.error("stored forecast %s cannot be read; it is left out", r["id"])
        return None


def rows(conn: sqlite3.Connection, *, state_id: int | None = None) -> list[Stored]:
    """Oldest first. A row that cannot be read takes away only itself."""
    where, args = ("WHERE state_id = ?", (state_id,)) if state_id is not None else ("", ())
    found = conn.execute(f"SELECT * FROM research_prospective_forecast {where} ORDER BY id", args)
    return [s for r in found if (s := _stored(r)) is not None]


def record_check(conn: sqlite3.Connection, now: datetime, outcome: Outcome) -> None:
    conn.execute(
        "INSERT INTO research_prospective_check(id, checked_at, outcome) VALUES (1, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET checked_at = excluded.checked_at, outcome = excluded.outcome",
        (to_utc_iso(now), outcome),
    )


def last_check(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM research_prospective_check").fetchone()
