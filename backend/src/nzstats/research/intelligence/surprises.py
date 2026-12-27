"""Economic surprises (Phase 4AV): the first official figure minus the last forecast published before its release day.

A surprise is described against earlier ones only, so what is said about a release never changes when a later one arrives.
Its rank needs 8 earlier surprises of the same measure and source, its standardised size 12 (it is divided by the root mean
square of the earlier ones, so a source that is always too low does not look unsurprising). The activity index is the plain
average of the standardised growth surprise and the unemployment surprise with its sign turned round; prices are kept apart,
because higher inflation is neither good nor bad news about activity. None of this says anything about markets or policy.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from nzstats.research.intelligence.dispersion import consensus_at
from nzstats.research.intelligence.outcomes import Observed, Outcomes
from nzstats.research.intelligence.panel import PanelRow, replace

MIN_RANK = 8
MIN_STANDARDISED = 12
CONSENSUS = "consensus"
INDEX: Mapping[str, tuple[int, str]] = {
    "gdp:quarterly": (1, "growth"),
    "unemployment:quarterly": (-1, "unemployment"),
}


@dataclass(frozen=True)
class Surprise:
    institution: str  # `consensus`: the median of three or more banks
    institution_name: str
    kind: str
    measure: str
    target: str
    forecast: PanelRow
    actual: Observed
    sources: tuple[PanelRow, ...]  # the forecasts behind it: one, or every bank in the median
    earlier: int  # surprises of the same source and measure before this one
    percentile: float | None  # share of earlier surprises that were smaller in size
    standardised: float | None

    @property
    def contributors(self) -> int:
        return len(self.sources)

    @property
    def surprise(self) -> Decimal:
        return self.actual.value - self.forecast.value

    @property
    def direction(self) -> Literal["above", "below", "in_line"]:
        return "in_line" if self.surprise == 0 else "above" if self.surprise > 0 else "below"

    @property
    def released_on(self):
        return self.actual.released_on


@dataclass(frozen=True)
class SurpriseIndex:
    value: float | None
    parts: tuple[str, ...]
    target: str | None
    reason: str | None


def surprises(rows: Iterable[PanelRow], outcomes: Outcomes) -> list[Surprise]:
    """Every surprise that can be stated, oldest release first within a source and measure."""
    groups: dict[tuple[str, str], list[PanelRow]] = defaultdict(list)
    for r in rows:
        if r.in_history:
            groups[(r.measure, r.target)].append(r)
    found: dict[tuple[str, str], list[tuple[PanelRow, Observed, tuple[PanelRow, ...]]]] = (
        defaultdict(list)
    )
    for (measure, target), members in groups.items():
        released, actual = outcomes.release_day(measure, target), outcomes.first(measure, target)
        if released is None or actual is None:
            continue
        before = sorted((r for r in members if r.published_on < released), key=lambda r: (r.published_on, r.version_id))  # fmt: skip
        for r in {r.institution: r for r in before}.values():
            found[(r.institution, measure)].append((r, actual, (r,)))
        for c in consensus_at(before, released - timedelta(days=1)):
            if c.median is not None:
                newest = max(c.contributors, key=lambda r: r.published_on)
                joint = replace(newest, institution=CONSENSUS, institution_name="Median of banks", value=Decimal(str(round(c.median, 6))))  # fmt: skip
                found[(CONSENSUS, measure)].append((joint, actual, c.contributors))
    out = []
    for (institution, measure), items in sorted(found.items()):
        items.sort(key=lambda i: (i[1].released_on, i[0].target))
        sizes: list[float] = []
        for forecast, actual, sources in items:
            size = float(actual.value - forecast.value)
            n = len(sizes)
            rank = 100 * sum(abs(s) < abs(size) for s in sizes) / n if n >= MIN_RANK else None
            scale = math.sqrt(sum(s * s for s in sizes) / n) if n >= MIN_STANDARDISED else 0.0
            out.append(Surprise(institution, forecast.institution_name, forecast.kind, measure, forecast.target, forecast,
                                actual, sources, n, rank, size / scale if scale else None))  # fmt: skip
            sizes.append(size)
    return out


def surprise_index(found: Iterable[Surprise], institution: str) -> SurpriseIndex:
    """The latest activity surprise of one source, for the newest quarter both indicators cover."""
    mine = [s for s in found if s.institution == institution and s.measure in INDEX]
    by = {(s.measure, s.target): s for s in mine if s.standardised is not None}
    targets = [t for t in sorted({s.target for s in mine}, reverse=True) if all((m, t) in by for m in INDEX)]  # fmt: skip
    if not targets:
        held = {m: max((s.earlier for s in mine if s.measure == m), default=0) for m in INDEX}
        counts = " and ".join(f"{name} {'has ' if i == 0 else ''}{held[m]}" for i, (m, (_, name)) in enumerate(INDEX.items()))  # fmt: skip
        return SurpriseIndex(None, (), None, f"Needs growth and unemployment surprises with {MIN_STANDARDISED} earlier ones each; {counts}.")  # fmt: skip
    values = [sign * (by[(m, targets[0])].standardised or 0.0) for m, (sign, _) in INDEX.items()]
    return SurpriseIndex(sum(values) / len(values), tuple(INDEX), targets[0], None)
