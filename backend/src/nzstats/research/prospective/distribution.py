"""Forecast distributions from past errors (Phase 5C, design section 7).

A residual is result minus forecast, of the same model at the same origin, for results that were out when the forecast was made.
Callers choose the residuals; nothing here looks at a date. No family claims a guarantee: forecast errors depend on each other and
change with the times, so a range is worth what its record shows.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from statistics import NormalDist

import numpy as np

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation.bayes import StudentT
from nzstats.research.intelligence.metrics import student_t_two_sided

LEVELS = (0.5, 0.8, 0.95)
QUANTILES = (0.025, 0.1, 0.25, 0.5, 0.75, 0.9, 0.975)
MIN_ERRORS = {0.5: 20, 0.8: 20, 0.95: 40}
FAMILIES = ("empirical", "gaussian", "student_t", "robust", "conformal", "adaptive")
WITH_CDF = (
    "empirical",
    "gaussian",
    "student_t",
)  # these give a whole distribution, not only ranges
STUDENT_DF = 5.0
MAD_SCALE = 1.4826
ADAPTIVE_STEP = 0.05
_NORMAL = NormalDist()


@dataclass(frozen=True)
class Distribution:
    family: str
    quantiles: Mapping[float, float]  # only those the number of errors allows
    cdf: Callable[[float], float] | None = None
    crps: Callable[[float], float] | None = None

    def range(self, level: float) -> tuple[float, float] | None:
        low, high = tail(level)
        if low not in self.quantiles or high not in self.quantiles:
            return None
        return self.quantiles[low], self.quantiles[high]


def tail(level: float) -> tuple[float, float]:
    low = round((1 - level) / 2, 3)
    return low, round(1 - low, 3)


def checked(quantiles: Mapping[float, float]) -> dict[float, float]:
    """The quantiles in order. Ones that are not finite or cross mean the distribution is wrong: it is dropped, never sorted into shape."""
    out = dict(sorted(quantiles.items()))
    values = list(out.values())
    if not all(map(math.isfinite, values)) or any(b < a for a, b in zip(values, values[1:], strict=False)):  # fmt: skip
        raise NotEnoughData("the quantiles of a distribution cross")
    return out


def allowed(n: int) -> tuple[float, ...]:
    return tuple(level for level in LEVELS if n >= MIN_ERRORS[level])


# --- Student's t ----------------------------------------------------------------------------------------------------


def t_cdf(x: float, df: float) -> float:
    half = student_t_two_sided(x, df) / 2  # type: ignore[arg-type]
    return 1 - half if x > 0 else half


@lru_cache(maxsize=4096)
def t_quantile(q: float, df: float) -> float:
    if q == 0.5:
        return 0.0
    if q < 0.5:
        return -t_quantile(round(1 - q, 12), df)
    low, high = 0.0, 1.0
    while t_cdf(high, df) < q:
        high *= 2
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if t_cdf(mid, df) < q else (low, mid)
    return (low + high) / 2


def t_crps(y: float, t: StudentT) -> float:
    """Closed form for a located and scaled t with more than one degree of freedom (Jordan, Krüger and Lerch 2019)."""
    z, v = (y - t.mean) / t.scale, t.df
    log_beta = lambda a, b: math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)  # noqa: E731
    density = math.exp(-log_beta(0.5, v / 2) - math.log(v) / 2 - (v + 1) / 2 * math.log1p(z * z / v))  # fmt: skip
    spread = 2 * math.sqrt(v) / (v - 1) * math.exp(log_beta(0.5, v - 0.5) - 2 * log_beta(0.5, v / 2))  # fmt: skip
    return t.scale * (z * (2 * t_cdf(z, v) - 1) + 2 * density * (v + z * z) / (v - 1) - spread)


def t_scale(residuals: np.ndarray, df: float = STUDENT_DF) -> float:
    """The maximum likelihood scale around zero, by the usual reweighting."""
    s2 = float(np.mean(residuals**2))
    for _ in range(500):
        new = float(np.mean((df + 1) * residuals**2 / (df + residuals**2 / s2))) if s2 > 0 else 0.0
        if abs(new - s2) <= 1e-13 * max(s2, 1e-300):
            return math.sqrt(new)
        s2 = new
    raise NotEnoughData("the scale of a distribution was not found")


def of_t(t: StudentT, family: str, levels: Sequence[float] = LEVELS) -> Distribution:
    q = {p: t.mean + t.scale * t_quantile(p, t.df) for p in _wanted(levels)}
    return Distribution(family, checked(q), lambda y: t_cdf((y - t.mean) / t.scale, t.df), lambda y: t_crps(y, t))  # fmt: skip


# --- the families ---------------------------------------------------------------------------------------------------


def _wanted(levels: Sequence[float]) -> list[float]:
    return sorted({0.5, *(p for level in levels for p in tail(level))})


def _gaussian(value: float, scale: float, family: str, levels: Sequence[float]) -> Distribution:
    normal = NormalDist(value, scale)

    def crps(y: float) -> float:
        z = (y - value) / scale
        return scale * (z * (2 * _NORMAL.cdf(z) - 1) + 2 * _NORMAL.pdf(z) - 1 / math.sqrt(math.pi))

    return Distribution(family, checked({p: normal.inv_cdf(p) if p != 0.5 else value for p in _wanted(levels)}), normal.cdf, crps)  # fmt: skip


def _empirical(value: float, r: np.ndarray, levels: Sequence[float]) -> Distribution:
    draws = np.sort(value + r)
    n = len(draws)
    # Half the mean distance between two draws, from the sorted values.
    inner = float(((2 * np.arange(1, n + 1) - n - 1) * draws).sum()) / n**2
    return Distribution(
        "empirical",
        checked({p: float(np.quantile(draws, p)) for p in _wanted(levels)}),
        lambda y: float(np.searchsorted(draws, y, side="left") + np.searchsorted(draws, y, side="right")) / (2 * n),
        lambda y: float(np.abs(draws - y).mean()) - inner,
    )  # fmt: skip


def _width(size: np.ndarray, level: float) -> float:
    """The split conformal half width: the ceil((n + 1) x level)-th smallest absolute error."""
    rank = math.ceil((len(size) + 1) * level - 1e-9)
    if rank > len(size):
        raise NotEnoughData("too few errors for this level")
    return float(np.sort(size)[max(rank, 1) - 1])


def _adaptive_level(size: np.ndarray, level: float) -> float:
    """The level after each past result moved it: up after a miss, down after a hit (Gibbs and Candès 2021)."""
    now = level
    for i in range(MIN_ERRORS[level], len(size)):
        rank = min(math.ceil((i + 1) * now - 1e-9), i)
        miss = size[i] > np.sort(size[:i])[max(rank, 1) - 1]
        now = min(max(now + ADAPTIVE_STEP * (float(miss) - (1 - level)), 0.0), 1.0)
    return now


def _symmetric(value: float, widths: Mapping[float, float], family: str) -> Distribution:
    out = {0.5: value}
    for level, w in widths.items():
        low, high = tail(level)
        out[low], out[high] = value - w, value + w
    return Distribution(family, checked(out))


def build(family: str, value: float, residuals: Sequence[float]) -> Distribution:
    """The distribution of the result, given a forecast and past results minus their forecasts, oldest first."""
    r = np.asarray(residuals, dtype=float)
    levels = allowed(len(r))
    if not levels:
        raise NotEnoughData("too few past errors for a range")
    if not np.isfinite(r).all() or not math.isfinite(value):
        raise NotEnoughData("a past error is not a number")
    size = np.abs(r)
    if family == "empirical":
        return _empirical(value, r, levels)
    if family == "conformal":
        return _symmetric(value, {level: _width(size, level) for level in levels}, family)
    if family == "adaptive":
        n = len(size)
        ranks = {level: min(max(math.ceil((n + 1) * _adaptive_level(size, level) - 1e-9), 1), n) for level in levels}  # fmt: skip
        return _symmetric(value, {level: float(np.sort(size)[k - 1]) for level, k in ranks.items()}, family)  # fmt: skip
    if family == "student_t":
        scale = t_scale(r)
        if scale > 0:
            return of_t(StudentT(value, scale, STUDENT_DF), family, levels)
    if family in ("gaussian", "robust"):
        scale = float(np.sqrt((r**2).mean())) if family == "gaussian" else MAD_SCALE * float(np.median(size))  # fmt: skip
        if scale > 0:
            return _gaussian(value, scale, family, levels)
    raise NotEnoughData("past errors have no spread")
