"""Probabilities of economic events (Phase 5C, design section 8). None is given unless its own record supports it.

Every event is about one quarter. Two falls in a row, the usual sign of a recession, is not among them: no model here gives the joint
distribution of two quarters.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.prospective.calibration import Past, known_at
from nzstats.research.prospective.distribution import build
from nzstats.research.prospective.scoring import brier

MIN_FORECASTS, MIN_EACH = 20, 5
FLOOR, CEILING = 0.05, 0.95

# Codes for the page: why there is no probability.
FEW, RARE, NO_BETTER, UNCALIBRATED, NOT_TESTED = "few_forecasts", "event_too_rare", "no_better_than_history", "not_calibrated", "origin_not_tested"  # fmt: skip


@dataclass(frozen=True)
class Event:
    name: str
    target: str
    above: bool  # the event is a result above the threshold, not below it


EVENTS = (
    Event("gdp_falls", "gdp", above=False),
    Event("inflation_above_3", "cpi", above=True),
    Event("inflation_eases", "cpi", above=False),
    Event("unemployment_rises", "unemployment", above=True),
)


@dataclass(frozen=True)
class Assessment:
    event: str
    n: int
    events: int
    brier: float | None
    history_brier: float | None  # of the event's own past frequency
    mean_probability: float | None
    probability: float | None  # None: withheld
    withheld: str | None


def probability(event: Event, family: str, value: float, residuals: Sequence[float], threshold: float) -> float:  # fmt: skip
    d = build(family, value, residuals)
    assert d.cdf is not None
    below = d.cdf(threshold)
    return 1 - below if event.above else below


def happened(event: Event, result: float, threshold: float) -> bool:
    return result > threshold if event.above else result < threshold


def assess(event: Event, family: str | None, history: Sequence[Past], thresholds: Mapping[str, float],
           now: tuple[float, float] | None) -> Assessment:  # fmt: skip
    """`thresholds`: by quarter, what the result is compared with, on the scale of the forecast. `now`: (forecast, threshold)."""
    probs, usual, outcomes = [], [], []
    for p in history:
        past = known_at(history, p.origin)
        earlier = [happened(event, x.actual, thresholds[x.quarter]) for x in past if x.quarter in thresholds]  # fmt: skip
        if family is None or p.quarter not in thresholds or not earlier:
            continue
        try:
            probs.append(probability(event, family, p.value, [x.residual for x in past], thresholds[p.quarter]))  # fmt: skip
        except NotEnoughData:
            continue
        usual.append(sum(earlier) / len(earlier))
        outcomes.append(happened(event, p.actual, thresholds[p.quarter]))
    n, k = len(outcomes), sum(outcomes)
    if n < MIN_FORECASTS:
        return Assessment(event.name, n, k, None, None, None, None, FEW)
    own, base, mean = brier(probs, outcomes), brier(usual, outcomes), float(np.mean(probs))
    spread = float(np.std([o - p for p, o in zip(probs, outcomes, strict=True)], ddof=1)) / n**0.5
    gains = [(u - o) ** 2 - (p - o) ** 2 for p, u, o in zip(probs, usual, outcomes, strict=True)]
    reason = None
    if min(k, n - k) < MIN_EACH:
        reason = RARE
    elif (
        float(np.mean(gains)) <= float(np.std(gains, ddof=1)) / n**0.5
    ):  # design, change 1: a gain within one standard error is none
        reason = NO_BETTER
    elif abs(mean - k / n) > 2 * spread:
        reason = UNCALIBRATED
    elif now is None:
        reason = NOT_TESTED
    value = None
    if reason is None and now is not None and family is not None:
        raw = probability(event, family, now[0], [x.residual for x in history], now[1])
        value = min(max(raw, FLOOR), CEILING)
    return Assessment(event.name, n, k, own, base, mean, value, reason)
