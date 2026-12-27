"""What was officially known, and when (Phase 4AV). Read-only, from the stored vintages.

Four different things are kept apart for one quarter:

- `first_release`: the figure in the quarter's own release, from a copy captured on the day it came out;
- `own_release_captured_late`: the same release, but captured later. Stats NZ may have corrected the file in between, so it
  is the earliest figure held and is not called the first publication;
- `later_release`: the quarter's own release is not held; the earliest later one that states it is used;
- `latest`: the figure in the newest release held, after every revision, rebasing or benchmark since.

A first publication is never reconstructed from later data. Stats NZ does not mark a figure "final" in these files, so no
figure is called final here. The cash rate's quarterly average is a fact about decisions and is `not_revised`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from nzstats.clock import AKL
from nzstats.ocr.store import current_ocr
from nzstats.research.intelligence.measures import OCR, SPECS, MeasureSpec
from nzstats.research.outcomes import akl_date, compute, quarter_end
from nzstats.research.rbnz_mps import _last_published
from nzstats.store.repo import list_vintages, supports_first_publication, vintage_points

ObservedBasis = Literal["first_release", "own_release_captured_late", "later_release", "latest", "not_revised"]  # fmt: skip


@dataclass(frozen=True)
class Observed:
    value: Decimal
    released_on: date
    release: str
    basis: ObservedBasis


@dataclass(frozen=True)
class Known:
    """The official figures out before a given day."""

    points: Mapping[str, Decimal]
    basis: Literal["as_published", "revised_data"]
    through: str  # the last quarter known


@dataclass(frozen=True)
class _Vintage:
    release: str
    reference: str | None
    released_on: date
    captured_on: date
    points: Mapping[str, Decimal]
    on_release_day: bool


class Outcomes:
    """Every official figure needed to score forecasts, loaded once per request."""

    def __init__(self, conn: sqlite3.Connection, now: datetime) -> None:
        today = now.astimezone(AKL).date()
        raw: dict[int, dict[str, float]] = {}
        self._first: dict[
            str, list[_Vintage]
        ] = {}  # each release's earliest copy, oldest release first
        self._latest: dict[
            str, list[_Vintage]
        ] = {}  # each release's current copy, oldest release first
        self._rate: dict[str, Decimal] = {}
        for key, spec in SPECS.items():
            if spec.official is None:
                rate = current_ocr(conn)
                cent = Decimal("0.01")
                self._rate = {
                    q.quarter: q.average.quantize(cent, rounding=ROUND_HALF_UP)
                    for q in (rate.quarters if rate else ())
                    if quarter_end(q.quarter) < today
                }
                continue
            infos = [i for i in list_vintages(conn, spec.official.series) if date.fromisoformat(akl_date(i.published_at)) <= today]  # fmt: skip
            earliest, current = {}, {}
            for info in infos:
                current[info.release_key] = info
                held = earliest.get(info.release_key)
                if held is None or info.vintage_id < held.vintage_id:
                    earliest[info.release_key] = info
            reference = {
                r["release_key"]: r["reference_period"]
                for r in conn.execute("SELECT release_key, reference_period FROM release")
            }

            def load(info, spec: MeasureSpec = spec, reference: dict = reference) -> _Vintage:
                if info.vintage_id not in raw:
                    raw[info.vintage_id] = {p: v.value for p, v in vintage_points(conn, info.vintage_id).items() if v.value is not None}  # fmt: skip
                return _Vintage(info.release_key, reference.get(info.release_key), date.fromisoformat(akl_date(info.published_at)),
                                date.fromisoformat(akl_date(info.captured_at)), _figures(spec, raw[info.vintage_id]), supports_first_publication(conn, info))  # fmt: skip

            self._first[key] = [load(i) for i in earliest.values()]
            self._latest[key] = [load(i) for i in current.values()]

    def first(self, measure: str, quarter: str) -> Observed | None:
        if measure == OCR:
            return self._policy(quarter)
        for v in self._first.get(measure, []):
            if v.reference == quarter and quarter in v.points:
                basis: ObservedBasis = "first_release" if v.on_release_day else "own_release_captured_late"  # fmt: skip
                return Observed(v.points[quarter], v.released_on, v.release, basis)
        for v in self._first.get(measure, []):
            if quarter in v.points:
                return Observed(v.points[quarter], v.released_on, v.release, "later_release")
        return None

    def latest(self, measure: str, quarter: str) -> Observed | None:
        if measure == OCR:
            return self._policy(quarter)
        held = self._latest.get(measure, [])
        if not held or quarter not in held[-1].points:
            return None
        v = held[-1]
        return Observed(v.points[quarter], v.released_on, v.release, "latest")

    def revised(self, measure: str, quarter: str) -> Decimal | None:
        first, latest = self.first(measure, quarter), self.latest(measure, quarter)
        return latest.value - first.value if first and latest else None

    def release_day(self, measure: str, quarter: str) -> date | None:
        """The day the quarter's own figure came out; None when that release is not held."""
        if measure == OCR:
            return quarter_end(quarter) + timedelta(days=1) if quarter in self._rate else None
        return next((v.released_on for v in self._first.get(measure, []) if v.reference == quarter), None)  # fmt: skip

    def known_before(self, measure: str, day: date) -> Known | None:
        """The official figures published strictly before `day`, from the earliest copy held of the newest such release:
        a copy captured again later may carry a correction nobody had seen on that day. When even the earliest copy was taken
        on that day or after it, the figures count as revised ones.

        With no vintage that old, the newest data are cut where the publication lag says they ended. The figures are then
        revised ones, and `basis` says so."""
        if measure == OCR:
            points = {q: v for q, v in self._rate.items() if quarter_end(q) < day}
            return Known(points, "as_published", max(points)) if points else None
        before = [v for v in self._first.get(measure, []) if v.released_on < day]
        if before and before[-1].points:
            seen = (
                before[-1].captured_on < day
            )  # a copy taken later may hold a correction made in between
            return Known(before[-1].points, "as_published" if seen else "revised_data", max(before[-1].points))  # fmt: skip
        held = self._latest.get(measure, [])
        if not held:
            return None
        last = _last_published(day, SPECS[measure].lag_days)
        points = {q: v for q, v in held[-1].points.items() if q <= last}
        return Known(points, "revised_data", max(points)) if points else None

    def history(self, measure: str) -> Mapping[str, Decimal]:
        """The newest figure of every quarter."""
        if measure == OCR:
            return self._rate
        held = self._latest.get(measure, [])
        return held[-1].points if held else {}

    def _policy(self, quarter: str) -> Observed | None:
        if quarter not in self._rate:
            return None
        ended = quarter_end(quarter) + timedelta(days=1)
        return Observed(self._rate[quarter], ended, "official-cash-rate", "not_revised")


def _figures(spec: MeasureSpec, raw: dict[str, float]) -> dict[str, Decimal]:
    official = spec.official
    assert official is not None
    found = raw if official.cpi is None else {q: compute(official.cpi, raw, q) for q in raw}
    step = Decimal(1).scaleb(-spec.decimals)
    return {q: Decimal(repr(v)).quantize(step, rounding=ROUND_HALF_UP) + 0 for q, v in found.items() if v is not None}  # fmt: skip
