"""What the stored figures allow (Phase 5B): coverage, gaps, copies held, revisions, and how much of a backtest is real time."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from nzstats.research.econometrics import design
from nzstats.research.econometrics.data import Copy, Dataset
from nzstats.stats.periods import months_between


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    frequency: str
    unit: str
    adjusted: bool
    first: str
    last: str
    observations: int
    missing: int  # periods absent between the first and the last
    lag: int  # days after the period ends, longest in the stored calendar
    copies: int
    revised: int  # periods that changed between two copies
    mean_revision: float | None


def revisions(copies: Sequence[Copy]) -> tuple[int, float | None]:
    """(periods whose figure changed between the first and the last copy that hold them, mean size of those changes)."""
    first: dict[str, float] = {}
    for c in copies:
        for p, v in c.points.items():
            first.setdefault(p, v)
    changes = [abs(v - first[p]) for p, v in copies[-1].points.items() if v != first[p]]
    return len(changes), sum(changes) / len(changes) if changes else None


def audit(conn: sqlite3.Connection, data: Dataset) -> list[Row]:
    names = {r["key"]: r for r in conn.execute("SELECT key, name, unit, seasonal_adjustment FROM series")}  # fmt: skip
    out = []
    for key, copies in data.copies.items():
        points = data.newest(key)
        if not points:
            continue
        first, last = min(points), max(points)
        monthly = key in design.CARD_SERIES or key == design.MIGRATION
        expected = months_between(first, last) // (1 if monthly else 3) + 1
        meta = names.get(key)
        changed, size = revisions(copies)
        slug = next((s for s, keys in design.SLUGS.items() if key in keys), None)
        out.append(Row(
            key, meta["name"] if meta else "Official Cash Rate, quarterly average", "monthly" if monthly else "quarterly",
            meta["unit"] if meta else "percent", bool(meta and meta["seasonal_adjustment"] == "seasonally_adjusted"),
            first, last, len(points), expected - len(points), design.LAGS[slug] if slug else 0, len(copies), changed, size,
        ))  # fmt: skip
    return out


def real_time_origins(data: Dataset) -> dict[str, tuple[int, int]]:
    """For each target: (origins at which every input was a copy already captured, all origins of the backtest)."""
    out = {}
    for target, key in design.TARGETS.items():
        points = data.newest(key)
        origins = [design.origin_day(target, q, h) for q in points if q >= design.FIRST_TARGET for h in design.HORIZONS[target]]  # fmt: skip
        out[target] = (sum(data.held(o).authentic for o in origins), len(origins))
    return out
