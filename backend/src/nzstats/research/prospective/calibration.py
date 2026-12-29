"""Which ranges have held (Phase 5C, design section 7). Every range is built from errors that were out at its own origin."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation.bayes import StudentT
from nzstats.research.prospective import scoring
from nzstats.research.prospective.distribution import (
    FAMILIES,
    LEVELS,
    WITH_CDF,
    Distribution,
    build,
    of_t,
)

log = logging.getLogger(__name__)
MIN_EVALUATED = 20
MIN_GROUP = 8
SCORED = (0.5, 0.8)  # every quarter scored has these two ranges, so all count alike
PIT_BINS = 5


@dataclass(frozen=True)
class Past:
    """One past forecast with its result, and the days that decide what it may be used for."""

    quarter: str
    origin: date
    out: date  # when the result counts as known
    value: float
    actual: float
    posterior: StudentT | None = None

    @property
    def residual(self) -> float:
        return self.actual - self.value


@dataclass(frozen=True)
class LevelRecord:
    level: float
    n: int
    hits: int
    width: float
    score: float  # mean interval score
    supported: bool


@dataclass(frozen=True)
class FamilyRecord:
    family: str
    n: int
    levels: tuple[LevelRecord, ...]
    wis: float
    pinball: float
    crps: float | None
    pit: tuple[int, ...] | None  # results by fifth of the distribution

    @property
    def supported(self) -> bool:
        """At 50% and at 80%."""
        return sum(r.supported for r in self.levels if r.level in SCORED) == len(SCORED)


@dataclass(frozen=True)
class Calibration:
    families: Mapping[str, FamilyRecord]
    chosen: str | None
    groups: Mapping[
        str, Mapping[float, tuple[int, int]]
    ]  # chosen family: (hits, quarters) by group and level

    def shown_levels(self) -> tuple[float, ...]:
        if self.chosen is None:
            return ()
        return tuple(r.level for r in self.families[self.chosen].levels if r.supported)


def known_at(history: Sequence[Past], day: date) -> list[Past]:
    return [p for p in history if p.out <= day]


def distributions(value: float, residuals: Sequence[float], posterior: StudentT | None = None) -> dict[str, Distribution]:  # fmt: skip
    """Every family that the past errors allow."""
    out: dict[str, Distribution] = {}
    for family in FAMILIES:
        try:
            out[family] = build(family, value, residuals)
        except NotEnoughData as exc:
            log.debug("no %s distribution: %s", family, exc)
    if posterior is not None:
        out["posterior"] = of_t(posterior, "posterior")
    return out


def replay(history: Sequence[Past]) -> dict[str, list[tuple[Past, Distribution]]]:
    """Each past forecast with the distributions it would have had, from errors out at its origin only."""
    out: dict[str, list[tuple[Past, Distribution]]] = {}
    for p in history:
        past = [x.residual for x in known_at(history, p.origin)]
        for family, d in distributions(p.value, past, p.posterior).items():
            out.setdefault(family, []).append((p, d))
    return out


def _level(level: float, pairs: Sequence[tuple[Past, Distribution]]) -> LevelRecord | None:
    held = [(r, p.actual) for p, d in pairs if (r := d.range(level)) is not None]
    if not held:
        return None
    hits = sum(bool(low <= y <= high) for (low, high), y in held)
    n = len(held)
    low_band, high_band = scoring.binomial_band(n, level)
    return LevelRecord(level, n, hits, sum(h - low for (low, h), _ in held) / n,
                       sum(scoring.interval_score(level, low, h, y) for (low, h), y in held) / n,
                       n >= MIN_EVALUATED and low_band <= hits <= high_band)  # fmt: skip


def record(family: str, pairs: Sequence[tuple[Past, Distribution]]) -> FamilyRecord:
    n = len(pairs)
    quantiles = [d.quantiles for _, d in pairs]
    common = set.intersection(*(set(q) for q in quantiles))
    pits = [d.cdf(p.actual) for p, d in pairs if d.cdf]
    bins = [0] * PIT_BINS
    for u in pits:
        bins[min(int(u * PIT_BINS), PIT_BINS - 1)] += 1
    return FamilyRecord(
        family, n,
        tuple(r for level in LEVELS if (r := _level(level, pairs)) is not None),
        sum(scoring.wis(d.quantiles, p.actual, SCORED) for p, d in pairs) / n,
        sum(scoring.pinball(q, d.quantiles[q], p.actual) for p, d in pairs for q in common) / (n * len(common)),
        sum(d.crps(p.actual) for p, d in pairs if d.crps) / n if pairs[0][1].crps else None,
        tuple(bins) if len(pits) >= MIN_EVALUATED else None,
    )  # fmt: skip


def calibrate(history: Sequence[Past], groups: Mapping[str, Callable[[str], bool]] | None = None) -> Calibration:  # fmt: skip
    """The family with the lowest mean WIS among those whose 50% and 80% ranges held as often as they should.

    All families are compared on the same quarters: those for which the past errors allowed a range."""
    replayed = replay(history)
    if not (held := replayed.get("gaussian") or replayed.get("empirical")):
        return Calibration({}, None, {})
    quarters = {p.quarter for p, _ in held}
    families = {}
    for family, pairs in replayed.items():
        same = [(p, d) for p, d in pairs if p.quarter in quarters]
        if len(same) == len(quarters):
            families[family] = record(family, same)
    usable = [f for f, r in families.items() if r.supported]
    chosen = min(usable, key=lambda f: (families[f].wis, f)) if usable else None
    split: dict[str, dict[float, tuple[int, int]]] = {}
    for name, inside in (groups or {}).items() if chosen else ():
        pairs = [(p, d) for p, d in replayed[chosen or ""] if inside(p.quarter) and p.quarter in quarters]  # fmt: skip
        if len(pairs) >= MIN_GROUP:
            split[name] = {r.level: (r.hits, r.n) for level in SCORED if (r := _level(level, pairs)) is not None}  # fmt: skip
    return Calibration(families, chosen, split)


def best_with_cdf(c: Calibration) -> str | None:
    """The whole distribution with the lowest CRPS, for probabilities."""
    held = {f: r.crps for f in WITH_CDF if (r := c.families.get(f)) is not None and r.crps is not None}  # fmt: skip
    return min(held, key=lambda f: (held[f], f)) if held else None
