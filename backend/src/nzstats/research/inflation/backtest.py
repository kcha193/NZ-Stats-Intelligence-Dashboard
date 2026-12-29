"""Exploratory runs over past quarters (Phase 5C). Every quarter here had been inspected before: nothing in it is a test.

Same origins, figures and errors as Phase 5B, so forecasts can be compared pair by pair.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.backtest import Record
from nzstats.research.econometrics.data import Dataset, Info
from nzstats.research.econometrics.evaluate import holm
from nzstats.research.econometrics.features import target_values
from nzstats.research.inflation import design
from nzstats.research.inflation.bayes import StudentT
from nzstats.research.inflation.models import Forecast, forecasts
from nzstats.research.inflation.prices import PriceData, Prices
from nzstats.research.intelligence.metrics import diebold_mariano
from nzstats.stats.periods import months_between

MIN_PAIRS = 8


@dataclass(frozen=True)
class Run:
    records: list[Record]
    posteriors: dict[tuple[str, str, str], StudentT]  # (quarter, origin, model)
    made: dict[tuple[str, str], dict[str, Forecast]]  # (quarter, origin)


def run(data: Dataset, prices: PriceData, *, first: str = design.FIRST_TARGET, last: str | None = None,
        known: Callable[[date], tuple[Info, Prices]] | None = None) -> Run:  # fmt: skip
    known = known or (lambda day: (data.known(day), prices.known(day)))
    actual = target_values("cpi", data.newest(econ.CPI))
    out = Run([], {}, {})
    for quarter in econ.quarter_range(first, last or max(actual, default="")):
        if quarter not in actual:
            continue
        for horizon in design.HORIZONS:
            day = econ.origin_day("cpi", quarter, horizon)  # type: ignore[arg-type]
            info, held = known(day)
            made = forecasts(info, held, quarter)
            out.made[quarter, horizon] = made
            steps = months_between(max(target_values("cpi", info.values(econ.CPI)), default=quarter), quarter) // 3  # fmt: skip
            for model, f in made.items():
                out.records.append(Record("cpi", quarter, horizon, day.isoformat(), model, f.value, actual[quarter], steps))  # type: ignore[arg-type]  # fmt: skip
                if f.posterior is not None:
                    out.posteriors[quarter, horizon, model] = f.posterior
    return out


@dataclass(frozen=True)
class Comparison:
    model: str
    reference: str
    horizon: str
    n: int
    rmse: float
    mae: float
    bias: float
    rmse_ratio: float
    mae_ratio: float
    wins: int  # quarters in which its error was smaller
    worst: str  # the quarter that adds most to its squared error
    ratio_without_worst: (
        float  # the RMSE ratio when the quarter with the largest difference is left out
    )


def _errors(records: Iterable[Record], model: str, horizon: str) -> dict[str, float]:
    return {r.quarter: r.error for r in records if r.model == model and r.horizon == horizon}


def compare(records: Sequence[Record], model: str, reference: str, horizon: str, quarters: Callable[[str], bool] = lambda q: True) -> Comparison | None:  # fmt: skip
    """On the same quarters only. None with fewer than eight."""
    a, b = _errors(records, model, horizon), _errors(records, reference, horizon)
    both = sorted(q for q in a.keys() & b.keys() if quarters(q))
    if len(both) < MIN_PAIRS:
        return None
    x, y = np.array([a[q] for q in both]), np.array([b[q] for q in both])
    apart = int(np.argmax(np.abs(x**2 - y**2)))
    keep = np.arange(len(both)) != apart
    if not (y[keep] ** 2).sum() or not np.abs(y).sum():
        return None
    return Comparison(
        model, reference, horizon, len(both), float(np.sqrt((x**2).mean())), float(np.abs(x).mean()), float(x.mean()),
        float(np.sqrt((x**2).sum() / (y**2).sum())), float(np.abs(x).sum() / np.abs(y).sum()), int((np.abs(x) < np.abs(y)).sum()),
        both[int(np.argmax(x**2))], float(np.sqrt((x[keep] ** 2).sum() / (y[keep] ** 2).sum())),
    )  # fmt: skip


def primary_tests(records: Sequence[Record]) -> dict[tuple[str, str, str], float | None]:
    """Holm-adjusted p-values of the five comparisons fixed in the design: exploratory, on inspected data."""
    raw: dict[tuple[str, str, str], float] = {}
    for _, model, reference, horizon in design.PRIMARY:
        a, b = _errors(records, model, horizon), _errors(records, reference, horizon)
        both = sorted(a.keys() & b.keys())
        test = diebold_mariano([a[q] ** 2 - b[q] ** 2 for q in both], 2 if horizon == "h0" else 1)
        if test is not None:
            raw[model, reference, horizon] = test.p_value
    adjusted = holm(raw)
    return {(m, r, h): adjusted.get((m, r, h)) for _, m, r, h in design.PRIMARY}
