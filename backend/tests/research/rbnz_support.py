"""The real December 2026 projections excerpt, the official history of that day, and edits to either."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from nzstats.research.rbnz_mps import interpret_projections
from nzstats.research.xlsx_anchor import OfficialVintage
from nzstats.research.xlsx_cells import WorkbookCells, XCell, read_cells
from tests.conftest import FIXTURES

FILE = FIXTURES / "rbnz" / "mps_2026-12_projections_excerpt.xlsx"
PUBLISHED = date(2026, 12, 9)
_BOOK: list[WorkbookCells] = []


def official(**changes) -> tuple[OfficialVintage, ...]:
    raw = json.loads((FIXTURES / "rbnz" / "stats_nz_history_as_of_2026-12-09.json").read_text())
    out = []
    for measure, v in raw.items():
        points = {q: Decimal(x) for q, x in v["points"].items()}
        out.append(OfficialVintage(measure, v["release"], points))
    return tuple(changes.get("edit", lambda vs: vs)(out))


def ocr_quarters() -> dict[str, Decimal]:
    from nzstats.ocr.source import parse_decisions_page, parse_rate_table, reconcile
    from tests.ocr.rbnz_support import DECISIONS, RATES

    s = reconcile(parse_decisions_page(DECISIONS), parse_rate_table(RATES))
    return {q.quarter: q.average for q in s.quarters}


def book(edit: Callable[[dict[tuple[int, int], XCell]], None] | None = None) -> WorkbookCells:
    """The excerpt; `edit` changes a copy of the Projections cells."""
    if not _BOOK:
        _BOOK.append(read_cells(FILE.read_bytes()))
    wb = _BOOK[0]
    if edit is None:
        return wb
    from dataclasses import replace

    cells = dict(wb.sheets[1].cells)
    edit(cells)
    return replace(wb, sheets=(wb.sheets[0], replace(wb.sheets[1], cells=cells)))


def run(wb=None, *, history=None, ocr=None, published_on=PUBLISHED):
    return interpret_projections(
        wb or book(),
        official=official() if history is None else history,
        ocr_quarters=ocr_quarters() if ocr is None else ocr,
        published_on=published_on,
        workbook_sha256="0" * 64,
    )
