"""SYNTHETIC monthly prices joined to the synthetic economy of Phase 5B. No figure here is real.

The CPI is built as the official one is: fixed quantities between reviews of the basket, chained at each review. With the same
weights the sum of components must therefore give it back exactly.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, time, timedelta

import numpy as np

from nzstats.clock import AKL
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.data import Copy, Dataset
from nzstats.research.inflation import design
from nzstats.research.inflation.prices import PriceData
from nzstats.stats.periods import add_months, month_range
from tests.research.econometrics.support import dataset as econ_dataset
from tests.research.econometrics.support import economy
from tests.signals.support import store_series

STARTS = {"food": "1999-01", "rents_stock": "2006-12", "domestic_air": "2015-06", "international_air": "2015-06", "accommodation": "2017-06"}  # fmt: skip
SHARES = {c.slug: c.printed for c in design.COMPONENTS}
AT = "2026-12-20T00:00:00Z"


def _mean(levels: dict[str, float], q: str) -> float | None:
    held = [levels.get(add_months(q, -k)) for k in range(3)]
    return None if None in held else sum(held) / 3


def monthly(seed: int = 3, *, noise: float = 0.6) -> dict[str, dict[str, float]]:
    """Every component from before the CPI begins; `visible` cuts them to when the official series begin."""
    rng = np.random.default_rng(seed)
    months, out = month_range("1999-01", "2026-11"), {}
    for c in design.COMPONENTS:
        season = rng.normal(0, 0.3, 12)
        size = 6 * noise if c.fuel or "air" in c.slug else noise
        g = 0.2 + np.array([season[int(m[5:]) - 1] for m in months]) + rng.normal(0, size, len(months))  # fmt: skip
        out[c.slug] = dict(zip(months, map(float, 700 * np.exp(np.cumsum(g) / 100)), strict=True))
    return out


def visible(full: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    return {s: {m: v for m, v in x.items() if m >= STARTS.get(s, "2011-06")} for s, x in full.items()}  # fmt: skip


def cpi(full: dict[str, dict[str, float]], rest: dict[str, float]) -> dict[str, float]:
    """A chained Laspeyres index of the components and a rest whose quarterly change is `rest[q]`."""
    quarters = [q for q in econ.quarter_range("1999-06", "2026-09")]
    parts = {s: {q: _mean(x, q) for q in quarters} for s, x in full.items()}
    level, other = {quarters[0]: 800.0}, {quarters[0]: 1.0}
    for q in quarters[1:]:
        other[q] = other[add_months(q, -3)] * (1 + rest.get(q, 0.5) / 100)
    for q in quarters[1:]:
        used = [i for i, first in enumerate(design.FIRST_USED) if first <= q]
        i = used[-1] if used else 0
        base = design.BASES[i] if used else quarters[0]
        weights = {c.slug: c.weights[i] for c in design.COMPONENTS}
        total = sum(w * parts[s][q] / parts[s][base] for s, w in weights.items())
        level[q] = level[base] * (total + (100 - sum(weights.values())) * other[q] / other[base]) / 100  # fmt: skip
    return level


def world(seed: int = 3, *, rest: dict[str, float] | None = None, noise: float = 0.6) -> tuple[Dataset, PriceData]:  # fmt: skip
    full = monthly(seed, noise=noise)
    if rest is None:
        rng = np.random.default_rng(seed + 100)
        rest = {q: float(0.6 + rng.normal(0, 0.15)) for q in econ.quarter_range("1999-06", "2026-09")}  # fmt: skip
    points = economy()
    points[econ.CPI] = cpi(full, rest)
    return econ_dataset(points), price_data(visible(full))


def price_data(levels: dict[str, dict[str, float]], shares: dict[str, float] = SHARES) -> PriceData:
    return PriceData({s: (Copy(1000 + i, "spi", AT, AT, dict(v)),) for i, (s, v) in enumerate(levels.items())}, shares)  # fmt: skip


def published(month: str) -> datetime:
    return datetime.combine(econ.period_end(month) + timedelta(days=design.LAG), time(10, 45), tzinfo=AKL)  # fmt: skip


def seed_prices(conn: sqlite3.Connection, levels: dict[str, dict[str, float]], *, last: str = "2026-11", shares: dict[str, float] = SHARES) -> None:  # fmt: skip
    """Stores one release of every component up to `last`, with the shares printed in it."""
    for slug, points in levels.items():
        held = {m: v for m, v in points.items() if m <= last}
        store_series(conn, "selected-price-indexes", design.PREFIX + slug, held, published(last), name=last)  # fmt: skip
    for slug, value in shares.items():
        store_series(conn, "selected-price-indexes", design.SHARE_PREFIX + slug, {last: value}, published(last), name=last)  # fmt: skip
