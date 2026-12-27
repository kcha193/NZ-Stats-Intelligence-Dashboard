"""The Reserve Bank's projections from the data file of a Monetary Policy Statement (Phase 4AU, `xlsx-rbnz-1`).

The Bank labels each column of its "Projections" sheet with an identifier, a name, a source, a seasonal adjustment and a
unit. A column is accepted only when all of these say what is expected *and* its past proves it: the latest quarters
before the projection must equal the published Stats NZ figures (or, for the policy rate, the average of the rate that
was in force) with no tolerance. No model reads the file and nobody picks a column. Each series stands alone, with a
fixed refusal code, so one that changes never takes the others with it.

Where the past ends is never guessed: the projection starts after the last quarter Stats NZ had published on the day of
the Statement. If the dashboard's own Stats NZ copy is behind that day, a real figure would be mistaken for a
projection, so the series is refused (`official_history_stale`) until the release is ingested.

The policy rate is the Bank's *quarterly average*, which is not the rate at the end of a quarter; its label says so and
the comparison rules keep the two apart. Values are rounded as the Bank presents them: one decimal, two for the rate.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import urlsplit

from nzstats.ocr.source import HOST
from nzstats.research.table_forecast import TableForecast
from nzstats.research.table_grid import Rejection
from nzstats.research.xlsx_anchor import (
    MEASURES,
    MIN_QUARTERS,
    WINDOW_QUARTERS,
    AnchoredResult,
    OfficialVintage,
)
from nzstats.research.xlsx_anz import _a1
from nzstats.research.xlsx_cells import WorkbookCells, XSheet, serial_date

RBNZ_INTERPRETER_VERSION = "xlsx-rbnz-1"
PUBLISHER_NAMES = ("Reserve Bank of New Zealand", "Reserve Bank", "RBNZ")
OCR_LABEL = "Official Cash Rate, quarterly average"
FILES_PREFIX = "/-/media/project/sites/rbnz/files/publications/monetary-policy-statements/"
_TITLE = re.compile(r"Monetary Policy Statement - ([A-Z][a-z]+) (\d{4})")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")  # fmt: skip
_NAME, _ADJUSTMENT, _UNIT, _IDENTIFIER, _FIRST = 3, 5, 6, 7, 8
_MAX_ABS = Decimal("25")


def is_statement_file(url: str) -> bool:
    """Whether this is the address of a Monetary Policy Statement data file, and not another workbook of the Bank's."""
    parts = urlsplit(url)
    return parts.netloc == HOST and parts.path.startswith(FILES_PREFIX) and parts.path.endswith(".xlsx")  # fmt: skip


@dataclass(frozen=True)
class _Series:
    identifier: str
    name: str
    adjustment: str
    unit: str
    label: str
    official: str  # the official series the history must reproduce
    lag_days: int  # by this many days after a quarter ends, its official figure is out (with slack)
    places: Decimal = Decimal("0.1")


_GDP, _CPI = "Gross domestic product (production)", "CPI headline"
_SA, _NSA = "Seasonally adjusted", "Not seasonally adjusted"
_SERIES: Mapping[str, _Series] = {
    "gdp:quarterly": _Series("gdpqpc", _GDP, _SA, "Quarterly % change", MEASURES["gdp:quarterly"].label,
                             MEASURES["gdp:quarterly"].series, 85),
    "gdp:annual": _Series("gdpapc", _GDP, _SA, "Annual % change", MEASURES["gdp:annual"].label,
                          MEASURES["gdp:annual"].series, 85),
    "cpi_inflation:quarterly": _Series("pqpc", _CPI, _NSA, "Quarterly % change",
                                       MEASURES["cpi_inflation:quarterly"].label,
                                       MEASURES["cpi_inflation:quarterly"].series, 28),
    "cpi_inflation:annual": _Series("papc", _CPI, _NSA, "Annual % change", MEASURES["cpi_inflation:annual"].label,
                                    MEASURES["cpi_inflation:annual"].series, 28),
    "unemployment:quarterly": _Series("urate", "Unemployment rate", _SA, "% labour force",
                                      MEASURES["unemployment:quarterly"].label,
                                      MEASURES["unemployment:quarterly"].series, 42),
    "ocr:quarterly_average": _Series("ocr", "Official Cash Rate", _NSA, "%", OCR_LABEL, "INM.DP1.N", 0,
                                     Decimal("0.01")),
}  # fmt: skip


class _Refusal(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _text(sheet: XSheet, row: int, col: int, *, carry: bool = False) -> str:
    """The cell's text; `carry`: a blank cell belongs to the group that starts to its left."""
    while col > 1:
        cell = sheet.cells.get((row, col))
        if cell is not None and cell.text.strip():
            return " ".join(cell.text.split())
        if not carry:
            break
        col -= 1
    return ""


def _quarters(sheet: XSheet, date1904: bool) -> dict[int, str]:
    """Row -> quarter (YYYY-MM), for an unbroken run of quarter-end dates; else a refusal."""
    out: dict[int, str] = {}
    row, previous = _FIRST, None
    while (cell := sheet.cells.get((row, 1))) is not None:
        day = serial_date(cell.text, date1904)
        ends = day is not None and day.month % 3 == 0 and (day + timedelta(days=1)).day == 1
        months = day.year * 12 + day.month if day is not None else 0
        if not ends or (previous is not None and months != previous + 3):
            raise _Refusal("dates_not_quarterly")
        out[row] = f"{day.year:04d}-{day.month:02d}"  # type: ignore[union-attr]
        previous, row = months, row + 1
    if not out:
        raise _Refusal("dates_not_quarterly")
    return out


def _last_published(published_on: date, lag_days: int) -> str:
    """The latest quarter whose official figure was certainly out on `published_on`."""
    day = published_on - timedelta(days=lag_days)
    first_month = (day.month - 1) // 3 * 3 + 1
    end = date(day.year, first_month, 1) - timedelta(days=1)  # the end of the quarter before `day`
    return f"{end.year:04d}-{end.month:02d}"


def _column(sheet: XSheet, s: _Series) -> int:
    found = [c for (r, c), cell in sheet.cells.items() if r == _IDENTIFIER and cell.text.strip() == s.identifier]  # fmt: skip
    if not found:
        raise _Refusal("series_missing")
    if len(found) > 1:
        raise _Refusal("series_duplicated")
    col = found[0]
    stated = (
        _text(sheet, _NAME, col, carry=True),
        _text(sheet, _ADJUSTMENT, col, carry=True),
        _text(sheet, _UNIT, col),
    )
    if stated != (s.name, s.adjustment, s.unit):
        raise _Refusal("definition_changed")
    return col


def _proof(
    values: Mapping[str, Decimal],
    vintages: Sequence[OfficialVintage],
    published_on: date,
    s: _Series,
) -> tuple[OfficialVintage, list[str]]:
    """The newest vintage the column's past reproduces, and the quarters compared."""
    if not vintages:
        raise _Refusal("official_history_missing")
    needed = _last_published(published_on, s.lag_days)
    stale = True
    for v in vintages:
        if max(v.points) < needed:
            continue
        stale = False
        window = sorted(v.points)[-WINDOW_QUARTERS:]
        if len(window) >= MIN_QUARTERS and all(values.get(q) == v.points[q] for q in window):
            return v, window
    raise _Refusal("official_history_stale" if stale else "no_history_match")


def _period_text(quarter: str) -> str:
    return f"{_MONTHS[int(quarter[5:]) - 1]} {quarter[:4]} quarter"


def quarter_of(period_text: str) -> str:
    """The inverse of `_period_text`: "September 2026 quarter" to 2026-09."""
    month, year, _ = period_text.split()
    return f"{year}-{_MONTHS.index(month) + 1:02d}"


def interpret_projections(
    wb: WorkbookCells,
    *,
    official: Sequence[OfficialVintage],
    ocr_quarters: Mapping[str, Decimal],
    published_on: date,
    workbook_sha256: str,
) -> AnchoredResult:
    """Every projection the file states for GDP, CPI, unemployment and the policy rate, each proven by its own past.

    `official`: the Stats NZ vintages published by `published_on`, newest first (`xlsx_anchor.official_history`).
    """
    sheets = {s.name: s for s in wb.sheets if s.state == "visible"}
    contents, sheet = sheets.get("Contents"), sheets.get("Projections")
    title = contents.cells.get((1, 1)) if contents is not None else None
    printed = _TITLE.fullmatch(title.text.strip()) if title is not None else None
    if sheet is None or printed is None:
        return AnchoredResult((), (), dict.fromkeys(_SERIES, "layout_changed"), None)
    if (printed[1], int(printed[2])) != (_MONTHS[published_on.month - 1], published_on.year):
        return AnchoredResult((), (), dict.fromkeys(_SERIES, "publication_mismatch"), None)
    forecasts: list[TableForecast] = []
    rejections: list[Rejection] = []
    decisions: dict[str, str] = {}
    for key, s in _SERIES.items():
        col: int | None = None
        try:
            quarters = _quarters(sheet, wb.date1904)
            col = _column(sheet, s)
            vintages = [v for v in official if v.measure == key and v.points]
            if key == "ocr:quarterly_average" and ocr_quarters:
                rounded = {q: a.quantize(s.places, rounding=ROUND_HALF_UP) for q, a in ocr_quarters.items() if q <= _last_published(published_on, 0)}  # fmt: skip
                vintages = [OfficialVintage(key, "official-cash-rate", rounded)]
            forecasts += _read(sheet, col, key, s, quarters, vintages, published_on, workbook_sha256, title.text.strip())  # fmt: skip
            decisions[key] = "accepted"
        except _Refusal as refused:
            decisions[key] = refused.code
            rejections.append(Rejection(refused.code, sheet.position, None, None, col))
    return AnchoredResult(tuple(forecasts), tuple(rejections), decisions, None)


def _read(
    sheet: XSheet,
    col: int,
    key: str,
    s: _Series,
    quarters: Mapping[int, str],
    vintages: Sequence[OfficialVintage],
    published_on: date,
    workbook_sha256: str,
    title: str,
) -> list[TableForecast]:
    values: dict[str, Decimal] = {}
    for row, quarter in quarters.items():
        cell = sheet.cells.get((row, col))
        try:
            value = Decimal(cell.text) if cell is not None and cell.kind == "number" else None
        except InvalidOperation:
            value = None
        if value is not None and value.is_finite():
            values[quarter] = value.quantize(s.places, rounding=ROUND_HALF_UP) + 0
    vintage, window = _proof(values, vintages, published_on, s)
    out = []
    for row, quarter in quarters.items():
        if quarter <= window[-1]:
            continue
        if quarter not in values:
            raise _Refusal("gap_in_projection")
        if abs(values[quarter]) > _MAX_ABS:
            raise _Refusal("implausible_value")
        cell, period = sheet.cells[(row, col)], _period_text(quarter)
        out.append(
            TableForecast(
                table=1, page=sheet.position, row=row, col=col, indicator=key.partition(":")[0], label=s.label,
                period_text=period, horizon=period, kind="forecast", unit="percent", raw_text=str(values[quarter]),
                value=values[quarter], missing=False, author_role="author", footnote=None,
                evidence={
                    "caption": sheet.name, "header_texts": [period], "unit_texts": ["percent"], "notes": [],
                    "document_title": title, "publisher_names": list(PUBLISHER_NAMES), "row_label": s.label,
                    "page": sheet.position, "table": 1, "row": row, "col": col, "bbox": None, "absent": False,
                    "sheet_position": sheet.position, "cell": _a1(row, col), "cell_text": str(values[quarter]),
                    "stored_text": cell.text, "number_format": cell.number_format, "series_id": s.identifier,
                    "series_name": s.name, "stated_unit": s.unit, "seasonal_adjustment": s.adjustment, "workbook_sha256": workbook_sha256,
                    "history_anchor": {
                        "measure": key, "series": s.official, "release": vintage.release, "quarters": len(window),
                        "first": window[0], "last": window[-1], "label": s.label,
                    },
                },
            )
        )  # fmt: skip
    if not out:
        raise _Refusal("no_forecast_cells")
    return out
