"""The economic briefing's routes (Phase 5A), mounted only by `drafts_api.internal_drafts_router`, behind its gate.

Loopback only, the local dashboard only, off unless internal analysis is on. Reads use a read-only connection and call no
model and no network. `POST refresh` starts the builder in the background and answers at once; it needs the page's own
`Origin`, like every request here that changes something. Responses are not cached or indexed.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response

from nzstats.clock import AKL, to_akl_iso, utc_now
from nzstats.research.briefing import analyst, store
from nzstats.research.briefing import models as m
from nzstats.research.briefing.builder import BriefingBuilder, stated_now
from nzstats.research.briefing.check import reconcile
from nzstats.research.briefing.facts import developments, published_day
from nzstats.research.private_api import _HEADERS, Conn, PrivateRoute
from nzstats.research.registry import Institution, RegistryError
from nzstats.signals import calendar
from nzstats.store.db import one_moment

log = logging.getLogger(__name__)
MAX_DAYS = 366 * 5
FIRST_DAY, LAST_DAY = date(1900, 1, 1), date(2999, 12, 31)
_BASE = "/internal/briefing"


def _readings(conn: sqlite3.Connection, held: store.Stored, registry: Mapping[str, Institution], builder: BriefingBuilder | None,
              *, reading: bool) -> m.BriefingReadingsOut:  # fmt: skip
    """`reading`: whether the model was still on this briefing before the database was read."""
    allowed = analyst.permitted(held.snapshot.facts, registry)
    if not allowed:
        return m.BriefingReadingsOut(state="nothing_permitted", items=[])
    run = store.latest_run(conn, held.id)
    if run is None or run.status != "stored":
        if reading:
            return m.BriefingReadingsOut(state="running", items=[])
        if run is not None:
            return m.BriefingReadingsOut(state="failed", items=[], model=run.model)
        look = builder.model_state if builder is not None else None
        return m.BriefingReadingsOut(state=look if look in ("not_configured", "unavailable") else "not_run", items=[])  # fmt: skip
    shown = analyst.shown(run.readings, allowed, analyst.names(registry))
    return m.BriefingReadingsOut(
        state="shown" if shown else "none_passed", items=[m.BriefingReadingOut(text=r.text, fact_ids=list(r.fact_ids)) for r in shown],
        model=run.model, verifier_model=run.verifier_model, created_at=to_akl_iso(run.created_at), seconds=run.seconds,
        refused=dict(sorted(run.rejected.items())),
    )  # fmt: skip


def _status(conn: sqlite3.Connection, building: bool, *, confirms: bool) -> m.BriefingStatusOut:
    """`confirms`: the briefing shown is the newest stored, which is the only one a check compares with."""
    row = store.last_check(conn)
    return m.BriefingStatusOut(
        building=building, checked_at=to_akl_iso(row["checked_at"]) if row else None, outcome=row["outcome"] if row else None,
        confirmed_at=to_akl_iso(row["confirmed_at"]) if confirms and row and row["confirmed_at"] else None,
    )  # fmt: skip


def briefing_router(*, gate: Callable[[Request], None], load: Callable[[], Mapping[str, Institution]],
                    builder: BriefingBuilder | None = None, now_fn: Callable[[], datetime] = utc_now) -> APIRouter:  # fmt: skip
    router = APIRouter(route_class=PrivateRoute)
    deps = [Depends(gate)]

    def registry() -> Mapping[str, Institution] | None:
        try:
            return load()
        except (RegistryError, OSError) as exc:
            log.warning("the briefing shows nothing: %s", type(exc).__name__)
            return None

    def busy() -> tuple[bool, Callable[[int], bool]]:
        """What is still being written, taken BEFORE the database is read. The page stops asking when nothing is, so an answer
        that says so must hold everything written until then; taken afterwards, it could describe a newer state than it shows."""
        if builder is None:
            return False, lambda _id: False
        building, reading = builder.building(), builder.being_read()
        return building, lambda briefing_id: briefing_id in reading

    def out(c: sqlite3.Connection, held: store.Stored, reg: Mapping[str, Institution], *, reading: bool) -> m.EconomicBriefingOut:  # fmt: skip
        return m.briefing_out(held, _readings(c, held, reg, builder, reading=reading))  # fmt: skip

    @router.get(_BASE, response_model=m.BriefingPageOut, dependencies=deps)
    def latest(request: Request, c: Conn, response: Response) -> m.BriefingPageOut:
        response.headers.update(_HEADERS)
        reg, now, (building, reading) = registry(), now_fn(), busy()
        with one_moment(c):
            held = store.load(c, reg, stated_now(c, request.app.state.settings, reg)) if reg is not None else None  # fmt: skip
            newest = store.newest_id(c)
            return m.BriefingPageOut(
                briefing=out(c, held, reg, reading=reading(held.id)) if held is not None and reg is not None else None,
                status=_status(c, building, confirms=held is not None and held.id == newest),
                newer_hidden=held is not None and held.id != newest,
                upcoming=[m.BriefingUpcomingOut(title=u.title, published_at=to_akl_iso(u.published_at), state=u.state, followed=u.followed)
                          for u in calendar.upcoming(c, now)],
                missing=list(calendar.not_yet_held(c, now)), due=list(calendar.due(c, now)),
            )  # fmt: skip

    @router.get(f"{_BASE}/history", response_model=m.BriefingHistoryOut, dependencies=deps)
    def history(request: Request, c: Conn, response: Response) -> m.BriefingHistoryOut:
        response.headers.update(_HEADERS)
        reg = registry()
        return m.BriefingHistoryOut(items=[m.BriefingEntryOut(id=e.id, as_of=to_akl_iso(e.as_of), title=e.title)
                                           for e in (store.history(c, reg, stated_now(c, request.app.state.settings, reg)) if reg is not None else [])])  # fmt: skip

    @router.get(f"{_BASE}/developments", response_model=m.BriefingDevelopmentsOut, dependencies=deps)  # fmt: skip
    def look_back(c: Conn, response: Response, days: Annotated[int, Query(ge=1, le=MAX_DAYS)] = 31,
                  start: date | None = None, end: date | None = None) -> m.BriefingDevelopmentsOut:  # fmt: skip
        """The last `days`, or the days from `start` to `end`, both included."""
        response.headers.update(_HEADERS)
        now = now_fn()
        if start is None and end is None:
            until, first_day = now, now.astimezone(AKL).date() - timedelta(days=days)
            since = datetime.combine(first_day, time.min, tzinfo=AKL) - timedelta(seconds=1)
        elif (
            start is None
            or end is None
            or end < start
            or (end - start).days > MAX_DAYS
            or start < FIRST_DAY
            or start > now.astimezone(AKL).date()
            or end > LAST_DAY
        ):
            raise HTTPException(
                422, "give a start that has come and an end, in order, at most five years apart"
            )
        else:
            since = datetime.combine(start, time.min, tzinfo=AKL) - timedelta(seconds=1)
            until = min(now, datetime.combine(end + timedelta(days=1), time.min, tzinfo=AKL) - timedelta(seconds=1))  # fmt: skip
        first = c.execute("SELECT MIN(r.published_at) FROM release r JOIN vintage v ON v.release_id = r.id").fetchone()[0]  # fmt: skip
        return m.BriefingDevelopmentsOut(
            start=(since + timedelta(seconds=1)).astimezone(AKL).date().isoformat(), end=until.astimezone(AKL).date().isoformat(),
            held_from=to_akl_iso(first) if first else None,
            items=[m.fact_out(f, published_day(f).isoformat()) for f in developments(c, since, until) if reconcile(c, f)],
        )  # fmt: skip

    @router.get(f"{_BASE}/{{briefing_id}}", response_model=m.EconomicBriefingOut, dependencies=deps)
    def one(request: Request, c: Conn, response: Response, briefing_id: Annotated[int, Path(ge=1, le=2**63 - 1)]) -> m.EconomicBriefingOut:  # fmt: skip
        reg, (_, reading) = registry(), busy()
        with one_moment(c):
            held = store.load(c, reg, stated_now(c, request.app.state.settings, reg), briefing_id) if reg is not None else None  # fmt: skip
            if held is None or reg is None:
                raise HTTPException(404, "not found")
            response.headers.update(_HEADERS)
            return out(c, held, reg, reading=reading(briefing_id))

    @router.post(f"{_BASE}/refresh", response_model=m.BriefingStatusOut, dependencies=deps)
    def refresh(request: Request, c: Conn, response: Response) -> m.BriefingStatusOut:
        if request.headers.get("origin") != f"{request.url.scheme}://{request.headers.get('host', '')}":  # fmt: skip
            raise HTTPException(403, "a briefing can only be requested by the local dashboard")
        response.headers.update(_HEADERS)
        if builder is not None:
            builder.start()
        return _status(c, busy()[0], confirms=True)

    return router
