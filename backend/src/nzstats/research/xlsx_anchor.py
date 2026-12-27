"""Identifying a forecasts workbook's headline columns by their history (Phase 4AT, `xlsx-anz-6-anchored`).

A bank's forecast column also prints the published past. When those historical cells reproduce one Stats NZ series
exactly, quarter by quarter, the column's indicator, basis, unit and period alignment are proven by the numbers: no
model reads the workbook and no person picks a column. This is the evidence an owner's or a model's choice only
stands in for, so nothing here can be satisfied by wording alone.

A column is accepted for a measure only when all of these hold, each with a fixed refusal code:

1. official history for the measure is stored, as of the document's import (`official_history_missing`);
2. the run of non-bold numbers directly before the forecast boundary covers at least `MIN_QUARTERS`, and every one of
   its latest `WINDOW_QUARTERS` equals one stored vintage of the series at the official one decimal, with no
   tolerance and no exception (`no_history_match`); a flat history proves nothing;
3. no other column in the workbook, on any sheet, visible or hidden, has the same history and goes on past it. A
   scenario beside the central path shares its past, so neither is chosen (`ambiguous_history_match`);
4. the printed words agree: neither the sheet nor the title names a variant (`variant_sheet`, `variant_title`), every
   label word is a plain headline word (`label_not_plain_headline`), and the label names the same indicator and basis
   as the matched series (`label_contradicts_history`);
5. the legend, or the document's title, says the forecasts are the publisher's (`attribution_not_stated`), and no line
   on the sheet names another forecaster (`attribution_contradicted`).

The history cannot show whether a forecast tail is central or a scenario; rules 3 to 5 and the unchanged context rules
(`table_context`) do that. The accepted columns then become a mapping (reviewer `history`), and the `xlsx-anz-4` rules
read each figure from its cell. Nothing is emitted for a column no official series proves (`not_history_anchored`).
Local and offline: official figures come from the stored vintages, and no workbook text leaves this process.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from nzstats.research.outcomes import NSA, compute
from nzstats.research.table_context import stored_context_rejection
from nzstats.research.table_forecast import TableForecast, _indicator
from nzstats.research.table_grid import Rejection
from nzstats.research.xlsx_anz import (
    HistoryAnchor,
    _a1,
    _blocks,
    _date_rows,
    _header,
    _notes,
    _stated_basis,
    interpret_anz_workbook,
    mapping_from_positions,
)
from nzstats.research.xlsx_cells import WorkbookCells, XSheet
from nzstats.research.xlsx_llm import _HEADLINE_WORDS, _words, dates_in
from nzstats.research.xlsx_mapping import MappingRefused, parse_mapping
from nzstats.store.repo import list_vintages, vintage_points

ANCHORED_INTERPRETER_VERSION = "xlsx-anz-6-anchored"
WINDOW_QUARTERS = 40  # the latest ten years of the column's own history
MIN_QUARTERS = 24
_MIN_DISTINCT = 5
_MAX_RELEASES = 3  # a workbook saved after a release may still hold the history of the one before
_MAX_AS_AT_AGE = timedelta(days=200)
_ONE_DECIMAL = Decimal("0.1")
_FORECASTS = re.compile(r"\bforecasts?\b", re.IGNORECASE)
_VARIANT = re.compile(
    r"\b(?:severe|adverse|optimistic|pessimistic|previous|prior|old|superseded|archived?|drafts?|shocks?|"
    r"recession|boom|(?:hard|soft)\s+landing|high|higher|low|lower|best|worst|bear|bull|stress\w*|scenarios?|"
    r"downside|upside|alternatives?|sensitivity|risks?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Measure:
    indicator: str
    basis: str
    series: str
    label: str  # the identity the match proves, in the words the comparison rules read
    cpi: str | None = None  # `outcomes.compute` measure, when the stored series is an index
    extra_words: frozenset[str] = frozenset()


_PRODUCTION = frozenset({"production", "measure", "based"})  # Stats NZ's headline GDP measure
MEASURES: Mapping[str, Measure] = {
    "gdp:quarterly": Measure(
        "gdp", "quarterly", "gdp.production.cv.sa.pct_qoq",
        "Real GDP, quarterly % change, seasonally adjusted", extra_words=_PRODUCTION),
    "gdp:annual": Measure(
        "gdp", "annual", "gdp.production.cv.sa.pct_yoy",
        "Real GDP, annual % change, seasonally adjusted", extra_words=_PRODUCTION),
    "gdp:annual_average": Measure(
        "gdp", "annual_average", "gdp.production.cv.nsa.pct_annual_avg",
        "Real GDP, annual average % change", extra_words=_PRODUCTION),
    "cpi_inflation:quarterly": Measure(
        "cpi_inflation", "quarterly", NSA, "CPI, quarterly % change, unadjusted", "quarterly_change_nsa"),
    "cpi_inflation:annual": Measure(
        "cpi_inflation", "annual", NSA, "CPI, annual % change", "annual_change"),
    "cpi_inflation:annual_average": Measure(
        "cpi_inflation", "annual_average", NSA, "CPI, annual average % change", "annual_average_change"),
    "unemployment:quarterly": Measure(
        "unemployment", "quarterly", "hlfs.rate.unemployment.sa", "Unemployment rate, seasonally adjusted"),
}  # fmt: skip


@dataclass(frozen=True)
class OfficialVintage:
    measure: str
    release: str
    points: Mapping[str, Decimal]  # quarter (YYYY-MM) -> the figure at one decimal


@dataclass(frozen=True)
class AnchoredResult:
    forecasts: tuple[TableForecast, ...]
    rejections: tuple[Rejection, ...]
    decisions: dict[str, str]  # measure -> "accepted" or a fixed code; content-free
    mapping_sha256: str | None


@dataclass(frozen=True)
class _Column:
    sheet: XSheet
    col: int
    values: dict[str, Decimal]  # every number in the dated rows, bold or not, at one decimal
    history: tuple[str, ...]  # the unbroken non-bold numbers directly before the first bold cell
    forecasts: bool  # whether any dated cell is bold


def _one_decimal(value: Decimal) -> Decimal:
    return value.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP) + 0  # + 0: never a negative zero


def official_history(
    conn: sqlite3.Connection, as_of: str, measures: Mapping[str, Measure] = MEASURES
) -> tuple[OfficialVintage, ...]:
    """The stored vintages of each measure's latest releases published by `as_of` (UTC ISO), newest first. Read-only."""
    out: list[OfficialVintage] = []
    points_of: dict[int, dict[str, float]] = {}
    for key, m in measures.items():
        known = [info for info in list_vintages(conn, m.series) if info.published_at <= as_of]
        releases = list(dict.fromkeys(info.release_key for info in known[::-1]))[:_MAX_RELEASES]
        # Every stored bundle of those releases: a correction keeps the release's publication date, and the workbook may
        # hold the figures from before it.
        for info in [i for i in known[::-1] if i.release_key in releases]:
            if info.vintage_id not in points_of:
                points_of[info.vintage_id] = {
                    p: pt.value
                    for p, pt in vintage_points(conn, info.vintage_id).items()
                    if pt.value is not None
                }
            raw = points_of[info.vintage_id]
            found = raw if m.cpi is None else {q: compute(m.cpi, raw, q) for q in raw}
            points = {q: _one_decimal(Decimal(repr(v))) for q, v in found.items() if v is not None}
            out.append(OfficialVintage(key, info.release_key, points))
    return tuple(out)


def _columns(wb: WorkbookCells) -> list[_Column]:
    out = []
    for sheet in wb.sheets:
        rows = _date_rows(sheet, wb.date1904)
        if rows is None:
            continue
        inside = {r for r, _ in rows}
        for col in sorted({c for r, c in sheet.cells if r in inside and c != 1}):
            values: dict[str, Decimal] = {}
            run: list[str] = []
            boundary = False
            for row, day in rows:
                cell, quarter = sheet.cells.get((row, col)), f"{day:%Y-%m}"
                boundary = boundary or (cell is not None and cell.bold)
                value = None
                if cell is not None and cell.kind == "number" and not cell.is_date:
                    try:
                        value = _one_decimal(Decimal(cell.text))
                    except InvalidOperation:
                        value = None
                if value is not None:
                    values[quarter] = value
                if not boundary:
                    run = [*run, quarter] if value is not None else []
            out.append(_Column(sheet, col, values, tuple(run) if boundary else (), boundary))
    return out


def _proves(column: _Column, vintage: OfficialVintage) -> tuple[str, ...]:
    """The compared quarters when every one equals the vintage; () otherwise."""
    window = column.history[-WINDOW_QUARTERS:]
    if len(window) < MIN_QUARTERS or len({column.values[q] for q in window}) < _MIN_DISTINCT:
        return ()
    return window if all(vintage.points.get(q) == column.values[q] for q in window) else ()


def _shares(column: _Column, window: Sequence[str], vintage: OfficialVintage) -> bool:
    """Whether the column holds the same past and goes on beyond it, whatever its fonts, sheet or words."""
    return all(column.values.get(q) == vintage.points[q] for q in window) and any(
        q > window[-1] for q in column.values
    )


def _names_publisher(text: str, publisher_names: Sequence[str]) -> bool:
    return any(
        re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.IGNORECASE)
        for n in publisher_names
        if n
    )


def _words_code(
    column: _Column, m: Measure, last_row: int, names: Sequence[str], document_title: str
) -> str | None:
    """Rules 4 and 5: the words on the sheet agree with what the history proved."""
    sheet = column.sheet
    blocks, _ = _blocks(sheet)
    if column.col not in blocks:
        return "unmapped_row"
    title, header = blocks[column.col][1], _header(sheet, column.col)
    if _VARIANT.search(sheet.name):
        return "variant_sheet"
    label = f"{title}: {header}"
    if not _words(label) <= _HEADLINE_WORDS | m.extra_words:
        return "label_not_plain_headline"
    if _VARIANT.search(title):
        return "variant_title"
    if _indicator(label) != {m.indicator} or _stated_basis(label, m.indicator) != m.basis:
        return "label_contradicts_history"
    notes = _notes(sheet, last_row)
    if notes is None:
        return "forecast_marker_missing"
    titled = _FORECASTS.search(document_title) and _names_publisher(document_title, names)
    return None if titled or _names_publisher(notes[0], names) else "attribution_not_stated"


def _as_at(sheet: XSheet, last_row: int, run_on: date) -> str | None:
    """The one full date in the sheet's "as at" note, when it is plausible for a document imported on `run_on`."""
    notes = _notes(sheet, last_row)
    found = dates_in(notes[1]) if notes and notes[1] else set()
    if len(found) != 1:
        return None
    (day,) = found
    return day.isoformat() if run_on - _MAX_AS_AT_AGE <= day <= run_on else None


def interpret_by_history(
    wb: WorkbookCells,
    *,
    official: Sequence[OfficialVintage],
    publisher_names: Sequence[str],
    document_title: str,
    workbook_sha256: str,
    run_on: date,
) -> AnchoredResult:
    """The forecasts of every column whose history proves what it measures. `run_on`: the document's import date."""
    columns = _columns(wb)
    decisions: dict[str, str] = {}
    chosen: dict[tuple[int, int], tuple[str, HistoryAnchor]] = {}
    for key, m in MEASURES.items():
        vintages = [v for v in official if v.measure == key and v.points]
        if not vintages:
            decisions[key] = "official_history_missing"
            continue
        proven = {}
        for column in columns:
            if column.sheet.state != "visible":
                continue
            for v in vintages:  # newest first
                if window := _proves(column, v):
                    proven[(column.sheet.position, column.col)] = (column, v, window)
                    break
        if not proven:
            decisions[key] = "no_history_match"
            continue
        at, (column, vintage, window) = next(iter(proven.items()))
        others = [c for c in columns if (c.sheet.position, c.col) != at]
        if len(proven) > 1 or any(_shares(c, window, vintage) for c in others) or at in chosen:
            decisions[key] = "ambiguous_history_match"
            chosen.pop(at, None)
            continue
        rows = _date_rows(column.sheet, wb.date1904) or []
        last_row = rows[-1][0]
        if code := _words_code(column, m, last_row, publisher_names, document_title):
            decisions[key] = code
            continue
        as_at = _as_at(column.sheet, last_row, run_on)
        chosen[at] = (key, HistoryAnchor(
            key, m.series, vintage.release, len(window), window[0], window[-1], m.label, as_at))  # fmt: skip
    if not chosen:
        return AnchoredResult((), _unanchored(columns, set()), decisions, None)

    names = {s.position: s for s in wb.sheets}
    try:
        raw = mapping_from_positions(
            wb, workbook_sha256=workbook_sha256, decided_on=run_on.isoformat(), reviewer="history",
            series=[(MEASURES[key].indicator, sheet, _blocks(names[sheet])[0][col][0], _a1(1, col)[:-1],
                     MEASURES[key].basis) for (sheet, col), (key, _) in chosen.items()],
            unit_evidence=None, published=None,
            # Rules 3 and 4 have ruled out a variant sheet, so an unlisted word in its name is an editorial title.
            sheet_context=[(s, "editorial") for s in sorted({s for s, _ in chosen})],
        )  # fmt: skip
        mapping = parse_mapping(raw)
    except MappingRefused as exc:
        # Text no mapping may hold, such as an overlong title: the workbook is refused and the caller carries on.
        decisions |= dict.fromkeys((key for key, _ in chosen.values()), exc.code)
        return AnchoredResult((), _unanchored(columns, set()), decisions, None)
    forecasts, rejections = interpret_anz_workbook(
        wb, publisher_names=publisher_names, document_title=document_title, workbook_sha256=workbook_sha256,
        mapping=mapping, anchors={at: anchor for at, (_, anchor) in chosen.items()},
    )  # fmt: skip
    # The label becomes the identity the numbers proved; the printed words stay in the evidence (`row_label`). The same
    # context rules then read it again, as every later consumer does.
    forecasts = tuple(replace(f, label=f.evidence["history_anchor"]["label"]) for f in forecasts
                      if "history_anchor" in f.evidence)  # fmt: skip
    # A sheet can contradict the proven identity (a tab named "Unadjusted" over an adjusted series): that column is
    # refused with the rule's own code, and the others are read.
    contradicted = {
        (f.page, f.col): code
        for f in forecasts
        if (code := stored_context_rejection(f.label, f.evidence)) is not None
    }
    foreign = {(f.page, f.col) for f in forecasts if f.author_role != "author"}
    kept = tuple(
        f
        for f in forecasts
        if (f.page, f.col) in chosen and (f.page, f.col) not in foreign | contradicted.keys()
    )
    emitted = {(f.page, f.col) for f in kept}
    refused = [r for r in rejections if (r.page, r.col) in chosen]
    for at, (key, _) in chosen.items():
        if at in foreign:
            decisions[key] = "attribution_contradicted"
            refused.append(Rejection("attribution_contradicted", at[0], None, None, at[1]))
        elif at in contradicted:
            decisions[key] = contradicted[at]
            refused.append(Rejection(contradicted[at], at[0], None, None, at[1]))
        elif at in emitted:
            decisions[key] = "accepted"
        else:
            decisions[key] = next(
                (r.code for r in refused if (r.page, r.col) == at), "no_forecast_cells"
            )
    return AnchoredResult(
        kept, (*refused, *_unanchored(columns, set(chosen))), decisions, mapping.sha256
    )


def _unanchored(columns: Sequence[_Column], chosen: set[tuple[int, int]]) -> tuple[Rejection, ...]:
    """One content-free line for each forecast column no official series proves."""
    return tuple(
        Rejection("not_history_anchored", c.sheet.position, None, None, c.col)
        for c in columns
        if c.sheet.state == "visible" and c.forecasts and (c.sheet.position, c.col) not in chosen
    )
