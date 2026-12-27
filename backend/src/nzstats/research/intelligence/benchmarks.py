"""Simple rules a forecast should beat, and how those rules have done on the official history (Phase 4AV).

- `no_change`: the last published figure stays where it is. For a rate this is the random walk.
- `ten_year_mean`: the average of the last 40 published quarters. For quarterly growth this is the random walk with drift
  in the level of GDP, the usual hard benchmark; for inflation it is a plain historical average.

The unemployment rate and the cash rate get `no_change` only: they move slowly, and a ten-year average says little about
the next few quarters. A rule is applied to the figures published before the forecast it is compared with.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from nzstats.research.intelligence.measures import SPECS, quarter_at, quarter_index
from nzstats.research.intelligence.metrics import (
    DmTest,
    ErrorSummary,
    block_length,
    bootstrap_interval,
    diebold_mariano,
    error_summary,
)
from nzstats.research.intelligence.outcomes import Known

Rule = Literal["no_change", "ten_year_mean"]
MEAN_QUARTERS = 40
RECORD_TARGETS = 80  # twenty years: long enough to test, recent enough to be relevant
STEPS = (
    1,
    2,
    3,
    5,
)  # quarters from the last known figure to the target: a nowcast, then one, two and four ahead


def rules_for(measure: str) -> tuple[Rule, ...]:
    if SPECS[measure].indicator in ("gdp", "cpi_inflation"):
        return ("no_change", "ten_year_mean")
    return ("no_change",)


def _mean(points: Mapping[str, Decimal], through: str) -> Decimal | None:
    end = quarter_index(through)
    window = [points.get(quarter_at(i)) for i in range(end - MEAN_QUARTERS + 1, end + 1)]
    found = [v for v in window if v is not None]
    return sum(found, Decimal(0)) / MEAN_QUARTERS if len(found) == MEAN_QUARTERS else None


def rule_values(measure: str, known: Known) -> dict[Rule, Decimal]:
    """What each rule would have forecast, whatever the target."""
    out: dict[Rule, Decimal] = {}
    for rule in rules_for(measure):
        value = known.points[known.through] if rule == "no_change" else _mean(known.points, known.through)  # fmt: skip
        if value is not None:
            out[rule] = value
    return out


@dataclass(frozen=True)
class RuleRecord:
    """How far off one rule has been over the official history. Uses today's revised figures throughout."""

    measure: str
    rule: Rule
    steps: int
    n: int
    first_target: str
    last_target: str
    summary: ErrorSummary
    mae_interval: tuple[float, float] | None
    against_no_change: DmTest | None


def simple_rule_record(measure: str, points: Mapping[str, Decimal]) -> tuple[RuleRecord, ...]:
    return _record(measure, tuple(sorted(points.items())))


@lru_cache(maxsize=32)  # the history changes only when a release is ingested
def _record(measure: str, history: tuple[tuple[str, Decimal], ...]) -> tuple[RuleRecord, ...]:
    out: list[RuleRecord] = []
    points = dict(history)
    quarters = sorted(points)
    for steps in STEPS:
        errors: dict[Rule, dict[str, float]] = {rule: {} for rule in rules_for(measure)}
        for target in quarters:
            origin = quarter_at(quarter_index(target) - steps)
            values = (
                rule_values(measure, Known(points, "revised_data", origin))
                if origin in points
                else {}
            )
            if len(values) < len(errors):
                continue  # the rules are compared on the same targets
            for rule, value in values.items():
                errors[rule][target] = float(value - points[target])
        for rule, by_target in errors.items():
            window = sorted(by_target)[-RECORD_TARGETS:]
            series = [by_target[q] for q in window]
            summary = error_summary(series)
            if summary is None:
                continue
            base = errors["no_change"]
            loss = [abs(by_target[q]) - abs(base[q]) for q in window]
            out.append(RuleRecord(
                measure, rule, steps, len(window), window[0], window[-1], summary,
                bootstrap_interval(series, "mae", block_length(len(window), steps)),
                None if rule == "no_change" else diebold_mariano(loss, steps),
            ))  # fmt: skip
    return tuple(out)
