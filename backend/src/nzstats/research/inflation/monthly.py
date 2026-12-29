"""The newest monthly prices, as published, and the ten groups together (Phase 5C). Arithmetic only: no model, no forecast.

The groups together are fixed quantities priced each month, as in the official index, so their change is exact for what they cover.
They are about half of the basket: this is not the CPI.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from nzstats.research.inflation import design
from nzstats.research.inflation.prices import PriceData, months_of
from nzstats.stats.periods import add_months, month_range

MONTHS = 36


@dataclass(frozen=True)
class Group:
    slug: str
    month: str
    share: float  # printed, percent of the basket
    monthly: float | None
    annual: float | None
    points: float | None  # of the monthly change of the groups together
    history: Mapping[str, float]  # annual change by month


@dataclass(frozen=True)
class Monthly:
    month: str
    published_at: str
    captured_at: str
    groups: tuple[Group, ...]
    missing: tuple[str, ...]
    share: float  # of the basket, together
    together_monthly: float | None
    together_annual: float | None
    together: Mapping[str, float]  # monthly change, by month


def _change(levels: Mapping[str, float], month: str, back: int) -> float | None:
    before = levels.get(add_months(month, -back))
    return None if before is None or month not in levels else 100 * (levels[month] / before - 1)


def values(prices: PriceData) -> dict[str, dict[str, float]]:
    """{group: {month: percent of the basket at the newest base x its price since then}}. Empty once the basket was reweighted, or
    when a group is missing: a sum over other groups would be another index."""
    out: dict[str, dict[str, float]] = {}
    for c in design.COMPONENTS:
        levels, weight, at = prices.newest(c.slug), c.weights[-1], design.BASES[-1]
        base = [levels.get(m) for m in months_of(at)]
        if prices.weights_changed or weight is None or None in base:
            return {}
        out[c.slug] = {m: weight * v * 3 / sum(base) for m, v in levels.items() if m >= at}  # type: ignore[arg-type]
    return out


def summary(prices: PriceData) -> Monthly | None:
    held = [c for c in design.COMPONENTS if prices.newest(c.slug)]
    if not held:
        return None
    copy = max((prices.copies[c.slug][-1] for c in held), key=lambda x: (x.published_at, x.captured_at))  # fmt: skip
    month = max(copy.points)
    parts = values(prices)
    together = {
        m: sum(p[m] for p in parts.values())
        for m in (month_range(design.BASES[-1], month) if parts else ())
        if all(m in p for p in parts.values())
    }
    groups = []
    for c in held:
        levels, before = prices.newest(c.slug), add_months(month, -1)
        own = parts.get(c.slug, {})
        points = 100 * (own[month] - own[before]) / together[before] if month in own and before in together else None  # fmt: skip
        first = add_months(month, 1 - MONTHS)
        # Where the file repeats a quarterly figure, a monthly comparison would be one of quarters.
        start = max(first, add_months(c.monthly_from, 12) if c.monthly_from else first)
        history = {m: v for m in month_range(start, month) if (v := _change(levels, m, 12)) is not None}  # fmt: skip
        groups.append(Group(c.slug, max(levels), c.printed if c.slug not in prices.shares else prices.shares[c.slug],
                            _change(levels, month, 1), _change(levels, month, 12), points, history))  # fmt: skip
    return Monthly(
        month, copy.published_at, copy.captured_at, tuple(groups), tuple(c.slug for c in design.COMPONENTS if c not in held),
        sum(g.share for g in groups), _change(together, month, 1), _change(together, month, 12),
        {m: v for m in sorted(together) if (v := _change(together, m, 1)) is not None},
    )  # fmt: skip
