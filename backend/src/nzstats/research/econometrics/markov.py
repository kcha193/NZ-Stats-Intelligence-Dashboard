"""Gaussian hidden Markov models with a few states, and least-squares change points (Phase 5B). Pure.

States are ordered by mean. `filtered` uses the past and present of a date, `smoothed` also its future, so only the first
may be called what was known then. With `ar`, the last figure enters the mean with one coefficient for all states.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

_ITERATIONS, _TOL = 500, 1e-8
_MIN_SD = 0.25  # of the sample's own standard deviation: a state must not shrink onto one figure


@dataclass(frozen=True)
class Hmm:
    means: np.ndarray  # with `ar`, the intercepts
    sds: np.ndarray
    transition: np.ndarray
    start: np.ndarray
    phi: float
    ar: bool
    loglik: float


@dataclass(frozen=True)
class Filtered:
    probabilities: np.ndarray
    loglik: float


def _density(y: np.ndarray, m: Hmm) -> np.ndarray:
    now, base = (y[1:], m.phi * y[:-1]) if m.ar else (y, np.zeros(len(y)))
    away = (now[:, None] - base[:, None] - m.means) / m.sds
    return np.maximum(np.exp(-0.5 * away**2) / (m.sds * math.sqrt(2 * math.pi)), 1e-300)


def _forward(dens: np.ndarray, m: Hmm) -> tuple[np.ndarray, np.ndarray]:
    alpha, scale = np.empty_like(dens), np.empty(len(dens))
    prior = m.start
    for t, d in enumerate(dens):
        joint = prior * d
        scale[t] = joint.sum()
        alpha[t] = joint / scale[t]
        prior = alpha[t] @ m.transition
    return alpha, scale


def filtered(y: np.ndarray, m: Hmm) -> Filtered:
    alpha, scale = _forward(_density(y, m), m)
    return Filtered(alpha, float(np.log(scale).sum()))


def _backward(dens: np.ndarray, scale: np.ndarray, m: Hmm) -> np.ndarray:
    beta = np.ones_like(dens)
    for t in range(len(dens) - 2, -1, -1):
        beta[t] = m.transition @ (dens[t + 1] * beta[t + 1]) / scale[t + 1]
    return beta


def smoothed(y: np.ndarray, m: Hmm) -> np.ndarray:
    dens = _density(y, m)
    alpha, scale = _forward(dens, m)
    return alpha * _backward(dens, scale, m)


def _maximise(y: np.ndarray, m: Hmm, floor: float) -> Hmm:
    """One step of expectation maximisation."""
    dens = _density(y, m)
    alpha, scale = _forward(dens, m)
    beta = _backward(dens, scale, m)
    gamma = alpha * beta
    moves = np.einsum("ti,ij,tj->ij", alpha[:-1], m.transition, dens[1:] * beta[1:] / scale[1:, None])  # fmt: skip
    now, before = (y[1:], y[:-1]) if m.ar else (y, np.zeros(len(y)))
    weight = np.maximum(gamma.sum(axis=0), 1e-12)
    phi = m.phi
    if m.ar:
        w = gamma / m.sds**2
        rest = now[:, None] - m.means
        phi = float(np.clip((w * rest * before[:, None]).sum() / max((w * before[:, None] ** 2).sum(), 1e-12), -0.95, 0.95))  # fmt: skip
    level = now - phi * before
    means = gamma.T @ level / weight
    sds = np.sqrt(np.maximum((gamma * (level[:, None] - means) ** 2).sum(axis=0) / weight, floor**2))  # fmt: skip
    transition = moves / np.maximum(moves.sum(axis=1, keepdims=True), 1e-12)
    return Hmm(means, sds, transition, gamma[0], phi, m.ar, float(np.log(scale).sum()))


def fit(y: np.ndarray, states: int, *, ar: bool = False) -> Hmm:
    """Maximum likelihood from a few fixed starting points, so the same data always give the same model."""
    sd = float(y.std()) or 1.0
    if states == 1 and not ar:
        one = np.ones(1)
        m = Hmm(np.array([y.mean()]), np.array([sd]), np.ones((1, 1)), one, 0.0, False, 0.0)
        return replace(m, loglik=filtered(y, m).loglik)
    floor, best = _MIN_SD * sd, None
    for low in (0.05, 0.15, 0.3):
        cuts = np.linspace(low, 1 - low, states) if states > 1 else [0.5]
        for stay in (0.7, 0.9):
            off = (1 - stay) / max(states - 1, 1)
            m = Hmm(np.quantile(y, cuts), np.full(states, sd * 0.8), np.full((states, states), off) + np.eye(states) * (stay - off),
                    np.full(states, 1 / states), 0.0, ar, -math.inf)  # fmt: skip
            if states == 1:
                m = replace(m, transition=np.ones((1, 1)))
            for _ in range(_ITERATIONS):
                after = _maximise(y, m, floor)
                done = abs(after.loglik - m.loglik) < _TOL
                m = after
                if done:
                    break
            m = replace(m, loglik=filtered(y, m).loglik)
            if best is None or m.loglik > best.loglik + 1e-9:
                best = m
    assert best is not None
    order = np.argsort(best.means, kind="stable")
    return replace(best, means=best.means[order], sds=best.sds[order], start=best.start[order],
                   transition=best.transition[np.ix_(order, order)])  # fmt: skip


def bic(m: Hmm, n: int) -> float:
    k = len(m.means)
    parameters = 2 * k + k * (k - 1) + (k - 1) + (1 if m.ar else 0)
    return -2 * m.loglik + parameters * math.log(n)


def predictive_logscore(y: np.ndarray, following: float, m: Hmm) -> float:
    """Log density of the figure after `y`."""
    prior = filtered(y, m).probabilities[-1] @ m.transition
    away = (following - (m.phi * y[-1] if m.ar else 0.0) - m.means) / m.sds
    return math.log(max(float(prior @ (np.exp(-0.5 * away**2) / (m.sds * math.sqrt(2 * math.pi)))), 1e-300))  # fmt: skip


def change_points(y: np.ndarray, *, most: int = 4, shortest: int = 8) -> list[int]:
    """Where the mean changed: the first index of each new segment, by least squares, their number by BIC."""
    n = len(y)
    total, squares = np.concatenate([[0], np.cumsum(y)]), np.concatenate([[0], np.cumsum(y**2)])

    def cost(a: int, b: int) -> float:
        return float(squares[b] - squares[a] - (total[b] - total[a]) ** 2 / (b - a))

    best = {0: {b: (cost(0, b), []) for b in range(shortest, n + 1)}}
    for k in range(1, most + 1):
        row = {}
        for b in range((k + 1) * shortest, n + 1):
            options = [
                (best[k - 1][a][0] + cost(a, b), [*best[k - 1][a][1], a])
                for a in range(k * shortest, b - shortest + 1)
            ]
            row[b] = min(options)
        best[k] = row
    scores = {k: n * math.log(max(v[n][0] / n, 1e-12)) + (2 * k + 1) * math.log(n) for k, v in best.items() if n in v}  # fmt: skip
    chosen = min(scores, key=lambda k: (scores[k], k))
    return best[chosen][n][1]
