"""Makes and archives forecasts when the figures have changed (Phase 5C). No approval step and no scheduler.

It runs as a step of the on-open check, after the Phase 5B nowcasts, which it reads. The same figures are never evaluated twice; a
quarter that begins without a new release only adds its forecasts. It makes no request and calls no language model. A failure
leaves the archive as it was and is recorded.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from datetime import datetime

from nzstats.clock import utc_now
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics import nowcast as econ_nowcast
from nzstats.research.econometrics import store as econ_store
from nzstats.research.econometrics.data import Dataset, load
from nzstats.research.inflation import backtest, design
from nzstats.research.inflation import prices as price_store
from nzstats.research.inflation.prices import PriceData
from nzstats.research.prospective import archive, events, live, vintages
from nzstats.research.prospective.calibration import Calibration, best_with_cdf, calibrate
from nzstats.stats.periods import add_months
from nzstats.store.db import one_moment

log = logging.getLogger(__name__)


def annual_rates(index: Mapping[str, float]) -> dict[str, float]:
    return {q: 100 * (v / b - 1) for q, v in index.items() if (b := index.get(add_months(q, -12)))}


def quarter_groups(data: Dataset) -> dict[str, Callable[[str], bool]]:
    annual = annual_rates(data.newest(econ.CPI))
    return {
        "calm": lambda q: not econ.is_exceptional(q),
        "covid": econ.is_exceptional,
        "inflation_above_3": lambda q: annual.get(q, 0.0) > 3,
    }


def threshold(event: events.Event, data: Dataset, quarter: str) -> float | None:
    """What the forecast of a quarter is compared with, from figures published before it. GDP and the unemployment rate are
    published to one decimal, so half a step separates a fall from no change."""
    if event.target == "gdp":
        return -0.05
    before = add_months(quarter, -3)
    if event.target == "unemployment":
        last = data.newest(econ.UNEMPLOYMENT).get(before)
        return None if last is None else last + 0.05
    index = data.newest(econ.CPI)
    if before not in index or add_months(quarter, -12) not in index:
        return None
    rate = 3.0 if event.name == "inflation_above_3" else annual_rates(index).get(before)
    return None if rate is None else 100 * ((1 + rate / 100) * index[add_months(quarter, -12)] / index[before] - 1)  # fmt: skip


def with_events(data: Dataset, found: live.Live, history: live.History) -> list[live.Made]:
    """The forecasts, the ones shown with what may be said about each event."""
    out = []
    for m in found.made:
        key = m.target, m.horizon, m.model
        c, past, assessed = found.calibrations.get(key), history.get(key, ()), []
        for event in events.EVENTS if m.shown else ():
            if event.target != m.target:
                continue
            limits = {
                p.quarter: t for p in past if (t := threshold(event, data, p.quarter)) is not None
            }
            limit = threshold(event, data, m.quarter)
            # A forecast from other inputs has no record. Without the quarter before there is no threshold.
            now = None if limit is None or m.reason else (m.value, limit)
            assessed.append(
                asdict(events.assess(event, best_with_cdf(c) if c else None, past, limits, now))
            )
        out.append(replace(m, extra={**m.extra, "events": assessed}) if assessed else m)
    return out


def calibration_payload(c: Calibration) -> dict:
    return {
        "chosen": c.chosen,
        "shown_levels": list(c.shown_levels()),
        "families": [{**asdict(r), "supported": r.supported} for r in c.families.values()],
        "groups": {g: {str(level): list(pair) for level, pair in x.items()} for g, x in c.groups.items()},
    }  # fmt: skip


def _exploratory(run: backtest.Run) -> dict:
    samples = {"all": lambda q: True, "calm": lambda q: not econ.is_exceptional(q), "recent": lambda q: q >= econ.HOLDOUT_FROM}  # fmt: skip
    rows = []
    for horizon in design.HORIZONS:
        for model in (*design.FROZEN, *design.MODELS):
            reference = design.REFERENCE[horizon]
            for sample, inside in samples.items():
                c = backtest.compare(run.records, model, reference, horizon, inside)
                if c is not None:
                    rows.append({**asdict(c), "sample": sample})
    tests = backtest.primary_tests(run.records)
    primary = []
    for name, model, reference, horizon in design.PRIMARY:
        c = backtest.compare(run.records, model, reference, horizon)
        primary.append({"hypothesis": name, "model": model, "reference": reference, "horizon": horizon,
                        "p_value": tests[model, reference, horizon], "rmse_ratio": c.rmse_ratio if c else None, "n": c.n if c else 0})  # fmt: skip
    series: dict[str, dict[str, dict[str, float]]] = {}
    actual = {}
    for r in run.records:
        if r.model in ("components", "mean4"):
            series.setdefault(r.horizon, {}).setdefault(r.model, {})[r.quarter] = r.value
            actual[r.quarter] = r.actual
    return {"rows": rows, "primary": primary, "series": series, "actual": actual}


class ForecastBuilder:
    def __init__(self, *, exploratory: Callable[[Dataset, PriceData], backtest.Run] = backtest.run,
                 now_fn: Callable[[], datetime] = utc_now) -> None:  # fmt: skip
        self._exploratory, self._now, self._lock = exploratory, now_fn, threading.Lock()

    def building(self) -> bool:
        return self._lock.locked()

    def build(self, conn: sqlite3.Connection) -> archive.Outcome:
        with self._lock:
            now = self._now()
            try:
                outcome = self._build(conn, now)
            except Exception:
                log.exception("the forecasts could not be archived; earlier ones stay")
                outcome = "failed"
            try:
                archive.record_check(conn, now, outcome)
            except sqlite3.Error:
                log.exception("the state of the forecast archive could not be recorded")
            return outcome

    def _build(self, conn: sqlite3.Connection, now: datetime) -> archive.Outcome:
        with one_moment(conn):
            data, prices = load(conn, now), price_store.load(conn, now)
            run_id = econ_store.find(conn, data.fingerprint)
            econ_run = econ_store.read(conn, run_id) if run_id else None
            if econ_run is None:
                return "no_data"
            print_ = archive.fingerprint(data, prices)
            state_id = archive.find(conn, print_)
            readiness = vintages.audit(conn) if state_id is None else None
        groups = quarter_groups(data)
        history = live.frozen_history(econ_run.cells)
        if state_id is not None:
            have = archive.held_quarters(conn, state_id)
            open_now = {
                (t, q) for t in econ.TARGETS for q, _ in econ_nowcast.live_quarters(data, t, now)
            }
            # A target that could not be judged has no forecast, however often it is asked for.
            possible = {(n.target, n.quarter) for n in econ_run.nowcasts}
            if not (open_now & possible) - have:
                return "unchanged"
            began = (
                backtest.Run([], {}, {}) if not prices.copies else self._exploratory(data, prices)
            )
            found = live.forecast_now(conn, data, prices, econ_run, history | live.price_history(began), now, groups)  # fmt: skip
            return (
                "stored"
                if archive.add(conn, state_id, with_events(data, found, history), now)
                else "unchanged"
            )
        began_at = time.monotonic()
        run = self._exploratory(data, prices) if prices.copies else backtest.Run([], {}, {})
        history |= live.price_history(run)
        found = live.forecast_now(conn, data, prices, econ_run, history, now, groups)
        calibrations = found.calibrations
        for horizon in design.HORIZONS:  # the page shows these at every origin
            for model in {live.reference("cpi", horizon), "components", "bayes_prices"}:
                if (key := ("cpi", horizon, model)) not in calibrations and history.get(key):
                    calibrations[key] = calibrate(history[key], groups)
        payload = {
            "exploratory": _exploratory(run) if run.records else None,
            "calibration": {"/".join(k): calibration_payload(c) for k, c in sorted(calibrations.items())},
            "weights_changed": prices.weights_changed,
            "vintages": readiness,
        }  # fmt: skip
        inputs = live.inputs(data, prices)
        archive.save(conn, print_, cutoff=max(i["published_at"] for i in inputs.values()), econ_run_id=econ_run.id, inputs=inputs,
                     payload=payload, seconds=time.monotonic() - began_at, made=with_events(data, found, history), now=now)  # fmt: skip
        return "stored"

    def source(self, conn: sqlite3.Connection, now: datetime, stop: threading.Event) -> tuple[int, list[dict]]:  # fmt: skip
        """As a step of the on-open check. It makes no request."""
        del now
        if not stop.is_set() and self.build(conn) == "failed":
            return 0, [
                {"key": "forecast_archive", "outcome": "failed", "error_class": "unexpected"}
            ]
        return 0, []
