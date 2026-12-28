"""The nowcast page's routes (Phase 5B), mounted only by `drafts_api.internal_drafts_router`, behind its gate.

Loopback only, the local dashboard only, read-only but for one guarded POST that starts the builder in the background. The
Reserve Bank's projection is added here, on request, under the registry and the owner's file as they are now; it is never
stored with a nowcast.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from nzstats.clock import to_akl_iso, utc_now
from nzstats.research.bank_view import bank_view
from nzstats.research.drafts import ALLOWLIST_FILE, DraftAllowlistError, load_allowlist
from nzstats.research.econometrics import api_models as m
from nzstats.research.econometrics import design, store
from nzstats.research.econometrics.builder import EconometricsBuilder
from nzstats.research.econometrics.models import spec
from nzstats.research.econometrics.nowcast import Nowcast
from nzstats.research.intelligence.panel import PanelRow, build_panel
from nzstats.research.private_api import _HEADERS, Conn, PrivateRoute
from nzstats.research.registry import Institution, RegistryError
from nzstats.store.db import one_moment

log = logging.getLogger(__name__)
_BASE = "/internal/econometrics"
# The Reserve Bank's measure with the same definition as ours. Its CPI projection is annual, so ours is compared as annual.
_COMPARABLE: dict[design.Target, str] = {"gdp": "gdp:quarterly", "cpi": "cpi_inflation:annual", "unemployment": "unemployment:quarterly"}  # fmt: skip


def _reserve_bank(rows: tuple[PanelRow, ...], n: Nowcast) -> m.EconReserveBankOut | None:
    ours = n.annual if n.target == "cpi" else n.value
    held = [r for r in rows if r.kind == "central_bank" and r.measure == _COMPARABLE[n.target] and r.target == n.quarter and r.current]  # fmt: skip
    if not held or ours is None:
        return None
    r = max(held, key=lambda r: r.published_on)
    return m.EconReserveBankOut(measure=r.measure, value=float(r.value), published_on=r.published_on.isoformat(),
                                compared_with=ours, difference=ours - float(r.value))  # fmt: skip


def _previous(history: list[store.Past], run_id: int, n: Nowcast) -> m.EconPreviousOut | None:
    p = next((p for p in history if p.run_id != run_id and (p.target, p.quarter) == (n.target, n.quarter)), None)  # fmt: skip
    if p is None:
        return None
    return m.EconPreviousOut(value=p.value, created_at=to_akl_iso(p.created_at), model=p.model, title=spec(n.target, p.model).title)  # fmt: skip


def econometrics_router(*, gate: Callable[[Request], None], load: Callable[[], Mapping[str, Institution]],
                        builder: EconometricsBuilder | None = None) -> APIRouter:  # fmt: skip
    router = APIRouter(route_class=PrivateRoute)
    deps = [Depends(gate)]

    def panel(request: Request, c: sqlite3.Connection) -> tuple[PanelRow, ...]:
        """Empty when the registry or the owner's file cannot be read: the page then has no Reserve Bank figure."""
        try:
            registry = load()
            allowlist = load_allowlist(request.app.state.settings.data_dir / ALLOWLIST_FILE)
            return build_panel(c, registry, bank_view(c, registry, allowlist), allowlist).rows
        except (RegistryError, DraftAllowlistError, OSError) as exc:
            log.warning("no Reserve Bank projection is shown: %s", type(exc).__name__)
            return ()

    def status(c: sqlite3.Connection, building: bool) -> m.EconStatusOut:
        row = store.last_check(c)
        return m.EconStatusOut(building=building, checked_at=to_akl_iso(row["checked_at"]) if row else None,
                               outcome=row["outcome"] if row else None)  # fmt: skip

    def busy() -> bool:
        return builder is not None and builder.building()

    @router.get(_BASE, response_model=m.EconometricsPageOut, dependencies=deps)
    def page(request: Request, c: Conn, response: Response) -> m.EconometricsPageOut:
        response.headers.update(_HEADERS)
        building = (
            busy()
        )  # before the database is read, so "finished" is never said about an older run
        with one_moment(c):
            run, history = store.current(c, utc_now()), store.shown_history(c, 400)
            shown = None
            if run is not None:
                rows = panel(request, c)
                shown = m.run_out(run, [m.nowcast_out(n, run, _previous(history, run.id, n), _reserve_bank(rows, n))
                                        for n in run.nowcasts if n.headline])  # fmt: skip
            return m.EconometricsPageOut(
                run=shown, status=status(c, building),
                history=[m.EconPastOut(created_at=to_akl_iso(p.created_at), target=p.target, quarter=p.quarter, horizon=p.horizon,
                                       title=spec(p.target, p.model).title, status=p.status, value=p.value) for p in history[:60]],
            )  # fmt: skip

    @router.get(f"{_BASE}/backtest/{{target}}/{{horizon}}", response_model=m.EconBacktestOut, dependencies=deps)  # fmt: skip
    def backtest(c: Conn, response: Response, target: m.TargetKey, horizon: m.HorizonKey, run: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None) -> m.EconBacktestOut:  # fmt: skip
        """Each model's forecast against the result, quarter by quarter, from the run the page shows."""
        held = store.current(c, utc_now()) if run is None else store.read(c, run)
        cell = held.cells.get((target, horizon)) if held else None
        if cell is None:
            raise HTTPException(404, "not found")
        response.headers.update(_HEADERS)
        return m.EconBacktestOut(
            target=target, horizon=horizon, holdout_from=design.HOLDOUT_FROM,
            points=[m.EconBacktestPointOut(quarter=q, actual=a, values={k: a + e[q] for k, e in cell.errors.items() if q in e})
                    for q, a in cell.actual.items()],
        )  # fmt: skip

    @router.post(f"{_BASE}/refresh", response_model=m.EconStatusOut, dependencies=deps)
    def refresh(request: Request, c: Conn, response: Response) -> m.EconStatusOut:
        if request.headers.get("origin") != f"{request.url.scheme}://{request.headers.get('host', '')}":  # fmt: skip
            raise HTTPException(403, "nowcasts can only be requested by the local dashboard")
        response.headers.update(_HEADERS)
        if builder is not None:
            builder.start()
        return status(c, busy())

    return router
