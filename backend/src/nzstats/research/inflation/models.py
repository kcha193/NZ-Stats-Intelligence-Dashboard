"""The CPI models of Phase 5C. Each turns what was known at an origin into one forecast with its arithmetic.

The Phase 5B models are imported and run as they are. None is refitted, renamed or given new data here.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import numpy as np

from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics import linear
from nzstats.research.econometrics.backtest import forecasts_at
from nzstats.research.econometrics.data import Info
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.features import Frame, target_values
from nzstats.research.inflation import bayes, components, design
from nzstats.research.inflation.bayes import StudentT
from nzstats.research.inflation.prices import Prices, months_of
from nzstats.stats.periods import add_months, months_between

log = logging.getLogger(__name__)
_DEMEANED = ("food", "alcohol_tobacco", "rents_stock")


@dataclass(frozen=True)
class Forecast:
    value: float
    contributions: Mapping[str, float] = field(default_factory=dict)
    posterior: StudentT | None = None
    rows: int | None = None
    parts: components.Breakdown | None = None


class PriceFrame:
    """One forecast to make. The target's side is a Phase 5B frame cut to the years with monthly prices."""

    def __init__(self, info: Info, prices: Prices, quarter: str) -> None:
        known = target_values("cpi", info.values(econ.CPI))
        if not known:
            raise NotEnoughData("no CPI is known")
        rows = len([q for q in econ.quarter_range(design.TRAIN_FROM, max(known)) if q in known])
        self.info, self.prices, self.quarter = info, prices, quarter
        self.frame = Frame(info, "cpi", quarter, rows=rows)
        self.cpi = info.values(econ.CPI)
        self.last = max(self.cpi)

    def _rate(self, slug: str, q: str) -> float:
        """Change of the quarter's mean price; months the forecast would not have take the last known level."""
        levels = self.prices.of(slug)
        end = add_months(q, -max(0, months_between(self.prices.last(slug), self.quarter)))
        now, before = ([levels.get(min(m, end), np.nan) for m in months_of(p)] for p in (q, add_months(q, -3)))  # fmt: skip
        return 100 * (sum(now) / sum(before) - 1)

    def _share(self, slug: str, q: str) -> float:
        before = min(add_months(q, -3), self.last)
        return components.share(slug, self.prices.quarterly(slug), self.cpi, before, components.base_for(q, self.last)) / 100  # fmt: skip

    def price(self, slug: str, *, weighted: bool, demean: bool) -> tuple[np.ndarray, float]:
        """(training rows, the quarter to forecast); NaN where a row's prices begin too late."""
        quarters = [*self.frame.quarters, self.quarter]
        out = []
        for q in quarters:
            try:
                out.append(self._rate(slug, q) * (self._share(slug, q) if weighted else 1.0))
            except NotEnoughData:
                if q == self.quarter:
                    raise
                out.append(np.nan)
        values = np.array(out)
        if not np.isfinite(values[-1]):
            raise NotEnoughData(f"{slug} needs a month that is not held")
        if demean:
            for season in ("03", "06", "09", "12"):
                rows = np.array([q[5:] == season for q in quarters])
                held = values[:-1][rows[:-1] & np.isfinite(values[:-1]) & self.frame.keep]
                if len(held) == 0:
                    raise NotEnoughData(f"{slug} has no such season yet")
                values[rows] -= held.mean()
        return values[:-1], float(values[-1])

    def matrix(self, columns: Mapping[str, tuple[np.ndarray, float]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:  # fmt: skip
        x = np.column_stack([c for c, _ in columns.values()])
        rows = self.frame.keep & np.isfinite(x).all(axis=1)
        if rows.sum() < design.MIN_ROWS:
            raise NotEnoughData("too few quarters with prices")
        return x[rows], self.frame.y[rows], np.array([n for _, n in columns.values()])

    def weighted(self) -> dict[str, tuple[np.ndarray, float]]:
        return {s: self.price(s, weighted=True, demean=True) for s in design.ALWAYS_MONTHLY}

    @property
    def anchor(self) -> float:
        return self.frame.anchor


def _least_squares(f: PriceFrame, columns: dict[str, tuple[np.ndarray, float]], *, ridge: bool = False) -> Forecast:  # fmt: skip
    x, y, new = f.matrix(columns)
    if ridge:
        fit = linear.penalised(x, y, linear.choose_penalty(x, y, 0.0, gap=f.frame.steps), 0.0)
    else:
        fit = linear.ols(x, y)
    parts = dict(zip(columns, map(float, fit.contributions(new)), strict=True))
    return Forecast(f.anchor + float(fit.intercept) + sum(parts.values()), parts, rows=len(y))


def _bridge_petrol(f: PriceFrame) -> Forecast:
    return _least_squares(f, {"petrol": f.price("petrol", weighted=False, demean=False), "mean4": f.frame.column("mean4")})  # fmt: skip


def _bridge_prices(f: PriceFrame) -> Forecast:
    held = f.weighted().values()
    covered = sum(c for c, _ in held), sum(n for _, n in held)
    return _least_squares(f, {"covered": covered, "mean4": f.frame.column("mean4")})


def _ridge_prices(f: PriceFrame) -> Forecast:
    prices = {s: f.price(s, weighted=False, demean=s in _DEMEANED) for s in design.ALWAYS_MONTHLY}
    own = {c: f.frame.column(c) for c in ("mean4", "last", "non_tradables")}
    return _least_squares(f, {**prices, **own}, ridge=True)


def _bayesian(f: PriceFrame, columns: dict[str, tuple[np.ndarray, float]], mean: list[float], sd: list[float]) -> Forecast:  # fmt: skip
    x, y, new = f.matrix(columns)
    fit = bayes.regression(np.column_stack([np.ones(len(y)), x]), y, [design.PRIOR_CONSTANT[0], *mean], [design.PRIOR_CONSTANT[1], *sd])  # fmt: skip
    out = fit.predict(np.concatenate([[1.0], new]))
    parts = dict(zip(columns, map(float, fit.mean[1:] * new), strict=True))
    value = f.anchor + out.mean
    return Forecast(value, parts, StudentT(value, out.scale, out.df), len(y))


def bayes_prices(f: PriceFrame, spread: float = 1.0) -> Forecast:
    """`spread` widens or narrows every prior of a coefficient, for the sensitivity check."""
    columns = {**f.weighted(), "mean4": f.frame.column("mean4")}
    n = len(design.ALWAYS_MONTHLY)
    mean = [design.PRIOR_PRICE[0]] * n + [design.PRIOR_MEAN4[0]]
    return _bayesian(f, columns, mean, [spread * s for s in [design.PRIOR_PRICE[1]] * n + [design.PRIOR_MEAN4[1]]])  # fmt: skip


def bayes_ar(f: PriceFrame, spread: float = 1.0) -> Forecast:
    columns = {f"lag{k}": f.frame.column(f"lag{k}") for k in range(4)}
    return _bayesian(f, columns, [0.0] * 4, [spread * design.PRIOR_SD / (k + 1) for k in range(4)])


def _dlm_level(f: PriceFrame) -> Forecast:
    held = dict(zip(f.frame.quarters, f.frame.y, strict=True))
    series = [held.get(q) for q in econ.quarter_range(f.frame.quarters[0], f.frame.last)]
    out = bayes.local_level(series, f.frame.steps)
    value = f.anchor + out.mean
    return Forecast(value, posterior=StudentT(value, out.scale, out.df), rows=len(held))


def _components(f: PriceFrame) -> Forecast:
    parts = components.breakdown(f.info, f.prices, f.quarter)
    held = {p.slug: p.points for p in parts.parts} | {"rest": parts.rest_share * parts.rest_change / 100}  # fmt: skip
    return Forecast(parts.value, held, parts=parts)


_RULES = {
    "bridge_petrol": _bridge_petrol, "bridge_prices": _bridge_prices, "components": _components, "ridge_prices": _ridge_prices,
    "bayes_prices": bayes_prices, "bayes_ar": bayes_ar, "dlm_level": _dlm_level,
}  # fmt: skip
_WEIGHTED = (
    "components",
    "bridge_prices",
    "bayes_prices",
)  # these multiply by a share of the basket


def forecasts(info: Info, prices: Prices, quarter: str, *, weights_ok: bool = True, frozen: Iterable[str] = design.FROZEN) -> dict[str, Forecast]:  # fmt: skip
    """Every model that can be computed, the frozen ones included. One that cannot is left out and named in the log."""
    out = {m: Forecast(v) for m, v in forecasts_at(info, "cpi", quarter, frozen).items()}
    try:
        f = PriceFrame(info, prices, quarter)
    except NotEnoughData as exc:
        log.warning("no price model for %s: %s", quarter, exc)
        return out
    for model, rule in _RULES.items():
        if model in _WEIGHTED and not weights_ok:
            log.warning("%s needs the new weights of the basket", model)
            continue
        try:
            found = rule(f)
        except (NotEnoughData, np.linalg.LinAlgError) as exc:
            log.warning("%s has no forecast for %s: %s", model, quarter, exc)
            continue
        if np.isfinite(found.value):
            out[model] = found
    for model, members in design.COMBINED.items():
        if all(m in out for m in members):
            out[model] = Forecast(float(np.mean([out[m].value for m in members])), {m: out[m].value / len(members) for m in members})  # fmt: skip
    return out
