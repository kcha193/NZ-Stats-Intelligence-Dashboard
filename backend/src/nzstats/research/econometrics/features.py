"""The rows a model learns from, built the way the forecast itself is built (Phase 5B).

An origin has a pattern: for each series, how many months lie between its last known period and the end of the target quarter.
Every training row uses each series only up to the same distance from its own quarter, so a model never learns from more
complete data than it is given. A missing month takes the last known monthly level, in training rows too.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from functools import cached_property

import numpy as np

from nzstats.research.econometrics import design, factor
from nzstats.research.econometrics.data import Info
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.linear import keep_rows
from nzstats.stats.periods import add_months, month_range, months_between

_FILLED_AT_MOST = 4  # rows whose lag falls on the one quarter treated as missing
_QUARTER_FROM_MONTHS = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 3  # monthly growth to quarterly growth, Mariano and Murasawa (2003)  # fmt: skip


# The official series behind each predictor, beside the target's own. `path0` and its like follow the target: see `series_of`.
SERIES_OF: dict[str, tuple[str, ...]] = {
    "cards": (design.CARDS,), "core": (design.CORE,), "services": (design.SERVICES,), "momentum": (design.CARDS,),
    "fuel": (design.FUEL,), "consumables": (design.CONSUMABLES,), "factor": design.FACTOR_PANEL,
    "employment": (design.EMPLOYED,), "unemployment": (design.UNEMPLOYMENT,), "gap": (design.UNEMPLOYMENT,), "wages": (design.WAGES,),
    "gdp_last": (design.GDP,), "gdp_mean4": (design.GDP,), "cpi_annual": (design.CPI,), "food": (design.FOOD,), "petrol": (design.PETROL,),
    "non_tradables": (design.NON_TRADABLES,), "cash_rate": (design.CASH_RATE,), "migration": (design.MIGRATION,), "last": (), "mean4": (),
}  # fmt: skip


def series_of(target: design.Target, column: str) -> tuple[str, ...]:
    if column.startswith("path"):
        return (_monthly(target),)
    return SERIES_OF[column]


def _monthly(target: design.Target) -> str:
    return design.FUEL if target == "cpi" else design.CARDS


class AlreadyKnown(ValueError):
    """The quarter asked for has a result, so there is nothing to forecast."""


def log_change(now: float, before: float) -> float:
    """Growth in percent, as a log change. A level that is not positive has none."""
    if now <= 0 or before <= 0:
        raise NotEnoughData("a level is not positive, so it has no growth rate")
    return 100 * math.log(now / before)


def rates(index: Mapping[str, float]) -> dict[str, float]:
    """Percentage change on the quarter before, without the quarter of the GST rise."""
    return {
        q: 100 * (v / index[b] - 1)
        for q, v in index.items()
        if v > 0 and index.get(b := add_months(q, -3), 0) > 0 and q != design.MISSING_CPI
    }


def target_values(target: design.Target, points: Mapping[str, float]) -> dict[str, float]:
    return rates(points) if target == "cpi" else dict(points)


class Frame:
    """One forecast to make: the target quarter, what was known, and the training rows with the same pattern."""

    def __init__(self, info: Info, target: design.Target, quarter: str, *, rows: int | None = None,
                 outliers: float | None = design.OUTLIER_MADS) -> None:  # fmt: skip
        self.info, self.target, self.quarter = info, target, quarter
        self.known = target_values(target, info.values(design.TARGETS[target]))
        if not self.known:
            raise NotEnoughData("no result of the target is known")
        self.last = max(self.known)
        self.steps = months_between(self.last, quarter) // 3
        if self.steps < 1:
            raise AlreadyKnown(f"{quarter} is already known")
        self.offset = {
            k: max(0, months_between(p, quarter)) for k, p in info.last.items()
        }  # never past the target quarter, so a later month cannot stand in for one of its own
        quarters = [
            q for q in design.quarter_range(design.TRAIN_FROM, self.last)
            if q in self.known and (target != "unemployment" or add_months(q, -3 * self.steps) in self.known)
        ]  # fmt: skip
        self.quarters = quarters[-rows:] if rows else quarters
        if len(self.quarters) < 8:
            raise NotEnoughData("fewer than eight results of the target are known")
        raw = np.array([self._result(q) for q in self.quarters])
        self.keep = keep_rows(raw, outliers)
        self._season = self._seasons(self.known, [q for q, k in zip(self.quarters, self.keep, strict=True) if k]) if target == "cpi" else {}  # fmt: skip
        self.y = raw - np.array([self._season.get(q[5:], 0.0) for q in self.quarters])
        self._columns: dict[str, tuple[np.ndarray, float]] = {}
        self._adjusted: dict[str, dict[str, float]] = {}

    # --- the target ---------------------------------------------------------------------------------------------

    def _result(self, q: str) -> float:
        if self.target == "unemployment":
            return self.known[q] - self.known[add_months(q, -3 * self.steps)]
        return self.known[q]

    @property
    def anchor(self) -> float:
        """What is added to a modelled figure: the last known rate, or the usual figure of the season."""
        if self.target == "unemployment":
            return self.known[self.last]
        return self._season.get(self.quarter[5:], 0.0)

    def _seasons(self, values: Mapping[str, float], quarters: list[str]) -> dict[str, float]:
        by_month: dict[str, list[float]] = {}
        for q in quarters:
            by_month.setdefault(q[5:], []).append(values[q])
        if len(by_month) < 4:
            raise NotEnoughData("a season has no result yet")
        return {m: float(np.mean(v)) for m, v in by_month.items()}

    def recent(self, n: int) -> list[float]:
        """The last `n` known figures of the target, as published; the missing quarter is left out."""
        held = [self.known.get(add_months(self.last, -3 * k)) for k in range(n)]
        return [v for v in held if v is not None]

    # --- predictors ---------------------------------------------------------------------------------------------

    def _points(self, key: str) -> Mapping[str, float]:
        if key not in self.offset:
            raise NotEnoughData(f"{key} is not known")
        return self.info.values(key)

    def _at(self, key: str, q: str) -> str:
        """The last period of `key` that a row for `q` may use."""
        return add_months(q, -self.offset[key])

    def _deseasonalised(self, key: str) -> dict[str, float]:
        """Quarterly rates of one price series less the usual figure of the season, from the training window only.

        Each series on its own: one that is absent or short must not take away a model that never reads it."""
        if key not in self._adjusted:
            values = rates(self._points(key))
            if key == design.CPI and self._season:
                season = self._season
            else:
                season = self._seasons(values, [q for q in values if q >= self.quarters[0]])
            self._adjusted[key] = {q: v - season[q[5:]] for q, v in values.items()}
        return self._adjusted[key]

    def _figure(self, values: Mapping[str, float], period: str, q: str) -> float:
        """The figure a row for `q` needs, or NaN where a training row may do without it.

        The forecast itself may not: only the quarter of prices that the design leaves out is known to be missing there."""
        left_out = self.target == "cpi" and period == design.MISSING_CPI
        if period not in values and q == self.quarter and not left_out:
            raise NotEnoughData("a figure the forecast itself needs is missing")
        return values.get(period, math.nan)

    def monthly_growth(self, key: str, month: str) -> float:
        points = self._points(key)
        return log_change(points[month], points[add_months(month, -1)])

    def _spending(self, key: str) -> Callable[[str], float]:
        points = self._points(key)

        def growth(q: str) -> float:
            known = self._at(key, q)
            held = [points[min(add_months(q, -k), known)] for k in range(6)]
            return log_change(sum(held[:3]), sum(held[3:]))

        return growth

    def _momentum(self, q: str) -> float:
        points, last = self._points(design.CARDS), self._at(design.CARDS, q)
        held = [points[add_months(last, -k)] for k in range(6)]
        return log_change(sum(held[:3]), sum(held[3:]))

    def _own(self, lag: int) -> Callable[[str], float]:
        """The target's own figure, `lag` quarters before the last one a row may know."""
        back = 3 * (self.steps + lag)
        values = self._own_values()

        def own(q: str) -> float:
            now = self._figure(values, add_months(q, -back), q)
            if self.target != "unemployment":
                return now
            return now - self._figure(values, add_months(q, -back - 3), q)

        return own

    def _own_values(self) -> Mapping[str, float]:
        return self._deseasonalised(design.CPI) if self.target == "cpi" else self.known

    def _own_mean(self) -> Callable[[str], float]:
        """The last four quarters a row may know; a missing one is left out, as in the simple rule."""
        values = self._own_values()

        def mean(q: str) -> float:
            held = [values[p] for k in range(4) if (p := add_months(q, -3 * (self.steps + k))) in values]  # fmt: skip
            return float(np.mean(held)) if held else math.nan

        return mean

    def _price(self, key: str) -> Callable[[str], float]:
        values = self._deseasonalised(key)
        return lambda q: self._figure(values, self._at(key, q), q)

    def _change(self, key: str, months: int, *, log: bool = False, scale: float = 1.0) -> Callable[[str], float]:  # fmt: skip
        points = self._points(key)

        def change(q: str) -> float:
            p = self._at(key, q)
            now, before = points[p], points[add_months(p, -months)]
            return log_change(now, before) if log else (now - before) / scale

        return change

    def _gap(self, q: str) -> float:
        points, p = self._points(design.UNEMPLOYMENT), self._at(design.UNEMPLOYMENT, q)
        return points[p] - float(np.mean([points[m] for k in range(20) if (m := add_months(p, -3 * k)) in points]))  # fmt: skip

    def _annual_inflation(self, q: str) -> float:
        points, p = self._points(design.CPI), self._at(design.CPI, q)
        now, before = points[p], points[add_months(p, -12)]
        if before <= 0:
            raise NotEnoughData("an index is not positive, so it has no rate of change")
        return 100 * (now / before - 1)

    def _wages(self, q: str) -> float:
        return self._points(design.WAGES)[self._at(design.WAGES, q)]

    def _gdp(self, quarters: int) -> Callable[[str], float]:
        points = self._points(design.GDP)
        return lambda q: float(np.mean([points[add_months(self._at(design.GDP, q), -3 * k)] for k in range(quarters)]))  # fmt: skip

    def _path(self, power: int) -> Callable[[str], float]:
        """Monthly growth over the last known months, weighted by lag^power: quadratic Almon weights are linear in these."""
        key = _monthly(self.target)
        self._points(key)
        return lambda q: sum(k**power * self.monthly_growth(key, add_months(self._at(key, q), -k)) for k in range(design.MIDAS_LAGS))  # fmt: skip

    def _rule(self, name: str) -> Callable[[str], float]:
        spending = {"cards": design.CARDS, "core": design.CORE, "services": design.SERVICES, "fuel": design.FUEL, "consumables": design.CONSUMABLES}  # fmt: skip
        prices = {
            "food": design.FOOD,
            "petrol": design.PETROL,
            "non_tradables": design.NON_TRADABLES,
        }
        if name in spending:
            return self._spending(spending[name])
        if name in prices:
            return self._price(prices[name])
        if name.startswith("lag"):
            return self._own(int(name[3:]))
        if name.startswith("path"):
            return self._path(int(name[4:]))
        return {
            "last": lambda: self._own(0), "mean4": self._own_mean, "momentum": lambda: self._momentum,
            "employment": lambda: self._change(design.EMPLOYED, 3, log=True), "unemployment": lambda: self._change(design.UNEMPLOYMENT, 3),
            "gap": lambda: self._gap, "cpi_annual": lambda: self._annual_inflation, "wages": lambda: self._wages,
            "gdp_last": lambda: self._gdp(1), "gdp_mean4": lambda: self._gdp(4), "factor": lambda: self._factor,
            "cash_rate": lambda: self._change(design.CASH_RATE, 12), "migration": lambda: self._change(design.MIGRATION, 12, scale=1000),
        }[name]()  # fmt: skip

    def column(self, name: str) -> tuple[np.ndarray, float]:
        """(one value for each training row, the value for the quarter to forecast)."""
        if name not in self._columns:
            train, usual = self._training(name)
            new = float(self._read(name, [self.quarter])[0])
            self._columns[name] = train, usual if math.isnan(new) else new
        return self._columns[name]

    def training(self, name: str) -> np.ndarray:
        """The training rows alone, for a choice made before it is known which columns the forecast needs."""
        return self._training(name)[0]

    def _training(self, name: str) -> tuple[np.ndarray, float]:
        train = self._read(name, self.quarters)
        missing = np.isnan(train)
        if missing.sum() > _FILLED_AT_MOST:
            raise NotEnoughData(f"{name} has too many gaps")
        usual = float(np.median(train[~missing]))
        return np.where(missing, usual, train), usual

    def _read(self, name: str, quarters: Sequence[str]) -> np.ndarray:
        try:
            rule = self._rule(name)
            return np.array([rule(q) for q in quarters], dtype=float)
        except KeyError as exc:  # a period, looked up in the figures known
            raise NotEnoughData(f"{name} needs a period that is not held") from exc
        except NotEnoughData as exc:
            raise NotEnoughData(f"{name}: {exc}") from exc

    # --- the factor ---------------------------------------------------------------------------------------------

    @cached_property
    def factor(self) -> tuple[factor.Factor, list[str]]:
        last = min(max(self._points(k)) for k in design.FACTOR_PANEL)
        first = max(add_months(min(self._points(k)), 1) for k in design.FACTOR_PANEL)
        if first > last:
            raise NotEnoughData("the card industries have no month in common")
        months = month_range(first, last)
        panel = np.array([[self.monthly_growth(k, m) for k in design.FACTOR_PANEL] for m in months])
        return factor.fit(panel), months

    def _factor(self, q: str) -> float:
        """The quarter's factor from what a row may know: filtered months, then the model's own path for missing ones."""
        fit, months = self.factor
        first, known = months[0], min(self._at(k, q) for k in design.FACTOR_PANEL)
        if known < first:  # a negative position would read the newest month instead
            raise NotEnoughData("the factor does not reach back far enough")
        last = float(fit.states[months_between(first, known)])
        out = []
        for k in range(5):
            m = add_months(q, -k)
            ahead = months_between(known, m)
            if ahead > 0:
                out.append(last * fit.phi**ahead)
            else:
                i = months_between(first, m)
                if i < 0:
                    raise NotEnoughData("the factor does not reach back far enough")
                out.append(float(fit.states[i]))
        return float(np.array(out) @ _QUARTER_FROM_MONTHS)
