"""The Phase 5C CPI models written a second time, from the design document. Imports nothing from `nzstats`.

Where a different route to the same answer exists it is taken: the Bayesian regression is least squares on the data plus one made-up row
for each prior, the drifting level is a sum of discounted weights, and least squares comes from statsmodels.
"""

from __future__ import annotations

import importlib.util
import math
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

# The Phase 5B second implementation, loaded by path: its file has the same name as one here.
_SPEC = importlib.util.spec_from_file_location("reproduce5b", Path(__file__).parents[1] / "econometrics" / "reproduce.py")
_5B = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_5B)
LAG, dm, inside, known, origin, recent, series = (getattr(_5B, n) for n in ("LAG", "dm", "inside", "known", "origin", "recent", "series"))

Q = lambda text: pd.Period(text, "Q")  # noqa: E731
# Design section 4: weight in percent at June 2014, September 2017, June 2020, December 2024; first month measured every month.
PARTS = {
    "food": ((18.84, 19.25, 18.72, 18.45), None), "alcohol_tobacco": ((6.96, 7.11, 7.49, 5.31), None), "rents_stock": ((9.22, 9.20, 10.26, 11.21), None),
    "electricity": ((4.03, 3.62, 3.16, 2.66), "2024-10"), "gas": ((0.41, 0.41, 0.34, 0.35), "2021-04"), "petrol": ((5.03, 4.06, 3.57, 3.50), None),
    "diesel": ((0.36, 0.25, 0.25, 0.44), None), "domestic_air": ((0.68, 0.56, 0.53, 0.51), None),
    "international_air": ((1.45, 1.82, 0.60, 1.90), "2020-10"), "accommodation": ((0.48, 1.71, 1.08, 2.68), "2022-01"),
}  # fmt: skip
BASES = [Q("2014Q2"), Q("2017Q3"), Q("2020Q2"), Q("2024Q4")]
FUELS, FIVE = ("petrol", "diesel"), ("food", "alcohol_tobacco", "rents_stock", "petrol", "diesel")
START = Q("2011Q3")


def read(path: str) -> tuple[pd.Series, dict[str, pd.Series]]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    prices = {}
    for slug in PARTS:
        vintage = conn.execute("SELECT v.id FROM vintage v JOIN series s ON s.id = v.series_id JOIN release r ON r.id = v.release_id"
                               " WHERE s.key = ? ORDER BY r.published_at DESC, v.id DESC LIMIT 1", (f"spi.index.nsa.{slug}",)).fetchone()[0]  # fmt: skip
        rows = conn.execute("SELECT period, value FROM observation WHERE vintage_id = ? AND value IS NOT NULL ORDER BY period", (vintage,)).fetchall()
        prices[slug] = pd.Series([v for _, v in rows], index=pd.PeriodIndex([p for p, _ in rows], freq="M"), dtype=float)
    return series(conn, "cpi.index.nsa.all_groups"), prices


def change_of(index: pd.Series) -> pd.Series:
    """The December 2010 quarter is left out, as in Phase 5B."""
    return (100 * index.pct_change()).drop(Q("2010Q4"), errors="ignore").dropna()


def quarterly(monthly: pd.Series) -> pd.Series:
    groups = monthly.groupby(monthly.index.asfreq("Q-DEC"))
    return groups.mean()[groups.count() == 3]


class Origin:
    """What was known on one day, and the forecasts of one quarter from it."""

    def __init__(self, index: pd.Series, prices: dict[str, pd.Series], q: pd.Period, h: str) -> None:
        day = origin(q, h, "cpi")
        self.q, self.h = q, h
        self.index = known(index, 27, day)
        self.prices = {k: known(p, 19, day) for k, p in prices.items()}
        self.quarters = {k: quarterly(p) for k, p in self.prices.items()}
        self.last = self.index.index[-1]
        self.full = change_of(self.index)
        y = self.full[self.full.index >= START]
        self.keep = inside(y.to_numpy())
        self.season = y[self.keep].groupby(y[self.keep].index.quarter).mean()
        self.y = y - self.season.reindex(y.index.quarter).to_numpy()
        self.anchor = self.season[q.quarter]
        self.gap = q.ordinal - self.last.ordinal

    # --- shares and changes of a component ---------------------------------------------------------------------------

    def base(self, q: pd.Period) -> int:
        """The newest base in force in `q` whose first CPI was out."""
        return max([i for i, b in enumerate(BASES) if b + 1 <= min(q, self.last)], default=0)

    def share(self, slug: str, before: pd.Period, base: int) -> float:
        p, at = self.quarters[slug], BASES[base]
        weight = PARTS[slug][0][base]
        return weight * p.get(before, math.nan) / p.get(at, math.nan) * self.index.get(at, math.nan) / self.index.get(before, math.nan)

    def step(self, slug: str, q: pd.Period) -> float:
        p = self.quarters[slug]
        return 100 * (p.get(q, math.nan) / p.get(q - 1, math.nan) - 1)

    # --- the sum of components ----------------------------------------------------------------------------------------

    def carried(self, slug: str) -> pd.Series:
        """The component's months to the end of the quarter: published, then projected."""
        seen, start = self.prices[slug], PARTS[slug][1]
        out = seen.copy()
        while out.index[-1] < self.q.asfreq("M", "end"):
            m, growth = out.index[-1] + 1, 0.0
            if slug not in FUELS:
                past = [seen[m - 12 * k] / seen[m - 12 * k - 1] - 1 for k in range(1, 6)
                        if m - 12 * k in seen.index and m - 12 * k - 1 in seen.index and (start is None or m - 12 * k - 1 >= pd.Period(start, "M"))]  # fmt: skip
                growth = sum(past) / len(past) if past else 0.0
            out[m] = out.iloc[-1] * (1 + growth)
        return out

    def components(self) -> float:
        eight = [self.last - k for k in range(8)]
        used = []
        for slug, (_, start) in PARTS.items():
            measured = start is None or (self.last + 1).asfreq("M", "start") >= pd.Period(start, "M")
            whole = all(np.isfinite(self.share(slug, q - 1, self.base(q)) * self.step(slug, q)) for q in eight)
            if len(self.prices[slug]) and measured and whole:
                used.append(slug)
        covered = weight = 0.0
        for slug in used:
            ahead = quarterly(self.carried(slug))
            s = self.share(slug, self.last, self.base(self.q))
            covered, weight = covered + s * (ahead[self.q] / ahead[self.last if self.gap == 1 else self.q - 1] - 1), weight + s
        rest = {}
        for q in [self.last - k for k in range(20)]:
            s = [self.share(slug, q - 1, self.base(q)) for slug in used]
            c = [self.step(slug, q) for slug in used]
            if q in self.full.index and np.isfinite([*s, *c]).all():
                rest[q] = (self.full[q] - np.dot(s, c) / 100) / (100 - sum(s)) * 100
        r = pd.Series(rest).sort_index()
        whole = r.iloc[-(len(r) // 4 * 4) :]
        other = r.iloc[-4:].mean() + whole[whole.index.quarter == self.q.quarter].mean() - whole.mean()
        return covered + (100 - weight) * other / 100

    # --- the regressions -----------------------------------------------------------------------------------------------

    def pattern(self, slug: str, q: pd.Period) -> float:
        """The quarter's change when it is known only as far as the forecast's own quarter is."""
        p = self.prices[slug]
        cut = q.asfreq("M", "end") - max(0, self.q.asfreq("M", "end").ordinal - p.index[-1].ordinal)
        months = [q.asfreq("M", "start") + i for i in range(-3, 3)]
        values = [p.get(min(m, cut), math.nan) for m in months]
        return 100 * (sum(values[3:]) / sum(values[:3]) - 1)

    def weighted(self, slug: str) -> pd.Series:
        rows = [*self.y.index, self.q]
        x = pd.Series([self.pattern(slug, q) * self.share(slug, min(q - 1, self.last), self.base(q)) / 100 for q in rows], index=rows)
        use = x.iloc[:-1][self.keep].dropna()
        usual = use.groupby([q.quarter for q in use.index]).mean()
        return x - usual.reindex([q.quarter for q in rows]).to_numpy()

    def memory(self) -> pd.Series:
        """`mean4`: the mean of the four newest seasonally adjusted figures at each row's own origin."""
        own = self.full - self.season.reindex(self.full.index.quarter).to_numpy()
        self.own = own
        rows = [*self.y.index, self.q]
        return pd.Series([recent(own, q - self.gap) for q in rows], index=rows)

    def table(self, columns: dict[str, pd.Series]) -> tuple[pd.DataFrame, pd.Series, np.ndarray]:
        x = pd.DataFrame(columns)
        train = x.iloc[:-1]
        use = self.keep & np.isfinite(train.to_numpy()).all(axis=1)
        if use.sum() < 20:
            raise ValueError("too few rows")
        return train[use], self.y[use], x.iloc[-1].to_numpy()

    def least_squares(self, columns: dict[str, pd.Series]) -> float:
        x, y, new = self.table(columns)
        return self.anchor + float(sm.OLS(y.to_numpy(), sm.add_constant(x.to_numpy())).fit().predict([[1.0, *new]])[0])

    def bridge_petrol(self) -> float:
        rows = [*self.y.index, self.q]
        return self.least_squares({"petrol": pd.Series([self.pattern("petrol", q) for q in rows], index=rows), "mean4": self.memory()})

    def bridge_prices(self) -> float:
        return self.least_squares({"covered": sum(self.weighted(s) for s in FIVE), "mean4": self.memory()})

    # --- Bayesian -------------------------------------------------------------------------------------------------------

    def bayes_table(self, model: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(rows, results, the new row, prior means, prior spreads), the constant first."""
        if model == "bayes_prices":
            columns = {s: self.weighted(s) for s in FIVE} | {"mean4": self.memory()}
            mean, sd = [0.0, *[1.0] * 5, 0.3], [0.5, *[0.5] * 5, 0.3]
        else:
            self.memory()
            rows = [*self.y.index, self.q]
            columns = {f"lag{k}": pd.Series([self.own.get(q - self.gap - k, math.nan) for q in rows], index=rows) for k in range(4)}
            mean, sd = [0.0] * 5, [0.5, *[0.3 / (k + 1) for k in range(4)]]
            # Phase 5B: a lag on the one quarter treated as missing takes the usual (median) value of its column.
            columns = {k: c.fillna(c.iloc[:-1].median()) for k, c in columns.items()}
        x, y, new = self.table(columns)
        return np.column_stack([np.ones(len(y)), x]), y.to_numpy(), np.array([1.0, *new]), np.array(mean), np.array(sd)

    def bayes(self, model: str, spread: float = 1.0) -> tuple[float, float, float]:
        x, y, new, mean, sd = self.bayes_table(model)
        sd = np.array([sd[0], *(spread * sd[1:])])
        m, s, v = regression(x, y, new, mean, sd)
        return self.anchor + m, s, v

    def level(self) -> tuple[float, float, float]:
        """Each step back in time weighs 0.9 of the one after; the start (mean 0) weighs as one figure."""
        figures = {q: self.y[q] for q in self.y.index}
        weight, total, n, d = 1.0, 0.0, 6.0, 6 * 0.3**2
        for q in pd.period_range(self.y.index[0], self.last, freq="Q-DEC"):
            weight, total, n, d = 0.9 * weight, 0.9 * total, 0.95 * n, 0.95 * d
            if q in figures:
                d += (figures[q] - total / weight) ** 2 / (1 / weight + 1)
                n, weight, total = n + 1, weight + 1, total + figures[q]
        return self.anchor + total / weight, math.sqrt(d / n * (1 / (weight * 0.9**self.gap) + 1)), 0.95**self.gap * n


def regression(x: np.ndarray, y: np.ndarray, new: np.ndarray, mean: np.ndarray, sd: np.ndarray) -> tuple[float, float, float]:
    """Student's t of the next result. A prior N(m, s^2) at an error spread of 0.3 is one more row, 0.3/s x b = 0.3/s x m."""
    rows, results = np.vstack([x, np.diag(0.3 / sd)]), np.concatenate([y, 0.3 / sd * mean])
    b, *_ = np.linalg.lstsq(rows, results, rcond=None)
    left = float(((results - rows @ b) ** 2).sum())
    df = 6 + len(y)
    # Six degrees of freedom with a mean variance of 0.3^2 is a sum of squares of 0.3^2 x (6 - 2).
    s2 = (0.3**2 * 4 + left) / df
    reach = float(new @ np.linalg.lstsq(rows.T @ rows, new, rcond=None)[0])
    return float(new @ b), math.sqrt(s2 * (1 + reach)), float(df)
