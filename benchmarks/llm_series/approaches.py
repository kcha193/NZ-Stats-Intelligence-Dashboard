"""Phase 4AU: the approaches that need no model, on the synthetic corpus and on a genuine Reserve Bank file.

    backend/.venv/bin/python benchmarks/llm_series/approaches.py --db COPY/nzstats.db --rbnz MPS.xlsx --published-on YYYY-MM-DD

A, deterministic only: the published layout rules with no mapping (`xlsx-anz-3`).
B, history anchoring: a column counts only when its own past equals the official history (`xlsx-anz-6-anchored`).
The file check is adversarial: every column of the Statement's `Projections` sheet is tested against every official measure,
so a wrong series that would pass the history proof is counted. The database is opened read-only. Prints counts only.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "src"))

from nzstats.research import rbnz_mps as mps  # noqa: E402
from nzstats.research.xlsx_anchor import (  # noqa: E402
    MIN_QUARTERS,
    WINDOW_QUARTERS,
    interpret_by_history,
    official_history,
)
from nzstats.research.xlsx_anz import interpret_anz_workbook  # noqa: E402
from nzstats.research.xlsx_cells import read_cells  # noqa: E402
from tests.research.llm_golden import CASES, PUBLISHER, SHA, TITLE, workbook  # noqa: E402


def synthetic(official) -> dict:
    a = b = 0
    for case in CASES:
        wb = workbook(case.sheets())
        a += len(interpret_anz_workbook(wb, publisher_names=PUBLISHER, document_title=TITLE, workbook_sha256=SHA)[0])
        b += len(interpret_by_history(wb, official=official, publisher_names=PUBLISHER, document_title=TITLE,
                                      workbook_sha256=SHA, run_on=date(2026, 12, 27)).forecasts)  # fmt: skip
    return {"workbooks": len(CASES), "deterministic_figures": a, "anchored_figures": b}


def every_column(path: Path, official) -> dict:
    wb = read_cells(path.read_bytes())
    sheet = next(s for s in wb.sheets if s.name == "Projections")
    quarters = mps._quarters(sheet, wb.date1904)
    named = {s.identifier: key for key, s in mps._SERIES.items()}
    out = {"columns": 0, "tests": 0, "right": [], "wrong": []}
    for col in sorted({c for (r, c) in sheet.cells if r == mps._IDENTIFIER and c > 1}):
        identifier = sheet.cells[(mps._IDENTIFIER, col)].text.strip()
        values = {}
        for row, quarter in quarters.items():
            cell = sheet.cells.get((row, col))
            try:
                values[quarter] = Decimal(cell.text) if cell is not None and cell.kind == "number" else None
            except InvalidOperation:
                values[quarter] = None
        out["columns"] += 1
        for v in official:
            window = sorted(v.points)[-WINDOW_QUARTERS:]
            if len(window) < MIN_QUARTERS:
                continue
            out["tests"] += 1
            if all(values.get(q) is not None and values[q].quantize(Decimal("0.1"), ROUND_HALF_UP) == v.points[q] for q in window):
                out["right" if named.get(identifier) == v.measure else "wrong"].append(f"{identifier}~{v.measure}")
    return {**out, "right": sorted(set(out["right"])), "wrong": sorted(set(out["wrong"]))}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--rbnz", type=Path, required=True)
    p.add_argument("--published-on", type=date.fromisoformat, required=True)
    args = p.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    print(json.dumps({"synthetic": synthetic(official_history(conn, "2026-12-27T00:00:00Z")),
                      "reserve_bank_file": every_column(args.rbnz, official_history(conn, f"{args.published_on}T00:00:00Z"))}, indent=1))  # fmt: skip


if __name__ == "__main__":
    main()
