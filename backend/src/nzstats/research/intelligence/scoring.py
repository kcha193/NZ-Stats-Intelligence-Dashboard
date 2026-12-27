"""Forecasts against outcomes (Phase 4AV): one error per forecast, then statistics only where the sample carries them.

A forecast is scored only when it was published before the day its outcome came out. Benchmarks are computed from the
figures published before the forecast. Horizons of one to four quarters are never pooled, and inside one horizon each
target quarter counts once per institution: the last forecast made in that window.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from nzstats.research.intelligence.benchmarks import Rule, rule_values
from nzstats.research.intelligence.measures import quarter_index
from nzstats.research.intelligence.metrics import (
    MIN_METRIC,
    Direction,
    DmTest,
    ErrorSummary,
    block_length,
    bootstrap_interval,
    diebold_mariano,
    directional,
    error_summary,
)
from nzstats.research.intelligence.outcomes import Known, Observed, Outcomes
from nzstats.research.intelligence.panel import BUCKETS, Bucket, Panel, PanelRow, horizon_bucket
from nzstats.research.outcomes import quarter_end

Against = Literal["first", "latest"]
ExclusionCode = Literal["published_after_outcome", "may_postdate_outcome", "not_in_history"]
_CPI = "cpi_inflation:annual"


@dataclass(frozen=True)
class Scored:
    row: PanelRow
    first: Observed
    latest: Observed
    known: Known | None  # the official figures out before the forecast
    rules: Mapping[Rule, Decimal]
    inflation_known: Decimal | None  # annual inflation as last published before the forecast

    def actual(self, against: Against) -> Decimal:
        return (self.first if against == "first" else self.latest).value

    def error(self, against: Against) -> Decimal:
        return self.row.value - self.actual(against)

    @property
    def steps(self) -> int:
        """Quarters from the last known figure to the target."""
        through = self.known.through if self.known else self.row.target
        return max(1, quarter_index(self.row.target) - quarter_index(through))


@dataclass(frozen=True)
class Scores:
    scored: tuple[Scored, ...]
    pending: tuple[PanelRow, ...]
    excluded: tuple[tuple[PanelRow, ExclusionCode], ...]


@dataclass(frozen=True)
class Relative:
    """Mean absolute error as a share of a simple rule's, on the same targets. Below 1 is better than the rule."""

    n: int
    mae_ratio: float | None  # None when the rule made no error at all
    rmse_ratio: float | None
    dm: DmTest | None
    on_revised_data: int  # targets where the rule had to use later revised figures


@dataclass(frozen=True)
class AccuracyCell:
    institution: str
    institution_name: str
    kind: str
    measure: str
    bucket: Bucket
    against: Against
    n: int
    first_target: str
    last_target: str
    errors: tuple[Scored, ...]
    summary: ErrorSummary | None = None
    mae_interval: tuple[float, float] | None = None
    direction: Direction | None = None
    relative: Mapping[Rule, Relative] = field(default_factory=dict)
    reason: str | None = None


@dataclass(frozen=True)
class Place:
    institution: str
    institution_name: str
    n: int
    mae: float


@dataclass(frozen=True)
class Ranking:
    places: tuple[Place, ...]
    reason: str | None


def score(panel: Panel, outcomes: Outcomes) -> Scores:
    scored, pending, excluded = [], [], []
    for r in panel.rows:
        first, latest = outcomes.first(r.measure, r.target), outcomes.latest(r.measure, r.target)
        if first is None or latest is None:
            pending.append(r)
            continue
        released = outcomes.release_day(r.measure, r.target)
        if not r.in_history:
            excluded.append((r, "not_in_history"))
        elif released is not None and r.published_on >= released:
            excluded.append((r, "published_after_outcome"))
        elif released is None and r.published_on > quarter_end(r.target):
            excluded.append((r, "may_postdate_outcome"))
        else:
            known = outcomes.known_before(r.measure, r.published_on)
            cpi = outcomes.known_before(_CPI, r.published_on)
            scored.append(Scored(r, first, latest, known, rule_values(r.measure, known) if known else {},
                                 cpi.points[cpi.through] if cpi else None))  # fmt: skip
    return Scores(tuple(scored), tuple(pending), tuple(excluded))


def _cells(scored: Iterable[Scored]) -> dict[tuple[str, str, Bucket], list[Scored]]:
    """Institution, measure and horizon -> its scored forecasts in target order, the last one made for each target."""
    held: dict[tuple[str, str, Bucket], dict[str, Scored]] = defaultdict(dict)
    for s in sorted(scored, key=lambda s: s.row.published_on):
        held[(s.row.institution, s.row.measure, horizon_bucket(s.row.horizon))][s.row.target] = s
    return {k: [v[q] for q in sorted(v)] for k, v in held.items()}


def _relative(items: Sequence[Scored], rule: Rule, against: Against) -> Relative | None:
    matched = [s for s in items if rule in s.rules]
    if len(matched) < MIN_METRIC:
        return None
    mine = error_summary([float(s.error(against)) for s in matched])
    other = [float(s.rules[rule] - s.actual(against)) for s in matched]
    theirs = error_summary(other)
    assert mine is not None and theirs is not None
    loss = [abs(float(s.error(against))) - abs(o) for s, o in zip(matched, other, strict=True)]
    return Relative(
        len(matched), mine.mae / theirs.mae if theirs.mae else None, mine.rmse / theirs.rmse if theirs.rmse else None,
        diebold_mariano(loss, max(s.steps for s in matched)),
        sum(s.known is not None and s.known.basis == "revised_data" for s in matched),
    )  # fmt: skip


def accuracy(scores: Scores | Iterable[Scored], against: Against) -> list[AccuracyCell]:
    """One cell per institution, measure and horizon. Statistics only from `MIN_METRIC` targets on."""
    out = []
    for (_, measure, bucket), items in _cells(scores.scored if isinstance(scores, Scores) else scores).items():  # fmt: skip
        r, n = items[0].row, len(items)
        errors = [float(s.error(against)) for s in items]
        head = (r.institution, r.institution_name, r.kind, measure, bucket, against, n, items[0].row.target,
                items[-1].row.target, tuple(items))  # fmt: skip
        summary = error_summary(errors)
        if summary is None:
            out.append(AccuracyCell(*head, reason=f"Needs {MIN_METRIC} scored quarters; {n} so far."))  # fmt: skip
            continue
        moves = [(float(s.row.value - s.known.points[s.known.through]),
                  float(s.actual(against) - s.known.points[s.known.through])) for s in items if s.known]  # fmt: skip
        direction = directional(moves)
        relative = {rule: found for rule in ("no_change", "ten_year_mean")
                    if (found := _relative(items, rule, against)) is not None}  # fmt: skip
        overlap = max(s.steps for s in items)
        out.append(AccuracyCell(*head, summary, bootstrap_interval(errors, "mae", block_length(n, overlap)),
                                direction if direction.n >= MIN_METRIC else None, relative))  # fmt: skip
    return sorted(out, key=lambda c: (c.measure, BUCKETS.index(c.bucket), c.institution))


def ranking(scores: Scores, measure: str, bucket: Bucket, against: Against) -> Ranking:
    """Institutions in order of mean absolute error, on the targets every one of them forecast."""
    cells = {k[0]: {s.row.target: s for s in v} for k, v in _cells(scores.scored).items() if k[1:] == (measure, bucket)}  # fmt: skip
    if len(cells) < 2:
        return Ranking((), "No ranking: it takes at least two institutions.")
    shared = sorted(set.intersection(*(set(v) for v in cells.values())))
    if len(shared) < MIN_METRIC:
        return Ranking((), f"No ranking: the institutions share {len(shared)} scored quarters and {MIN_METRIC} are needed.")  # fmt: skip
    places = [
        Place(key, by[shared[0]].row.institution_name, len(shared),
              sum(abs(float(by[q].error(against))) for q in shared) / len(shared))
        for key, by in cells.items()
    ]  # fmt: skip
    return Ranking(tuple(sorted(places, key=lambda p: (p.mae, p.institution))), None)


def segment(s: Scored, by: Literal["period", "inflation"]) -> str:
    """The period of the target, or inflation against the 1 to 3 percent target range when the forecast was made."""
    if by == "period":
        if s.row.target < "2020-03":
            return "Before 2020"
        return "2020 and 2021" if s.row.target <= "2021-12" else "2022 onwards"
    if s.inflation_known is None:
        return "unknown"
    return "below" if s.inflation_known < 1 else "above" if s.inflation_known > 3 else "inside"


def by_segment(scores: Scores, against: Against, by: Literal["period", "inflation"]) -> dict[str, list[AccuracyCell]]:  # fmt: skip
    """The same cells inside each segment. A segment short of the minimum sample gives its reason, not a metric."""
    groups: dict[str, list[Scored]] = defaultdict(list)
    for s in scores.scored:
        groups[segment(s, by)].append(s)
    return {name: accuracy(items, against) for name, items in groups.items()}
