"""The project's own nowcasts in a briefing (Phase 5B): only from a model that passed every test, only for the figures held now.

The number is read from the stored row, never worked out here. No language model is given one."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from nzstats.research.econometrics import store
from nzstats.research.econometrics.data import load
from nzstats.research.intelligence.facts import Figure, printed, quarter_words

if TYPE_CHECKING:
    from nzstats.research.briefing.facts import BriefFact

STATED = ("candidate", "proven")
NOTHING_PASSED = "No nowcasting model has passed every test at this point in the quarter, so no nowcast is stated."  # fmt: skip
ONLY_THE_RULE = "No nowcasting model has passed every test at this point in the quarter, so for consumer prices only the simple rule is this project's forecast, and none is stated for the rest."  # fmt: skip
NOT_USABLE = "A nowcasting model has passed every test, but it needs figures not held or adds too little to a plain average, so no nowcast is stated."  # fmt: skip
_WHAT = {
    "gdp": ("quarterly GDP growth", "at {v}"),
    "cpi": ("the change in consumer prices", "at {v} over the quarter"),
    "unemployment": ("the unemployment rate", "at {v}"),
}


def _current(conn: sqlite3.Connection, as_of: datetime) -> list[sqlite3.Row] | None:
    """What is shown for each open quarter. None when nothing was worked out from the figures held now."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'research_econ_run'").fetchone():  # fmt: skip
        return None
    if conn.execute("SELECT 1 FROM research_econ_run LIMIT 1").fetchone() is None:
        return None
    run = store.find(conn, load(conn, as_of).fingerprint)
    if run is None:
        return None
    return conn.execute("SELECT * FROM research_econ_nowcast WHERE run_id = ? AND headline = 1 ORDER BY id", (run,)).fetchall()  # fmt: skip


def why_none(conn: sqlite3.Connection, as_of: datetime) -> str | None:
    """Why there are nowcasts and none may be stated. Without a single one there is no model to speak of."""
    rows = _current(conn, as_of)
    if not rows or any(r["status"] in STATED for r in rows):
        return None
    held = store.read(conn, rows[0]["run_id"])
    cells = [held.cells.get((r["target"], r["horizon"])) for r in rows] if held else []
    able = any(m.status in STATED for c in cells if c for m in c.models.values())
    return NOT_USABLE if able else NOTHING_PASSED


def _words(r: sqlite3.Row) -> tuple[str, str, tuple[Figure, ...], tuple[str, ...]]:
    """(headline, text, figures, every number printed) of one stored nowcast."""
    name, how = _WHAT[r["target"]]
    value = printed(r["value"], 1)
    figures, shown = [Figure(value, "percent")], [f"{value}%"]
    quarter = quarter_words(r["quarter"])
    text = f"This project's own statistical estimate puts {name} in the {quarter} {how.format(v=f'{value}%')}"
    if r["target"] == "cpi" and r["annual"] is not None:
        annual = printed(r["annual"], 1)
        figures.append(Figure(annual, "percent"))
        shown.append(f"{annual}%")
        text += f", which would make annual inflation {annual}%"
    text += ". It is not an official figure."
    if r["half_width"] is not None:
        miss = printed(r["half_width"], 1)
        figures.append(Figure(miss, "points"))
        shown.append(miss)
        text += (
            f" About four in five of its past estimates came within {miss} points of the result."
        )
    return f"Our estimate of {name}: {value}%", text, tuple(figures), tuple(shown)


def nowcast_facts(conn: sqlite3.Connection, as_of: datetime) -> list[BriefFact]:
    from nzstats.research.briefing.facts import BriefFact, Source  # here: facts reads this module

    out = []
    for r in _current(conn, as_of) or ():
        if r["status"] not in STATED:
            continue
        headline, text, figures, shown = _words(r)
        out.append(BriefFact(
            f"nowcast.{r['target']}.{r['quarter']}", "nowcasts", r["target"], "forecast", headline, text, figures, shown, (r["quarter"],),
            None, 3, False, 0.0, None, Source("This project", "Nowcasts from official figures", r["created_at"], "/econometrics", f"nowcast {r['id']}"),
            signal={"kind": "nowcast"},
        ))  # fmt: skip
    return out


def confirmed(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """The stored row gives exactly these words and numbers, and its model still had passed when it was stored."""
    found = re.fullmatch(r"nowcast (\d+)", f.source.reference)
    r = conn.execute("SELECT * FROM research_econ_nowcast WHERE id = ?", (int(found[1]),)).fetchone() if found else None  # fmt: skip
    if r is None or r["status"] not in STATED or not r["headline"]:
        return False
    headline, text, figures, _ = _words(r)
    return (f.headline, f.text, f.figures, f.dates) == (
        headline,
        text,
        figures,
        (r["quarter"],),
    ) and all(Decimal(x.value).is_finite() for x in f.figures)
