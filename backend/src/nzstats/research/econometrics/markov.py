"""Gaussian hidden Markov models with a few states, and least-squares change points (Phase 5B). Pure.

States are ordered by mean. `filtered` uses the past and present of a date, `smoothed` also its future, so only the first
may be called what was known then. With `ar`, the last figure enters the mean with one coefficient for all states.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

# Steps every start gets, how many of the best are then finished, their most steps, and when one has settled.
_FIRST_LOOK, _FINISHED, _ITERATIONS, _TOL = 60, 6, 400, 1e-5
_RANDOM_STARTS, _SEED = 30, 20261228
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


def _maximise(now: np.ndarray, before: np.ndarray, real: np.ndarray, p: dict[str, np.ndarray], floor: np.ndarray, ar: bool):  # fmt: skip
    """One step of expectation maximisation for a batch of samples (first axis). `real` marks what is not padding.

    Padding has density one, so it adds nothing to a likelihood and passes nothing back."""
    away = (now[:, :, None] - p["phi"][:, None, None] * before[:, :, None] - p["means"][:, None]) / p["sds"][:, None]  # fmt: skip
    dens = np.maximum(np.exp(-0.5 * away**2) / (p["sds"][:, None] * math.sqrt(2 * math.pi)), 1e-300)
    dens = np.where(real[:, :, None], dens, 1.0)
    n, move = now.shape[1], p["transition"]
    alpha, scale, prior = np.empty_like(dens), np.empty(now.shape), p["start"]
    for t in range(n):
        joint = prior * dens[:, t]
        scale[:, t] = joint.sum(axis=1)
        alpha[:, t] = joint / scale[:, t, None]
        prior = np.einsum("bi,bij->bj", alpha[:, t], move)
    beta = np.ones_like(dens)
    for t in range(n - 2, -1, -1):
        beta[:, t] = np.einsum("bij,bj->bi", move, dens[:, t + 1] * beta[:, t + 1]) / scale[:, t + 1, None]  # fmt: skip
    gamma = alpha * beta * real[:, :, None]
    ahead = dens[:, 1:] * beta[:, 1:] / scale[:, 1:, None] * real[:, 1:, None]
    moves = np.einsum("bti,bij,btj->bij", alpha[:, :-1], move, ahead)
    weight = np.maximum(gamma.sum(axis=1), 1e-12)
    phi = p["phi"]
    if ar:
        w = gamma / p["sds"][:, None] ** 2
        rest = now[:, :, None] - p["means"][:, None]
        above = (w * rest * before[:, :, None]).sum(axis=(1, 2))
        phi = np.clip(above / np.maximum((w * before[:, :, None] ** 2).sum(axis=(1, 2)), 1e-12), -0.95, 0.95)  # fmt: skip
    level = now - phi[:, None] * before
    means = np.einsum("btk,bt->bk", gamma, level) / weight
    spread = (gamma * (level[:, :, None] - means[:, None]) ** 2).sum(axis=1) / weight
    after = {"means": means, "sds": np.sqrt(np.maximum(spread, floor[:, None] ** 2)), "start": gamma[:, 0], "phi": phi,
             "transition": moves / np.maximum(moves.sum(axis=2, keepdims=True), 1e-12)}  # fmt: skip
    return after, np.log(scale).sum(axis=1)


def _starts(states: int) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Where each search begins: (quantiles of the sample for the means, spreads against the sample's, transitions).

    A few regular ones, then `_RANDOM_STARTS` from a fixed seed. The likelihood has several peaks, and states can differ in
    spread as well as in level: regular starts alone stopped at a lower peak on real growth."""
    if states == 1:
        return [(np.array([0.5]), np.array([0.8]), np.ones((1, 1)))]

    def move(stay: np.ndarray) -> np.ndarray:
        return np.where(np.eye(states, dtype=bool), stay[:, None], (1 - stay[:, None]) / (states - 1))  # fmt: skip

    regular = [(np.linspace(low, 1 - low, states), np.full(states, 0.8), move(np.full(states, stay)))
               for low in (0.05, 0.15, 0.3) for stay in (0.7, 0.9)]  # fmt: skip
    rng = np.random.default_rng(_SEED)
    return regular + [(rng.uniform(0, 1, states), rng.uniform(0.3, 2.0, states), move(rng.uniform(0.6, 0.97, states)))
                      for _ in range(_RANDOM_STARTS)]  # fmt: skip


def fit_windows(windows: list[np.ndarray], states: int, *, ar: bool = False) -> list[Hmm]:
    """Maximum likelihood for each sample, from fixed starting points, so the same data always give the same model."""
    if states == 1 and not ar:
        out = []
        for y in windows:
            m = Hmm(np.array([y.mean()]), np.array([float(y.std()) or 1.0]), np.ones((1, 1)), np.ones(1), 0.0, False, 0.0)  # fmt: skip
            out.append(replace(m, loglik=filtered(y, m).loglik))
        return out
    skip, longest = int(ar), max(len(y) for y in windows)
    tried = _starts(states)
    rows = [(y, _MIN_SD * (float(y.std()) or 1.0)) for y in windows for _ in tried]
    starts = [(np.quantile(y, cuts), spread * (float(y.std()) or 1.0), move) for y in windows for cuts, spread, move in tried]  # fmt: skip
    size = len(rows)
    now, before, real = (np.zeros((size, longest - skip)) for _ in range(3))
    for i, (y, _) in enumerate(rows):
        now[i, : len(y) - skip] = y[skip:]
        real[i, : len(y) - skip] = 1
        if ar:
            before[i, : len(y) - 1] = y[:-1]
    real, floor = real.astype(bool), np.array([f for _, f in rows])
    p = {"means": np.array([s[0] for s in starts]), "sds": np.array([s[1] for s in starts]), "transition": np.array([s[2] for s in starts]),
         "start": np.full((size, states), 1 / states), "phi": np.zeros(size)}  # fmt: skip
    reached, each = np.full(size, -math.inf), size // len(windows)

    def improve(active: np.ndarray, steps: int) -> None:
        for _ in range(steps):
            n = int(real[active].any(axis=0).sum())
            part, loglik = _maximise(now[active, :n], before[active, :n], real[active, :n], {k: v[active] for k, v in p.items()}, floor[active], ar)  # fmt: skip
            for k, v in part.items():
                p[k][active] = v
            moving = np.abs(loglik - reached[active]) >= _TOL
            reached[active] = loglik
            active = active[moving]
            if not len(active):
                return

    improve(np.arange(size), _FIRST_LOOK)
    leading = np.argsort(-reached.reshape(-1, each), axis=1, kind="stable")[:, :_FINISHED]
    finished = (np.arange(0, size, each)[:, None] + leading).ravel()
    improve(finished, _ITERATIONS)
    ends = finished.reshape(len(windows), -1)
    chosen = ends[np.arange(len(windows)), reached[ends].argmax(axis=1)]
    out = []
    for i, y in zip(chosen, windows, strict=True):
        best = Hmm(p["means"][i], p["sds"][i], p["transition"][i], p["start"][i], float(p["phi"][i]), ar, 0.0)  # fmt: skip
        best = replace(best, loglik=filtered(y, best).loglik)
        order = np.argsort(best.means, kind="stable")
        out.append(replace(best, means=best.means[order], sds=best.sds[order], start=best.start[order],
                           transition=best.transition[np.ix_(order, order)]))  # fmt: skip
    return out


def fit(y: np.ndarray, states: int, *, ar: bool = False) -> Hmm:
    return fit_windows([y], states, ar=ar)[0]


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
