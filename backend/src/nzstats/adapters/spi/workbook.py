"""The shares of the CPI basket printed in table 1.02 of the Selected price indexes workbook. Optional input."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
import zipfile

from nzstats.adapters.cpi.workbook import CELL, M, R, checked_workbook, rels_of, xml_part
from nzstats.adapters.spi.series import SHARES
from nzstats.domain import ErrorClass, IngestError

SHEET = "1.02"
SUM_TOLERANCE = 0.06  # ten shares at two decimals against a total at one; measured 0.00 to 0.05


def _bad(message: str) -> IngestError:
    return IngestError(ErrorClass.LAYOUT_CHANGED, message)


def read_shares(raw: bytes) -> dict[str, float]:
    """`{component: percent of the CPI basket}` with `total`. Raises unless every part is there and they add up."""
    return checked_workbook(raw, _shares)


def _cells(row: ET.Element, strings: list[str]) -> dict[str, str]:
    out = {}
    for c in row:
        v, match = c.find(M + "v"), CELL.fullmatch(c.get("r", ""))
        if v is not None and v.text is not None and match is not None:
            out[match[1]] = strings[int(v.text)] if c.get("t") == "s" else v.text
    return out


def _shares(z: zipfile.ZipFile) -> dict[str, float]:
    sheets = xml_part(z, "xl/workbook.xml").find(M + "sheets")
    rels = rels_of(z)
    target = next((rels[s.get(R + "id")] for s in (sheets if sheets is not None else ()) if s.get("name") == SHEET), None)  # fmt: skip
    if target is None:
        raise _bad("the workbook has no table 1.02")
    strings = ["".join(t.text or "" for t in si.iter(M + "t")) for si in xml_part(z, "xl/sharedStrings.xml").findall(M + "si")]  # fmt: skip
    column, reference, out = None, None, {}
    for row in xml_part(z, target).iter(M + "row"):
        cells = _cells(row, strings)
        for col, text in cells.items():
            if re.match(r"Weight \(percent\)", text):
                column = col
            elif text.startswith("Series ref"):
                reference = col
        if column is None:
            continue
        slug = "total" if cells.get("A", "").startswith("Contribution of CPI basket") else SHARES.get(cells.get(reference or "", ""))  # fmt: skip
        if slug is None or column not in cells:
            continue
        if slug in out:
            raise _bad("table 1.02 repeats a share")
        out[slug] = float(cells[column])
    if set(out) != {*SHARES.values(), "total"}:
        raise _bad("table 1.02 does not print every share")
    if not all(math.isfinite(v) and 0 < v < 100 for v in out.values()):
        raise _bad("a share in table 1.02 is not a percentage")
    if abs(sum(v for k, v in out.items() if k != "total") - out["total"]) > SUM_TOLERANCE:
        raise _bad("the shares in table 1.02 do not add up to the total printed")
    return out
