"""The models of the experimental design (Phase 5B). Each turns a `Frame` into one forecast with its arithmetic.

`contributions` say how far each predictor moves the forecast from the figure the model gives at average conditions. They
describe the fitted equation. They are not causes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from nzstats.research.econometrics import design, linear
from nzstats.research.econometrics.features import Frame


@dataclass(frozen=True)
class Forecast:
    value: float
    base: float
    contributions: Mapping[str, float]
    detail: Mapping[str, float | int] = field(default_factory=dict)


@dataclass(frozen=True)
class Model:
    family: str
    title: str
    columns: tuple[str, ...] = ()
    mixing: float | None = None  # None: least squares


_ACTIVITY = ("cards", "core", "services", "momentum", "employment", "unemployment", "gdp_last", "gdp_mean4", "cpi_annual", "wages")  # fmt: skip
_COSTS = ("fuel", "consumables", "cards", "last", "mean4", "food", "petrol", "non_tradables", "wages", "gap")  # fmt: skip
_WIDE = ("cash_rate", "migration")
_PATH = ("path0", "path1", "path2")

_MEAN = Model("benchmark", "Training mean")
_LAST = Model("benchmark", "Last published figure")
_MEAN4 = Model("benchmark", "Mean of the last four quarters")
_AR = Model("benchmark", "Autoregression")


def _regularised(columns: tuple[str, ...]) -> dict[str, Model]:
    return {
        "ridge": Model("regularised", "Ridge regression", columns, 0.0),
        "lasso": Model("regularised", "Lasso", columns, 1.0),
        "enet": Model("regularised", "Elastic net", columns, design.ENET_MIXING),
        "ridge_wide": Model(
            "diagnostic", "Ridge with the cash rate and migration", (*columns, *_WIDE), 0.0
        ),  # fmt: skip
    }


MODELS: dict[design.Target, dict[str, Model]] = {
    "gdp": {
        "mean": _MEAN, "last": _LAST, "mean4": _MEAN4, "ar": _AR,
        "bridge_cards": Model("bridge", "Bridge: card spending", ("cards",)),
        "bridge_lag": Model("bridge", "Bridge: card spending and last GDP", ("cards", "last")),
        "bridge_multi": Model("bridge", "Bridge: card spending and jobs", ("cards", "employment", "unemployment")),
        "midas": Model("midas", "MIDAS: monthly card spending", _PATH),
        "dfm": Model("factor", "Dynamic factor of card spending", ("factor",)),
        **_regularised(_ACTIVITY),
    },
    "cpi": {
        "mean": Model("benchmark", "Training mean of the season"), "last": _LAST, "mean4": _MEAN4,
        "seasonal_last": Model("benchmark", "Same quarter a year before"), "ar": _AR,
        "bridge_fuel": Model("bridge", "Bridge: fuel spending", ("fuel", "mean4")),
        "bridge_multi": Model("bridge", "Bridge: fuel, groceries and price components", ("fuel", "consumables", "food", "non_tradables")),
        "phillips": Model("bridge", "Phillips curve", ("mean4", "gap")),
        "midas": Model("midas", "MIDAS: monthly fuel spending", _PATH),
        **_regularised(_COSTS),
    },
    "unemployment": {
        "last": Model("benchmark", "No change"), "ar": _AR,
        "bridge_cards": Model("bridge", "Bridge: card spending and last change", ("cards", "last")),
        "ridge": Model("regularised", "Ridge regression", _ACTIVITY, 0.0),
    },
}  # fmt: skip
ENSEMBLES = {
    "ens_mean": Model("ensemble", "Equal-weight average"),
    "ens_median": Model("ensemble", "Median of the models"),
    "ens_weighted": Model("ensemble", "Average weighted by past accuracy"),
    "ens_shrunk": Model("ensemble", "Weighted average, half way to equal"),
}
_NO_MEMBER = ("last", "mean4", "seasonal_last", "ridge_wide")
MEMBERS = {t: tuple(m for m in models if m not in _NO_MEMBER) for t, models in MODELS.items()}
BENCHMARKS = {t: tuple(m for m, d in models.items() if d.family == "benchmark") for t, models in MODELS.items()}  # fmt: skip


def spec(target: design.Target, model: str) -> Model:
    return ENSEMBLES[model] if model in ENSEMBLES else MODELS[target][model]


def _plain(value: float) -> Forecast:
    return Forecast(value, value, {})


def _regression(f: Frame, columns: tuple[str, ...], mixing: float | None) -> Forecast:
    held = [f.column(c) for c in columns]
    x, new = np.column_stack([c for c, _ in held])[f.keep], np.array([n for _, n in held])
    y, detail = f.y[f.keep], {"rows": int(f.keep.sum())}
    if mixing is None:
        fit = linear.ols(x, y)
    else:
        penalty = linear.choose_penalty(x, y, mixing, gap=f.steps)
        fit = linear.penalised(x, y, penalty, mixing)
        detail |= {"penalty": penalty, "used": int(np.count_nonzero(fit.coef))}
    parts = dict(zip(columns, map(float, fit.contributions(new)), strict=True))
    if columns == _PATH:
        parts = {"fuel" if f.target == "cpi" else "cards": sum(parts.values())}
    base = f.anchor + fit.intercept
    return Forecast(base + sum(parts.values()), base, parts, detail)


def _autoregression(f: Frame) -> Forecast:
    lags = tuple(f"lag{k}" for k in range(4))
    x = np.column_stack([f.training(c) for c in lags])[f.keep]
    order = linear.best_order(x, f.y[f.keep])
    out = _regression(f, lags[:order], None)
    return Forecast(out.value, out.base, {"last": sum(out.contributions.values())}, {**out.detail, "lags": order})  # fmt: skip


def forecast(model: str, f: Frame) -> Forecast:
    if model == "ar":
        return _autoregression(f)
    if model == "last":
        return _plain(f.known[f.last])
    if model == "mean4":
        return _plain(float(np.mean(f.recent(4))))
    if model == "seasonal_last":
        # Never empty: a frame of prices has a result of every season.
        year = [q for q in f.known if q[5:] == f.quarter[5:]]
        return _plain(f.known[max(year)])
    if model == "mean":
        return _plain(f.anchor + float(f.y[f.keep].mean()))
    m = MODELS[f.target][model]
    return _regression(f, m.columns, m.mixing)
