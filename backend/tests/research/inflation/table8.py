"""Expenditure weights from table 8 of the captured CPI workbook, for checking the constants of the design."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile

from tests.conftest import fixture_bytes

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def weights() -> dict[str, tuple[float, ...]]:
    z = zipfile.ZipFile(io.BytesIO(fixture_bytes("cpi_2026-09_workbook.xlsx")))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}  # fmt: skip
    sheets = {s.get("name"): rels[s.get(R + "id")] for s in ET.fromstring(z.read("xl/workbook.xml")).iter(M + "sheet")}  # fmt: skip
    strings = ["".join(t.text or "" for t in si.iter(M + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]  # fmt: skip
    name = next(n for n in sheets if n in ("8", "8.00", "Table 8"))
    out = {}
    for row in ET.fromstring(z.read("xl/" + sheets[name].lstrip("/").removeprefix("xl/"))).iter(M + "row"):  # fmt: skip
        cells = [strings[int(v.text)] if c.get("t") == "s" else v.text for c in row if (v := c.find(M + "v")) is not None]  # fmt: skip
        ref = next((c for c in cells if c.startswith("SE9")), None)
        figures = [float(c) for c in cells if c.replace(".", "", 1).isdigit()]
        if ref and len(figures) >= 4:
            out[ref] = tuple(figures[:4])
    return out
