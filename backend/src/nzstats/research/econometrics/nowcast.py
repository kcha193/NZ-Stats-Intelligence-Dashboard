"""Nowcasts for every quarter without a result (Phase 5B), from what is held now, and how each came about.

The origin of a live nowcast is read from the figures held, not from the calendar, so a late release cannot make a model look
better informed than it is. Where the gap to the last result is longer than any gap in the backtest, no accuracy is known: the
benchmark is shown, without an interval.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np

from nzstats.clock import AKL, from_utc_iso
from nzstats.research.econometrics import design
from nzstats.research.econometrics.data import Copy, Dataset, Info
from nzstats.research.econometrics.ensemble import combine
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.evaluate import Cell, Key, Status, headline
from nzstats.research.econometrics.features import AlreadyKnown, Frame, series_of, target_values
from nzstats.research.econometrics.models import BENCHMARKS, ENSEMBLES, MEMBERS, MODELS, forecast
from nzstats.stats.periods import add_months

log = logging.getLogger(__name__)
_ORIGINS: tuple[design.Horizon, ...] = ("h0", "h1", "h2", "h3", "h4")


@dataclass(frozen=True)
class Nowcast:
    target: design.Target
    quarter: str
    horizon: design.Horizon
    model: str
    status: Status
    headline: bool
    value: float
    half_width: float | None
    annual: float | None
    detail: Mapping[str, object]


def _today(now: datetime) -> date:
    return now.astimezone(AKL).date()


def _quarter_of(day: date) -> str:
    return f"{day.year}-{(day.month - 1) // 3 * 3 + 3:02d}"


def _newest(data: Dataset, day: date) -> Info:
    return Info(day, {k: data.newest(k) for k in data.copies})


def _horizon(data: Dataset, target: design.Target, quarter: str) -> design.Horizon:
    """The origin whose information comes nearest to what is held, never more than it.

    Cards can be ahead of the target: for about a week each quarter two months of them are out and the GDP of the quarter before
    is not. The tests with two months of cards knew that result, so the nowcast is judged by those with one."""
    if target == "gdp" and quarter in data.newest(design.UNEMPLOYMENT) and quarter in data.newest(design.CARDS):  # fmt: skip
        n = 4
    else:
        n = sum(add_months(quarter, -k) in data.newest(design.CARDS) for k in range(3))
    while n and not _as_tested(data, target, quarter, _ORIGINS[n]):
        n -= 1
    # GDP is an input of the unemployment models, and late in the same week. Missing for longer, it costs those models only.
    if target == "unemployment":
        held = max(data.newest(design.GDP), default="")
        n = next((k for k in range(n, -1, -1) if held >= _tested_to(design.GDP, quarter, design.origin_day(target, quarter, _ORIGINS[k]))), n)  # fmt: skip
    return _ORIGINS[n]


def _tested_to(key: str, quarter: str, day: date) -> str:
    """The last period of a series that the tests of `quarter` knew on that day, none after the quarter itself."""
    step = 1 if key in design.CARD_SERIES or key == design.MIGRATION else 3
    period = quarter
    while design.available_on(key, period) > day:
        period = add_months(period, -step)
    return period


def _as_tested(data: Dataset, target: design.Target, quarter: str, horizon: design.Horizon) -> bool:  # fmt: skip
    """Whether the last result the tests at this origin knew is held."""
    return _result_held(data, target) >= _tested_to(design.TARGETS[target], quarter, design.origin_day(target, quarter, horizon))  # fmt: skip


def _result_held(data: Dataset, target: design.Target) -> str:
    return max(target_values(target, data.newest(design.TARGETS[target])))


def _ends(data: Dataset, target: design.Target, quarter: str, horizon: design.Horizon, model: str) -> list[tuple[str, str]]:  # fmt: skip
    """(last period held, last period in the tests) of the target and of every series the model reads.

    An average reads what its members read."""
    day, parts = design.origin_day(target, quarter, horizon), MEMBERS[target] if model in ENSEMBLES else (model,)  # fmt: skip
    keys = {k for m in parts for c in MODELS[target][m].columns for k in series_of(target, c)}
    own = (_result_held(data, target), _tested_to(design.TARGETS[target], quarter, day))
    return [own, *((max(data.newest(k), default=""), _tested_to(k, quarter, day)) for k in sorted(keys))]  # fmt: skip


def up_to_date(data: Dataset, target: design.Target, quarter: str, horizon: design.Horizon, model: str) -> bool:  # fmt: skip
    """Nothing the model reads is older than in the tests at this origin: their errors may be quoted for it."""
    return all(held >= tested for held, tested in _ends(data, target, quarter, horizon, model))


def as_tested(data: Dataset, target: design.Target, quarter: str, horizon: design.Horizon, model: str) -> bool:  # fmt: skip
    """Nothing it reads is older or newer: only then is its own error evidence about this origin."""
    return all(min(held, quarter) == tested for held, tested in _ends(data, target, quarter, horizon, model))  # fmt: skip


def live_quarters(data: Dataset, target: design.Target, now: datetime) -> list[tuple[str, design.Horizon]]:  # fmt: skip
    """Every quarter that has begun and has no result yet, oldest first.

    A price index published after a missing one gives no change, but it is a result all the same."""
    published = data.newest(design.TARGETS[target])
    known = target_values(target, published)
    if not known:
        return []
    quarters = design.quarter_range(add_months(max(known), 3), _quarter_of(_today(now)))
    return [(q, _horizon(data, target, q)) for q in quarters if q not in published]


def _all_values(info: Info, target: design.Target, quarter: str, cell: Cell) -> tuple[dict[str, float], dict[str, dict]]:  # fmt: skip
    """Every model of the cell that can be computed, and its arithmetic."""
    try:
        frame = Frame(info, target, quarter)
    except (NotEnoughData, AlreadyKnown) as exc:
        log.warning("no nowcast of %s for %s: %s", target, quarter, exc)
        return {}, {}
    about = {"steps": frame.steps, "first": frame.quarters[0], "last": frame.last}
    values: dict[str, float] = {}
    detail: dict[str, dict] = {}
    for model in MODELS[target]:
        if model not in cell.models:
            continue
        try:
            f = forecast(model, frame)
        except (NotEnoughData, np.linalg.LinAlgError) as exc:
            log.warning("%s has no nowcast of %s for %s: %s", model, target, quarter, exc)
            continue
        if np.isfinite(f.value):
            values[model] = f.value
            detail[model] = {"base": f.base, "contributions": dict(f.contributions), **f.detail, **about}  # fmt: skip
    members = {m: values[m] for m in MEMBERS[target] if m in values}
    if len(members) == len(MEMBERS[target]):
        known = target_values(
            target, info.values(design.TARGETS[target])
        )  # an error counts from the day its result was out
        past = {m: [e for q, e in cell.errors.get(m, {}).items() if q in known] for m in members}
        for kind in ENSEMBLES:
            if kind in cell.models:
                values[kind], weights = combine(kind, members, past)
                detail[kind] = {"base": values[kind], "contributions": {}, "weights": weights, **about}  # fmt: skip
    return values, detail


def _path(data: Dataset, target: design.Target, quarter: str, cell: Cell, now: datetime) -> list[dict]:  # fmt: skip
    """The same models at the start of the quarter and after each release since, from the copies that were out on each day.

    A correction keeps the date of its release, so it is a step on the day it was stored here. The cash rate has no release of
    figures: a quarter's average counts from the day the quarter ends."""
    start, today = design.origin_day(target, quarter, "h0"), _today(now)
    slug_of = {k: slug for slug, keys in design.SLUGS.items() for k in keys}
    released: dict[date, set[str]] = {}
    corrected: dict[date, set[str]] = {}
    for key, copies in data.copies.items():
        if key not in slug_of:
            continue
        before: dict[str, Copy] = {}  # by release time: a correction may have another name
        for c in sorted(copies, key=lambda c: (c.published_at, c.captured_at)):
            first = before.get(c.published_at)
            before[c.published_at] = c
            stamp, steps = (c.published_at, released) if first is None else (c.captured_at, corrected)  # fmt: skip
            day = from_utc_iso(stamp).astimezone(AKL).date()
            if start < day <= today and (first is None or first.points != c.points):
                steps.setdefault(day, set()).add(slug_of[key])
    for q in data.newest(design.CASH_RATE):
        if start < (day := design.available_on(design.CASH_RATE, q)) <= today:
            released.setdefault(day, set()).add("official-cash-rate")
    out = []
    for day in [start, *sorted({*released, *corrected})]:
        held = data.held(day)
        values, _ = _all_values(held.info, target, quarter, cell)
        if values:
            out.append({"day": day.isoformat(), "releases": sorted(released.get(day, ())), "corrected": sorted(corrected.get(day, ())), "real_time": held.authentic, "values": values})  # fmt: skip
    return out


def paths(data: Dataset, now: datetime, cells: Mapping[Key, Cell] | None = None) -> list[dict]:
    """For each open quarter: the day, the releases of that day, and each model's figure after them."""
    out = []
    for target in design.TARGETS:
        for quarter, horizon in live_quarters(data, target, now):
            cell = (cells or {}).get((target, horizon)) or _any_cell(target)
            out.append({"target": target, "quarter": quarter, "events": _path(data, target, quarter, cell, now)})  # fmt: skip
    return out


def _any_cell(target: design.Target) -> Cell:
    """A cell with every single model and no history, for a path without weights."""
    return Cell("", "", dict.fromkeys(MODELS[target]), {}, {}, ("", ""), None, 0, {}, {})  # type: ignore[arg-type]


def _annual(index: Mapping[str, float], quarter: str, changes: Mapping[str, float]) -> float | None:
    """The index published before the quarter, extended by the forecast quarters, against four quarters earlier."""
    q = max(p for p in index if p < quarter)
    level = index[q]
    if level <= 0:
        return None
    while q < quarter:
        q = add_months(q, 3)
        if q not in changes:
            return None
        level *= 1 + changes[q] / 100
    before = index.get(add_months(quarter, -12))
    return 100 * (level / before - 1) if before else None


def nowcasts(data: Dataset, cells: Mapping[Key, Cell], now: datetime) -> list[Nowcast]:
    info, out = _newest(data, _today(now)), []
    for target in design.TARGETS:
        chain: dict[str, dict[str, float]] = {}
        for quarter, horizon in live_quarters(data, target, now):
            cell = cells.get((target, horizon))
            if cell is None:
                continue
            values, detail = _all_values(info, target, quarter, cell)
            if not values:
                continue
            usual = _as_tested(data, target, quarter, horizon)
            fresh = {m: up_to_date(data, target, quarter, horizon, m) for m in values}
            usable = {m: cell.models[m] for m in values if fresh[m]}  # fmt: skip
            shown = headline(usable, cell.reference) if usual else cell.reference
            if shown not in values:
                shown = next((m for m in BENCHMARKS[target] if m in values), None)
            path = _path(data, target, quarter, cell, now)
            for model, value in values.items():
                result = cell.models[model]
                status = result.status if fresh[model] or result.status == "benchmark" else "experimental"  # fmt: skip
                annual = None
                if target == "cpi":
                    changes = chain.setdefault(model, {})
                    changes[quarter] = value
                    annual = _annual(data.newest(design.CPI), quarter, changes)
                steps_seen = [{**{k: e[k] for k in ("day", "releases", "corrected", "real_time")}, "value": e["values"][model]} for e in path if model in e["values"]]  # fmt: skip
                out.append(Nowcast(target, quarter, horizon, model, status, model == shown, value, result.half_width if fresh[model] else None,
                                   annual, {**detail[model], "usual_gap": fresh[model], "as_tested": as_tested(data, target, quarter, horizon, model), "path": steps_seen}))  # fmt: skip
    return out
