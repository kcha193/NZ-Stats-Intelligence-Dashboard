"""The state of growth and inflation (Phase 5B): a plain rule, Markov models that must earn their place, and diagnostics.

`filtered` at a quarter comes from a model fitted on data up to that quarter only. `smoothed` uses the whole sample and is
retrospective. New Zealand has no official recession dates; "contraction" is the rule below and nothing more.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from nzstats.research.econometrics import design, factor, markov
from nzstats.research.econometrics.data import Dataset
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.features import rates
from nzstats.stats.periods import add_months, month_range

log = logging.getLogger(__name__)
GROWTH_FROM, INFLATION_FROM, SCORED_FROM, LATER_START = "1987-06", "1992-03", "2005-03", "1999-03"  # fmt: skip
TREND_QUARTERS, AGREEMENT = 40, 0.8
TARGET_BAND = (1.0, 3.0)
_MODELS = {"hmm1": (1, False), "hmm2": (2, False), "hmm3": (3, False), "msar": (2, True)}


@dataclass(frozen=True)
class StateModel:
    states: int
    means: tuple[float, ...]
    bic: float
    log_score: float  # average one-step predictive log density, from SCORED_FROM
    agreement: (
        float | None
    )  # share of quarters where the real-time state is still the state seen from today
    later_start: float | None  # the same share against a model that starts in 1999
    supported: bool
    filtered: dict[str, float]  # real-time probability of the lowest-mean state
    smoothed: dict[str, float]  # retrospective


@dataclass(frozen=True)
class Study:
    models: dict[str, StateModel]
    chosen: str | None
    breaks: tuple[str, ...]


# --- rules ----------------------------------------------------------------------------------------------------------


def growth_rule(growth: Sequence[float], level: Sequence[float]) -> str | None:
    """From quarterly growth and the level of GDP up to one quarter, oldest first."""
    if len(growth) < TREND_QUARTERS + 2:
        return None
    g = (growth[-1] + growth[-2]) / 2
    trend = float(np.median(growth[-TREND_QUARTERS - 2 : -2]))
    if g < 0:
        return "contraction"
    if level[-1] < max(level[:-1]):
        return "recovery"
    return "slowdown" if g < trend / 2 else "expansion"


def inflation_rule(annual: Sequence[float]) -> tuple[str, str] | None:
    """(where annual inflation stands against 1% to 3%, its move over two quarters), at the published one decimal."""
    if len(annual) < 3:
        return None
    now, before = round(annual[-1], 1), round(annual[-3], 1)
    low, high = TARGET_BAND
    place = "below" if now < low else "above" if now > high else "inside"
    return place, "rising" if now > before else "falling" if now < before else "steady"


# --- models ---------------------------------------------------------------------------------------------------------


def _bounds(y: np.ndarray) -> tuple[float, float]:
    middle = float(np.median(y))
    reach = design.OUTLIER_MADS * design.MAD_SCALE * float(np.median(np.abs(y - middle)))
    return (middle - reach, middle + reach) if reach > 0 else (float(y.min()), float(y.max()))


def _state(probabilities: np.ndarray) -> np.ndarray:
    return probabilities.argmax(axis=1)


def _seasonal(quarters: Sequence[str], y: np.ndarray, end: int) -> np.ndarray:
    """Each quarter's usual figure for its season, learned only from the quarters before index `end`."""
    months = np.array([q[5:] for q in quarters])
    return np.select([months == m for m in ("03", "06", "09", "12")], [y[:end][months[:end] == m].mean() for m in ("03", "06", "09", "12")])  # fmt: skip


def study(quarters: Sequence[str], values: Sequence[float], *, seasonal: bool = False) -> Study:
    """Every model on the same quarters. The first one is given up by all, because the autoregression needs a figure before."""
    given = np.asarray(values, dtype=float)
    first = next(i for i, q in enumerate(quarters) if q >= SCORED_FROM)
    ends = range(first, len(given) + 1)  # each window holds the quarters before index `end`
    seen = {e: given - _seasonal(quarters, given, e) if seasonal else given for e in ends}
    limits = {e: _bounds(seen[e][:e]) for e in ends}
    windows = [np.clip(seen[e][:e], *limits[e]) for e in ends]
    late = next(i for i, q in enumerate(quarters) if q >= LATER_START)
    dates = list(quarters[1:])
    raw: dict[str, tuple] = {}
    for name, (states, ar) in _MODELS.items():
        skip = 0 if ar else 1
        used = [w[skip:] for w in windows]
        fits = markov.fit_windows(used, states, ar=ar)
        scores = [markov.predictive_logscore(used[i], float(np.clip(seen[e][e], *limits[e])), fits[i]) for i, e in enumerate(ends) if e < len(given)]  # fmt: skip
        live = np.array([markov.filtered(w, m).probabilities[-1] for w, m in zip(used[1:], fits[1:], strict=True)])  # fmt: skip
        whole = markov.smoothed(used[-1], fits[-1])
        tail = windows[-1][late - (1 if ar else 0) :]
        other = markov.smoothed(tail, markov.fit_windows([tail], states, ar=ar)[0])
        raw[name] = (fits[-1], markov.bic(fits[-1], len(dates)), float(np.mean(scores)), live, whole, other)  # fmt: skip
    plain = raw["hmm1"]
    models = {}
    for name, (m, bic, score, live, whole, other) in raw.items():
        states = len(m.means)
        n = len(live)
        agreement = float((_state(live) == _state(whole[-n:])).mean()) if states > 1 else None
        later = (
            float((_state(other) == _state(whole[-len(other) :])).mean()) if states > 1 else None
        )
        supported = agreement is not None and bic < plain[1] and score > plain[2] and agreement >= AGREEMENT  # fmt: skip
        models[name] = StateModel(
            states, tuple(map(float, m.means)), bic, score, agreement, later, supported,
            dict(zip(dates[-n:], map(float, live[:, 0]), strict=True)) if states > 1 else {},
            dict(zip(dates, map(float, whole[:, 0]), strict=True)) if states > 1 else {},
        )  # fmt: skip
    allowed = [n for n, m in models.items() if m.supported]
    chosen = max(allowed, key=lambda n: models[n].log_score) if allowed else None
    breaks = tuple(quarters[i] for i in markov.change_points(windows[-1]))
    return Study(models, chosen, breaks)


# --- the page's view ------------------------------------------------------------------------------------------------


def _models_json(s: Study) -> dict:
    return {
        "chosen": s.chosen,
        "breaks": list(s.breaks),
        "models": {
            n: {"states": m.states, "means": list(m.means), "bic": m.bic, "log_score": m.log_score, "agreement": m.agreement,
                "later_start": m.later_start, "supported": m.supported}
            for n, m in s.models.items()
        },
    }  # fmt: skip


def _chance(s: Study, q: str) -> dict[str, float | None]:
    """The chosen model's probability of the lowest state. A model that did not earn its place gives none."""
    m = s.models[s.chosen] if s.chosen else None
    return {"filtered": m.filtered.get(q) if m else None, "smoothed": m.smoothed.get(q) if m else None}  # fmt: skip


def _enough(quarters: Sequence[str], *, absent: Sequence[str] = ()) -> bool:
    """Long, early and unbroken: the rules and the models take the figure before for the quarter before."""
    if len(quarters) < TREND_QUARTERS + 20 or quarters[0] > "1995":
        return False
    return {*design.quarter_range(quarters[0], quarters[-1])} - {*quarters} <= {*absent}


def _growth(data: Dataset) -> dict | None:
    growth, level = data.newest(design.GDP), data.newest(design.GDP_LEVEL)
    quarters = [q for q in sorted(growth) if q >= GROWTH_FROM and q in level]
    if not _enough(quarters):
        return None
    s = study(quarters, [growth[q] for q in quarters])
    path = []
    for i, q in enumerate(quarters):
        seen = quarters[: i + 1]
        state = growth_rule([growth[p] for p in seen], [level[p] for p in seen])
        if state is not None:
            path.append({"quarter": q, "growth": growth[q], "rule": state, **_chance(s, q)})  # fmt: skip
    return {"last": quarters[-1], "path": path, **_models_json(s)}


def _inflation(data: Dataset) -> dict | None:
    index = data.newest(design.CPI)
    change = {q: v for q, v in rates(index).items() if q >= INFLATION_FROM}
    quarters = sorted(change)
    if not _enough(quarters, absent=(design.MISSING_CPI,)):
        return None
    s = study(quarters, [change[q] for q in quarters], seasonal=True)
    annual = {q: 100 * (index[q] / index[b] - 1) for q in sorted(index) if (b := add_months(q, -12)) in index}  # fmt: skip
    path = []
    for q in quarters:
        seen = [annual[p] for k in (2, 1, 0) if (p := add_months(q, -3 * k)) in annual]
        if (rule := inflation_rule(seen)) is not None:
            path.append({"quarter": q, "annual": annual[q], "rule": rule[0], "move": rule[1], **_chance(s, q)})  # fmt: skip
    return {"last": quarters[-1], "path": path, **_models_json(s)}


def _factor(data: Dataset) -> list[dict]:
    """The common monthly movement of eight card industries, three-month average, in its own standard deviations."""
    held = [data.newest(k) for k in design.FACTOR_PANEL]
    if not all(held):
        return []
    first, last = max(min(p) for p in held), min(max(p) for p in held)
    months = month_range(add_months(first, 1), last)
    if len(months) < 60 or any(p.get(m, 0) <= 0 for p in held for m in (first, *months)):
        return []
    panel = np.array([[100 * np.log(p[m] / p[add_months(m, -1)]) for p in held] for m in months])
    try:
        states = factor.fit(panel).states
    except NotEnoughData as exc:
        log.warning("no momentum of card spending: %s", exc)
        return []
    smooth = np.convolve(states, np.ones(3) / 3, mode="valid")
    spread = float(np.median(np.abs(smooth - np.median(smooth)))) * design.MAD_SCALE or 1.0
    return [
        {"month": m, "value": float(v / spread)} for m, v in zip(months[2:], smooth, strict=True)
    ]


def analyse(data: Dataset) -> dict:
    """Plain values for storing and showing. A part without enough history is None, and the factor an empty list.

    No forecast reads any of them, so a defect in one must not cost the nowcasts: it is logged in full, named under `failed`
    for the page, and the part is left empty."""
    out: dict = {"failed": []}
    parts: dict[str, tuple[Callable[[Dataset], object], object]] = {
        "growth": (_growth, None), "inflation": (_inflation, None), "factor": (_factor, []),
    }  # fmt: skip
    for name, (part, empty) in parts.items():
        try:
            value = part(data)
            json.dumps(value, allow_nan=False)  # what is not a number cannot be stored
        except Exception:
            log.exception("the %s diagnostic failed; the nowcasts go on without it", name)
            value, out["failed"] = empty, [*out["failed"], name]
        out[name] = value
    return out
