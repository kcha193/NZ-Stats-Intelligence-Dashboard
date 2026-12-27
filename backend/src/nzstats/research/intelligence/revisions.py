"""How each institution's forecast of the same quarter has moved (Phase 4AV).

A revision is a change between two consecutive forecasts by one institution of one measure for one quarter. A quarter that
enters the projection, or a measure stated on another basis, is never one: the panel's measure is the full definition.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from nzstats.research.intelligence.measures import OCR, SPECS, quarter_at, quarter_index
from nzstats.research.intelligence.panel import PanelRow

_WINDOW = 40


@dataclass(frozen=True)
class Threshold:
    value: Decimal
    basis: str


@dataclass(frozen=True)
class Change:
    target: str
    from_day: date
    to_day: date
    old: Decimal
    new: Decimal
    material: bool

    @property
    def change(self) -> Decimal:
        return self.new - self.old


@dataclass(frozen=True)
class RevisionSummary:
    n: int
    up: int
    down: int
    unchanged: int
    mean: float
    mean_absolute: float
    material: int
    largest: Change


@dataclass(frozen=True)
class RevisionTable:
    institution: str
    institution_name: str
    kind: str
    measure: str
    vintages: tuple[date, ...]
    targets: tuple[str, ...]
    values: Mapping[tuple[date, str], Decimal]
    changes: tuple[Change, ...]
    cumulative: Mapping[
        str, Decimal
    ]  # target -> last forecast minus first; only quarters forecast twice or more
    threshold: Threshold | None
    summary: RevisionSummary | None


def material_threshold(measure: str, history: Mapping[str, Decimal]) -> Threshold | None:
    """A revision is worth pointing out when it is at least as large as the series' own usual quarterly move."""
    if measure == OCR:
        return Threshold(Decimal("0.25"), "0.25 points, the Reserve Bank's usual step")
    moves = [
        abs(history[q] - history[before])
        for q in sorted(history)[-_WINDOW:]
        if (before := quarter_at(quarter_index(q) - 1)) in history
    ]
    if not moves:
        return None
    floor = 2 * Decimal(1).scaleb(-SPECS[measure].decimals)
    usual = median(moves)
    if usual <= floor:
        return Threshold(floor, f"{floor} points, twice the rounding of the published figure")
    return Threshold(usual, f"{usual} points, the median quarterly move of the official figure over ten years")  # fmt: skip


def _summary(changes: list[Change]) -> RevisionSummary | None:
    if not changes:
        return None
    moves = [c.change for c in changes]
    return RevisionSummary(
        len(moves), sum(m > 0 for m in moves), sum(m < 0 for m in moves), sum(m == 0 for m in moves),
        float(sum(moves)) / len(moves), float(sum(abs(m) for m in moves)) / len(moves),
        sum(c.material for c in changes), max(changes, key=lambda c: (abs(c.change), c.to_day, c.target)),
    )  # fmt: skip


def revision_tables(
    rows: Iterable[PanelRow], history: Callable[[str], Mapping[str, Decimal]]
) -> list[RevisionTable]:
    """One table per institution and measure. `history`: the newest official figures of a measure."""
    groups: dict[tuple[str, str], list[PanelRow]] = defaultdict(list)
    for r in rows:
        if r.in_history:
            groups[(r.institution, r.measure)].append(r)
    out = []
    for (_, measure), members in sorted(groups.items()):
        threshold = material_threshold(measure, history(measure))
        by_target: dict[str, list[PanelRow]] = defaultdict(list)
        for r in sorted(members, key=lambda r: r.published_on):
            by_target[r.target].append(r)
        changes = [
            Change(target, a.published_on, b.published_on, a.value, b.value,
                   threshold is not None and abs(b.value - a.value) >= threshold.value)
            for target in sorted(by_target)
            for a, b in zip(by_target[target], by_target[target][1:], strict=False)
        ]  # fmt: skip
        first = members[0]
        out.append(RevisionTable(
            first.institution, first.institution_name, first.kind, measure,
            tuple(sorted({r.published_on for r in members})), tuple(sorted(by_target)),
            {(r.published_on, r.target): r.value for r in members}, tuple(changes),
            {q: v[-1].value - v[0].value for q, v in sorted(by_target.items()) if len(v) > 1}, threshold,
            _summary(changes),
        ))  # fmt: skip
    return out
