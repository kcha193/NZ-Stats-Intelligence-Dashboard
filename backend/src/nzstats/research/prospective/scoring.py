"""How good a forecast distribution was (Phase 5C). Lower is better for every score here."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from nzstats.research.prospective.distribution import tail


def pinball(q: float, forecast: float, y: float) -> float:
    return (q - (y < forecast)) * (y - forecast)


def interval_score(level: float, low: float, high: float, y: float) -> float:
    """Width, plus 2 / (1 - level) for each unit by which the result was missed (Gneiting and Raftery 2007)."""
    return high - low + 2 / (1 - level) * (max(low - y, 0.0) + max(y - high, 0.0))


def wis(quantiles: Mapping[float, float], y: float, levels: Sequence[float]) -> float:
    """The weighted interval score of the median and the ranges (Bracher and others 2021). All ranges must be there."""
    total = abs(y - quantiles[0.5]) / 2
    for level in levels:
        low, high = tail(level)
        total += (1 - level) / 2 * interval_score(level, quantiles[low], quantiles[high], y)
    return total / (len(levels) + 0.5)


def binomial_band(n: int, p: float) -> tuple[int, int]:
    """The central 95% of the number of hits in `n` independent tries."""
    total, low = 0.0, None
    for k in range(n + 1):
        total += math.comb(n, k) * p**k * (1 - p) ** (n - k)
        if low is None and total >= 0.025:
            low = k
        if total >= 0.975:
            return low or 0, k
    return low or 0, n


def brier(probabilities: Sequence[float], outcomes: Sequence[bool]) -> float:
    return sum((p - o) ** 2 for p, o in zip(probabilities, outcomes, strict=True)) / len(outcomes)
