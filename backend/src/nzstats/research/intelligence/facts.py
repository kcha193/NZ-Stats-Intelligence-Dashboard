"""Calculated facts in fixed sentences (Phase 4AV): what the page states, and the only thing a model may read.

Every number in a fact is computed in Python from the stored vintages. A fact carries its own numbers, dates, direction and
sources as data, so a sentence built on it can be checked without understanding it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from nzstats.research.intelligence.measures import SPECS, quarter_at, quarter_index

if TYPE_CHECKING:
    from nzstats.research.intelligence.service import Analysis

Kind = Literal[
    "outcome", "official_revision", "surprise", "revision", "disagreement", "uncertainty", "gap"
]
Way = Literal["up", "down"]
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December")  # fmt: skip
# The measures described in words, most watched first. The others are on the page as tables.
HEADLINE = ("cpi_inflation:annual", "gdp:quarterly", "unemployment:quarterly", "ocr:quarterly_average")  # fmt: skip
_NOUN = {
    "cpi_inflation:annual": "annual CPI inflation",
    "gdp:quarterly": "quarterly GDP growth",
    "gdp:annual": "GDP growth on a year earlier",
    "gdp:annual_average_sa": "annual average GDP growth",
    "unemployment:quarterly": "the unemployment rate",
    "ocr:quarterly_average": "the average Official Cash Rate",
}


@dataclass(frozen=True)
class Figure:
    value: str  # without a sign: the direction carries it
    unit: Literal["percent", "points", "count"]


@dataclass(frozen=True)
class Fact:
    id: str
    kind: Kind
    indicator: str
    measure: str
    institution: str | None  # whose forecast it describes; None for official figures alone
    institution_name: str | None
    text: str
    figures: tuple[Figure, ...]
    dates: tuple[str, ...]  # YYYY-MM for a quarter, YYYY-MM-DD for a day
    direction: Way | None
    versions: tuple[int, ...]  # research documents behind it
    acquisition: str | None = (
        None  # how those documents were obtained, for the source's model permission
    )


def facts_sha256(facts: Iterable[Fact]) -> str:
    body = [[f.id, f.kind, f.measure, f.institution, f.text] for f in facts]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def day_words(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def quarter_words(quarter: str) -> str:
    return f"{_MONTHS[int(quarter[5:]) - 1]} {quarter[:4]} quarter"


def _size(value: Decimal | float, measure: str) -> str:
    places = SPECS[measure].decimals
    return f"{abs(value):.{places}f}"


def _rate(value: Decimal | float, measure: str) -> str:
    return f"{value:.{SPECS[measure].decimals}f}%"


def _way(change: Decimal | float) -> Way | None:
    return "up" if change > 0 else "down" if change < 0 else None


def _signed(value: Decimal, measure: str) -> tuple[Figure, ...]:
    return (Figure(_size(value, measure), "percent"),)


def _first_up(text: str) -> str:
    return text[0].upper() + text[1:]


def build_facts(a: Analysis) -> tuple[Fact, ...]:
    """The facts worth a sentence, in reading order. Ids are stable for the same content."""
    out: list[Fact] = []

    def add(kind: Kind, measure: str, text: str, figures: tuple[Figure, ...], dates: tuple[str, ...],
            direction: Way | None, row=None) -> None:  # fmt: skip
        out.append(Fact(
            f"{kind}-{len(out) + 1}", kind, SPECS[measure].indicator, measure, row.institution if row else None,
            row.institution_name if row else None, text, figures, dates, direction,
            (row.version_id,) if row else (), a.acquisitions.get(row.version_id) if row else None,
        ))  # fmt: skip

    for m in HEADLINE:
        history = a.outcomes.history(m)
        if len(history) < 2:
            continue
        q = max(history)
        before = quarter_at(quarter_index(q) - 1)
        if before not in history:
            continue
        now, then, noun = history[q], history[before], _NOUN[m]
        way = _way(now - then)
        words = {"up": "up from", "down": "down from", None: "unchanged from"}[way]
        add("outcome", m, f"{_first_up(noun)} was {_rate(now, m)} in the {quarter_words(q)}, {words} {_rate(then, m)}"
            f" in the {quarter_words(before)}.", _signed(now, m) + _signed(then, m), (q, before), way)  # fmt: skip
        for quarter in (before, q):
            change = a.outcomes.revised(m, quarter)
            first, latest = a.outcomes.first(m, quarter), a.outcomes.latest(m, quarter)
            if change and first and latest:
                held = "first published at" if first.basis == "first_release" else "stated at"
                add("official_revision", m, f"{SPECS[m].source} has revised {noun} for the {quarter_words(quarter)} to"
                    f" {_rate(latest.value, m)}; it was {held} {_rate(first.value, m)} in the release of"
                    f" {day_words(first.released_on)}.", _signed(latest.value, m) + _signed(first.value, m),
                    (quarter, first.released_on.isoformat()), _way(change))  # fmt: skip

    for m in HEADLINE:
        latest_target = max((s.target for s in a.surprises if s.measure == m), default=None)
        for s in a.surprises:
            if s.measure != m or s.target != latest_target:
                continue
            noun, who, day = _NOUN[m], s.institution_name, day_words(s.forecast.published_on)
            actual, forecast = _rate(s.actual.value, m), _rate(s.forecast.value, m)
            dates = (s.target, s.forecast.published_on.isoformat())
            figures = _signed(s.actual.value, m) + _signed(s.forecast.value, m)
            if s.direction == "in_line":
                text = f"{_first_up(noun)} was {actual} in the {quarter_words(s.target)}, as {who} forecast on {day}."  # fmt: skip
                add("surprise", m, text, figures, dates, None, s.forecast)
                continue
            text = (f"{_first_up(noun)} was {actual} in the {quarter_words(s.target)}, {_size(s.surprise, m)} points"
                    f" {s.direction} the forecast of {forecast} that {who} published on {day}.")  # fmt: skip
            add("surprise", m, text, (*figures, Figure(_size(s.surprise, m), "points")), dates, _way(s.surprise), s.forecast)  # fmt: skip

    for t in a.revisions:
        if t.measure not in HEADLINE or t.summary is None or len(t.vintages) < 2:
            continue
        old, new = t.vintages[-2:]
        latest = [c for c in t.changes if (c.from_day, c.to_day) == (old, new) and c.change]
        noun, dates = _NOUN[t.measure], (old.isoformat(), new.isoformat())
        rows = {(r.published_on, r.target): r for r in a.panel.rows if (r.institution, r.measure) == (t.institution, t.measure)}  # fmt: skip
        if not latest:
            any_row = next(r for (day, _), r in rows.items() if day == new)
            add("revision", t.measure, f"{t.institution_name} left its forecasts of {noun} unchanged between"
                f" {day_words(old)} and {day_words(new)}.", (), dates, None, any_row)  # fmt: skip
            continue
        c = max(latest, key=lambda c: (abs(c.change), c.target))
        verb = "raised" if c.change > 0 else "lowered"
        add("revision", t.measure, f"{t.institution_name} {verb} its forecast of {noun} for the {quarter_words(c.target)}"
            f" from {_rate(c.old, t.measure)} to {_rate(c.new, t.measure)} between {day_words(old)} and {day_words(new)},"
            " its largest change to that forecast.", _signed(c.old, t.measure) + _signed(c.new, t.measure),
            (c.target, *dates), _way(c.change), rows[(new, c.target)])  # fmt: skip

    for c in a.consensus:
        if (
            c.measure not in HEADLINE
            or c.state != "consensus"
            or c.low == c.high
            or c.low is None
            or c.high is None
        ):
            continue
        if c.target != min(
            x.target for x in a.consensus if x.measure == c.measure and x.state == "consensus"
        ):
            continue
        for r in c.contributors[:1]:  # one row carries the sources of a joint fact
            text = (f"{c.n} banks' forecasts of {_NOUN[c.measure]} for the {quarter_words(c.target)} run from"
                    f" {_rate(c.low, c.measure)} to {_rate(c.high, c.measure)}, with a median of {c.median:.2f}%.")  # fmt: skip
            figures = (*_signed(c.low, c.measure), *_signed(c.high, c.measure), Figure(f"{c.median:.2f}", "percent"),
                       Figure(str(c.n), "count"))  # fmt: skip
            out.append(Fact(f"disagreement-{len(out) + 1}", "disagreement", SPECS[c.measure].indicator, c.measure,
                            "banks", "banks", text, figures, (c.target,), None,
                            tuple(sorted({x.version_id for x in c.contributors})), a.acquisitions.get(r.version_id)))  # fmt: skip

    for m in HEADLINE:
        record = next(
            (r for r in a.records.get(m, ()) if (r.rule, r.steps) == ("no_change", 1)), None
        )
        if record is None or m == "ocr:quarterly_average":
            continue
        miss = f"{record.summary.mae:.1f}"
        add("uncertainty", m, f"Assuming no change from the last published figure would have missed {_NOUN[m]} by"
            f" {miss} points on average over the {record.n} quarters to the {quarter_words(record.last_target)}.",
            (Figure(miss, "points"), Figure(str(record.n), "count")), (record.last_target,), None)  # fmt: skip
    return tuple(out)
