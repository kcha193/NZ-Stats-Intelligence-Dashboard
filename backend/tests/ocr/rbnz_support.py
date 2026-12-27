"""Real Reserve Bank excerpts and a scripted server for the OCR tests. Nothing here contacts the network."""

from __future__ import annotations

import httpx

from tests.conftest import FIXTURES
from tests.research.xlsx_support import C, Sheet, build

RBNZ = FIXTURES / "rbnz"
DECISIONS = (RBNZ / "decisions_table.html").read_text(encoding="utf-8")
RATES = (RBNZ / "b2_daily_ocr_excerpt.xlsx").read_bytes()
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def page(*rows: tuple[str, str]) -> str:
    """A decisions page of (date, rate) rows, newest first, in the shape of the real one."""
    body = "".join(f"<tr><td>{d}</td><td>{r}</td><td></td></tr>" for d, r in rows)
    return f"<html><body><table><tr><th>Date</th><th>OCR</th><th>Documents</th></tr>{body}</table></body></html>"


def rates(days: dict[int, str], *, series: str = "INM.DP1.N", unit: str = "%pa") -> bytes:
    """A rate table of {Excel serial day: rate}, in the shape of the real one."""
    cells = {
        (1, 2): C("Cash rate"), (2, 2): C("Official Cash Rate (OCR)"), (3, 1): C("Notes"), (4, 1): C("Unit"),
        (4, 2): C(unit), (5, 1): C("Series Id"), (5, 2): C(series),
    }  # fmt: skip
    for row, (day, rate) in enumerate(days.items(), start=6):
        cells[(row, 1)] = C(day, kind="number")
        cells[(row, 2)] = C(rate, kind="number")
    about = {(4, 1): C("Published Date"), (4, 2): C(max(days) + 1, kind="number")}
    return build([Sheet("Data", cells), Sheet("Table Description", about)])


class Server:
    """Serves the pages it is given and records each request."""

    def __init__(self, **bodies) -> None:
        self.bodies = {"decisions": DECISIONS, "rates": RATES, **bodies}
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        name = "rates" if request.url.path.endswith("hb2-daily-close.xlsx") else "decisions"
        body = self.bodies[name]
        if isinstance(body, int):
            return httpx.Response(body)
        kind = XLSX if name == "rates" else "text/html; charset=utf-8"
        return httpx.Response(200, content=body, headers={"content-type": kind})
