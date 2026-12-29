"""Two automatic checks before a briefing is stored (Phase 5A). Neither asks a person and neither corrects anything.

`check_text`: every number and date printed in a sentence is one the facts it cites print. `reconcile`: what a fact's own
sentence and headline print (figures, their order, periods, direction words, and "highest since") is worked out again from the
database, by code that shares only the list of indicators with the code that wrote it, and must be the same. For a forecast it
checks the figures, the direction and, for a projection, whose publication date each figure stands under; a median of banks and
"the largest change" are not worked out again. Sentences that join facts are fixed wording with their own tests.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from nzstats.research.briefing import inflation
from nzstats.research.briefing.facts import BriefFact
from nzstats.research.briefing.nowcasts import confirmed
from nzstats.research.briefing.words import month_words
from nzstats.research.intelligence.facts import day_words
from nzstats.signals.indicators import BY_KEY


def _day(day: str) -> str:
    """A pattern for the words of a day. "1 November 2026" is also the end of "11 November 2026", which is another day."""
    return rf"(?<!\d){re.escape(day_words(date.fromisoformat(day)))}"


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
        text = re.sub(_day(d) if len(d) == 10 else month_words(d), " ", text)
    for number in sorted({n for f in facts for n in f.shown}, key=len, reverse=True):
        text = re.sub(rf"(?<![\d.,]){re.escape(number)}(?![\d%]|[.,]\d)", " ", text)
    if re.search(r"\d", text):
        codes.append("number_not_in_facts")
    return tuple(codes)


def _shift(period: str, months: int) -> str:
    index = int(period[:4]) * 12 + int(period[5:]) - 1 - months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _quoted(conn: sqlite3.Connection, vintage: int, indicator: str) -> dict[str, Decimal]:
    """Every figure of a stored copy as it is quoted, worked out again from the stored observations."""
    spec = BY_KEY[indicator]
    raw = {r[0]: Decimal(str(r[1])) for r in conn.execute("SELECT period, value FROM observation WHERE vintage_id = ?", (vintage,))
           if r[1] is not None}  # fmt: skip
    step = Decimal("1") if spec.decimals == 0 else Decimal("0.1")
    width, out = 3 if spec.transform == "three_months" else 1, {}
    for period, value in raw.items():
        if spec.transform != "published":
            now, then = [raw.get(_shift(period, k)) for k in range(width)], [raw.get(_shift(period, spec.lag + k)) for k in range(width)]  # fmt: skip
            if None in now or None in then or not sum(then):  # type: ignore[arg-type]
                continue
            value = Decimal(100) * (sum(now) - sum(then)) / sum(then)  # type: ignore[arg-type]
        out[period] = value.quantize(step, rounding=ROUND_HALF_UP) + 0
    return out


def _sign(value: Decimal) -> int:
    return (value > 0) - (value < 0)


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_GROWTH = {"rose": 1, "a rise of": 1, "rising": 1, "fell": -1, "a fall of": -1, "falling": -1, "did not change": 0, "no change": 0}  # fmt: skip


def _numbers(text: str) -> list[str]:
    """The numbers of a sentence in order, without those inside a date."""
    text = re.sub(rf"\b(?:\d{{1,2}} )?(?:{_MONTHS}) \d{{4}}\b", " ", text)
    return re.findall(r"\d[\d,]*(?:\.\d+)?%?", text)


def _periods(text: str) -> list[str]:
    names = _MONTHS.split("|")
    return [
        f"{y}-{names.index(m) + 1:02d}" for m, y in re.findall(rf"\b({_MONTHS}) (\d{{4}})\b", text)
    ]


def _official(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """What the sentence prints, in the order it prints it: figures, periods, direction words, and any claim about history."""
    d = f.signal
    if f.id == "cpi_top_group":
        rows = conn.execute(
            "SELECT o.value, s.name FROM observation o JOIN vintage v ON v.id = o.vintage_id JOIN vintage_series_definition s ON s.vintage_id = v.id"
            " JOIN vintage top ON top.id = ? WHERE v.release_id = top.release_id AND v.bundle_sha256 = top.bundle_sha256"
            " AND s.key LIKE 'cpi.contrib.a.%' AND o.period = ? ORDER BY o.value DESC", (d["vintage_id"], d["period"])).fetchall()  # fmt: skip
        points = Decimal(str(rows[0][0])).quantize(Decimal("0.01")) if rows else None
        return points is not None and points == Decimal(f.figures[0].value) and _numbers(f.text) == [str(points)] \
            and f.text.startswith(f"{rows[0][1].split(',')[0]} added") and _periods(f.text) == [d["period"]]  # fmt: skip
    spec = BY_KEY[d["indicator"]]
    held = _quoted(conn, d["vintage_id"], d["indicator"])
    now, was = held.get(d["period"]), None
    expected, periods = [now], [d["period"]]
    if d["previous_period"] is not None:
        was = held.get(d["previous_period"])
        expected.append(was)
        periods.append(d["previous_period"])
    if d["revised_from"] is not None:
        expected.append(
            _quoted(conn, d["revised_vintage_id"], d["indicator"]).get(d["previous_period"])
        )
    if [
        None if x is None else Decimal(x)
        for x in (d["value"], d["previous"], d["revised_from"])
        if x is not None
    ] != expected:
        return False
    values = [v for v in expected if v is not None]
    if [Decimal(x.value) for x in f.figures] != values:
        return False
    growth, people = spec.move == "value", spec.unit == "people"
    shown = [f"{abs(v):,}" if people else f"{abs(v):.1f}%" for v in values if v or not growth]
    printed = _periods(f.text)
    if (
        _numbers(f.text) != shown
        or _numbers(f.headline) != (shown[:1] if now or not growth else [])
        or printed[:1] != periods[:1]
    ):
        return False
    if growth:
        said = [_GROWTH[m] for m in re.findall("|".join(_GROWTH), f.text)]
        title = (
            1 if re.search(r"\b(?:grew|rose)\b", f.headline) else -1 if "fell" in f.headline else 0
        )
        return said == [_sign(v) for v in values] and title == _sign(values[0])
    if people:
        kinds = ["gain" if v >= 0 else "loss" for v in values]
        return f"was a {kinds[0]} of" in f.text and f"Net migration {kinds[0]} of" in f.headline and (was is None or _people_words(values[0], was) in f.text)  # fmt: skip
    if was is not None:
        way = _sign(values[0] - was)
        words, title = (
            ("unchanged from", "held at"),
            ("up from", "rose to"),
            ("down from", "fell to"),
        )[way]
        if words not in f.text or title not in f.headline or printed[1:2] != periods[1:2]:
            return False
    elif re.search(r"\b(?:rose|fell|held)\b", f.headline):
        return False
    return _history(f, held, printed[1 if was is None else 2 :][:1])


def _people_words(now: Decimal, was: Decimal) -> str:
    if (now >= 0) != (was >= 0):
        return f"after a {'gain' if was >= 0 else 'loss'} of"
    return "unchanged from" if now == was else ("up from" if now > was else "down from") if now >= 0 else ("a larger loss than" if now < was else "a smaller loss than")  # fmt: skip


def _history(f: BriefFact, held: dict[str, Decimal], printed: list[str]) -> bool:
    """The claim that a level is the highest or lowest since a period (`printed`, if one is), or of all the figures held."""
    period = f.signal["period"]
    now, earlier = held[period], sorted(p for p in held if p < period)
    word, since = f.signal["extreme"] or (f.signal["record"], None)
    claims = re.findall(r"\b(highest|lowest)\b", f.text)
    if claims != ([word] if word else []):
        return False
    if word is None:
        return True
    beaten = [p for p in earlier if (held[p] >= now if word == "highest" else held[p] <= now)]
    if since is None:
        return not beaten and earlier[:1] == printed and "in the figures held" in f.text
    return beaten[-1:] == [since] == printed


def _cash_rate(conn: sqlite3.Connection, f: BriefFact) -> bool:
    held = {r[0]: Decimal(r[1]) for r in conn.execute("SELECT announced_on, rate FROM ocr_decision WHERE snapshot_id = ?", (f.signal["snapshot_id"],))}  # fmt: skip
    day = f.dates[0]
    before = (
        f.signal["year_ago"]
        if f.id == "ocr_year"
        else max((d for d in held if d < day), default=None)
    )
    if day not in held or before not in held or Decimal(f.figures[0].value) != held[day]:
        return False
    rate, change = f"{held[day]:.2f}%", held[day] - held[before]
    if f.id == "ocr_year":
        words = ("the same as", "up from", "down from")[_sign(change)]
        return Decimal(f.figures[1].value) == held[before] and _numbers(f.text) == [rate, f"{held[before]:.2f}%"] \
            and words in f.text and words in f.headline  # fmt: skip
    points = str(abs(int(change * 100)))
    verb, title = (("left", "held"), ("raised", "raised"), ("lowered", "lowered"))[_sign(change)]
    return ([x.value for x in f.figures[1:]] == ([points] if change else []) and _numbers(f.text) == ([points, rate] if change else [rate])
            and f"The Reserve Bank {verb} " in f.text and f"Rate {title} " in f.headline
            and re.search(_day(day), f.text) is not None)  # fmt: skip


def _own_dates(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """Each projected figure follows the day its own document was published, and no other day."""
    published = dict(conn.execute(
        f"SELECT v.id, COALESCE(p.published_on, '') FROM research_document_version v JOIN research_publication p ON p.id = v.publication_id"
        f" WHERE v.id IN ({','.join('?' * len(f.versions))})", f.versions).fetchall())  # fmt: skip
    said = sorted((m.start(), d) for d in f.dates if len(d) == 10 for m in re.finditer(_day(d), f.text))  # fmt: skip
    for (_, version, target, _), (point, value) in zip(sorted(f.forecasts, key=lambda k: k[2]), sorted(f.signal["points"]), strict=True):  # fmt: skip
        at = f.text.find(f"{value.lstrip('-')}% for the {month_words(target)}")
        nearest = next((d for start, d in reversed(said) if start < at), None)
        if target != point or at < 0 or nearest != published[version]:
            return False
    return True


def _forecast_words(f: BriefFact, levels: list[Decimal]) -> bool:
    kind = f.signal["kind"]
    if kind == "revision":
        word, title = (("unchanged", "kept"), ("raised", "raised"), ("lowered", "lowered"))[_sign(levels[1] - levels[0]) if levels else 0]  # fmt: skip
    elif kind == "surprise":
        word, title = (("in line with", "matched"), ("points above", "came in above"), ("points below", "came in below"))[_sign(levels[0] - levels[1])]  # fmt: skip
    else:
        return True
    return word in f.text and title in f.headline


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
    if not _forecast_words(f, levels) or any(f"{x.value.lstrip('-')}{'%' if x.unit == 'percent' else ''}" not in _numbers(f.text) for x in f.figures):  # fmt: skip
        return False
    if f.signal["kind"] == "projection" and not _own_dates(conn, f):
        return False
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
    if f.domain == "prices" or f.id.startswith("prospective."):
        return inflation.confirmed(conn, f)
    if f.domain == "nowcasts":
        return confirmed(conn, f)
    if f.domain == "forecasts":
        return _forecast(conn, f)
    return _cash_rate(conn, f) if f.domain == "policy" else _official(conn, f)
