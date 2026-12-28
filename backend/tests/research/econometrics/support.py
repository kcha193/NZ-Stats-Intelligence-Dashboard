"""SYNTHETIC economy for the econometrics tests. No figure here is real.

One hidden monthly activity factor drives card spending and, with noise, GDP, jobs and prices, so a model that reads the
card data has something to find. `economy` gives plain points; `seed` stores them as releases.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta

import numpy as np

from nzstats.clock import AKL
from nzstats.research.econometrics import design
from nzstats.research.econometrics.data import Copy, Dataset
from nzstats.stats.periods import add_months, month_range
from tests.signals.support import store_series

LAST_MONTH, LAST_QUARTER = "2026-11", "2026-09"
NOW = datetime(2026, 12, 27, 21, 0, tzinfo=UTC)
Economy = dict[str, dict[str, float]]


def economy(rng_seed: int = 1, *, signal: float = 1.0) -> Economy:
    rng = np.random.default_rng(rng_seed)
    months = month_range("2002-01", LAST_MONTH)
    f = np.zeros(len(months))
    for i in range(1, len(f)):
        f[i] = 0.5 * f[i - 1] + rng.normal(0, 0.6)
    out: Economy = {}
    for n, key in enumerate(design.CARD_SERIES):
        g = 0.4 + (0.5 + 0.05 * n) * f + rng.normal(0, 0.25, len(f))
        level = 1000 * np.exp(np.cumsum(g) / 100)
        out[key] = {m: float(v) for m, v in zip(months, level, strict=True) if m >= "2002-10"}
    quarters = [
        m for m in month_range("2000-03", LAST_QUARTER) if m[5:] in ("03", "06", "09", "12")
    ]
    # Growth between quarterly averages weighs the growth of five months one, two, three, two, one.
    path = {q: [f[months.index(add_months(q, -k))] for k in range(5)] for q in quarters if q >= "2002-06"}  # fmt: skip
    activity = {q: float(np.dot(path[q], [1, 2, 3, 2, 1]) / 6) if q in path else 0.0 for q in quarters}  # fmt: skip

    def growing(start: float, drift: float, load: float, noise: float) -> dict[str, float]:
        x, points = start, {}
        for q in quarters:
            x *= 1 + (drift + load * activity[q] + rng.normal(0, noise)) / 100
            points[q] = float(x)
        return points

    out[design.GDP] = {q: round(0.6 + signal * activity[q] + rng.normal(0, 0.3), 1) for q in quarters}  # fmt: skip
    out[design.GDP_LEVEL] = growing(50000, 0.6, signal, 0.1)
    for key in design.PRICE_SERIES:
        out[key] = growing(800, 0.6, 0.2, 0.25)
    out[design.EMPLOYED] = growing(2000, 0.4, 0.2, 0.3)
    out[design.UNEMPLOYMENT] = {q: round(5 - 0.8 * activity[q] + rng.normal(0, 0.1), 1) for q in quarters}  # fmt: skip
    out[design.WAGES] = {q: round(2.5 + 0.3 * activity[q], 1) for q in quarters}
    out[design.MIGRATION] = {m: float(40000 + 9000 * f[i]) for i, m in enumerate(months) if m <= "2026-10"}  # fmt: skip
    out[design.CASH_RATE] = {q: 3.0 + 0.5 * activity[q] for q in quarters}
    return out


def dataset(points: Economy | None = None) -> Dataset:
    """Every series as one copy published and captured just before NOW."""
    at = "2026-12-20T00:00:00Z"
    return Dataset({k: (Copy(i, f"r{i}", at, at, dict(v)),) for i, (k, v) in enumerate((points or economy()).items())})  # fmt: skip


def published(slug: str, period: str) -> datetime:
    day = design.period_end(period) + timedelta(days=design.LAGS[slug])
    return datetime.combine(day, time(10, 45), tzinfo=AKL)


def seed(conn: sqlite3.Connection, points: Economy | None = None, *, cuts: Mapping[str, tuple[str, ...]] | None = None) -> None:  # fmt: skip
    """Stores each series as its newest release, or as one release for each period in `cuts[slug]`."""
    points = economy() if points is None else points
    for slug, keys in design.SLUGS.items():
        for key in keys:
            if key not in points:
                continue
            for last in (cuts or {}).get(slug, (max(points[key]),)):
                held = {p: v for p, v in points[key].items() if p <= last}
                store_series(conn, slug, key, held, published(slug, last), name=last)


def day(text: str) -> date:
    return date.fromisoformat(text)
