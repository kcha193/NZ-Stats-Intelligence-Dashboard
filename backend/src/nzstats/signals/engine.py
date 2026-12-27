"""Signals from the stored releases, as they stood at any moment (Phase 5A). Read-only.

Point in time: a release counts once its publication time has passed. Of its stored copies the newest captured by then is
used; when every copy was captured later, the earliest is, and the signal says so (`captured_late`), because Stats NZ may
have corrected the file in between. Nothing published after the moment asked for can reach a signal.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from nzstats.clock import to_utc_iso
from nzstats.signals import measure
from nzstats.signals.indicators import BY_KEY, FOLLOWED_SLUGS, INDICATORS, Indicator
from nzstats.stats.periods import add_months, months_between
from nzstats.store.repo import VintageInfo, list_vintages, vintage_points

_TAIL = {
    3: 21,
    1: 37,
}  # observations kept for a small chart: five years of quarters, three of months
ALL_CONTRIBUTIONS = "cpi.contrib.a.%"


@dataclass(frozen=True)
class Signal:
    indicator: str
    period: str
    value: Decimal
    previous_period: str | None
    previous: Decimal | None
    revised_from: (
        Decimal | None
    )  # the previous figure as the release before stated it, when that differs
    change: Decimal | None
    relative_change: (
        Decimal | None
    )  # percent, for counts of people only: a percentage of a percentage misleads
    year_ago: Decimal | None
    move: Decimal | None
    size: measure.Size
    percentile: float | None
    run: int
    extreme: tuple[Literal["highest", "lowest"], str] | None
    history: tuple[tuple[str, Decimal], ...]
    release_key: str
    release_title: str
    published_at: str
    vintage_id: int
    captured_late: bool

    @property
    def spec(self) -> Indicator:
        return BY_KEY[self.indicator]

    @property
    def extreme_months(self) -> int:
        """How far back the level was last as high, or as low; 0 when that is recent or never happened."""
        return months_between(self.extreme[1], self.period) if self.extreme else 0


@dataclass(frozen=True)
class Contribution:
    """The CPI group that added most to annual inflation, in the percentage points Stats NZ publishes."""

    group: str
    points: Decimal
    groups: int
    period: str
    vintage_id: int
    release_key: str
    release_title: str
    published_at: str


class _Reader:
    """Vintages and points, each read once."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._infos: dict[str, list[VintageInfo]] = {}
        self._points: dict[int, dict[str, float]] = {}

    def held(self, series: str, as_of: str) -> list[tuple[VintageInfo, bool]]:
        """(copy, captured late) for every release published by `as_of`, oldest release first."""
        if series not in self._infos:
            self._infos[series] = list_vintages(self._conn, series)
        by_release: dict[str, list[VintageInfo]] = defaultdict(list)
        for info in self._infos[series]:
            if info.published_at <= as_of:
                by_release[info.release_key].append(info)
        out = []
        for copies in by_release.values():
            known = [c for c in copies if c.captured_at <= as_of]
            out.append((known[-1], False) if known else (min(copies, key=lambda c: c.vintage_id), True))  # fmt: skip
        return out

    def points(self, vintage_id: int) -> dict[str, float]:
        if vintage_id not in self._points:
            self._points[vintage_id] = {p: v.value for p, v in vintage_points(self._conn, vintage_id).items()}  # fmt: skip
        return self._points[vintage_id]


def _signal(reader: _Reader, ind: Indicator, as_of: str, release_key: str | None) -> Signal | None:
    held = reader.held(ind.series, as_of)
    if release_key is not None and (not held or held[-1][0].release_key != release_key):
        return None
    if not held:
        return None
    info, late = held[-1]
    values = measure.transform(ind, reader.points(info.vintage_id))
    if not values:
        return None
    period = max(values)
    moved, before = measure.moves(ind, values), add_months(period, -ind.compare)
    previous = values.get(before)
    change = None if previous is None else values[period] - previous
    stated = None
    if len(held) > 1 and previous is not None:
        earlier = measure.transform(ind, reader.points(held[-2][0].vintage_id)).get(before)
        stated = earlier if earlier is not None and earlier != previous else None
    relative = None
    if ind.unit == "people" and change is not None and previous is not None and previous > 0 and values[period] >= 0:  # fmt: skip
        relative = (change / previous * 100).quantize(Decimal("0.1"))
    size = measure.size_of(ind, moved, period) if period in moved else measure.Size("unranked", None, None, 0)  # fmt: skip
    return Signal(
        ind.key, period, values[period], before if previous is not None else None, previous, stated, change, relative,
        values.get(add_months(period, -12)), moved.get(period), size, measure.value_percentile(values, period),
        measure.run_length(ind, moved, period), measure.extreme_since(values, period),
        tuple(measure.tail(values, period, _TAIL[ind.step])), info.release_key, info.title, info.published_at, info.vintage_id, late,
    )  # fmt: skip


def signals_at(conn: sqlite3.Connection, as_of: datetime, indicators: Iterable[Indicator] = INDICATORS) -> tuple[Signal, ...]:  # fmt: skip
    """The newest signal of every indicator that has one, from what was published by `as_of`."""
    reader, moment = _Reader(conn), to_utc_iso(as_of)
    return tuple(s for i in indicators if (s := _signal(reader, i, moment, None)) is not None)


def signals_between(conn: sqlite3.Connection, start: datetime, end: datetime) -> tuple[Signal, ...]:
    """What each release published after `start` and by `end` said on its day, newest release first."""
    marks = ",".join("?" * len(FOLLOWED_SLUGS))
    releases = conn.execute(
        f"SELECT r.release_key, r.series_slug, r.published_at FROM release r WHERE r.series_slug IN ({marks})"
        " AND r.published_at > ? AND r.published_at <= ? AND EXISTS (SELECT 1 FROM vintage v WHERE v.release_id = r.id)"
        " ORDER BY r.published_at DESC, r.id DESC",
        (*FOLLOWED_SLUGS, to_utc_iso(start), to_utc_iso(end)),
    ).fetchall()  # fmt: skip
    reader = _Reader(conn)
    return tuple(
        s for r in releases for i in INDICATORS if i.slug == r["series_slug"]
        and (s := _signal(reader, i, r["published_at"], r["release_key"])) is not None
    )  # fmt: skip


def top_contribution(conn: sqlite3.Connection, cpi: Signal) -> Contribution | None:
    """The largest contributor to annual inflation in the release `cpi` came from; None when it states no contributions."""
    rows = conn.execute(
        "SELECT v.id AS vintage_id, d.key, d.name, o.value FROM vintage v JOIN vintage_series_definition d ON d.vintage_id = v.id"
        " JOIN observation o ON o.vintage_id = v.id WHERE d.key LIKE ? AND o.period = ? AND v.release_id ="
        " (SELECT release_id FROM vintage WHERE id = ?) AND v.bundle_sha256 = (SELECT bundle_sha256 FROM vintage WHERE id = ?)",
        (ALL_CONTRIBUTIONS, cpi.period, cpi.vintage_id, cpi.vintage_id),
    ).fetchall()  # fmt: skip
    if len(rows) < 2:
        return None
    ordered = sorted(rows, key=lambda r: r["value"], reverse=True)
    top = ordered[0]
    if top["value"] <= 0 or top["value"] == ordered[1]["value"]:
        return None  # a tie has no largest
    points = Decimal(repr(top["value"])).quantize(Decimal("0.01"))
    return Contribution(top["name"].split(",")[0], points, len(rows), cpi.period, top["vintage_id"], cpi.release_key, cpi.release_title, cpi.published_at)  # fmt: skip


def by_key(signals: Iterable[Signal]) -> Mapping[str, Signal]:
    return {s.indicator: s for s in signals}
