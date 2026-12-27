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
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Literal

from nzstats.research.intelligence.measures import SPECS, quarter_at, quarter_index

if TYPE_CHECKING:
    from nzstats.research.intelligence.panel import ForecastKey, PanelRow
    from nzstats.research.intelligence.service import Analysis

Kind = Literal[
    "outcome", "official_revision", "surprise", "revision", "disagreement", "uncertainty"
]
Way = Literal["up", "down"]
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December")  # fmt: skip
BANKS = "banks"  # a joint fact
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
    value: (
        str  # a level keeps its sign; a size in points has none, because the direction carries it
    )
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
    # Every research document a figure in it was read from, and how those were obtained: each needs the source's permission.
    versions: tuple[int, ...]
    acquisitions: tuple[str, ...] = ()
    # Every forecast the sentence rests on, printed or not. `dates` holds only what the sentence prints.
    forecasts: tuple[ForecastKey, ...] = ()


def facts_sha256(facts: Iterable[Fact]) -> str:
    body = [[f.id, f.kind, f.measure, f.institution, f.text, list(f.versions)] for f in facts]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def day_words(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def quarter_words(quarter: str) -> str:
    return f"{_MONTHS[int(quarter[5:]) - 1]} {quarter[:4]} quarter"


def printed(value: Decimal | float, places: int) -> str:
    """The one way a forecast is rounded for print: a half goes up, as `check` reads it back, and never "-0.0"."""
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP) + 0)


def _size(value: Decimal | float, measure: str) -> str:
    places = SPECS[measure].decimals
    return printed(abs(value), places)


def _rate(value: Decimal | float, measure: str, places: int = 0) -> str:
    return f"{printed(value, max(places, SPECS[measure].decimals))}%"


def _way(change: Decimal | float) -> Way | None:
    return "up" if change > 0 else "down" if change < 0 else None


def _signed(value: Decimal, measure: str, places: int = 0) -> tuple[Figure, ...]:
    return (Figure(_rate(value, measure, places).removesuffix("%"), "percent"),)


def _places(*values: Decimal) -> int:
    """Decimals needed to print the values exactly."""
    return max(-int(v.normalize().as_tuple().exponent) for v in values)


def _name(row: PanelRow) -> str:
    """The institution inside a sentence. A central bank or ministry takes an article; a bank does not."""
    return (
        row.institution_name
        if row.kind == "bank"
        else "the " + row.institution_name.removeprefix("The ")
    )


def _first_up(text: str) -> str:
    return text[0].upper() + text[1:]


def build_facts(a: Analysis) -> tuple[Fact, ...]:
    """The facts worth a sentence, in reading order. Ids are stable for the same content."""
    out: list[Fact] = []

    def add(kind: Kind, measure: str, text: str, figures: tuple[Figure, ...], dates: tuple[str, ...],
            direction: Way | None, *rows: PanelRow) -> None:  # fmt: skip
        """`rows`: every forecast the sentence rests on; none for official figures alone.

        Several institutions together are "banks", which no registry entry can permit a model to read: each would have to."""
        versions = tuple(sorted({r.version_id for r in rows}))
        acquisitions = tuple(sorted({a.acquisitions[v] for v in versions}))
        who = {r.institution: r.institution_name for r in rows}
        key, name = next(iter(who.items()), (None, None)) if len(who) < 2 else (BANKS, "Banks")
        out.append(Fact(
            f"{kind}-{len(out) + 1}", kind, SPECS[measure].indicator, measure, key, name, text, figures, dates, direction, versions, acquisitions,
            tuple(sorted({r.key for r in rows})),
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
            now = a.outcomes.latest(m, s.target)
            if now is None:
                continue  # the figure was taken back, so there is no result to compare
            noun, day = _first_up(_NOUN[m]), s.forecast.published_on
            # The median of an even number of banks can fall between two printed figures.
            places = max(SPECS[m].decimals, _places(s.forecast.value))
            actual, forecast, size = _rate(s.actual.value, m), printed(s.forecast.value, places), printed(abs(s.surprise), places)  # fmt: skip
            figures = (*_signed(s.actual.value, m), Figure(forecast, "percent"))
            came, since = f"{noun} was {actual} in the {quarter_words(s.target)}", ""
            if _rate(now.value, m) != actual:
                # A forecast is judged by the first figure, which is no longer the figure.
                first = "first published at" if s.actual.basis == "first_release" else "first held here at"  # fmt: skip
                came = f"{noun} was {first} {actual} for the {quarter_words(s.target)}"
                since = f" It has since been revised to {_rate(now.value, m)}."
                figures = (*figures, *_signed(now.value, m))
            if s.contributors > 1:
                source = f"the median of {forecast}% forecast by {s.contributors} banks"
                figures, dates = (*figures, Figure(str(s.contributors), "count")), (s.target,)
            else:
                source = f"the forecast of {forecast}% that {_name(s.forecast)} published on {day_words(day)}"
                dates = (s.target, day.isoformat())
            if s.direction == "in_line":
                add(
                    "surprise",
                    m,
                    f"{came}, in line with {source}.{since}",
                    figures,
                    dates,
                    None,
                    *s.sources,
                )
                continue
            add("surprise", m, f"{came}, {size} points {s.direction} {source}.{since}", (*figures, Figure(size, "points")), dates,
                _way(s.surprise), *s.sources)  # fmt: skip

    for t in a.revisions:
        if t.measure not in HEADLINE or t.summary is None or len(t.vintages) < 2:
            continue
        old, new = t.vintages[-2:]
        compared = [c for c in t.changes if (c.from_day, c.to_day) == (old, new)]
        if not compared:
            continue  # the two publications share no quarter, so nothing can be said about them
        latest = [c for c in compared if c.change]
        noun, dates = _NOUN[t.measure], (old.isoformat(), new.isoformat())
        rows = {(r.published_on, r.target): r for r in a.panel.rows if (r.institution, r.measure) == (t.institution, t.measure)}  # fmt: skip
        if not latest:
            # Only the quarters both publications cover were compared, so only they support the sentence.
            both = [rows[(day, c.target)] for c in compared for day in (old, new)]
            add("revision", t.measure, f"{_first_up(_name(both[0]))} left its forecasts of {noun} unchanged between"
                f" {day_words(old)} and {day_words(new)}.", (), dates, None, *both)  # fmt: skip
            continue
        c = max(latest, key=lambda c: (abs(c.change), c.target))
        verb = "raised" if c.change > 0 else "lowered"
        # A change of 0.04 is not printed as "from 2.2% to 2.2%", nor as "from 2.3% to 2.2%".
        places = SPECS[t.measure].decimals
        while places < _places(c.old, c.new) and abs(c.change) < Decimal(1).scaleb(-places):
            places += 1
        largest = (
            ""
            if sum(abs(x.change) == abs(c.change) for x in latest) > 1
            else ", the largest change to that forecast"
        )
        add("revision", t.measure, f"{_first_up(_name(rows[(new, c.target)]))} {verb} its forecast of {noun} for the {quarter_words(c.target)}"
            f" from {_rate(c.old, t.measure, places)} to {_rate(c.new, t.measure, places)} between {day_words(old)} and"
            f" {day_words(new)}{largest}.", _signed(c.old, t.measure, places) + _signed(c.new, t.measure, places),
            (c.target, *dates), _way(c.change), rows[(old, c.target)], rows[(new, c.target)])  # fmt: skip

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
        # Two banks that differ are never printed alike.
        places = max(SPECS[c.measure].decimals, _places(c.low, c.high))
        middle = printed(c.median, max(2, places))
        text = (f"{c.n} banks' forecasts of {_NOUN[c.measure]} for the {quarter_words(c.target)} run from"
                f" {_rate(c.low, c.measure, places)} to {_rate(c.high, c.measure, places)}, with a median of {middle}%.")  # fmt: skip
        figures = (*_signed(c.low, c.measure, places), *_signed(c.high, c.measure, places), Figure(middle, "percent"),
                   Figure(str(c.n), "count"))  # fmt: skip
        add("disagreement", c.measure, text, figures, (c.target,), None, *c.contributors)

    for m in HEADLINE:
        record = next(
            (r for r in a.records.get(m, ()) if (r.rule, r.steps) == ("no_change", 1)), None
        )
        if record is None or m == "ocr:quarterly_average":
            continue
        miss = f"{record.summary.median_ae:.1f}"
        add("uncertainty", m, f"In half of the {record.n} quarters to the {quarter_words(record.last_target)}, assuming no"
            f" change from the last published figure would have missed {_NOUN[m]} by {miss} points or more.",
            (Figure(miss, "points"), Figure(str(record.n), "count")), (record.last_target,), None)  # fmt: skip
    return tuple(out)
