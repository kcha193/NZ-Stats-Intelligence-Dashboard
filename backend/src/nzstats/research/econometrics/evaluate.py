"""What the backtest shows, and what may be said about it (Phase 5B). Rules and thresholds are those of the design.

Every comparison is paired: all models on the same quarters. A model that failed at one origin leaves the comparison; the
quarters stay. An error is forecast minus result.
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np

from nzstats.research.econometrics import design
from nzstats.research.econometrics.backtest import Record
from nzstats.research.econometrics.data import Dataset
from nzstats.research.econometrics.models import BENCHMARKS, spec
from nzstats.research.intelligence.metrics import (
    MIN_INTERVAL,
    REPS,
    ErrorSummary,
    block_length,
    diebold_mariano,
    error_summary,
    long_run_variance,
)
from nzstats.stats.periods import add_months

log = logging.getLogger(__name__)
score = error_summary
Status = Literal["benchmark", "experimental", "candidate", "proven"]
Key = tuple[design.Target, design.Horizon]
# For (target, origin, model): the error of each quarter's stored nowcast, made before its result came out.
Prospective = Mapping[tuple[str, str, str], Mapping[str, float]]
_SEED = 20261228
_NESTS_THE_MEAN = ("bridge", "midas", "factor", "regularised")


@dataclass(frozen=True)
class Coverage:
    n: int
    hits: int
    width: float  # average full width

    @property
    def shown(self) -> bool:
        if self.n < design.MIN_COVERAGE_TARGETS:
            return False
        low, high = coverage_band(self.n)
        return low <= self.hits <= high


@dataclass(frozen=True)
class ModelResult:
    model: str
    status: Status
    reasons: tuple[str, ...]  # fixed codes: why it stays experimental
    development: ErrorSummary | None
    calm: ErrorSummary | None  # without the exceptional quarters
    holdout: ErrorSummary | None
    ratio: float | None  # RMSE against the reference, development sample
    ratio_interval: tuple[float, float] | None
    calm_ratio: float | None
    holdout_ratio: float | None
    r2: float | None  # against the training mean, development sample
    holdout_r2: float | None
    wins: int  # development quarters with a smaller error than the reference
    direction: tuple[int, int]  # right, of those where forecast and result both moved
    dm_p: float | None
    holm_p: float | None
    cw_p: float | None
    better: bool  # the only case in which "better than the reference" may be written
    coverage: Coverage | None
    half_width: float | None  # for the next forecast; None where the interval may not be shown


@dataclass(frozen=True)
class Cell:
    """One target at one origin."""

    reference: str
    headline: str
    models: Mapping[str, ModelResult]
    splits: Mapping[str, dict]
    rolling: Mapping[str, list[tuple[str, float]]]
    development: tuple[str, str]
    holdout: tuple[str, str] | None
    steps: int
    actual: Mapping[str, float]  # the results, by quarter
    errors: Mapping[
        str, Mapping[str, float]
    ]  # by model and quarter; also for a model that is incomplete


# --- statistics -----------------------------------------------------------------------------------------------------


def holm(p: Mapping[str, float]) -> dict[str, float]:
    """p-values adjusted for the number of comparisons, Holm (1979)."""
    out, worst = {}, 0.0
    for i, (name, value) in enumerate(sorted(p.items(), key=lambda x: x[1])):
        worst = max(worst, min(1.0, value * (len(p) - i)))
        out[name] = worst
    return out


def clark_west(small: Sequence[float], large: Sequence[float], *, lags: int) -> float | None:
    """One-sided p-value that the larger model predicts better in population, given the errors of nested models.

    It asks another question than a lower RMSE: a larger model can carry information and still forecast worse in a sample."""
    s, g = np.asarray(small, dtype=float), np.asarray(large, dtype=float)
    adjusted = s**2 - (g**2 - (s - g) ** 2)
    if len(adjusted) < design.MIN_DEVELOPMENT:
        return None
    variance = long_run_variance(adjusted, lags)
    if variance <= 1e-12:
        return None
    return 0.5 * math.erfc(float(adjusted.mean()) / math.sqrt(variance / len(adjusted)) / math.sqrt(2))  # fmt: skip


def ratio_interval(model: np.ndarray, reference: np.ndarray, steps: int) -> tuple[float, float] | None:  # fmt: skip
    """95% interval for the RMSE ratio, from a circular block bootstrap of the paired errors."""
    n = len(model)
    if n < MIN_INTERVAL or not (reference**2).sum():
        return None
    block = block_length(n, steps)
    starts = np.random.default_rng(_SEED).integers(0, n, size=(REPS, math.ceil(n / block)))
    index = (starts[:, :, None] + np.arange(block)).reshape(REPS, -1)[:, :n] % n
    below = (reference[index] ** 2).mean(axis=1)
    ratios = np.sqrt((model[index] ** 2).mean(axis=1)[below > 0] / below[below > 0])
    low, high = np.quantile(ratios, [0.025, 0.975])
    return float(low), float(high)


def coverage_band(n: int) -> tuple[int, int]:
    """The central 95% of how many of `n` intervals cover, if each covers with the stated probability."""
    p, total, low, high = design.INTERVAL_LEVEL, 0.0, 0, n
    found = False
    for k in range(n + 1):
        total += math.comb(n, k) * p**k * (1 - p) ** (n - k)
        if not found and total >= 0.025:
            low, found = k, True
        if total >= 0.975:
            high = k
            break
    return low, high


def half_width(errors: Sequence[float]) -> float | None:
    """The split conformal half width from past errors, or None when there are too few."""
    rank = math.ceil((len(errors) + 1) * design.INTERVAL_LEVEL)
    if len(errors) < design.MIN_INTERVAL_ERRORS or rank > len(errors):
        return None
    return float(sorted(abs(e) for e in errors)[rank - 1])


def interval_path(target: design.Target, errors: Sequence[tuple[str, float, date]]) -> list[tuple[str, float]]:  # fmt: skip
    """The half width each quarter would have had: from errors of results that were out at its origin."""
    out = []
    for quarter, _, origin in errors:
        past = [e for q, e, _ in errors if design.available_on(design.TARGETS[target], q) <= origin]
        if (w := half_width(past)) is not None:
            out.append((quarter, w))
    return out


# --- one target at one origin ---------------------------------------------------------------------------------------


def _ratio(a: ErrorSummary | None, b: ErrorSummary | None) -> float | None:
    return a.rmse / b.rmse if a and b and b.rmse > 0 else None


def _reasons(family: str, development: ErrorSummary | None, holdout: ErrorSummary | None, ratios: tuple[float | None, ...]) -> tuple[str, ...]:  # fmt: skip
    out = ["diagnostic"] if family == "diagnostic" else []
    whole, calm, held = ratios
    if development is None or development.n < design.MIN_DEVELOPMENT:
        out.append("too_few")
    # A ratio that does not exist (too few quarters, or a rule without error) fails the test, but it is not a worse result.
    if None in (whole, calm) or (holdout is not None and held is None):
        out.append("not_comparable")
    if whole is not None and whole >= 1:
        out.append("worse_development")
    if calm is not None and calm >= 1:
        out.append("worse_without_exceptional")
    if holdout is None:
        out.append("no_holdout")
    elif held is not None and held >= 1:
        out.append("worse_holdout")
    return tuple(out)


def headline(models: Mapping[str, ModelResult], reference: str) -> str:
    """The model that passed with the smallest error outside the exceptional quarters, else the reference."""

    def calm(m: str) -> float:
        s = models[m].calm
        return s.rmse if s else math.inf

    allowed = [m for m, r in models.items() if r.status in ("candidate", "proven")]
    if "ens_mean" in models:
        limit = (1 - design.COMPLEX_ENSEMBLE_GAIN) * calm("ens_mean")
        allowed = [m for m in allowed if m not in ("ens_weighted", "ens_shrunk") or calm(m) <= limit]  # fmt: skip
    return min(allowed, key=calm) if allowed else reference


def _cell(target: design.Target, horizon: design.Horizon, held: Mapping[str, dict[str, Record]],
          prospective: Prospective, labels: Mapping[str, frozenset[str]]) -> Cell | None:  # fmt: skip
    """None when nothing can be chosen or compared: no quarter of the development years, or no benchmark for every quarter."""
    quarters = sorted({q for r in held.values() for q in r})
    complete = {m: r for m, r in held.items() if len(r) == len(quarters)}
    benchmarks = [m for m in BENCHMARKS[target] if m in complete]
    if quarters[0] >= design.HOLDOUT_FROM or not benchmarks:
        what = "no benchmark for every quarter" if not benchmarks else "no result in the development years"  # fmt: skip
        log.warning("%s at %s is not evaluated: %s", target, horizon, what)
        return None
    errors = {m: np.array([r[q].error for q in quarters]) for m, r in complete.items()}
    early = np.array([q < design.HOLDOUT_FROM for q in quarters])
    calm = early & np.array([not design.is_exceptional(q) for q in quarters])
    steps = max(r.steps for r in next(iter(complete.values())).values())
    reference = min(benchmarks, key=lambda m: float(np.square(errors[m][early]).mean()))
    ref = errors[reference]
    dm = {}
    for m, e in errors.items():
        if spec(target, m).family not in ("benchmark", "diagnostic"):
            test = diebold_mariano(e[early] ** 2 - ref[early] ** 2, steps)
            if test is not None:
                dm[m] = test
    adjusted = holm({m: t.p_value for m, t in dm.items()})
    summaries = {m: tuple(score(e[k]) for k in (early, calm, ~early)) for m, e in errors.items()}
    naive = complete.get("last")
    out: dict[str, ModelResult] = {}
    for m in held:
        family = spec(target, m).family
        if m not in complete:
            out[m] = ModelResult(m, "benchmark" if family == "benchmark" else "experimental", ("incomplete",), None, None, None, None,
                                 None, None, None, None, None, 0, (0, 0), None, None, None, False, None, None)  # fmt: skip
            continue
        e, (dev, quiet, late) = errors[m], summaries[m]
        ratios = tuple(_ratio(s, r) for s, r in zip(summaries[m], summaries[reference], strict=True))  # fmt: skip
        reasons = () if family == "benchmark" else _reasons(family, dev, late, ratios)
        status: Status = "benchmark" if family == "benchmark" else "experimental" if reasons else "candidate"  # fmt: skip
        if status == "candidate":
            own, other = (prospective.get((target, horizon, x), {}) for x in (m, reference))
            both = own.keys() & other.keys()
            if len(both) >= design.MIN_PROSPECTIVE and sum(own[q] ** 2 for q in both) < sum(other[q] ** 2 for q in both):  # fmt: skip
                status = "proven"
        r2 = [None, None]
        if "mean" in errors:
            for i, part in enumerate((early, ~early)):
                if part.sum() >= 8 and (total := float(np.square(errors["mean"][part]).sum())) > 0:
                    r2[i] = 1 - float(np.square(e[part]).sum()) / total
        moved = [(r.value - naive[q].value, r.actual - naive[q].value) for q, r in complete[m].items() if naive and q < design.HOLDOUT_FROM]  # fmt: skip
        moved = [(a, b) for a, b in moved if a and b]
        origins = [(q, float(x), date.fromisoformat(complete[m][q].origin)) for q, x in zip(quarters, e, strict=True)]  # fmt: skip
        widths, size = interval_path(target, origins), {q: abs(x) for q, x, _ in origins}
        coverage = Coverage(len(widths), sum(size[q] <= w for q, w in widths), 2 * float(np.mean([w for _, w in widths]))) if widths else None  # fmt: skip
        nests = family in _NESTS_THE_MEAN and "mean" in errors
        out[m] = ModelResult(
            m, status, reasons, dev, quiet, late, ratios[0],
            None if m == reference else ratio_interval(e[early], ref[early], steps), ratios[1], ratios[2], r2[0], r2[1],
            int((np.abs(e[early]) < np.abs(ref[early])).sum()), (sum((a > 0) == (b > 0) for a, b in moved), len(moved)),
            dm[m].p_value if m in dm else None, adjusted.get(m),
            clark_west(errors["mean"][early], e[early], lags=steps - 1) if nests else None,
            m in adjusted and adjusted[m] < design.SIGNIFICANCE and dm[m].statistic < 0,
            coverage, (half_width(list(e)) or None) if coverage and coverage.shown else None,  # a width of zero claims certainty
        )  # fmt: skip
    splits = {}
    for name, members in labels.items():
        inside = np.array([q in members for q in quarters])
        n = int(inside.sum())
        splits[name] = {"n": n, "rmse": {m: s.rmse for m, e in errors.items() if (s := score(e[inside]))}}  # fmt: skip
    k = design.ROLLING_EVALUATION
    rolling = {m: [(quarters[i], float(np.sqrt(np.square(e[i - k + 1 : i + 1]).mean()))) for i in range(k - 1, len(e))]
               for m, e in errors.items()}  # fmt: skip
    dev_quarters = [q for q in quarters if q < design.HOLDOUT_FROM]
    late_quarters = [q for q in quarters if q >= design.HOLDOUT_FROM]
    return Cell(reference, headline(out, reference), out, splits, rolling, (dev_quarters[0], dev_quarters[-1]),
                (late_quarters[0], late_quarters[-1]) if late_quarters else None, steps,
                {q: next(r[q].actual for r in held.values() if q in r) for q in quarters},
                {m: {q: x.error for q, x in sorted(r.items())} for m, r in held.items()})  # fmt: skip


def period_labels() -> dict[str, frozenset[str]]:
    return {
        "2011 to 2019": frozenset(design.quarter_range(design.FIRST_TARGET, "2019-12")),
        "March 2020 to December 2021": frozenset(design.quarter_range(*design.EXCEPTIONAL)),
    }


def condition_labels(data: Dataset) -> dict[str, frozenset[str]]:
    """Kinds of quarter, from the newest figures. For reporting errors only: no model reads them."""
    gdp, index, rate = (data.newest(k) for k in (design.GDP, design.CPI, design.CASH_RATE))
    return period_labels() | {
        "GDP falling": frozenset(q for q, v in gdp.items() if v < 0),
        "Annual inflation above 3%": frozenset(q for q, v in index.items() if (b := index.get(add_months(q, -12))) and 100 * (v / b - 1) > 3),
        "Cash rate above a year before": frozenset(q for q, v in rate.items() if (b := rate.get(add_months(q, -12))) is not None and v > b),
    }  # fmt: skip


def evaluate(records: Iterable[Record], *, prospective: Prospective | None = None,
             labels: Mapping[str, frozenset[str]] | None = None) -> dict[Key, Cell]:  # fmt: skip
    """Every cell of the records that can be judged: one target at one origin."""
    held: dict[Key, dict[str, dict[str, Record]]] = defaultdict(lambda: defaultdict(dict))
    for r in records:
        held[r.target, r.horizon][r.model][r.quarter] = r
    marks = labels if labels is not None else period_labels()
    cells = {(t, h): _cell(t, h, models, prospective or {}, marks) for (t, h), models in held.items()}  # fmt: skip
    return {k: c for k, c in cells.items() if c is not None}
