"""One common factor in a monthly panel (Phase 5B), after Doz, Giannone and Reichlin (2011): principal components for the
loadings, a first-order autoregression for the factor, then a Kalman filter with both held fixed.

Loadings are estimated on data limited to five scaled deviations, so that a few extreme months do not define the factor. The
filter reads the data as they are, so an extreme month still shows.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics import design
from nzstats.research.econometrics.errors import NotEnoughData


@dataclass(frozen=True)
class Factor:
    states: (
        np.ndarray
    )  # filtered: each month from that month and earlier ones only, given the parameters
    loadings: np.ndarray
    phi: float
    share: float  # of the panel's variance


def kalman(z: np.ndarray, loadings: np.ndarray, noise: np.ndarray, phi: float, q: float) -> np.ndarray:  # fmt: skip
    """E[f_t | z_1..z_t] of a scalar AR(1) state seen through independent noise, started from its long-run distribution."""
    weight = loadings / noise
    precision = float(weight @ loadings)
    mean, var = 0.0, q / (1 - phi**2)
    out = np.empty(len(z))
    for t, row in enumerate(z):
        if t:
            mean, var = phi * mean, phi * phi * var + q
        after = 1 / (1 / var + precision)
        mean = after * (mean / var + float(weight @ row))
        var = after
        out[t] = mean
    return out


def fit(panel: np.ndarray) -> Factor:
    if len(panel) < 2 or not (panel != panel[0]).any():
        raise NotEnoughData("a panel that does not move has no common factor")
    middle = np.median(panel, axis=0)
    spread = np.median(np.abs(panel - middle), axis=0) * design.MAD_SCALE
    z = (panel - middle) / np.where(spread > 0, spread, 1.0)
    calm = np.clip(z, -design.OUTLIER_MADS, design.OUTLIER_MADS)
    calm = calm - calm.mean(axis=0)
    values, vectors = np.linalg.eigh(calm.T @ calm / len(calm))
    direction = vectors[:, -1] * (np.sign(vectors[:, -1].sum()) or 1.0)
    pc = calm @ direction
    scale = float(pc.std()) or 1.0
    f, loadings = pc / scale, direction * scale
    noise = np.maximum((calm - np.outer(f, loadings)).var(axis=0), 1e-3)
    phi = float(np.clip(f[1:] @ f[:-1] / (f[:-1] @ f[:-1]), -0.95, 0.95))
    q = max(float((f[1:] - phi * f[:-1]).var()), 1e-3)
    return Factor(kalman(z, loadings, noise, phi, q), loadings, phi, float(values[-1] / values.sum()))  # fmt: skip
