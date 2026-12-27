"""What the banks expect together, on any day (Phase 4AV).

One forecast per bank: its latest for the measure and quarter, published by the day asked about. A forecast more than 180
days old is stale and left out by name. Reference institutions (the Reserve Bank, the Treasury) are shown beside the banks
and never counted. Three banks make a consensus, whose headline is the equal-weight median; two are a comparison; one is
that bank's forecast. Weighting by past accuracy is not offered: no bank has a scored history here, so such weights could
not be tested out of sample.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

import numpy as np

from nzstats.research.consensus import STALE_DAYS
from nzstats.research.intelligence.panel import PanelRow

MIN_CONSENSUS = 3
MIN_QUARTILES = 4
State = Literal["no_bank", "one_bank", "two_banks", "consensus"]


@dataclass(frozen=True)
class ConsensusCell:
    measure: str
    target: str
    state: State
    n: int
    contributors: tuple[PanelRow, ...]
    references: tuple[PanelRow, ...]
    stale: tuple[str, ...]  # names of banks whose forecast is too old
    low: Decimal | None = None
    high: Decimal | None = None
    youngest_days: int | None = None
    oldest_days: int | None = None
    median: float | None = None
    mean: float | None = None
    standard_deviation: float | None = None
    lower_quartile: float | None = None
    upper_quartile: float | None = None


def _latest(rows: Iterable[PanelRow]) -> dict[str, PanelRow]:
    out: dict[str, PanelRow] = {}
    for r in sorted(rows, key=lambda r: (r.published_on, r.version_id)):
        out[r.institution] = r
    return out


def consensus_at(
    rows: Iterable[PanelRow], as_of: date, *, current_only: bool = False
) -> list[ConsensusCell]:
    """Every measure and quarter with a forecast on `as_of`. `current_only` applies today's freshness rules as well."""
    groups: dict[tuple[str, str], list[PanelRow]] = defaultdict(list)
    for r in rows:
        if r.published_on <= as_of and (r.current or not current_only):
            groups[(r.measure, r.target)].append(r)
    out = []
    for (measure, target), members in sorted(groups.items()):
        banks = _latest(r for r in members if r.kind == "bank")
        references = _latest(r for r in members if r.kind != "bank")
        fresh = tuple(r for _, r in sorted(banks.items()) if (as_of - r.published_on).days <= STALE_DAYS)  # fmt: skip
        stale = tuple(r.institution_name for _, r in sorted(banks.items()) if r not in fresh)
        n = len(fresh)
        state: State = "consensus" if n >= MIN_CONSENSUS else ("no_bank", "one_bank", "two_banks")[n]  # fmt: skip
        head = (measure, target, state, n, fresh, tuple(r for _, r in sorted(references.items())), stale)  # fmt: skip
        if not fresh:
            out.append(ConsensusCell(*head))
            continue
        values, ages = [r.value for r in fresh], [(as_of - r.published_on).days for r in fresh]
        spread = (min(values), max(values), min(ages), max(ages))
        if n < MIN_CONSENSUS:
            out.append(ConsensusCell(*head, *spread))
            continue
        v = np.array([float(x) for x in values])
        quartiles = [float(q) for q in np.quantile(v, [0.25, 0.75])] if n >= MIN_QUARTILES else [None, None]  # fmt: skip
        out.append(ConsensusCell(*head, *spread, float(np.median(v)), float(v.mean()), float(v.std(ddof=1)), *quartiles))  # fmt: skip
    return out
