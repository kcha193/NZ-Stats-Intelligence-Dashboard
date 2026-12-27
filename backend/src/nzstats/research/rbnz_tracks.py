"""The projections of the Statement before, printed beside the new ones in a Statement's data file (Phase 4AV).

Several figures of the file carry two columns, for example "Dec MPS" and "Sep MPS". The second is the previous
Statement's projection, exactly as the Bank restates it: a second vintage without a second document. Nothing is taken
on the header's word alone. A column is accepted only when

1. the figure's title and subtitle are the expected ones, and every figure of that kind in the file agrees;
2. the two headers name the months of this Statement and of the one before it in the Bank's own list of decisions;
3. the first column equals the file's "Projections" sheet, already proven by `rbnz_mps` (annual average GDP growth is
   not on that sheet, so there the first column must prove itself like the second); and
4. the second column's past equals the Stats NZ vintage *of the previous Statement's day*, over every quarter shown.

Rule 4 is what makes it a vintage: a past since revised by Stats NZ would not match. The projection then starts after the
last quarter published on that day. Each measure stands alone with a fixed refusal code. No model, no request.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from nzstats.clock import to_utc_iso
from nzstats.research.rbnz_mps import _MAX_ABS, _last_published
from nzstats.research.xlsx_anchor import Measure, OfficialVintage, official_history
from nzstats.research.xlsx_anz import _a1
from nzstats.research.xlsx_cells import WorkbookCells, XSheet
from nzstats.store.db import transaction

TRACK_READER_VERSION = "xlsx-rbnz-tracks-1"
MIN_HISTORY = 12  # the shortest figure starts in 2022, so fewer quarters are printed than on the Projections sheet
_MIN_SHARED = 8
_HEADER, _FIRST, _DATES = 5, 7, 3
_DATE = re.compile(r"01/(03|06|09|12)/(\d{4})")
_ABBREVIATIONS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # fmt: skip

# The Bank's annual average GDP growth uses seasonally adjusted levels: the sum of four quarters against the four before.
# The Stats NZ headline uses unadjusted ones and differs by up to 0.1 point, so the two are different measures here.
GDP_AVERAGE_SA = "gdp:annual_average_sa"
GDP_AVERAGE_MEASURE = Measure(
    "gdp", "annual_average", "gdp.production.cv.sa",
    "Real GDP, annual average % change, seasonally adjusted levels", "annual_average_change",
)  # fmt: skip

Role = Literal["own", "previous"]


@dataclass(frozen=True)
class _Figure:
    title: str
    subtitle: str
    prefix: str  # before the Statement's name in the column header
    lag_days: int
    places: Decimal = Decimal("0.1")
    on_projections_sheet: bool = True


_FIGURES: Mapping[str, _Figure] = {
    GDP_AVERAGE_SA: _Figure("Production GDP growth", "(annual average)", "", 85,
                                  on_projections_sheet=False),
    "cpi_inflation:annual": _Figure("Inflation components", "(annual)", "CPI headline ", 28),
    "unemployment:quarterly": _Figure(
        "Unemployment rate", "(unemployed people as a share of the labour force, seasonally adjusted)", "", 42),
    "ocr:quarterly_average": _Figure("OCR", "(quarterly average)", "", 0, Decimal("0.01")),
}  # fmt: skip


@dataclass(frozen=True)
class Track:
    measure: str
    role: Role
    published_on: date
    points: Mapping[
        str, Decimal
    ]  # quarter (YYYY-MM) -> projection; only quarters unpublished on `published_on`
    cells: Mapping[str, str]
    evidence: Mapping[str, object]


@dataclass(frozen=True)
class TrackResult:
    tracks: tuple[Track, ...]
    decisions: dict[str, str]  # "measure/role" -> "accepted" or a fixed code; content-free


class _Refusal(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _text(sheet: XSheet, row: int, col: int) -> str:
    cell = sheet.cells.get((row, col))
    return " ".join(cell.text.split()) if cell is not None else ""


def _figures(wb: WorkbookCells, f: _Figure) -> list[XSheet]:
    title = re.compile(rf"Figure \S+ {re.escape(f.title)}")
    return [
        s
        for s in wb.sheets
        if s.state == "visible" and title.fullmatch(_text(s, 1, 1)) and _text(s, 2, 1) == f.subtitle
    ]


def _column(sheet: XSheet, col: int, places: Decimal) -> dict[str, tuple[Decimal, str]]:
    """Quarter -> (figure, cell) of one column. The date is the first day of the quarter's last month."""
    out: dict[str, tuple[Decimal, str]] = {}
    for (row, c), label in sheet.cells.items():
        if c != _DATES or row < _FIRST or (m := _DATE.fullmatch(label.text.strip())) is None:
            continue
        cell = sheet.cells.get((row, col))
        if cell is None or cell.kind != "number":
            continue
        try:
            value = Decimal(cell.text)
        except InvalidOperation:
            continue
        if value.is_finite():
            rounded = value.quantize(places, rounding=ROUND_HALF_UP) + 0
            out[f"{m[2]}-{m[1]}"] = (rounded, f"{sheet.name}!{_a1(row, col)}")
    return out


def _merged(columns: Sequence[dict[str, tuple[Decimal, str]]]) -> dict[str, tuple[Decimal, str]]:
    out: dict[str, tuple[Decimal, str]] = {}
    for column in columns:
        for quarter, (value, cell) in column.items():
            if out.setdefault(quarter, (value, cell))[0] != value:
                raise _Refusal("figures_disagree")
    return out


def _next(quarter: str) -> str:
    year, month = int(quarter[:4]), int(quarter[5:]) + 3
    return f"{year + 1}-03" if month > 12 else f"{year}-{month:02d}"


def _proven(
    column: Mapping[str, tuple[Decimal, str]],
    vintages: Sequence[OfficialVintage],
    published_on: date,
    f: _Figure,
) -> tuple[OfficialVintage, list[str]]:
    """The newest vintage the column's whole past equals, and the quarters compared."""
    if not vintages:
        raise _Refusal("official_history_missing")
    needed = _last_published(published_on, f.lag_days)
    current = [v for v in vintages if max(v.points) >= needed]
    if not current:
        raise _Refusal("official_history_stale")
    for v in current:
        window = [q for q in sorted(v.points) if q >= min(column)]
        if len(window) >= MIN_HISTORY and all(
            q in column and column[q][0] == v.points[q] for q in window
        ):
            return v, window
    raise _Refusal("no_history_match")


def _projection(
    measure: str,
    role: Role,
    published_on: date,
    column: Mapping[str, tuple[Decimal, str]],
    vintages: Sequence[OfficialVintage],
    f: _Figure,
    figures: Sequence[str],
) -> Track:
    vintage, window = _proven(column, vintages, published_on, f)
    points: dict[str, Decimal] = {}
    quarter = _next(window[-1])
    while quarter <= max(column):
        if quarter not in column:
            raise _Refusal("gap_in_projection")
        if abs(column[quarter][0]) > _MAX_ABS:
            raise _Refusal("implausible_value")
        points[quarter] = column[quarter][0]
        quarter = _next(quarter)
    if not points:
        raise _Refusal("no_forecast_cells")
    return Track(
        measure, role, published_on, points, {q: column[q][1] for q in points},
        {"figures": list(figures), "release": vintage.release, "first": window[0], "last": window[-1],
         "quarters": len(window)},
    )  # fmt: skip


def read_tracks(
    wb: WorkbookCells,
    *,
    published_on: date,
    previous_on: date | None,
    own: Mapping[str, Mapping[str, Decimal]],
    official_now: Sequence[OfficialVintage],
    official_then: Sequence[OfficialVintage],
    ocr_quarters: Mapping[str, Decimal],
) -> TrackResult:
    """Every earlier (and additional) projection the figures state and the official past proves.

    `own`: the projections already accepted from the Projections sheet, by measure. `previous_on`: the day of the
    Statement before this one, from the Bank's decisions. `official_now`, `official_then`: the Stats NZ vintages
    published by either day, newest first.
    """
    tracks: list[Track] = []
    decisions: dict[str, str] = {}

    def vintages(measure: str, f: _Figure, day: date, official: Sequence[OfficialVintage]) -> list[OfficialVintage]:  # fmt: skip
        if measure != "ocr:quarterly_average":
            return [v for v in official if v.measure == measure and v.points]
        last = _last_published(day, 0)
        points = {q: a.quantize(f.places, rounding=ROUND_HALF_UP) for q, a in ocr_quarters.items() if q <= last}  # fmt: skip
        return [OfficialVintage(measure, "official-cash-rate", points)] if points else []

    def headed(sheets: Sequence[XSheet], f: _Figure) -> list[tuple[XSheet, int, int]]:
        name = f"{f.prefix}{_ABBREVIATIONS[published_on.month - 1]} MPS"
        before = f"{f.prefix}{_ABBREVIATIONS[previous_on.month - 1]} MPS" if previous_on else None
        out = []
        for s in sheets:
            by_text: dict[str, list[int]] = {}
            for (row, col), _ in s.cells.items():
                if row == _HEADER:
                    by_text.setdefault(_text(s, row, col), []).append(col)
            now, then = by_text.get(name, []), by_text.get(before or "", [])
            if len(now) == 1 and (before is None or (before != name and len(then) == 1)):
                out.append((s, now[0], then[0] if then else 0))
        return out

    for measure, f in _FIGURES.items():
        first = True
        try:
            sheets = _figures(wb, f)
            if not sheets:
                raise _Refusal("figure_missing")
            found = headed(sheets, f)
            if not found:
                raise _Refusal("header_mismatch")
            names = [s.name for s, _, _ in found]
            current = _merged([_column(s, now, f.places) for s, now, _ in found])
            if f.on_projections_sheet:
                shared = [q for q in own.get(measure, {}) if q in current]
                if len(shared) < _MIN_SHARED or any(own[measure][q] != current[q][0] for q in shared):  # fmt: skip
                    raise _Refusal("current_column_unproven")
            else:
                if not current:
                    raise _Refusal("no_forecast_cells")
                tracks.append(_projection(measure, "own", published_on, current,
                                          vintages(measure, f, published_on, official_now), f, names))  # fmt: skip
                decisions[f"{measure}/own"] = "accepted"
            first = False
            if previous_on is None:
                raise _Refusal("previous_statement_unknown")
            earlier = _merged([_column(s, then, f.places) for s, _, then in found])
            if not earlier:
                raise _Refusal("no_forecast_cells")
            tracks.append(_projection(measure, "previous", previous_on, earlier,
                                      vintages(measure, f, previous_on, official_then), f, names))  # fmt: skip
            decisions[f"{measure}/previous"] = "accepted"
        except _Refusal as refused:
            if first and not f.on_projections_sheet:
                decisions[f"{measure}/own"] = refused.code
            decisions[f"{measure}/previous"] = refused.code
    return TrackResult(tuple(tracks), decisions)


def average_history(conn: sqlite3.Connection, as_of: str) -> tuple[OfficialVintage, ...]:
    """Annual average growth computed from the adjusted levels of each vintage published by `as_of`, newest first."""
    return official_history(conn, as_of, {GDP_AVERAGE_SA: GDP_AVERAGE_MEASURE})


def already_read(conn: sqlite3.Connection, version_id: int, inputs_sha256: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM research_vintage_read WHERE version_id=? AND reader_version=? AND inputs_sha256=?",
        (version_id, TRACK_READER_VERSION, inputs_sha256),
    ).fetchone() is not None  # fmt: skip


def store_tracks(
    conn: sqlite3.Connection,
    version_id: int,
    result: TrackResult,
    now: datetime,
    *,
    inputs_sha256: str,
) -> bool:
    """Record one reading and its tracks; False when the same reading is already stored."""
    with transaction(conn):
        if already_read(conn, version_id, inputs_sha256):
            return False
        read_id = conn.execute(
            "INSERT INTO research_vintage_read(version_id, reader_version, inputs_sha256, decisions, read_at)"
            " VALUES (?,?,?,?,?)",
            (version_id, TRACK_READER_VERSION, inputs_sha256, json.dumps(result.decisions, sort_keys=True),
             to_utc_iso(now)),
        ).lastrowid  # fmt: skip
        for t in result.tracks:
            track_id = conn.execute(
                "INSERT INTO research_vintage_track(read_id, measure, role, published_on, evidence) VALUES (?,?,?,?,?)",
                (read_id, t.measure, t.role, t.published_on.isoformat(), json.dumps(t.evidence, sort_keys=True)),
            ).lastrowid  # fmt: skip
            conn.executemany(
                "INSERT INTO research_vintage_point(track_id, quarter, value, cell) VALUES (?,?,?,?)",
                [(track_id, q, str(v), t.cells[q]) for q, v in t.points.items()],
            )
    return True


def load_tracks(conn: sqlite3.Connection, version_id: int) -> tuple[Track, ...]:
    """The tracks of a document's latest reading by the current reader. Read-only."""
    rows = conn.execute(
        "SELECT t.* FROM research_vintage_track t WHERE t.read_id = (SELECT MAX(id) FROM research_vintage_read"
        " WHERE version_id=? AND reader_version=?) ORDER BY t.id",
        (version_id, TRACK_READER_VERSION),
    ).fetchall()
    out = []
    for r in rows:
        points = conn.execute(
            "SELECT quarter, value, cell FROM research_vintage_point WHERE track_id=? ORDER BY quarter",
            (r["id"],),
        ).fetchall()
        out.append(
            Track(r["measure"], r["role"], date.fromisoformat(r["published_on"]),
                  {p["quarter"]: Decimal(p["value"]) for p in points}, {p["quarter"]: p["cell"] for p in points},
                  json.loads(r["evidence"]))
        )  # fmt: skip
    return tuple(out)


def inputs_key(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, default=str, sort_keys=True).encode()).hexdigest()
