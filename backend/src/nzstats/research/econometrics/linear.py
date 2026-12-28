"""Small linear estimators (Phase 5B). Pure: arrays in, a fit out. Scaling uses only the rows given.

A penalised fit minimises, on standardised data, mean squared error / 2 + penalty * (mixing * |b| + (1 - mixing) / 2 * b^2),
which is how scikit-learn writes it, so the two can be compared.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics import design
from nzstats.research.econometrics.errors import NotEnoughData

_SWEEPS, _TOL = 2000, 1e-10


@dataclass(frozen=True)
class Fit:
    intercept: float  # the forecast at the mean of every predictor
    coef: np.ndarray
    centre: np.ndarray

    def contributions(self, x: np.ndarray) -> np.ndarray:
        """How far each predictor moves the forecast away from the training mean."""
        return self.coef * (x - self.centre)

    def predict(self, x: np.ndarray) -> float:
        return float(self.intercept + self.contributions(x).sum())


def _scale(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(standard deviations with 1 for a constant column, which columns vary)."""
    sd = x.std(axis=0)
    varies = sd > 1e-9 * np.maximum(1.0, np.abs(x).max(axis=0, initial=0.0))
    return np.where(varies, sd, 1.0), varies


def ols(x: np.ndarray, y: np.ndarray) -> Fit:
    centre, (sd, varies) = x.mean(axis=0), _scale(x)
    z = (x - centre) / sd * varies
    b = np.linalg.lstsq(z, y - y.mean(), rcond=1e-8)[0] if x.shape[1] else np.zeros(0)
    return Fit(float(y.mean()), b / sd * varies, centre)


def penalised(x: np.ndarray, y: np.ndarray, penalty: float, mixing: float) -> Fit:
    b = _paths(x, y, np.array([penalty]), mixing)[0]
    return Fit(float(y.mean()), b, x.mean(axis=0))


def _shrink(gram: np.ndarray, cross: np.ndarray, l1: float, l2: float, start: np.ndarray) -> np.ndarray:  # fmt: skip
    """The minimum itself: coordinate descent finds which coefficients are not zero, and their equations are then solved."""
    b, scale = start.copy(), np.diag(gram) + l2
    for _ in range(_SWEEPS):
        used = np.flatnonzero(b)
        try:
            exact = np.zeros(len(b))
            exact[used] = np.linalg.solve(gram[np.ix_(used, used)] + l2 * np.eye(len(used)), cross[used] - l1 * np.sign(b[used]))  # fmt: skip
            slack = np.abs(cross - gram @ exact)
            slack[used] = 0.0
            if (exact[used] * b[used] > 0).all() and (slack <= l1 + 1e-12).all():
                return exact
        except np.linalg.LinAlgError:
            pass  # two predictors in use are copies of each other: plain descent still converges
        before = b.copy()
        for j in np.flatnonzero(np.diag(gram) > 0):
            partial = float(cross[j] - gram[j] @ b + gram[j, j] * b[j])
            b[j] = math.copysign(max(abs(partial) - l1, 0.0), partial) / scale[j]
        if np.abs(b - before).max(initial=0.0) < _TOL:
            break
    return b


def _paths(x: np.ndarray, y: np.ndarray, penalties: np.ndarray, mixing: float) -> np.ndarray:
    """Coefficients in the units of the data, one row for each penalty."""
    n, p = x.shape
    centre, (sd, varies) = x.mean(axis=0), _scale(x)
    spread = float(y.std()) or 1.0
    z, t = (x - centre) / sd * varies, (y - y.mean()) / spread
    gram, cross = z.T @ z / n, z.T @ t / n
    if mixing == 0:
        b = np.stack([np.linalg.solve(gram + lam * np.eye(p), cross) for lam in penalties])
    else:
        order = np.argsort(-penalties)  # from the strongest, each starting where the last one ended
        b, now = np.zeros((len(penalties), p)), np.zeros(p)
        for i in order:
            now = _shrink(gram, cross, float(penalties[i]) * mixing, float(penalties[i]) * (1 - mixing), now)  # fmt: skip
            b[i] = now
    return b * spread / sd * varies


def grid(mixing: float) -> np.ndarray:
    low, high, count = design.RIDGE_GRID if mixing == 0 else design.L1_GRID
    return np.geomspace(low, high, count)


def choose_penalty(x: np.ndarray, y: np.ndarray, mixing: float, *, gap: int) -> float:
    """Expanding one-step validation over the last rows. A row learns only from rows whose result was out when it was
    forecast: those at least `gap` rows earlier."""
    penalties = grid(mixing)
    loss = np.zeros(len(penalties))
    tested = range(max(len(y) - design.VALIDATION_ROWS, gap + 2), len(y))
    if not tested:  # every loss would be zero, and the weakest penalty would win unseen
        raise NotEnoughData("too few rows to choose a penalty")
    for i in tested:
        past_x, past_y = x[: i - gap + 1], y[: i - gap + 1]
        b = _paths(past_x, past_y, penalties, mixing)
        loss += (y[i] - past_y.mean() - b @ (x[i] - past_x.mean(axis=0))) ** 2
    return float(penalties[int(np.argmin(loss))])


def keep_rows(y: np.ndarray, mads: float | None = design.OUTLIER_MADS) -> np.ndarray:
    """Which training rows to learn from: those whose target is not far from the training median."""
    away = np.abs(y - np.median(y))
    spread = float(np.median(away)) * design.MAD_SCALE
    if mads is None or spread == 0:
        return np.ones(len(y), dtype=bool)
    return away <= mads * spread


def best_order(lags: np.ndarray, y: np.ndarray) -> int:
    """How many of the first columns to use, by the Bayesian information criterion, all on the same rows."""
    n, scores = len(y), []
    for p in range(1, lags.shape[1] + 1):
        fit = ols(lags[:, :p], y)
        rss = float(np.sum((y - fit.intercept - (lags[:, :p] - fit.centre) @ fit.coef) ** 2))
        scores.append(n * math.log(max(rss / n, 1e-12)) + (p + 1) * math.log(n))
    return int(np.argmin(scores)) + 1
