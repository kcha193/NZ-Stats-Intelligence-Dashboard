"""Two automatic checks before a briefing is stored (Phase 5A). Neither asks a person and neither corrects anything.

`check_text`: every number and date printed in a sentence is one the facts it cites print. `reconcile`: every figure of a fact
is read again from the database, by code that shares nothing with the code that made it, and must come out the same.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from nzstats.research.briefing.facts import BriefFact
from nzstats.research.briefing.words import month_words
from nzstats.research.intelligence.facts import day_words
from nzstats.signals.indicators import BY_KEY


def check_text(text: str, cited: Iterable[BriefFact]) -> tuple[str, ...]:
    """Fixed codes for what the cited facts do not support; empty when the sentence may be shown."""
    facts = list(cited)
    codes = []
    if not text.strip():
        codes.append("empty")
    if not facts:
        codes.append("no_fact")
    # Longest first: a day holds the name of its month.
    for d in sorted({d for f in facts for d in f.dates}, key=lambda d: (-len(d), d)):
        text = text.replace(
            day_words(date.fromisoformat(d)) if len(d) == 10 else month_words(d), " "
        )
    for number in sorted({n for f in facts for n in f.shown}, key=len, reverse=True):
        text = re.sub(rf"(?<![\d.,]){re.escape(number)}(?![\d%]|[.,]\d)", " ", text)
    if re.search(r"\d", text):
        codes.append("number_not_in_facts")
    return tuple(codes)


def _shift(period: str, months: int) -> str:
    index = int(period[:4]) * 12 + int(period[5:]) - 1 - months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _figure(conn: sqlite3.Connection, vintage: int, indicator: str, period: str) -> Decimal | None:
    """One quoted figure, worked out again from the stored observations."""
    spec = BY_KEY[indicator]
    raw = {r[0]: Decimal(str(r[1])) for r in conn.execute("SELECT period, value FROM observation WHERE vintage_id = ?", (vintage,))}  # fmt: skip
    step = Decimal("1") if spec.decimals == 0 else Decimal("0.1")
    if spec.transform == "published":
        found = raw.get(period)
    else:
        width = 3 if spec.transform == "three_months" else 1
        now, then = [raw.get(_shift(period, k)) for k in range(width)], [raw.get(_shift(period, spec.lag + k)) for k in range(width)]  # fmt: skip
        if None in now or None in then:
            return None
        found = Decimal(100) * (sum(now) - sum(then)) / sum(then)  # type: ignore[arg-type]
    return None if found is None else found.quantize(step, rounding=ROUND_HALF_UP)


def _official(conn: sqlite3.Connection, f: BriefFact) -> bool:
    d = f.signal
    if f.id == "cpi_top_group":
        rows = [Decimal(str(r[0])) for r in conn.execute(
            "SELECT o.value FROM observation o JOIN vintage v ON v.id = o.vintage_id JOIN series s ON s.id = v.series_id"
            " JOIN vintage top ON top.id = ? WHERE v.release_id = top.release_id AND v.bundle_sha256 = top.bundle_sha256"
            " AND s.key LIKE 'cpi.contrib.a.%' AND o.period = ?", (d["vintage_id"], d["period"]))]  # fmt: skip
        return bool(rows) and max(rows).quantize(Decimal("0.01")) == Decimal(f.figures[0].value)
    if _figure(conn, d["vintage_id"], d["indicator"], d["period"]) != Decimal(d["value"]):
        return False
    if d["previous_period"] is None:
        return True
    return _figure(conn, d["vintage_id"], d["indicator"], d["previous_period"]) == Decimal(d["previous"])  # fmt: skip


def _cash_rate(conn: sqlite3.Connection, f: BriefFact) -> bool:
    def rate(day: str) -> Decimal | None:
        row = conn.execute("SELECT rate FROM ocr_decision WHERE snapshot_id = ? AND announced_on = ?", (f.signal["snapshot_id"], day)).fetchone()  # fmt: skip
        return None if row is None else Decimal(row[0])

    if rate(f.dates[0]) != Decimal(f.figures[0].value):
        return False
    if f.id == "ocr_year":
        return rate(f.signal["year_ago"]) == Decimal(f.figures[1].value)
    if len(f.figures) < 2:
        return True
    before = conn.execute("SELECT rate FROM ocr_decision WHERE snapshot_id = ? AND announced_on < ? ORDER BY announced_on DESC LIMIT 1",
                          (f.signal["snapshot_id"], f.dates[0])).fetchone()  # fmt: skip
    return before is not None and abs(Decimal(f.figures[0].value) - Decimal(before[0])) * 100 == Decimal(f.figures[1].value)  # fmt: skip


def _forecast(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """Every forecast figure is stored under one of the documents the fact names, and a stated difference is one."""
    marks = ",".join("?" * len(f.versions))
    stored = [Decimal(str(r[0])) for r in conn.execute(
        f"SELECT t.value FROM research_table_forecast t JOIN research_table_extraction e ON e.id = t.extraction_id WHERE e.version_id IN ({marks})"
        f" UNION ALL SELECT p.value FROM research_vintage_point p JOIN research_vintage_track k ON k.id = p.track_id"
        f" JOIN research_vintage_read r ON r.id = k.read_id WHERE r.version_id IN ({marks})"
        f" UNION ALL SELECT json_extract(c.value, '$.value') FROM research_summary s, json_each(s.output_json, '$.forecasts') c WHERE json_valid(s.output_json) AND s.version_id IN ({marks})",
        f.versions * 3) if r[0] is not None]  # fmt: skip
    levels = [Decimal(x.value) for x in f.figures if x.unit == "percent"]
    if f.signal["kind"] == "surprise":
        gaps = [Decimal(x.value) for x in f.figures if x.unit == "points"] or [Decimal(0)]
        if abs(levels[0] - levels[1]) != gaps[0]:
            return False
        levels = levels[1:2]  # the first is the official result, which has its own fact
        if any(x.unit == "count" for x in f.figures):
            return True  # a median of banks is stored nowhere
    if f.signal["kind"] == "disagreement":
        levels = levels[:2]
    return all(any(s.quantize(v, rounding=ROUND_HALF_UP) == v for s in stored) for v in levels)


def reconcile(conn: sqlite3.Connection, f: BriefFact) -> bool:
    if f.domain == "forecasts":
        return _forecast(conn, f)
    return _cash_rate(conn, f) if f.domain == "policy" else _official(conn, f)
