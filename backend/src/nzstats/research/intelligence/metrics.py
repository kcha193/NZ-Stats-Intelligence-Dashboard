"""Forecast error statistics (Phase 4AV). Pure functions of numbers; an error is forecast minus actual.

Percentage errors (MAPE) are not offered: growth and inflation pass through zero, where they explode. Below a minimum
sample a function returns None, and callers show the individual results instead of a statistic.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

MIN_METRIC = 8  # targets behind any average error
MIN_INTERVAL = 20  # a bootstrap over fewer errors mostly resamples the same few
MIN_DM = 30  # the test's normal approximation is poor in smaller samples
REPS = 2000
_SEED = 20261227

Stat = Literal["bias", "mae", "rmse"]


@dataclass(frozen=True)
class ErrorSummary:
    n: int
    bias: float
    mae: float
    rmse: float
    median_ae: float


@dataclass(frozen=True)
class Direction:
    n: int  # forecasts of a change whose outcome also changed
    hits: int
    no_change: int  # left out: the forecast or the outcome did not move


@dataclass(frozen=True)
class DmTest:
    statistic: float  # below zero: the first set of losses is smaller
    p_value: float
    n: int
    lags: int


def error_summary(errors: Sequence[float]) -> ErrorSummary | None:
    if len(errors) < MIN_METRIC:
        return None
    e = np.asarray(errors, dtype=float)
    size = np.abs(e)
    return ErrorSummary(len(e), float(e.mean()), float(size.mean()), float(math.sqrt(float((e**2).mean()))),
                        float(np.median(size)))  # fmt: skip


def directional(pairs: Sequence[tuple[float, float]]) -> Direction:
    """`pairs`: (forecast, actual), each as a change from the last figure known when the forecast was made."""
    moved = [(f, a) for f, a in pairs if f != 0 and a != 0]
    return Direction(len(moved), sum((f > 0) == (a > 0) for f, a in moved), len(pairs) - len(moved))


def block_length(n: int, overlap: int) -> int:
    """Long enough for the overlap of multi-quarter forecasts, else the usual cube root of the sample."""
    return min(n, max(math.ceil(round(n ** (1 / 3), 9)), overlap, 1))


def bootstrap_interval(
    errors: Sequence[float], stat: Stat, block: int, *, reps: int = REPS, level: float = 0.95
) -> tuple[float, float] | None:
    """Percentile interval from a circular block bootstrap, with a fixed seed so a page reads the same twice.

    Blocks keep neighbouring errors together, because errors of overlapping forecasts are correlated."""
    e = np.asarray(errors, dtype=float)
    n = len(e)
    if n < MIN_INTERVAL:
        return None
    rng = np.random.default_rng(_SEED)
    starts = rng.integers(0, n, size=(reps, math.ceil(n / block)))
    index = (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :n] % n
    draws = e[index]
    if stat == "bias":
        values = draws.mean(axis=1)
    elif stat == "mae":
        values = np.abs(draws).mean(axis=1)
    else:
        values = np.sqrt((draws**2).mean(axis=1))
    lo, hi = np.quantile(values, [(1 - level) / 2, (1 + level) / 2])
    return float(lo), float(hi)


def long_run_variance(x: Sequence[float], lags: int) -> float:
    """Variance of the mean times n, with equal weight on the autocovariances up to `lags`."""
    v = np.asarray(x, dtype=float)
    c, n = v - v.mean(), len(v)
    total = float(c @ c) / n
    for k in range(1, lags + 1):
        total += 2 * float(c[k:] @ c[:-k]) / n
    return total


def diebold_mariano(differential: Sequence[float], horizon: int) -> DmTest | None:
    """Equal accuracy of two forecasts, from the loss differences of matched targets in time order.

    With the small-sample correction of Harvey, Leybourne and Newbold (1997). `horizon` is the number of quarters a
    forecast spans, so `horizon - 1` autocovariances are used. None when the sample is small or the variance estimate
    is not positive. Not valid for nested models estimated on the same data."""
    d = np.asarray(differential, dtype=float)
    n, h = len(d), max(1, horizon)
    if n < MIN_DM or h > n // 3:
        return None
    variance = long_run_variance(d, h - 1)
    if variance <= 1e-12:
        return None
    correction = (n + 1 - 2 * h + h * (h - 1) / n) / n
    statistic = float(d.mean()) / math.sqrt(variance / n) * math.sqrt(correction)
    return DmTest(statistic, student_t_two_sided(statistic, n - 1), n, h - 1)


def student_t_two_sided(t: float, df: int) -> float:
    """P(|T| >= |t|), through the regularised incomplete beta function."""
    return _incomplete_beta(df / 2, 0.5, df / (df + t * t))


def _incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))  # fmt: skip
    if x < (a + 1) / (a + b + 2):
        return front * _fraction(a, b, x) / a
    return 1 - front * _fraction(b, a, 1 - x) / b


def _fraction(a: float, b: float, x: float) -> float:
    """The continued fraction of the incomplete beta function, by Lentz's method."""
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    total = d
    for m in range(1, 300):
        for step in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 + step * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + step / c
            c = c if abs(c) > tiny else tiny
            total *= c * d
        if abs(c * d - 1) < 1e-14:
            break
    return total
