"""The structural digest of a workbook that a local model reads (Phase 4AS).

Positions and words only: sheet names and states, each data column's block title and unit header with their cell
addresses, the date range, where each column turns bold, the notes below the table, and other text cells. No figure
is ever included. A cell inside a sheet's dated table region is a value, so it is counted and never quoted, whatever
its type. The model therefore cannot copy a number from the digest, and every figure that is stored is read from the
cell by deterministic code.

All text here is untrusted workbook content. It reaches only a loopback model (`local_model`) and the owner's private
audit file, never a tool session or a hosted service. Cell texts are cut to `MAX_TEXT_CHARS`, cover paragraphs to `MAX_DRAWING_CHARS`, and notes and other text to
`MAX_TEXT_CELLS` in total. A cut is declared (`truncated`), so a model is never shown a partial picture as if whole.
"""

from __future__ import annotations

from typing import Any

from nzstats.research.xlsx_anz import (
    _DATE_COL,
    _HEADER_ROW,
    _TITLE_ROW,
    _a1,
    _blocks,
    _date_rows,
    _forecast_rows,
)
from nzstats.research.xlsx_cells import WorkbookCells, XSheet

# 2: cover paragraphs are read whole up to their own limit. 3: a column without a header names no header cell.
DIGEST_VERSION = "anz-digest-3"
MAX_TEXT_CHARS = 500
MAX_TEXT_CELLS = 400
MAX_DRAWING_TEXTS = 50
# A cover's text boxes hold whole paragraphs (up to about 1,700 characters in the real workbook), unlike cells.
MAX_DRAWING_CHARS = 4_000


def _letters(col: int) -> str:
    return _a1(1, col)[:-1]


class _Budget:
    def __init__(self) -> None:
        self.left = MAX_TEXT_CELLS
        self.truncated = False

    def text(self, value: str, limit: int = MAX_TEXT_CHARS) -> str:
        if len(value) > limit:
            self.truncated = True
        return value[:limit]

    def take(self) -> bool:
        if self.left <= 0:
            self.truncated = True
            return False
        self.left -= 1
        return True


def _texts(sheet: XSheet, keep, budget: _Budget) -> list[dict[str, str]]:
    out = []
    for (r, c), cell in sorted(sheet.cells.items()):
        if cell.kind == "text" and cell.text.strip() and keep(r, c) and budget.take():
            out.append({"cell": _a1(r, c), "text": budget.text(cell.text.strip())})
    return out


def _sheet(sheet: XSheet, date1904: bool, budget: _Budget) -> dict[str, Any]:
    head: dict[str, Any] = {
        "sheet": sheet.position,
        "name": budget.text(sheet.name),
        "state": sheet.state,
    }
    if sheet.state != "visible":
        return head
    rows = _date_rows(sheet, date1904)
    if rows is None:
        return {**head, "dates": None, "columns": [], "notes": [],
                "other_text": _texts(sheet, lambda r, c: True, budget)}  # fmt: skip
    first, last = rows[0][0], rows[-1][0]
    by_row = dict(rows)
    blocks, untitled = _blocks(sheet)
    starts: dict[int, int] = {}
    for col, (number, _title) in blocks.items():
        starts[number] = min(starts.get(number, col), col)
    data_cols = {c for (r, c) in sheet.cells if c != _DATE_COL and first <= r <= last}
    columns = []
    for col in sorted(data_cols | blocks.keys() | untitled):
        block = blocks.get(col)
        bold = [
            r
            for r in range(first, last + 1)
            if (cell := sheet.cells.get((r, col))) is not None and cell.bold
        ]
        header = sheet.cells.get((_HEADER_ROW, col))
        words = header.text.strip() if header is not None and header.kind == "text" else ""
        columns.append({
            "block": block[0] if block else None,
            "column": _letters(col),
            "title_cell": _a1(_TITLE_ROW, starts[block[0]]) if block else None,
            "title": budget.text(block[1]) if block else None,
            "header_cell": _a1(_HEADER_ROW, col) if words else None,
            "header": budget.text(words),
            "first_bold_date": by_row[bold[0]].isoformat() if bold else None,
            "bold_contiguous": bool(bold) and _forecast_rows(sheet, col, rows) is not None,
            "values": sum(1 for r in range(first, last + 1) if (r, col) in sheet.cells),
        })  # fmt: skip
    titled = {(_TITLE_ROW, c) for c in blocks} | {(_TITLE_ROW, c) for c in starts.values()}
    headers = {(_HEADER_ROW, c) for c in data_cols | blocks.keys()}
    return {
        **head,
        "dates": {
            "first": rows[0][1].isoformat(),
            "last": rows[-1][1].isoformat(),
            "count": len(rows),
        },
        "columns": columns,
        "notes": _texts(sheet, lambda r, c: r > last, budget),
        "other_text": _texts(
            sheet,
            lambda r, c: (
                r <= last
                and (r, c) not in titled
                and (r, c) not in headers
                and not first <= r <= last
            ),
            budget,
        ),
    }


def workbook_digest(wb: WorkbookCells) -> dict[str, Any]:
    budget = _Budget()
    sheets = [_sheet(s, wb.date1904, budget) for s in wb.sheets]
    drawings = [budget.text(t, MAX_DRAWING_CHARS) for t in wb.drawing_texts[:MAX_DRAWING_TEXTS]]
    if len(wb.drawing_texts) > MAX_DRAWING_TEXTS:
        budget.truncated = True
    return {"digest_version": DIGEST_VERSION, "sheets": sheets, "drawing_texts": drawings,
            "truncated": budget.truncated}  # fmt: skip
