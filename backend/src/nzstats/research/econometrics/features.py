"""The rows a model learns from, built the way the forecast itself is built (Phase 5B).

An origin has a pattern: for each series, how many months lie between its last known period and the end of the target quarter.
Every training row uses each series only up to the same distance from its own quarter, so a model never learns from more
complete data than it is given. A missing month takes the last known monthly level, in training rows too.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from functools import cached_property

import numpy as np

from nzstats.research.econometrics import design, factor
from nzstats.research.econometrics.data import Info
from nzstats.research.econometrics.linear import keep_rows
from nzstats.stats.periods import add_months, month_range, months_between

_FILLED_AT_MOST = 4  # rows whose lag falls on the one quarter treated as missing
_QUARTER_FROM_MONTHS = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 3  # monthly growth to quarterly growth, Mariano and Murasawa (2003)  # fmt: skip


class NotEnoughData(Exception):
    """A model cannot be fitted from what was known. Its message names a series or a column, never a figure."""


def rates(index: Mapping[str, float]) -> dict[str, float]:
    """Percentage change on the quarter before, without the quarter of the GST rise."""
    return {
        q: 100 * (v / index[b] - 1)
        for q, v in index.items()
        if (b := add_months(q, -3)) in index and q != design.MISSING_CPI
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
            raise ValueError(f"{quarter} is already known")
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

    @cached_property
    def _deseasonalised(self) -> dict[str, dict[str, float]]:
        """Quarterly rates of each price series less the usual figure of the season, from the training window only."""
        first = self.quarters[0]
        out = {}
        for key in design.PRICE_SERIES:
            values = rates(self.info.values(key))
            if key == design.CPI and self._season:
                season = self._season
            else:
                season = self._seasons(values, [q for q in values if q >= first])
            out[key] = {q: v - season[q[5:]] for q, v in values.items()}
        return out

    def monthly_growth(self, key: str, month: str) -> float:
        points = self._points(key)
        return 100 * math.log(points[month] / points[add_months(month, -1)])

    def _spending(self, key: str) -> Callable[[str], float]:
        points = self._points(key)

        def growth(q: str) -> float:
            known = self._at(key, q)
            held = [points[min(add_months(q, -k), known)] for k in range(6)]
            return 100 * math.log(sum(held[:3]) / sum(held[3:]))

        return growth

    def _momentum(self, q: str) -> float:
        points, last = self._points(design.CARDS), self._at(design.CARDS, q)
        held = [points[add_months(last, -k)] for k in range(6)]
        return 100 * math.log(sum(held[:3]) / sum(held[3:]))

    def _own(self, lag: int) -> Callable[[str], float]:
        """The target's own figure, `lag` quarters before the last one a row may know."""
        back = 3 * (self.steps + lag)
        if self.target == "unemployment":
            return lambda q: self.known[add_months(q, -back)] - self.known[add_months(q, -back - 3)]
        values = self._deseasonalised[design.CPI] if self.target == "cpi" else self.known
        return lambda q: values.get(add_months(q, -back), math.nan)

    def _own_mean(self, q: str) -> float:
        held = [v for k in range(4) if not math.isnan(v := self._own(k)(q))]
        return float(np.mean(held))

    def _price(self, key: str) -> Callable[[str], float]:
        self._points(key)
        return lambda q: self._deseasonalised[key].get(self._at(key, q), math.nan)

    def _change(self, key: str, months: int, *, log: bool = False, scale: float = 1.0) -> Callable[[str], float]:  # fmt: skip
        points = self._points(key)

        def change(q: str) -> float:
            p = self._at(key, q)
            now, before = points[p], points[add_months(p, -months)]
            return 100 * math.log(now / before) if log else (now - before) / scale

        return change

    def _gap(self, q: str) -> float:
        points, p = self._points(design.UNEMPLOYMENT), self._at(design.UNEMPLOYMENT, q)
        return points[p] - float(np.mean([points[m] for k in range(20) if (m := add_months(p, -3 * k)) in points]))  # fmt: skip

    def _annual_inflation(self, q: str) -> float:
        points, p = self._points(design.CPI), self._at(design.CPI, q)
        return 100 * (points[p] / points[add_months(p, -12)] - 1)

    def _wages(self, q: str) -> float:
        return self._points(design.WAGES)[self._at(design.WAGES, q)]

    def _gdp(self, quarters: int) -> Callable[[str], float]:
        points = self._points(design.GDP)
        return lambda q: float(np.mean([points[add_months(self._at(design.GDP, q), -3 * k)] for k in range(quarters)]))  # fmt: skip

    def _path(self, power: int) -> Callable[[str], float]:
        """Monthly growth over the last known months, weighted by lag^power: quadratic Almon weights are linear in these."""
        key = design.FUEL if self.target == "cpi" else design.CARDS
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
            "last": lambda: self._own(0), "mean4": lambda: self._own_mean, "momentum": lambda: self._momentum,
            "employment": lambda: self._change(design.EMPLOYED, 3, log=True), "unemployment": lambda: self._change(design.UNEMPLOYMENT, 3),
            "gap": lambda: self._gap, "cpi_annual": lambda: self._annual_inflation, "wages": lambda: self._wages,
            "gdp_last": lambda: self._gdp(1), "gdp_mean4": lambda: self._gdp(4), "factor": lambda: self._factor,
            "cash_rate": lambda: self._change(design.CASH_RATE, 12), "migration": lambda: self._change(design.MIGRATION, 12, scale=1000),
        }[name]()  # fmt: skip

    def column(self, name: str) -> tuple[np.ndarray, float]:
        """(one value for each training row, the value for the quarter to forecast)."""
        if name not in self._columns:
            rule = self._rule(name)
            try:
                train = np.array([rule(q) for q in self.quarters], dtype=float)
                new = float(rule(self.quarter))
            except KeyError as exc:
                raise NotEnoughData(f"{name} does not reach back far enough") from exc
            missing = np.isnan(train)
            if missing.sum() > _FILLED_AT_MOST:
                raise NotEnoughData(f"{name} has too many gaps")
            usual = float(np.median(train[~missing]))
            self._columns[name] = np.where(missing, usual, train), usual if math.isnan(new) else new
        return self._columns[name]

    # --- the factor ---------------------------------------------------------------------------------------------

    @cached_property
    def factor(self) -> tuple[factor.Factor, list[str]]:
        last = min(max(self._points(k)) for k in design.FACTOR_PANEL)
        first = max(add_months(min(self._points(k)), 1) for k in design.FACTOR_PANEL)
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
