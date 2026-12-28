"""Forecast combinations (Phase 5B). Weights are never negative, add to one, and come from past errors only."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from nzstats.research.econometrics import design


def combine(kind: str, values: Mapping[str, float], past: Mapping[str, Sequence[float]]) -> tuple[float, dict[str, float]]:  # fmt: skip
    """(combined forecast, weight of each model; empty for the median). `past`: errors of results already out."""
    if kind == "ens_median":
        return float(np.median(list(values.values()))), {}
    n = len(values)
    weights = {m: 1 / n for m in values}
    if kind != "ens_mean" and all(len(past.get(m, ())) >= design.MIN_ENSEMBLE_ERRORS for m in values):  # fmt: skip
        inverse = {m: 1 / max(float(np.mean(np.square(past[m]))), 1e-12) for m in values}
        total = sum(inverse.values())
        share = 0.5 if kind == "ens_shrunk" else 1.0
        weights = {m: share * inverse[m] / total + (1 - share) / n for m in values}
    return sum(weights[m] * v for m, v in values.items()), weights
