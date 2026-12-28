"""One loop for every model (Phase 5B): take what was known at an origin, fit, forecast, and compare only afterwards.

The holdout is not run unless `last` asks for it. A model that cannot be fitted at an origin leaves no record there, and the
evaluation counts what is missing.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

import numpy as np

from nzstats.research.econometrics import design
from nzstats.research.econometrics.data import Dataset, Info
from nzstats.research.econometrics.ensemble import combine
from nzstats.research.econometrics.features import Frame, NotEnoughData, target_values
from nzstats.research.econometrics.models import ENSEMBLES, MEMBERS, MODELS, forecast
from nzstats.stats.periods import add_months

log = logging.getLogger(__name__)
DEVELOPMENT_ENDS = add_months(design.HOLDOUT_FROM, -3)


@dataclass(frozen=True)
class Record:
    target: design.Target
    quarter: str
    horizon: design.Horizon
    origin: str
    model: str
    value: float
    actual: float
    steps: int  # quarters from the last known result to the target

    @property
    def error(self) -> float:
        return self.value - self.actual


def past_errors(records: Iterable[Record], target: design.Target, day: date) -> dict[tuple[str, str], list[float]]:  # fmt: skip
    """Errors by (model, horizon) of results that were out by `day`, oldest first."""
    key, out = design.TARGETS[target], defaultdict(list)
    for r in records:
        if r.target == target and design.available_on(key, r.quarter) <= day:
            out[r.model, r.horizon].append(r.error)
    return out


def forecasts_at(info: Info, target: design.Target, quarter: str, models: Iterable[str], **options) -> dict[str, float]:  # fmt: skip
    """Each model's forecast from one information set; a model that fails is left out and named in the log."""
    out = {}
    try:
        f = Frame(info, target, quarter, **options)
    except NotEnoughData as exc:
        log.warning("no forecast of %s for %s: %s", target, quarter, exc)
        return out
    for model in models:
        try:
            value = forecast(model, f).value
        except (NotEnoughData, np.linalg.LinAlgError) as exc:
            log.warning("%s could not forecast %s for %s: %s", model, target, quarter, exc)
            continue
        if np.isfinite(value):
            out[model] = value
    return out


def run(data: Dataset, targets: Iterable[design.Target], *, models: tuple[str, ...] | None = None, last: str = DEVELOPMENT_ENDS,
        first: str = design.FIRST_TARGET, known: Callable[[date], Info] | None = None, rows: int | None = None,
        outliers: float | None = design.OUTLIER_MADS) -> list[Record]:  # fmt: skip
    """Every model at every origin of every target quarter from `first` to `last` that has a result."""
    known = known or data.known
    out: list[Record] = []
    for target in targets:
        actual = target_values(target, data.newest(design.TARGETS[target]))
        chosen = models or tuple(MODELS[target])
        members = MEMBERS[target]
        done: list[Record] = []
        for quarter in design.quarter_range(first, last):
            if quarter not in actual:
                continue
            for horizon in design.HORIZONS[target]:
                origin = design.origin_day(target, quarter, horizon)
                info = known(origin)
                values = forecasts_at(info, target, quarter, chosen, rows=rows, outliers=outliers)
                if set(members) <= values.keys():
                    errors = past_errors(done, target, origin)
                    held = {m: values[m] for m in members}
                    past = {m: errors[m, horizon] for m in members}
                    values |= {k: combine(k, held, past)[0] for k in ENSEMBLES}
                steps = Frame(info, target, quarter, rows=rows, outliers=outliers).steps if values else 0  # fmt: skip
                done += [Record(target, quarter, horizon, origin.isoformat(), m, v, actual[quarter], steps) for m, v in values.items()]  # fmt: skip
        out += done
    return out
