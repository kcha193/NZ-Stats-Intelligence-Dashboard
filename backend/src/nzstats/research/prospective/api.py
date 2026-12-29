"""The inflation and track record routes (Phase 5C), mounted only by `drafts_api.internal_drafts_router`, behind its gate.

Loopback only and read-only. Official figures and this project's own forecasts: no institution's forecast is read here.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, Request, Response

from nzstats.clock import to_akl_iso, utc_now
from nzstats.research.econometrics.data import load
from nzstats.research.inflation import design
from nzstats.research.inflation import prices as price_store
from nzstats.research.inflation.monthly import summary
from nzstats.research.private_api import _HEADERS, Conn, PrivateRoute
from nzstats.research.prospective import api_models as m
from nzstats.research.prospective import archive, track
from nzstats.research.prospective.archive import State, Stored
from nzstats.research.prospective.live import published_at
from nzstats.store.db import one_moment

log = logging.getLogger(__name__)
T = TypeVar("T")
_BASE = "/internal/econometrics"


def _usable(make: Callable[[Any], T], body: Any, what: str) -> T | None:
    """One damaged part of a stored state takes away only itself."""
    if body is None:
        return None
    try:
        return make(body)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        log.error("the stored %s cannot be shown: %s", what, type(exc).__name__)
        return None


def _status(c: sqlite3.Connection) -> m.ForecastStatusOut:
    row = archive.last_check(c)
    return m.ForecastStatusOut(checked_at=to_akl_iso(row["checked_at"]) if row else None, outcome=row["outcome"] if row else None)  # fmt: skip


def _due(c: sqlite3.Connection, target: str, quarter: str) -> str | None:
    day = published_at(c, target, quarter)
    return to_akl_iso(day) if day else None


def _paths(rows: Sequence[Stored], quarter: str) -> list[m.PathOut]:
    """How the forecast shown and the sum of components moved while the quarter was open."""
    out = []
    held = [r for r in rows if r.target == "cpi" and r.quarter == quarter and r.reason != "already_published"]  # fmt: skip
    shown = next((r.model for r in reversed(held) if r.shown), None)
    for model in dict.fromkeys(x for x in (shown, "components") if x):
        steps = [m.step_out(r) for r in held if r.model == model]
        if steps:
            out.append(m.PathOut(model=model, title=m.title("cpi", model), steps=steps))
    return out


def _quarters(c: sqlite3.Connection, state: State, rows: Sequence[Stored], judged: dict[tuple[str, str, str], int]) -> list[m.QuarterOut]:  # fmt: skip
    mine = [r for r in rows if r.state_id == state.id and r.target == "cpi"]
    out = []
    for quarter in sorted({r.quarter for r in mine}):
        held = [r for r in mine if r.quarter == quarter]
        values = [r.value for r in held]
        parts = next((r.extra.get("parts") for r in held if r.model == "components"), None)
        out.append(m.QuarterOut(
            quarter=quarter, horizon=held[0].horizon, due=_due(c, "cpi", quarter), parts=_usable(m.parts_out, parts, "parts of a forecast"),
            forecasts=[m.forecast_out(r, judged.get(("cpi", r.horizon, r.model), 0)) for r in held],
            paths=_paths(rows, quarter), lowest=min(values), highest=max(values),
        ))  # type: ignore[arg-type]  # fmt: skip
    return out


def forecast_router(*, gate: Callable[[Request], None]) -> APIRouter:
    router = APIRouter(route_class=PrivateRoute)
    deps = [Depends(gate)]

    @router.get(f"{_BASE}/inflation", response_model=m.InflationPageOut, dependencies=deps)
    def inflation(c: Conn, response: Response) -> m.InflationPageOut:
        response.headers.update(_HEADERS)
        with one_moment(c):
            now = utc_now()
            data, prices = load(c, now), price_store.load(c, now)
            state = archive.current(c, archive.fingerprint(data, prices))
            monthly = summary(prices)
            quarters, events, exploratory = [], [], None
            if state is not None:
                rows = archive.rows(c)
                judged = {(r.target, r.horizon, r.model): len(r.judged) for r in track.track(c, data).records}  # fmt: skip
                quarters = _quarters(c, state, rows, judged)
                events = [e for r in rows if r.state_id == state.id and r.shown for e in _usable(m.events_out, r, "events") or ()]  # fmt: skip
                exploratory = _usable(m.exploratory_out, state.payload.get("exploratory"), "exploratory results")  # fmt: skip
            return m.InflationPageOut(status=_status(c), state=_usable(m.state_out, state, "state"), quarters=quarters, events=events,
                                      monthly=m.monthly_out(monthly) if monthly else None, exploratory=exploratory)  # fmt: skip

    @router.get(f"{_BASE}/track-record", response_model=m.TrackPageOut, dependencies=deps)
    def track_record(c: Conn, response: Response) -> m.TrackPageOut:
        response.headers.update(_HEADERS)
        with one_moment(c):
            now = utc_now()
            data, prices = load(c, now), price_store.load(c, now)
            t = track.track(c, data)
            state = archive.current(c, archive.fingerprint(data, prices))
            count, began = c.execute("SELECT COUNT(*), MIN(created_at) FROM research_prospective_forecast").fetchone()  # fmt: skip
            groups: dict[tuple[str, str, str], list[Stored]] = {}
            for r in t.waiting:
                groups.setdefault((r.target, r.quarter, r.horizon), []).append(r)
            payload = state.payload if state else {}
            return m.TrackPageOut(
                status=_status(c), needs=m.NeedsOut(supported=track.MIN_SUPPORTED, coverage=track.MIN_COVERAGE, test=track.MIN_TEST),
                began=to_akl_iso(began) if began else None, archived=count,
                waiting=[m.WaitingOut(target=k[0], quarter=k[1], horizon=k[2], models=len(v), made_at=to_akl_iso(max(r.created_at for r in v)), due=_due(c, k[0], k[1]))
                         for k, v in sorted(groups.items(), key=lambda x: (x[0][1], x[0][0], x[0][2]))],
                records=[m.record_out(r) for r in t.records],
                judged=[m.judged_out(j) for r in t.records for j in r.judged if j.row.shown or r.model in (*design.MODELS, "bridge_fuel")],
                left_out=dict(t.left_out), calibration=_usable(m.calibration_out, payload.get("calibration"), "calibration") or [],
                vintages=_usable(lambda v: [m.VintageOut(**x) for x in v], payload.get("vintages"), "vintages") or [],
            )  # type: ignore[arg-type]  # fmt: skip

    return router
