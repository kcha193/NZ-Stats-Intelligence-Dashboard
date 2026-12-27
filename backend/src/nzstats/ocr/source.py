"""The Official Cash Rate as the Reserve Bank publishes it: read, and reconciled, with no network access (Phase 4AU).

Two independent publications are needed, because neither has everything:

- the "Monetary policy decisions" page lists every decision since 17 March 1999 with the date it was *announced*;
- statistical table B2 (daily) gives the rate *in force* on each business day since 2018, by its series identifier.

`reconcile` accepts them only together: every change in the rate table must follow, within days, the announcement of
the same rate, and every announced change must appear in the table once it is due. Anything else is refused with a fixed
code and nothing is stored. An effective date is stated only where the rate table shows it, so it is empty for a
decision that left the rate unchanged, for one before 2018 and for one the table has not reached yet.

The quarter average is the mean over the table's business days. The Bank's own published quarterly averages were equal
to it in all 35 quarters from 2018 to 2026 Q3 (docs/data-sources/ocr.md). Other rates in the same table (the
overnight deposit rate, interbank rates) are never read.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from nzstats.domain import IngestError
from nzstats.research.xlsx_cells import XSheet, read_cells, serial_date

HOST = "www.rbnz.govt.nz"
DECISIONS_URL = f"https://{HOST}/monetary-policy/monetary-policy-decisions"
RATES_URL = (
    f"https://{HOST}/-/media/project/sites/rbnz/files/statistics/series/b/b2/hb2-daily-close.xlsx"
)
STATEMENT_PREFIX = "/monetary-policy/monetary-policy-statement/"
SERIES_ID = "INM.DP1.N"
MAX_RATE = Decimal("25")
MAX_LAG = timedelta(days=7)  # an announced change is in force the next day; a holiday may delay it
_YEAR = re.compile(r"\d{4}")
_CENT = Decimal("0.01")
_AVERAGE = Decimal("0.000001")


class OcrSourceError(ValueError):
    """A publication refused; `code` is a fixed word, never upstream text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PageDecision:
    announced_on: date
    rate: Decimal
    statement_url: str | None


@dataclass(frozen=True)
class RateTable:
    published_on: date
    days: Mapping[date, Decimal]  # business day -> the rate in force


@dataclass(frozen=True)
class SnapshotDecision:
    announced_on: date
    effective_on: date | None
    rate: Decimal
    change_bp: int | None
    statement_url: str | None


@dataclass(frozen=True)
class QuarterAverage:
    quarter: str  # YYYY-MM, the quarter's last month
    average: Decimal
    days: int


@dataclass(frozen=True)
class OcrSnapshot:
    decisions: tuple[SnapshotDecision, ...]  # oldest first
    quarters: tuple[QuarterAverage, ...]
    rates_through: date
    rates_published_on: date


class _Tables(HTMLParser):
    """Each table row as [(cell text, [(link text, href)])]."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[list[str], list[tuple[list[str], str]]]]] = []
        self._cell: tuple[list[str], list[tuple[list[str], str]]] | None = None
        self._link: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self._cell = ([], [])
            self.rows[-1].append(self._cell)
        elif tag == "a" and self._cell is not None:
            self._link = []
            self._cell[1].append((self._link, dict(attrs).get("href") or ""))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._cell = self._link = None
        elif tag == "a":
            self._link = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell[0].append(data)
        if self._link is not None:
            self._link.append(data)


def _text(parts: Sequence[str]) -> str:
    return " ".join("".join(parts).split())


def _rate(text: str) -> Decimal | None:
    try:
        rate = Decimal(text)
    except InvalidOperation:
        return None
    ok = rate.is_finite() and 0 <= rate <= MAX_RATE and rate == rate.quantize(_CENT)
    return rate if ok else None


def _statement(links: Sequence[tuple[list[str], str]]) -> str | None:
    for text, href in links:
        url = urljoin(DECISIONS_URL, href)
        parts = urlsplit(url)
        if (
            _text(text).endswith("Statement")
            and (parts.scheme, parts.netloc) == ("https", HOST)
            and parts.path.startswith(STATEMENT_PREFIX)
        ):
            return url
    return None


def parse_decisions_page(html: str) -> list[PageDecision]:
    """Every decision on the page, newest first. A row that is neither a decision nor a year heading refuses the page."""
    parser = _Tables()
    parser.feed(html)
    out: list[PageDecision] = []
    headed = False
    for cells in parser.rows:
        texts = [_text(c[0]) for c in cells]
        if texts[:2] == ["Date", "OCR"]:
            headed = True
            continue
        if not any(texts) or (_YEAR.fullmatch(texts[0]) and not any(texts[1:])):
            continue
        rate = _rate(texts[1]) if len(texts) > 1 else None
        try:
            day = datetime.strptime(texts[0], "%d %B %Y").date()
        except ValueError:
            raise OcrSourceError("decisions_layout") from None
        if rate is None or (out and day >= out[-1].announced_on):
            raise OcrSourceError("decisions_layout")
        links = [link for _, found in cells[2:] for link in found]
        out.append(PageDecision(day, rate, _statement(links)))
    if not headed or not out:
        raise OcrSourceError("decisions_layout")
    return out


def _cell_text(sheet: XSheet, row: int, col: int) -> str:
    cell = sheet.cells.get((row, col))
    return cell.text.strip() if cell is not None else ""


def parse_rate_table(body: bytes) -> RateTable:
    """The one column whose series identifier is the OCR's, with its label and unit checked."""
    try:
        wb = read_cells(body)
    except IngestError:
        raise OcrSourceError("rates_layout") from None
    sheets = {s.name: s for s in wb.sheets}
    data, about = sheets.get("Data"), sheets.get("Table Description")
    if data is None or about is None:
        raise OcrSourceError("rates_layout")
    columns = [c for (r, c), cell in data.cells.items() if r == 5 and cell.text == SERIES_ID]
    if (
        len(columns) != 1
        or _cell_text(data, 5, 1) != "Series Id"
        or _cell_text(data, 2, columns[0]) != "Official Cash Rate (OCR)"
        or _cell_text(data, 4, columns[0]) != "%pa"
    ):
        raise OcrSourceError("rates_layout")
    days: dict[date, Decimal] = {}
    last: date | None = None
    for row in sorted({r for r, c in data.cells if r > 5 and c == columns[0]}):
        cell, stamp = data.cells[(row, columns[0])], data.cells.get((row, 1))
        if not cell.text.strip():
            continue
        rate = _rate(cell.text) if cell.kind == "number" else None
        day = serial_date(stamp.text, wb.date1904) if stamp is not None else None
        if rate is None or day is None or (last is not None and day <= last):
            raise OcrSourceError("rates_layout")
        days[day] = rate
        last = day
    published = None
    for (row, col), cell in about.cells.items():
        if col == 1 and cell.text.strip() == "Published Date":
            published = serial_date(_cell_text(about, row, 2), wb.date1904)
    if not days or published is None:
        raise OcrSourceError("rates_layout")
    return RateTable(published, days)


def _quarter_of(day: date) -> str:
    return f"{day.year:04d}-{(day.month + 2) // 3 * 3:02d}"


def _quarter_averages(days: Mapping[date, Decimal]) -> tuple[QuarterAverage, ...]:
    """Quarters the table covers from start to end: a later quarter has begun, and the first starts in its first week."""
    by: dict[str, list[date]] = defaultdict(list)
    for day in days:
        by[_quarter_of(day)].append(day)
    out = []
    for quarter in sorted(by)[:-1]:
        first = min(by[quarter])
        start = date(first.year, (first.month - 1) // 3 * 3 + 1, 1)
        if first - start > MAX_LAG:
            continue
        n = len(by[quarter])
        mean = sum((days[d] for d in by[quarter]), Decimal(0)) / n
        out.append(QuarterAverage(quarter, mean.quantize(_AVERAGE), n))
    return tuple(out)


def reconcile(page: Sequence[PageDecision], table: RateTable) -> OcrSnapshot:
    """The two publications as one snapshot, or `OcrSourceError` when they do not tell the same story."""
    oldest_first = sorted(page, key=lambda d: d.announced_on)
    ordered = sorted(table.days)
    first, last = ordered[0], ordered[-1]
    steps = [
        (b, table.days[b])
        for a, b in zip(ordered, ordered[1:], strict=False)
        if table.days[a] != table.days[b]
    ]
    before = [d for d in oldest_first if d.announced_on < first]
    if not before or before[-1].rate != table.days[first]:
        raise OcrSourceError("rates_disagree")
    out: list[SnapshotDecision] = []
    previous: Decimal | None = None
    for d in oldest_first:
        change = None if previous is None else int((d.rate - previous) * 100)
        effective = None
        if change and d.announced_on >= first:
            if steps and d.announced_on <= steps[0][0] <= d.announced_on + MAX_LAG:
                effective, rate = steps.pop(0)
                if rate != d.rate:
                    raise OcrSourceError("rates_disagree")
            elif last > d.announced_on + MAX_LAG:
                raise OcrSourceError("change_not_in_rates")
        out.append(SnapshotDecision(d.announced_on, effective, d.rate, change, d.statement_url))
        previous = d.rate
    if steps:
        raise OcrSourceError("change_not_announced")
    return OcrSnapshot(tuple(out), _quarter_averages(table.days), last, table.published_on)
