"""The CPI from its parts (Phase 5C): what is published by month, what is projected, and the rest of the basket.

change of the CPI = sum over parts of (share x change of the part) + share of the rest x change of the rest

This is the arithmetic of the official index: between two reviews of the basket its quantities are fixed, so a share grows with the
price of its part relative to the whole. No coefficient is estimated.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.data import Info
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.features import rates
from nzstats.research.inflation import design
from nzstats.research.inflation.prices import Prices, months_of
from nzstats.stats.periods import add_months, month_range, months_between


@dataclass(frozen=True)
class Part:
    slug: str
    share: float  # percent of the basket
    change: float  # percent on the quarter before
    known_months: int  # of the target quarter

    @property
    def points(self) -> float:
        return self.share * self.change / 100


@dataclass(frozen=True)
class Breakdown:
    value: float
    parts: tuple[Part, ...]
    rest_share: float
    rest_change: float
    left_out: Mapping[str, str]  # component: why it is in the rest

    @property
    def coverage(self) -> float:
        return sum(p.share for p in self.parts)


def base_for(quarter: str, last_cpi: str) -> int:
    """The newest weight base in force in a quarter and public once the CPI of `last_cpi` was out."""
    usable = [
        i for i, first in enumerate(design.FIRST_USED) if first <= quarter and first <= last_cpi
    ]
    return usable[-1] if usable else 0


def share(slug: str, quarterly: Mapping[str, float], cpi: Mapping[str, float], before: str, base: int) -> float:  # fmt: skip
    """Percent of the basket at the prices of `before`: the weight at the base, moved by its price relative to the CPI."""
    weight, at = design.BY_SLUG[slug].weights[base], design.BASES[base]
    if weight is None or any(at not in x or before not in x for x in (quarterly, cpi)):
        raise NotEnoughData(f"{slug} has no share for the quarter after {before}")
    return weight * (quarterly[before] / quarterly[at]) / (cpi[before] / cpi[at])


def change(quarterly: Mapping[str, float], quarter: str) -> float:
    before = add_months(quarter, -3)
    if quarter not in quarterly or before not in quarterly:
        raise NotEnoughData("a quarter of prices is not complete")
    return 100 * (quarterly[quarter] / quarterly[before] - 1)


def project(slug: str, levels: Mapping[str, float], to: str) -> dict[str, float]:
    """Levels to the end of `to`. Fuel stays where it is; others take the average change of that calendar month in recent years."""
    component, last = design.BY_SLUG[slug], max(levels)
    out, level = dict(levels), levels[last]
    for month in month_range(add_months(last, 1), to) if last < to else ():
        if not component.fuel:
            past = []
            for year in range(1, design.SEASON_YEARS + 1):
                now, before = add_months(month, -12 * year), add_months(month, -12 * year - 1)
                measured = component.monthly_from is None or before >= component.monthly_from
                if measured and now in levels and before in levels:
                    past.append(levels[now] / levels[before] - 1)
            level *= 1 + (float(np.mean(past)) if past else 0.0)
        out[month] = level
    return out


def _why_not(slug: str, prices: Prices, cpi: Mapping[str, float], last: str) -> str | None:
    """Why a component stays in the rest of the basket, or None."""
    start = design.BY_SLUG[slug].monthly_from
    if not prices.levels.get(slug):
        return "its prices are not held"
    if start and add_months(last, 1) < start:
        return "it was not yet measured every month"
    quarterly = prices.quarterly(slug)
    window = [add_months(last, -3 * k) for k in range(design.MIN_QUARTERS)]
    try:
        for q in window:
            _points(slug, quarterly, cpi, q, last)
    except NotEnoughData:
        return "it has fewer than eight complete quarters"
    return None


def belongs(slug: str, prices: Prices, cpi: Mapping[str, float]) -> bool:
    """Whether the sum reads this group, or would if its prices had not stopped: judged at the last quarter they complete."""
    if not prices.levels.get(slug):
        return True  # held in every test
    whole = [q for q in prices.quarterly(slug) if q <= max(cpi)]
    return bool(whole) and _why_not(slug, prices, cpi, max(whole)) is None


def _points(slug: str, quarterly: Mapping[str, float], cpi: Mapping[str, float], q: str, last: str) -> tuple[float, float]:  # fmt: skip
    """(share, change) of a component in a past quarter."""
    s = share(slug, quarterly, cpi, add_months(q, -3), base_for(q, last))
    return s, change(quarterly, q)


def rest_history(slugs: list[str], prices: Prices, cpi: Mapping[str, float], last: str) -> dict[str, tuple[float, float]]:  # fmt: skip
    """{quarter: (share, change) of the rest of the basket}, with the same components left out of it in every quarter."""
    known, held = rates(cpi), {s: prices.quarterly(s) for s in slugs}
    out: dict[str, tuple[float, float]] = {}
    for k in range(4 * design.SEASON_YEARS):
        q = add_months(last, -3 * k)
        if q not in known:
            continue
        try:
            parts = [_points(s, held[s], cpi, q, last) for s in slugs]
        except NotEnoughData:
            continue
        rest = 100 - sum(s for s, _ in parts)
        out[q] = rest, 100 * (known[q] - sum(s * c for s, c in parts) / 100) / rest
    return out


def rest_forecast(history: Mapping[str, tuple[float, float]], quarter: str) -> float:
    """The mean of its last four quarters and the usual deviation of the season."""
    quarters = sorted(history)
    if len(quarters) < design.MIN_QUARTERS:
        raise NotEnoughData("the rest of the basket has too short a history")
    recent = float(np.mean([history[q][1] for q in quarters[-4:]]))
    whole = [history[q][1] for q in quarters[-(len(quarters) // 4 * 4) :]]
    season = [history[q][1] for q in quarters[-len(whole) :] if q[5:] == quarter[5:]]
    if not season:
        raise NotEnoughData("the rest of the basket has no such season")
    return recent + float(np.mean(season)) - float(np.mean(whole))


def breakdown(info: Info, prices: Prices, quarter: str) -> Breakdown:
    cpi = info.values(econ.CPI)
    if not cpi:
        raise NotEnoughData("no CPI is known")
    last = max(cpi)
    if months_between(last, quarter) < 3:
        raise NotEnoughData("the quarter already has a result")
    left_out, slugs = {}, []
    for c in design.COMPONENTS:
        reason = _why_not(c.slug, prices, cpi, last)
        if reason is None:
            slugs.append(c.slug)
        else:
            left_out[c.slug] = reason
    if not slugs:
        raise NotEnoughData("no component can be used")
    parts, base = [], base_for(quarter, last)
    for slug in slugs:
        levels = prices.of(slug)
        ahead = Prices({slug: project(slug, levels, quarter)}).quarterly(slug)
        s = share(slug, prices.quarterly(slug), cpi, last, base)
        parts.append(Part(slug, s, change(ahead, quarter), sum(m in levels for m in months_of(quarter))))  # fmt: skip
    rest_share = 100 - sum(p.share for p in parts)
    rest = rest_forecast(rest_history(slugs, prices, cpi, last), quarter)
    value = sum(p.points for p in parts) + rest_share * rest / 100
    return Breakdown(value, tuple(parts), rest_share, rest, left_out)
