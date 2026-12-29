"""Forecasts of every quarter without a result, from what is held now (Phase 5C, design section 9)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime

from nzstats.clock import AKL, to_utc_iso
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics import nowcast as econ_nowcast
from nzstats.research.econometrics import store as econ_store
from nzstats.research.econometrics.data import Dataset, Info
from nzstats.research.econometrics.evaluate import Cell
from nzstats.research.econometrics.features import target_values
from nzstats.research.inflation import backtest, components, design
from nzstats.research.inflation.models import Forecast, forecasts
from nzstats.research.inflation.prices import PriceData, available_on, months_of
from nzstats.research.prospective.calibration import Calibration, Past, calibrate, distributions
from nzstats.stats.periods import add_months

CODE_VERSION = "prosp-3"  # raise it when a change to the code can change a figure
REFERENCE = {"gdp": "mean", "unemployment": "last"}
ALREADY_PUBLISHED, INPUTS_DIFFER = "already_published", "inputs_differ"
_SLUG = {t: next(s for s, keys in econ.SLUGS.items() if key in keys) for t, key in econ.TARGETS.items()}  # fmt: skip
_PRICE_MODELS = {*design.SINGLE, *design.COMBINED} - {"bayes_ar", "dlm_level"}
_EVERY_GROUP = {"components"} | {
    m for m, members in design.COMBINED.items() if "components" in members
}

History = Mapping[tuple[str, str, str], Sequence[Past]]  # by target, origin and model


@dataclass(frozen=True)
class Made:
    """One forecast, ready to be archived."""

    target: str
    quarter: str
    horizon: str
    model: str
    model_version: str
    shown: bool
    value: float
    annual: float | None
    family: str | None
    levels: tuple[float, ...]
    quantiles: Mapping[str, Mapping[float, float]]
    errors: int
    reason: str | None
    extra: Mapping[str, object] = field(
        default_factory=dict
    )  # parts and contributions of the CPI, events

    @property
    def counts(self) -> bool:
        return self.reason is None


def reference(target: str, horizon: str) -> str:
    return design.REFERENCE[horizon] if target == "cpi" else REFERENCE[target]


def frozen_version() -> str:
    return f"{econ.DESIGN_VERSION}/{econ_store.CODE_VERSION}"


def own_version() -> str:
    return f"{design.DESIGN_VERSION}/{CODE_VERSION}"


# --- past forecasts -------------------------------------------------------------------------------------------------


def _past(target: str, quarter: str, horizon: str, value: float, actual: float, posterior=None) -> Past:  # fmt: skip
    day = econ.origin_day(target, quarter, horizon)  # type: ignore[arg-type]
    return Past(quarter, day, econ.available_on(econ.TARGETS[target], quarter), value, actual, posterior)  # type: ignore[index]  # fmt: skip


def frozen_history(cells: Mapping[tuple[str, str], Cell]) -> dict[tuple[str, str, str], list[Past]]:
    """The stored Phase 5B forecasts. They are read, not made again."""
    return {
        (target, horizon, model): [_past(target, q, horizon, cell.actual[q] + e, cell.actual[q]) for q, e in sorted(errors.items())]
        for (target, horizon), cell in cells.items() for model, errors in cell.errors.items()
    }  # fmt: skip


def price_history(run: backtest.Run) -> dict[tuple[str, str, str], list[Past]]:
    out: dict[tuple[str, str, str], list[Past]] = {}
    for r in run.records:
        if r.model in design.MODELS:
            posterior = run.posteriors.get((r.quarter, r.horizon, r.model))
            out.setdefault(("cpi", r.horizon, r.model), []).append(_past("cpi", r.quarter, r.horizon, r.value, r.actual, posterior))  # fmt: skip
    return {k: sorted(v, key=lambda p: p.quarter) for k, v in out.items()}


# --- what may count -------------------------------------------------------------------------------------------------


def published_at(conn: sqlite3.Connection, target: str, quarter: str) -> str | None:
    """When the quarter's result comes or came out, from the stored calendar."""
    row = conn.execute(
        "SELECT MIN(published_at) FROM release WHERE series_slug = ? AND reference_period = ?",
        (_SLUG[target], quarter),  # type: ignore[index]
    ).fetchone()
    return row[0]


def price_horizon(prices: PriceData, quarter: str) -> str:
    """The origin given by the months of prices held for the quarter, from its first month on."""
    held, n = prices.held().levels, 0
    for month in months_of(quarter):
        if not all(month in held.get(s, {}) for s in design.ALWAYS_MONTHLY):
            break
        n += 1
    return f"h{n}"


def prices_as_tested(prices: PriceData, quarter: str, horizon: str, slugs: Iterable[str] = design.ALWAYS_MONTHLY) -> bool:  # fmt: skip
    """Each of these prices ends where it did in the tests at this origin."""
    day, held = econ.origin_day("cpi", quarter, horizon), prices.held()  # type: ignore[arg-type]
    for slug in slugs:
        month = quarter
        while available_on(slug, month) > day:
            month = add_months(month, -1)
        if not held.levels.get(slug) or held.last(slug) != month:
            return False
    return True


# --- forecasts now --------------------------------------------------------------------------------------------------


def annual_change(index: Mapping[str, float], changes: Mapping[str, float], quarter: str) -> float | None:  # fmt: skip
    """The published index carried forward by the forecast changes, against four quarters before."""
    q = max(index)
    level, before = index[q], index.get(add_months(quarter, -12))
    while q < quarter:
        q = add_months(q, 3)
        if q not in changes:
            return None
        level *= 1 + changes[q] / 100
    return 100 * (level / before - 1) if before else None


def _made(target: str, quarter: str, horizon: str, model: str, version: str, shown: bool, value: float, annual: float | None,
          history: Sequence[Past], calibration: Calibration | None, posterior, tested: bool, late: bool,
          extra: Mapping[str, object] | None = None) -> Made:  # fmt: skip
    held = distributions(value, [p.residual for p in history], posterior) if history else {}
    # The record of a range is of forecasts that read the same months. From others the quantiles are kept, and none is stated.
    chosen = calibration.chosen if tested and calibration and calibration.chosen in held else None
    reason = ALREADY_PUBLISHED if late else None if tested else INPUTS_DIFFER
    levels = calibration.shown_levels() if calibration and chosen else ()
    return Made(target, quarter, horizon, model, version, shown, value, annual, chosen, levels,
                {f: dict(d.quantiles) for f, d in held.items()}, len(history), reason, extra or {})  # fmt: skip


def _workings(f: Forecast) -> dict[str, object]:
    """What the forecast is made of, kept with it."""
    out: dict[str, object] = {}
    if f.parts:
        out["parts"] = asdict(f.parts)
    if f.contributions:
        out["contributions"] = {k: float(v) for k, v in dict(f.contributions).items()}
    return out


@dataclass(frozen=True)
class Live:
    made: list[Made]
    calibrations: dict[tuple[str, str, str], Calibration]


def forecast_now(conn: sqlite3.Connection, data: Dataset, prices: PriceData, econ_run: econ_store.Run, history: History,
                 now: datetime, groups: Mapping) -> Live:  # fmt: skip
    out = Live([], {})

    def calibration(target: str, horizon: str, model: str) -> Calibration | None:
        key = target, horizon, model
        if key not in out.calibrations and history.get(key):
            out.calibrations[key] = calibrate(history[key], groups)
        return out.calibrations.get(key)

    def closed(target: str, quarter: str) -> bool:
        day = published_at(conn, target, quarter)
        return day is not None and day <= to_utc_iso(now)

    for n in econ_run.nowcasts:
        if n.target == "cpi":
            continue
        # An evaluation is kept when a quarter gets its result by a release that adds nothing else, so ask again.
        if n.quarter in target_values(n.target, data.newest(econ.TARGETS[n.target])):
            continue
        tested = econ_nowcast.as_tested(data, n.target, n.quarter, n.horizon, n.model)
        key = n.target, n.horizon, n.model
        out.made.append(_made(n.target, n.quarter, n.horizon, n.model, frozen_version(), n.headline, n.value, None,
                              history.get(key, ()), calibration(*key), None, tested, closed(n.target, n.quarter)))  # fmt: skip

    info, held = (
        Info(now.astimezone(AKL).date(), {k: data.newest(k) for k in data.copies}),
        prices.held(),
    )
    changes: dict[str, dict[str, float]] = {}
    for quarter, _ in econ_nowcast.live_quarters(data, "cpi", now):
        horizon = price_horizon(prices, quarter)
        chosen = next((n for n in econ_run.nowcasts if n.target == "cpi" and n.quarter == quarter and n.headline), None)  # fmt: skip
        found = forecasts(info, held, quarter, weights_ok=not prices.weights_changed)
        late, same_prices = closed("cpi", quarter), prices_as_tested(prices, quarter, horizon)
        index = data.newest(econ.CPI)
        read = [c.slug for c in design.COMPONENTS if components.belongs(c.slug, held, index)]
        same_groups = same_prices and prices_as_tested(prices, quarter, horizon, read)
        for model, f in found.items():
            frozen = model in design.FROZEN
            tested = econ_nowcast.as_tested(data, "cpi", quarter, horizon, model if frozen else "mean4")  # type: ignore[arg-type]  # fmt: skip
            if model in _PRICE_MODELS:
                tested = tested and (same_groups if model in _EVERY_GROUP else same_prices)
            changes.setdefault(model, {})[quarter] = f.value
            key = "cpi", horizon, model
            out.made.append(_made("cpi", quarter, horizon, model, frozen_version() if frozen else own_version(), chosen is not None and model == chosen.model,
                                  f.value, annual_change(data.newest(econ.CPI), changes[model], quarter), history.get(key, ()),
                                  calibration(*key), f.posterior, tested, late, _workings(f)))  # fmt: skip
        if (
            chosen is not None and chosen.model not in found
        ):  # Phase 5B has more models than are made again here
            key = "cpi", chosen.horizon, chosen.model
            tested = econ_nowcast.as_tested(data, "cpi", quarter, chosen.horizon, chosen.model)
            out.made.append(_made("cpi", quarter, chosen.horizon, chosen.model, frozen_version(), True, chosen.value, chosen.annual,
                                  history.get(key, ()), calibration(*key), None, tested, late))  # fmt: skip
    return out


def inputs(data: Dataset, prices: PriceData) -> dict[str, dict]:
    """Every stored copy read: which release it is from and where it ends."""
    copies = {**{k: v[-1] for k, v in data.copies.items()}, **{design.PREFIX + s: v[-1] for s, v in prices.copies.items()}}  # fmt: skip
    return {k: {"vintage": c.vintage_id, "release": c.release_key, "published_at": c.published_at, "captured_at": c.captured_at, "last": max(c.points)}
            for k, c in sorted(copies.items()) if c.points}  # fmt: skip
