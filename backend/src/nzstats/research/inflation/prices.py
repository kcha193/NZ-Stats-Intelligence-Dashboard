"""Official monthly prices with the day each figure became known (Phase 5C). Read-only.

In many early quarters the file gives one quarterly figure for all three months of a component. Month 1 then holds the whole
quarter, so such a month counts as known only when the quarter's last month does. That is decided here, once, for every model.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from nzstats.clock import AKL, from_utc_iso, to_utc_iso
from nzstats.research.econometrics.data import Copy
from nzstats.research.econometrics.design import period_end
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation import design
from nzstats.stats.periods import add_months
from nzstats.store.repo import list_vintages, vintage_points

SHARE_TOLERANCE = 0.005 + 1e-9


def months_of(quarter: str) -> tuple[str, str, str]:
    return add_months(quarter, -2), add_months(quarter, -1), quarter


def quarter_of(month: str) -> str:
    return add_months(month, -int(month[5:]) % 3)


def available_on(slug: str, month: str) -> date:
    start = design.BY_SLUG[slug].monthly_from
    last = quarter_of(month) if start and month < start else month
    return period_end(last) + timedelta(days=design.LAG)


@dataclass(frozen=True)
class Prices:
    """Monthly index levels by component, as known on one day."""

    levels: Mapping[str, Mapping[str, float]]
    _means: dict[str, dict[str, float]] = field(default_factory=dict, compare=False, repr=False)

    def of(self, slug: str) -> Mapping[str, float]:
        if not self.levels.get(slug):
            raise NotEnoughData(f"{slug} prices are not known")
        return self.levels[slug]

    def last(self, slug: str) -> str:
        return max(self.of(slug))

    def quarterly(self, slug: str) -> Mapping[str, float]:
        """The mean of the three months, for quarters with all three."""
        if slug in self._means:
            return self._means[slug]
        levels, out = self.of(slug), {}
        for month in levels:
            if month[5:] in ("03", "06", "09", "12"):
                held = [levels.get(m) for m in months_of(month)]
                if None not in held:
                    out[month] = sum(held) / 3
        self._means[slug] = out
        return out


class PriceData:
    """Every copy of every component, oldest release first."""

    def __init__(self, copies: Mapping[str, tuple[Copy, ...]], shares: Mapping[str, float]) -> None:
        self.copies = {k: v for k, v in copies.items() if v}
        self.shares = dict(shares)  # as printed in the newest release that has them

    def newest(self, slug: str) -> Mapping[str, float]:
        return self.copies[slug][-1].points if slug in self.copies else {}

    def known(self, day: date) -> Prices:
        return Prices({s: {m: v for m, v in self.newest(s).items() if available_on(s, m) <= day} for s in self.copies})  # fmt: skip

    def held(self) -> Prices:
        """Everything held now. A part of a quarter that only repeats a quarterly figure still waits for its last month."""
        out = {}
        for s in self.copies:
            points, start = self.newest(s), design.BY_SLUG[s].monthly_from
            out[s] = {m: v for m, v in points.items() if not start or m >= start or quarter_of(m) in points}  # fmt: skip
        return Prices(out)

    def out_by(self, day: date) -> tuple[Prices, bool]:
        """The release that was out on a day, as it stood; and whether every copy had been made by then."""
        levels, authentic = {}, bool(self.copies)
        for slug, copies in self.copies.items():
            out = [c for c in copies if _day(c.published_at) <= day]
            authentic = authentic and bool(out) and _day(out[-1].captured_at) <= day
            levels[slug] = out[-1].points if out else self.known(day).levels.get(slug, {})
        return Prices(levels), authentic

    @property
    def weights_changed(self) -> list[str]:
        """Components whose printed share is no longer the one held here: the basket was reweighted."""
        return [c.slug for c in design.COMPONENTS if c.slug in self.shares and not abs(self.shares[c.slug] - c.printed) <= SHARE_TOLERANCE]  # fmt: skip

    @property
    def fingerprint(self) -> str:
        body = {k: [[c.published_at, sorted(c.points.items())] for c in v] for k, v in sorted(self.copies.items())}  # fmt: skip
        return hashlib.sha256(json.dumps([design.DESIGN_VERSION, body, sorted(self.shares.items())]).encode()).hexdigest()  # fmt: skip


def _day(stamp: str) -> date:
    return from_utc_iso(stamp).astimezone(AKL).date()


def load(conn: sqlite3.Connection, now: datetime) -> PriceData:
    moment = to_utc_iso(now)
    copies = {
        c.slug: tuple(
            Copy(i.vintage_id, i.release_key, i.published_at, i.captured_at,
                 {p: v.value for p, v in vintage_points(conn, i.vintage_id).items() if v.value is not None and math.isfinite(v.value) and v.value > 0})
            for i in list_vintages(conn, design.PREFIX + c.slug) if i.published_at <= moment
        )
        for c in design.COMPONENTS
    }  # fmt: skip
    shares = {}
    for c in design.COMPONENTS:
        held = [i for i in list_vintages(conn, design.SHARE_PREFIX + c.slug) if i.published_at <= moment]  # fmt: skip
        if held:
            points = vintage_points(conn, held[-1].vintage_id)
            shares[c.slug] = points[max(points)].value
    return PriceData(copies, shares)
