"""The modelling dataset (Phase 5B): official figures with the day each became known. Read-only.

Two ways to ask what was known on a day, kept apart on purpose:

- `known`: the newest figures, cut where the release delays say they ended. Later revisions are in them. Pseudo real time.
- `held`: the copy of each release that was out by then, as it stood. `authentic` only when every copy had also been captured
  by then; a series without a copy that old falls back to `known` and the whole set stops being authentic.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from nzstats.clock import AKL, from_utc_iso, to_utc_iso
from nzstats.ocr.store import current_ocr
from nzstats.research.econometrics import design
from nzstats.stats.periods import add_months
from nzstats.store.repo import list_vintages, vintage_points


@dataclass(frozen=True)
class Copy:
    """One stored copy of a series, from one release."""

    vintage_id: int
    release_key: str
    published_at: str
    captured_at: str
    points: Mapping[str, float]


@dataclass(frozen=True)
class Info:
    """What was known on `day`: figures by series, and the last period of each."""

    day: date
    points: Mapping[str, Mapping[str, float]]

    @property
    def last(self) -> dict[str, str]:
        return {k: max(v) for k, v in self.points.items() if v}

    def values(self, key: str) -> Mapping[str, float]:
        return self.points.get(key, {})


@dataclass(frozen=True)
class Held:
    info: Info
    authentic: bool


def _day(stamp: str) -> date:
    return from_utc_iso(stamp).astimezone(AKL).date()


class Dataset:
    """Every copy of every series, oldest release first."""

    def __init__(self, copies: Mapping[str, tuple[Copy, ...]], decisions: tuple[tuple[date, float], ...] = ()) -> None:  # fmt: skip
        self.copies = {k: v for k, v in copies.items() if v}
        self.decisions = decisions
        self._newest = {k: v[-1].points for k, v in self.copies.items()}

    def newest(self, key: str) -> Mapping[str, float]:
        return self._newest.get(key, {})

    def _cut(self, key: str, day: date) -> dict[str, float]:
        return {p: v for p, v in self._newest[key].items() if design.available_on(key, p) <= day}

    def known(self, day: date) -> Info:
        return Info(day, {k: cut for k in self.copies if (cut := self._cut(k, day))})

    def held(self, day: date) -> Held:
        points: dict[str, Mapping[str, float]] = {}
        authentic = True
        for key, copies in self.copies.items():
            if key == design.CASH_RATE:  # one copy holds every quarter; each has a date of its own
                points[key] = self._cut(key, day)
                continue
            out = [c for c in copies if _day(c.published_at) <= day]
            seen = [
                c
                for c in out
                if c.release_key == out[-1].release_key and _day(c.captured_at) <= day
            ]
            if out:
                points[key] = (
                    seen[-1]
                    if seen
                    else next(c for c in out if c.release_key == out[-1].release_key)
                ).points
                authentic = authentic and bool(seen)
            else:
                authentic = False
                if cut := self._cut(key, day):
                    points[key] = cut
        return Held(Info(day, points), authentic)

    @property
    def fingerprint(self) -> str:
        """Identifies the figures and when each release came out; opening the dashboard on another day changes nothing."""
        body = {k: [[c.published_at, sorted(c.points.items())] for c in v] for k, v in sorted(self.copies.items())}  # fmt: skip
        return hashlib.sha256(json.dumps([design.DESIGN_VERSION, body]).encode()).hexdigest()


def _cash_rate(decisions: tuple[tuple[date, float], ...], now: date) -> dict[str, float]:
    """The average rate over the days of each complete quarter, from the days decisions took effect."""
    out: dict[str, float] = {}
    if not decisions:
        return out
    first = decisions[0][0]
    quarter = f"{first.year}-{(first.month - 1) // 3 * 3 + 3:02d}"
    quarter = add_months(quarter, 3)  # the first quarter wholly covered
    while design.period_end(quarter) < now:
        end = design.period_end(quarter)
        start = design.period_end(add_months(quarter, -3)) + timedelta(days=1)
        rate = next(r for d, r in reversed(decisions) if d <= start)
        total, at = 0.0, start
        for d, r in [x for x in decisions if start < x[0] <= end]:
            total += rate * (d - at).days
            rate, at = r, d
        out[quarter] = (total + rate * ((end - at).days + 1)) / ((end - start).days + 1)
        quarter = add_months(quarter, 3)
    return out


def load(conn: sqlite3.Connection, now: datetime) -> Dataset:
    """Every release published by `now`, with all its copies."""
    moment, copies = to_utc_iso(now), {}
    for keys in design.SLUGS.values():
        for key in keys:
            copies[key] = tuple(
                Copy(i.vintage_id, i.release_key, i.published_at, i.captured_at,
                     {p: v.value for p, v in vintage_points(conn, i.vintage_id).items() if v.value is not None})
                for i in list_vintages(conn, key) if i.published_at <= moment
            )  # fmt: skip
    rate = current_ocr(conn)
    today = now.astimezone(AKL).date()
    decisions = tuple(
        (day, float(d.rate))
        for d in (rate.decisions if rate else ())
        if (day := d.effective_on or d.announced_on) <= today
    )
    if points := _cash_rate(decisions, today):
        # Decisions are never revised and each has its own date, so one copy is as good as many.
        copies[design.CASH_RATE] = (Copy(0, "official-cash-rate", "1999-01-01T00:00:00Z", "1999-01-01T00:00:00Z", points),)  # fmt: skip
    return Dataset(copies, decisions)
