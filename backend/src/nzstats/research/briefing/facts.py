"""Everything a briefing may state, as facts that carry their own numbers, dates and provenance (Phase 5A).

A fact is one sentence (sometimes two) with the figures in it as data, so any text built on it can be checked. Ids are stable:
the same indicator keeps its id from one briefing to the next, which is how two briefings are compared.

`notable` applies the published rule in `docs/phase-5a-economic-briefing.md`: a movement larger than at least 70% of the
indicator's own earlier ones, a level last seen five or more years ago or never in at least five years held, inflation outside the target range, a change of the
cash rate, or a forecast revision or surprise at least as large as the series' usual quarterly move.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from nzstats.clock import AKL, from_utc_iso
from nzstats.ocr.source import SnapshotDecision
from nzstats.ocr.store import current_ocr
from nzstats.research.briefing.inflation import inflation_facts
from nzstats.research.briefing.nowcasts import nowcast_facts
from nzstats.research.briefing.words import first_up, month_words, people
from nzstats.research.intelligence.facts import _NOUN as FORECAST_NOUN
from nzstats.research.intelligence.facts import (
    HEADLINE,
    Fact,
    Figure,
    build_facts,
    day_words,
    printed,
    quarter_words,
)
from nzstats.research.intelligence.measures import SPECS, quarter_at, quarter_index
from nzstats.research.intelligence.panel import ForecastKey
from nzstats.research.intelligence.revisions import material_threshold
from nzstats.research.intelligence.service import Analysis
from nzstats.signals.engine import (
    Contribution,
    Signal,
    signals_at,
    signals_between,
    top_contribution,
)
from nzstats.signals.measure import LARGE

Status = Literal["observed", "revised", "decision", "forecast", "comparison"]
RESERVE_BANK = "rbnz"
TARGET_LOW, TARGET_HIGH = (
    Decimal(1),
    Decimal(3),
)  # the inflation target range, as `scoring.segment` uses it
_LONG_AGO_MONTHS = 60
_KINDS = (
    "surprise",
    "revision",
    "disagreement",
)  # what Phase 4AV calculates and the signals do not
TITLES = {
    "cpi_inflation:annual": "annual inflation", "gdp:quarterly": "quarterly GDP growth",
    "unemployment:quarterly": "unemployment", "ocr:quarterly_average": "the Official Cash Rate",
}  # fmt: skip


@dataclass(frozen=True)
class Source:
    name: str
    title: str
    published_at: str  # UTC timestamp of an official release, or the day a document was published
    path: str | None  # the dashboard page that shows it
    reference: (
        str  # what identifies the figures: a vintage, a cash rate snapshot or document versions
    )


@dataclass(frozen=True)
class BriefFact:
    id: str
    domain: str
    subject: str
    status: Status
    headline: str
    text: str
    figures: tuple[Figure, ...]
    shown: tuple[str, ...]  # every number in `text` and `headline`, exactly as printed
    dates: tuple[str, ...]
    direction: Literal["up", "down"] | None
    relevance: int
    notable: bool
    rank: float  # percentile of the movement (at least 90 when the level itself stands out); 0 when unranked
    institution: str | None  # whose content it is, for permissions; None for Stats NZ
    source: Source
    versions: tuple[int, ...] = ()
    acquisitions: tuple[str, ...] = ()
    signal: Mapping[str, Any] = field(default_factory=dict)
    # Every forecast it rests on, printed or not. Each must still be permitted for the fact to be shown.
    forecasts: tuple[ForecastKey, ...] = ()

    def as_checked_fact(self) -> Fact:
        """The Phase 4AV shape, which its checker reads."""
        return Fact(self.id, "outcome", self.subject, self.id, self.institution, None, self.text, self.figures,
                    self.dates, self.direction, self.versions, self.acquisitions, self.forecasts)  # fmt: skip


_PAGES = {"growth": "/gdp", "inflation": "/inflation", "labour": "/labour-market",
          "consumption": "/electronic-card-transactions", "population": "/migration"}  # fmt: skip


def period_words(s: Signal) -> str:
    if s.spec.step == 3:
        return quarter_words(s.period)
    return month_words(s.period)


def _earlier_words(s: Signal, period: str) -> str:
    return quarter_words(period) if s.spec.step == 3 else month_words(period)


def _pct(value: Decimal) -> str:
    return f"{value:.1f}%"


def _size_words(value: Decimal, rising: str, falling: str, none: str) -> str:
    return none if value == 0 else f"{rising if value > 0 else falling} {_pct(abs(value))}"


def _way(value: Decimal | None) -> Literal["up", "down"] | None:
    return None if not value else "up" if value > 0 else "down"


def _stands_out(s: Signal) -> bool:
    """The level itself is unusual, whatever the size of the last movement."""
    outside = s.indicator == "cpi_annual" and not TARGET_LOW <= s.value <= TARGET_HIGH
    return s.extreme_months >= _LONG_AGO_MONTHS or s.record is not None or outside


def _is_notable(s: Signal) -> bool:
    return s.size.label in ("large", "moderate") or _stands_out(s)


def _growth_sentence(s: Signal) -> tuple[str, str]:
    spec, now = s.spec, s.value
    if spec.transform == "three_months":
        when = f"in the three months to {month_words(s.period)} from the three months before"
        text = f"{first_up(spec.noun)} {_size_words(now, 'rose', 'fell', 'did not change')} {when}"
        if s.previous is not None and s.previous_period:
            text += f". The same comparison a month earlier showed {_size_words(s.previous, 'a rise of', 'a fall of', 'no change')}"  # fmt: skip
        return (
            f"{first_up(spec.noun)} {_size_words(now, 'rose', 'fell', 'was flat')} over three months",
            text + ".",
        )
    text = f"{first_up(spec.noun)} {_size_words(now, 'rose', 'fell', 'did not change')} in {'the ' if spec.step == 3 else ''}{period_words(s)}"  # fmt: skip
    if s.previous is not None and s.previous_period:
        before = f"{'the ' if spec.step == 3 else ''}{_earlier_words(s, s.previous_period)}"
        text += f", after {_size_words(s.previous, 'rising', 'falling', 'no change')} in {before}"
    return f"{first_up(spec.noun)} {_size_words(now, 'grew' if spec.subject == 'gdp' else 'rose', 'fell', 'was flat')}", text + "."  # fmt: skip


def _than_before(now: Decimal, before: Decimal) -> str:
    """How a gain or loss of people compares. "Up" and "down" fit gains only: a loss that grows is a number that falls."""
    if (now >= 0) != (before >= 0):
        return f"after a {'gain' if before >= 0 else 'loss'} of"
    if now == before:
        return "unchanged from"
    if now >= 0:
        return "up from" if now > before else "down from"
    return "a larger loss than" if now < before else "a smaller loss than"


def _level_sentence(s: Signal) -> tuple[str, str]:
    spec = s.spec
    if spec.unit == "people":
        gain = "gain" if s.value >= 0 else "loss"
        text = f"{first_up(spec.noun)} was a {gain} of {people(s.value)} people in the year ended {month_words(s.period)}"
        if s.previous is not None:
            text += f", {_than_before(s.value, s.previous)} {people(s.previous)} a year earlier"
        return f"Net migration {gain} of {people(s.value)} in a year", text + "."
    text = f"{first_up(spec.noun)} was {_pct(s.value)} in the {period_words(s)}"
    if s.previous is not None and s.previous_period:
        word = {"up": "up from", "down": "down from", None: "unchanged from"}[_way(s.change)]
        text += f", {word} {_pct(s.previous)} in the {_earlier_words(s, s.previous_period)}"
    # With nothing before it, a figure did not move and did not hold either.
    moved = (
        "was"
        if s.change is None
        else {"up": "rose to", "down": "fell to", None: "held at"}[_way(s.change)]
    )
    title = spec.noun.removeprefix("the ")
    return f"{first_up(title)} {moved} {_pct(s.value)}", text + "."


def _before_revision(s: Signal, was: Decimal, period: str) -> str:
    """What the earlier period was first said to be. A change says its direction, which a revision can reverse."""
    spec = s.spec
    if spec.unit == "people":
        return f"The earlier figure was a {'gain' if was >= 0 else 'loss'} of {people(was)} before revision."
    where = _earlier_words(s, period)
    if spec.move == "change":
        return f"The {where} figure was {was:.1f}% before revision."
    what = (
        "that comparison"
        if spec.transform == "three_months"
        else f"{'the ' if spec.step == 3 else ''}{where}"
    )
    return (
        f"Before revision, {what} showed {_size_words(was, 'a rise of', 'a fall of', 'no change')}."
    )


def _signal_fact(s: Signal) -> BriefFact:
    spec = s.spec
    headline, text = _growth_sentence(s) if spec.move == "value" else _level_sentence(s)
    values, dates = [s.value], [s.period]
    if s.previous is not None and s.previous_period:
        values.append(s.previous)
        dates.append(s.previous_period)
    if s.extreme is not None and spec.move == "change" and spec.unit == "percent":
        text += f" That is the {s.extreme[0]} since the {_earlier_words(s, s.extreme[1])}."
        dates.append(s.extreme[1])
    elif s.record is not None and spec.move == "change" and spec.unit == "percent":
        text += f" That is the {s.record[0]} in the figures held, which begin in the {_earlier_words(s, s.record[1])}."
        dates.append(s.record[1])
    if s.revised_from is not None and s.previous_period:
        text += f" {_before_revision(s, s.revised_from, s.previous_period)}"
        values.append(s.revised_from)
    unit: Literal["percent", "count"] = "count" if spec.unit == "people" else "percent"
    # A growth rate can be positive and lower than before. Then neither "up" nor "down" fits everything a reader could say.
    way = _way(s.change)
    if spec.move == "value" and _way(s.value) != way:
        way = None
    shown = [people(v) if unit == "count" else _pct(abs(v)) for v in values]
    return BriefFact(
        spec.key, spec.domain, spec.subject, "observed", headline, text,
        tuple(Figure(str(v), unit) for v in values), tuple(dict.fromkeys(shown)), tuple(dates), way,
        spec.relevance, _is_notable(s), max(s.size.percentile or 0.0, LARGE if _stands_out(s) else 0.0), None,
        Source("Stats NZ", s.release_title, s.published_at, _PAGES[spec.domain], f"vintage {s.vintage_id}, series {spec.series}"),
        signal=_signal_data(s),
    )  # fmt: skip


def _text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _signal_data(s: Signal) -> dict[str, Any]:
    """The whole signal as plain data: the evidence behind the sentence, and what a chart needs."""
    spec = s.spec
    return {
        "indicator": s.indicator, "title": spec.title, "note": spec.note, "unit": spec.unit, "decimals": spec.decimals,
        "step": spec.step, "polarity": spec.polarity, "period": s.period, "value": str(s.value), "previous_period": s.previous_period,
        "previous": _text(s.previous), "revised_from": _text(s.revised_from), "change": _text(s.change),
        "relative_change": _text(s.relative_change), "year_ago": _text(s.year_ago), "move": spec.move, "movement": _text(s.move),
        "size": s.size.label, "size_percentile": s.size.percentile, "robust_z": s.size.robust_z, "compared_with": s.size.n,
        "value_percentile": s.percentile, "run": s.run, "extreme": list(s.extreme) if s.extreme else None,
        "record": s.record[0] if s.record else None, "standing": asdict(s.standing) if s.standing else None,
        "revised_vintage_id": s.revised_vintage_id,
        "history": [[p, str(v)] for p, v in s.history], "published_at": s.published_at, "vintage_id": s.vintage_id,
        "captured_late": s.captured_late,
    }  # fmt: skip


def _contribution_fact(c: Contribution) -> BriefFact:
    shown = f"{c.points:.2f}"
    return BriefFact(
        "cpi_top_group", "inflation", "cpi_inflation", "observed", f"{c.group} added most to annual inflation",
        f"{c.group} added {shown} percentage points to annual inflation in the {quarter_words(c.period)}, the most of any of the"
        " CPI's main groups.",
        (Figure(shown, "points"),), (shown,), (c.period,), "up", 2, False, 0.0, None,
        Source("Stats NZ", c.release_title, c.published_at, "/inflation", f"vintage {c.vintage_id}"),
        signal={"vintage_id": c.vintage_id, "period": c.period, "groups": c.groups},
    )  # fmt: skip


def _bp(change: Decimal) -> str:
    return str(abs(int(change * 100)))


def _decision_fact(known: Sequence[SnapshotDecision], snapshot_id: int) -> BriefFact:
    """The last of `known`, which are at least two decisions in order."""
    last, before = known[-1], known[-2]
    change = last.rate - before.rate
    on = day_words(last.announced_on)
    source = Source("Reserve Bank of New Zealand", "Official Cash Rate decisions", last.announced_on.isoformat(), "/ocr",
                    f"cash rate snapshot {snapshot_id}")  # fmt: skip
    verb = "raised" if change > 0 else "lowered"
    if change:
        text = f"The Reserve Bank {verb} the Official Cash Rate by {_bp(change)} basis points to {last.rate:.2f}% on {on}."
        shown, headline = (
            [f"{_bp(change)}", f"{last.rate:.2f}%"],
            f"Official Cash Rate {verb} to {last.rate:.2f}%",
        )
    else:
        text = f"The Reserve Bank left the Official Cash Rate at {last.rate:.2f}% on {on}."
        shown, headline = [f"{last.rate:.2f}%"], f"Official Cash Rate held at {last.rate:.2f}%"
    return BriefFact(
        "ocr_decision", "policy", "ocr", "decision", headline, text,
        (Figure(f"{last.rate:.2f}", "percent"), *((Figure(_bp(change), "count"),) if change else ())), tuple(shown),
        (last.announced_on.isoformat(),), _way(change), 1, bool(change), 100.0 if change else 0.0, RESERVE_BANK, source,
        signal={"snapshot_id": snapshot_id, "rate": f"{last.rate:.2f}", "announced_on": last.announced_on.isoformat(),
                "decisions": [[d.announced_on.isoformat(), f"{d.rate:.2f}"] for d in known[-8:]]},
    )  # fmt: skip


def _rate_facts(conn: sqlite3.Connection, day: date) -> list[BriefFact]:
    """The cash rate and the last decision, from decisions announced by `day`. The Reserve Bank's content."""
    held = current_ocr(conn)
    known = [d for d in held.decisions if d.announced_on <= day] if held else []
    if held is None or len(known) < 2:
        return []
    last = known[-1]
    out = [_decision_fact(known, held.snapshot_id)]
    leap_day = (day.month, day.day) == (2, 29)
    year_ago = date(day.year - 1, day.month, 28 if leap_day else day.day)
    then = next((d for d in reversed(known) if d.announced_on <= year_ago), None)
    if then is not None and then is not last:
        moved = last.rate - then.rate
        words = "the same as" if not moved else "up from" if moved > 0 else "down from"
        out.append(BriefFact(
            "ocr_year", "policy", "ocr", "observed", f"Cash rate {words} a year earlier",
            f"At {last.rate:.2f}%, the rate is {words} {then.rate:.2f}% a year earlier.",
            (Figure(f"{last.rate:.2f}", "percent"), Figure(f"{then.rate:.2f}", "percent")), (f"{last.rate:.2f}%", f"{then.rate:.2f}%"),
            (last.announced_on.isoformat(),), _way(moved), 2, False, 0.0, RESERVE_BANK, out[0].source,
            signal={"snapshot_id": held.snapshot_id, "year_ago": then.announced_on.isoformat()},
        ))  # fmt: skip
    return out


def _document_source(name: str, a: Analysis, versions: tuple[int, ...]) -> Source:
    days = sorted({r.published_on for r in a.panel.rows if r.version_id in versions})
    return Source(name, "Published forecasts", days[-1].isoformat() if days else "", "/forecasts",
                  "document versions " + ", ".join(map(str, versions)))  # fmt: skip


def _printed(f: Fact) -> tuple[str, ...]:
    return tuple(dict.fromkeys(f"{x.value.lstrip('-')}%" if x.unit == "percent" else x.value for x in f.figures))  # fmt: skip


def _forecast_facts(a: Analysis) -> list[BriefFact]:
    """The Phase 4AV facts about forecasts, word for word, with whether each is large for its series."""
    out = []
    for f in build_facts(a):
        if f.kind not in _KINDS or f.institution is None:
            continue
        threshold = material_threshold(f.measure, a.outcomes.history(f.measure))
        size = Decimal(0)
        if f.kind == "revision" and len(f.figures) == 2:
            size = abs(Decimal(f.figures[1].value) - Decimal(f.figures[0].value))
        elif f.kind == "surprise":
            size = next((Decimal(x.value) for x in f.figures if x.unit == "points"), Decimal(0))
        name = f.institution_name or "Banks"
        what = TITLES[f.measure]
        first = "first " if f.kind == "surprise" and "It has since been revised" in f.text else ""
        headline = {
            "surprise": f"{first_up(what)} {first}{'came in above' if f.direction == 'up' else 'came in below' if f.direction else 'matched'} the forecast of {name}",
            "revision": f"{name} {'raised' if f.direction == 'up' else 'lowered' if f.direction else 'kept'} its forecast of {what}",
            "disagreement": f"Banks differ on {what}",
        }[f.kind]  # fmt: skip
        out.append(BriefFact(
            f"{f.kind}.{f.measure}.{f.institution}", "forecasts", f.indicator, "comparison" if f.kind == "surprise" else "forecast",
            headline, f.text, f.figures, _printed(f), f.dates, f.direction, 2,
            threshold is not None and size >= threshold.value, 0.0, f.institution, _document_source(name, a, f.versions),
            f.versions, f.acquisitions, {"kind": f.kind, "measure": f.measure, "size": str(size), "usual": str(threshold.value) if threshold else None},
            f.forecasts,
        ))  # fmt: skip
    return out


def _projection_facts(a: Analysis) -> list[BriefFact]:
    """What each institution now expects: the next quarter without a result, and the one a year after it."""
    out = []
    held: dict[tuple[str, str], dict[str, Any]] = {}
    for r in a.panel.rows:
        if r.current and r.in_history and r.measure in HEADLINE and a.outcomes.latest(r.measure, r.target) is None:  # fmt: skip
            held.setdefault((r.measure, r.institution), {})[r.target] = r
    for (measure, key), rows in sorted(held.items(), key=lambda i: (HEADLINE.index(i[0][0]), i[0][1])):  # fmt: skip
        near = min(rows)
        later = quarter_at(quarter_index(near) + 4)
        chosen = [rows[q] for q in (near, later) if q in rows]
        places, name = SPECS[measure].decimals, chosen[0].institution_name
        values = [printed(r.value, places) for r in chosen]
        said = [
            f"{v}% for the {quarter_words(r.target)}" for v, r in zip(values, chosen, strict=True)
        ]
        # The newest forecast for each quarter can come from another publication, which keeps its own date.
        days = list(dict.fromkeys(r.published_on for r in chosen))
        text = f"Forecasts {name} published on {day_words(days[0])} put {FORECAST_NOUN[measure]} at " + (
            " and ".join(said) if len(days) == 1 else f"{said[0]}, and those it published on {day_words(days[1])} put it at {said[1]}")  # fmt: skip
        versions = tuple(sorted({r.version_id for r in chosen}))
        way = _way(chosen[-1].value - chosen[0].value) if len(days) == 1 else None
        out.append(BriefFact(
            f"projection.{measure}.{key}", "forecasts", SPECS[measure].indicator, "forecast", f"{name}: {TITLES[measure]}",
            f"{text}.", tuple(Figure(v, "percent") for v in values), tuple(dict.fromkeys(f"{v.lstrip('-')}%" for v in values)),
            (*(r.target for r in chosen), *(d.isoformat() for d in days)), way, 2, False, 0.0, key, _document_source(name, a, versions),
            versions, tuple(sorted({a.acquisitions[v] for v in versions})),
            {"kind": "projection", "measure": measure, "points": [[r.target, v] for r, v in zip(chosen, values, strict=True)]},
            tuple(sorted(r.key for r in chosen)),
        ))  # fmt: skip
    return out


def collect_facts(conn: sqlite3.Connection, as_of: datetime, analysis: Analysis | None) -> tuple[BriefFact, ...]:  # fmt: skip
    """Every fact available at `as_of`, in a fixed order. `analysis` None: forecasts cannot be read, so none is stated."""
    signals = signals_at(conn, as_of)
    out = [_signal_fact(s) for s in signals]
    cpi = next((s for s in signals if s.indicator == "cpi_annual"), None)
    top = top_contribution(conn, cpi) if cpi else None
    if top is not None:
        out.append(_contribution_fact(top))
    out += _rate_facts(conn, as_of.astimezone(AKL).date())
    if analysis is not None:
        out += _forecast_facts(analysis) + _projection_facts(analysis)
    return tuple(out + inflation_facts(conn, as_of) + nowcast_facts(conn, as_of))


def developments(conn: sqlite3.Connection, start: datetime, end: datetime) -> tuple[BriefFact, ...]:
    """What every release and cash rate decision after `start` and by `end` said on its day, newest first."""
    out = [_signal_fact(s) for s in signals_between(conn, start, end)]
    held = current_ocr(conn)
    if held:
        first, last = start.astimezone(AKL).date(), end.astimezone(AKL).date()
        out += [_decision_fact(held.decisions[: i + 1], held.snapshot_id) for i, d in enumerate(held.decisions)
                if i and first < d.announced_on <= last]  # fmt: skip
    return tuple(sorted(out, key=published_day, reverse=True))


def published_day(f: BriefFact) -> date:
    stamp = f.source.published_at
    return from_utc_iso(stamp).astimezone(AKL).date() if "T" in stamp else date.fromisoformat(stamp)
