"""Bayesian models with exact answers (Phase 5C): conjugate normal regression, and a local level model with discount factors.

Every prior is stated in the design with its reason. No sampling is used, so there is no convergence to check; the closed forms are
checked against numerical integration and a second implementation in `benchmarks/inflation/`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation import design


@dataclass(frozen=True)
class StudentT:
    """A predictive distribution: location, scale and degrees of freedom."""

    mean: float
    scale: float
    df: float


@dataclass(frozen=True)
class Posterior:
    mean: np.ndarray
    cov: np.ndarray  # of the coefficients, in units of the error variance
    a: float
    b: float

    def predict(self, x: np.ndarray) -> StudentT:
        return StudentT(float(x @ self.mean), float(np.sqrt(self.b / self.a * (1 + x @ self.cov @ x))), 2 * self.a)  # fmt: skip


def error_prior(scale: float = 1.0) -> tuple[float, float]:
    """Inverse gamma (a, b) with the design's degrees of freedom and mean variance."""
    a = design.PRIOR_DF / 2
    return a, (design.PRIOR_SD * scale) ** 2 * (a - 1)


def regression(x: np.ndarray, y: np.ndarray, mean: Sequence[float], sd: Sequence[float]) -> Posterior:  # fmt: skip
    """y = x b + e with b | v ~ N(mean, v V0) and v ~ IG(a, b). V0 makes the prior spread `sd` at the prior mean of v."""
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise NotEnoughData("a figure of the regression is missing")
    a0, b0 = error_prior()
    m0, precision = np.asarray(mean, float), np.diag((b0 / (a0 - 1)) / np.asarray(sd, float) ** 2)
    post = precision + x.T @ x
    m = np.linalg.solve(post, precision @ m0 + x.T @ y)
    # The same sum of squares as y'y + m0'P0m0 - m'Pm, written so that rounding cannot make it negative.
    resid, shift = y - x @ m, m - m0
    b = b0 + float(resid @ resid + shift @ precision @ shift) / 2
    return Posterior(m, np.linalg.inv(post), a0 + len(y) / 2, b)


def local_level(series: Sequence[float | None], steps: int) -> StudentT:
    """The forecast `steps` ahead of a level that drifts; a missing figure (None) only lets the level drift."""
    if sum(v is not None for v in series) < design.MIN_QUARTERS:
        raise NotEnoughData("too few figures for a level")
    level, s, n = 0.0, design.PRIOR_SD**2, design.PRIOR_DF
    c = s
    for value in series:
        r = c / design.LEVEL_DISCOUNT
        n_prior = design.VARIANCE_DISCOUNT * n
        if value is None:
            c, n = r, n_prior
            continue
        q = r + s
        error, gain = value - level, r / q
        n = n_prior + 1
        s_new = s * (n_prior + error**2 / q) / n
        level += gain * error
        c = s_new / s * (r - gain**2 * q)
        s = s_new
    ahead = c / design.LEVEL_DISCOUNT**steps
    return StudentT(level, float(np.sqrt(ahead + s)), design.VARIANCE_DISCOUNT**steps * n)
