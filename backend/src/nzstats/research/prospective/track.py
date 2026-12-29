"""How stored forecasts did once their results came out (Phase 5C, design section 9). Read-only; nothing is stored.

A forecast counts when it was made before the result was published and read what the tests read. The result is the first figure
published. A quarter counts once for each model and origin: the last forecast made there.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from nzstats.clock import from_utc_iso
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.data import Dataset
from nzstats.research.econometrics.evaluate import holm
from nzstats.research.econometrics.features import target_values
from nzstats.research.intelligence.metrics import diebold_mariano
from nzstats.research.prospective import archive
from nzstats.research.prospective.archive import Stored
from nzstats.research.prospective.live import reference

MIN_SUPPORTED, MIN_COVERAGE, MIN_TEST = 8, 20, 30


@dataclass(frozen=True)
class Outcome:
    """The result of one quarter, as it was first published and as it stands."""

    published_at: str
    first: float
    corrected: float | None  # a later copy of the same release, where it differs
    latest: float


def outcomes(data: Dataset, target: str) -> dict[str, Outcome]:
    """Quarters whose own release was stored. When only a later release holds a quarter, its first figure is not known."""
    out: dict[str, Outcome] = {}
    copies = sorted(data.copies.get(econ.TARGETS[target], ()), key=lambda c: (c.published_at, c.captured_at))  # type: ignore[index]  # fmt: skip
    seen: set[str] = set()
    for c in copies:
        results = target_values(target, c.points)  # type: ignore[arg-type]
        for q, v in results.items():
            if q not in seen and q == max(results):
                out[q] = Outcome(c.published_at, v, None, v)
            elif q in out:
                o = out[q]
                corrected = o.corrected
                if c.published_at == o.published_at:
                    corrected = v if v != o.first else None
                out[q] = Outcome(o.published_at, o.first, corrected, v)
            seen.add(q)
    return out


def bounds(level: float) -> tuple[float, float]:
    """The two quantiles a range runs between."""
    return round((1 - level) / 2, 3), round((1 + level) / 2, 3)


@dataclass(frozen=True)
class Judged:
    row: Stored
    outcome: Outcome

    @property
    def error(self) -> float:
        return self.row.value - self.outcome.first

    def inside(self, level: float) -> bool | None:
        """Whether the range stored with the forecast held the result; None without such a range."""
        low, high = bounds(level)
        q = self.row.quantiles.get(self.row.family or "", {})
        if level not in self.row.levels or low not in q or high not in q:
            return None
        return q[low] <= self.outcome.first <= q[high]


@dataclass(frozen=True)
class Record:
    """One model at one origin."""

    target: str
    horizon: str
    model: str
    status: str  # too_few | benchmark | experimental | supported | better
    judged: tuple[Judged, ...]
    pairs: int  # quarters in which the reference was judged too
    rmse: float | None = None
    mae: float | None = None
    bias: float | None = None
    rmse_ratio: float | None = None
    mae_ratio: float | None = None
    p_value: float | None = None
    coverage: Mapping[float, tuple[int, int]] = field(default_factory=dict)  # (hits, quarters)


@dataclass(frozen=True)
class Track:
    records: tuple[Record, ...]
    waiting: tuple[Stored, ...]  # the forecast that will count for each open quarter
    left_out: Mapping[str, int]  # why rows never count


def _last(rows: Sequence[Stored], data: Dataset) -> tuple[dict[tuple[str, str, str], dict[str, Judged]], list[Stored], dict[str, int]]:  # fmt: skip
    results = {t: outcomes(data, t) for t in econ.TARGETS}
    known = {t: target_values(t, data.newest(key)) for t, key in econ.TARGETS.items()}
    judged: dict[tuple[str, str, str], dict[str, Judged]] = {}
    waiting: dict[tuple[str, str, str, str], Stored] = {}
    left_out: dict[str, int] = {}
    for r in rows:
        if r.reason:
            left_out[r.reason] = left_out.get(r.reason, 0) + 1
            continue
        found = results[r.target].get(r.quarter)
        if found is None:
            if r.quarter in known[r.target]:
                left_out["release_not_stored"] = left_out.get("release_not_stored", 0) + 1
            else:
                waiting[r.target, r.horizon, r.model, r.quarter] = r
        elif from_utc_iso(r.created_at) >= from_utc_iso(found.published_at):
            # The calendar was wrong when it was made: the published time decides.
            left_out["already_published"] = left_out.get("already_published", 0) + 1
        else:
            judged.setdefault((r.target, r.horizon, r.model), {})[r.quarter] = Judged(r, found)
    return judged, list(waiting.values()), left_out


def _coverage(held: Sequence[Judged]) -> dict[float, tuple[int, int]]:
    out = {}
    for level in (0.5, 0.8, 0.95):
        inside = [x for j in held if (x := j.inside(level)) is not None]
        if len(inside) >= MIN_COVERAGE:
            out[level] = sum(inside), len(inside)
    return out


def track(conn: sqlite3.Connection, data: Dataset) -> Track:
    judged, waiting, left_out = _last(archive.rows(conn), data)
    drafts, tests = [], {}
    for (target, horizon, model), by_quarter in sorted(judged.items()):
        name = reference(target, horizon)
        base = judged.get((target, horizon, name), {})
        both = sorted(by_quarter.keys() & base.keys())
        held = tuple(by_quarter[q] for q in sorted(by_quarter))
        extra: dict = {}
        status = "too_few"
        if len(both) >= MIN_SUPPORTED:
            e, b = (np.array([x[q].error for q in both]) for x in (by_quarter, base))
            extra = {"rmse": float(np.sqrt((e**2).mean())), "mae": float(np.abs(e).mean()), "bias": float(e.mean())}  # fmt: skip
            status = "benchmark" if model == name else "experimental"
            if model != name and (b**2).sum() > 0:
                extra |= {"rmse_ratio": float(np.sqrt((e**2).sum() / (b**2).sum())), "mae_ratio": float(np.abs(e).sum() / np.abs(b).sum())}  # fmt: skip
                if extra["rmse_ratio"] < 1 and extra["mae_ratio"] < 1:
                    status = "supported"
                if len(both) >= MIN_TEST and (t := diebold_mariano(list(e**2 - b**2), 2 if horizon == "h0" else 1)):  # fmt: skip
                    tests[target, horizon, model] = t.p_value
        drafts.append((target, horizon, model, status, held, len(both), extra, _coverage(held)))
    records = []
    adjusted = {}
    for cell in {(t, h) for t, h, _ in tests}:  # one family of tests for each target and origin
        adjusted |= {(*cell, m): p for m, p in holm({m: p for (t, h, m), p in tests.items() if (t, h) == cell}).items()}  # fmt: skip
    for target, horizon, model, status, held, pairs, extra, coverage in drafts:
        p = adjusted.get((target, horizon, model))
        if status == "supported" and p is not None and p < econ.SIGNIFICANCE:
            status = "better"
        records.append(Record(target, horizon, model, status, held, pairs, **extra, p_value=p, coverage=coverage))  # fmt: skip
    return Track(tuple(records), tuple(waiting), left_out)
