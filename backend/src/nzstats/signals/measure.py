"""Pure arithmetic for signals (Phase 5A): the transform, and how unusual a movement is for its own indicator.

Size compares a movement only with earlier movements of the same indicator, so an indicator that always swings widely cannot
outrank a calm one by having larger numbers. It is a statement about history, not about sampling error: a large movement
can still be within the survey's margin of error, and an ordinary one can matter.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Literal

from nzstats.signals.indicators import Indicator
from nzstats.stats.periods import add_months, months_between

WINDOW_MONTHS = 240  # twenty years: long enough for several cycles, without the inflation of the 1970s and 1980s
MIN_MOVES = 20
LARGE, MODERATE = 90.0, 70.0
MAD_SCALE = 1.4826  # makes the median absolute deviation comparable with a standard deviation of normal data
RECORD_MONTHS = 60  # as long as a level has to be unseen to stand out
_EXTREME_MONTHS = 24  # "highest since" is said only when it reaches back at least two years

SizeClass = Literal["large", "moderate", "ordinary", "unranked"]


@dataclass(frozen=True)
class Size:
    label: SizeClass
    percentile: float | None  # share of earlier movements that were further from usual by less
    robust_z: float | None  # distance from the median movement in scaled median absolute deviations
    n: int  # earlier movements compared with


def _round(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP) + 0  # + 0: never a negative zero  # fmt: skip


def transform(ind: Indicator, points: Mapping[str, float]) -> dict[str, Decimal]:
    """The quoted figure of every period it can be worked out for, rounded as it is published."""
    raw = {p: Decimal(repr(v)) for p, v in points.items() if v is not None}
    if ind.transform == "published":
        return {p: _round(v, ind.decimals) for p, v in sorted(raw.items())}
    out = {}
    for p in sorted(raw):
        months = [add_months(p, -k) for k in range(6)] if ind.transform == "three_months" else [p, add_months(p, -ind.lag)]  # fmt: skip
        if any(m not in raw for m in months):
            continue
        half = len(months) // 2
        before = sum((raw[m] for m in months[half:]), Decimal(0))
        if before > 0:
            now = sum((raw[m] for m in months[:half]), Decimal(0))
            out[p] = _round((now / before - 1) * 100, ind.decimals)
    return out


def moves(ind: Indicator, values: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """The movement at each period: the value itself, or its change over `compare` months."""
    if ind.move == "value":
        return dict(values)
    return {p: v - values[b] for p, v in values.items() if (b := add_months(p, -ind.compare)) in values}  # fmt: skip


def size_of(ind: Indicator, moved: Mapping[str, Decimal], period: str) -> Size:
    """How far the movement at `period` is from the usual one, against those of the twenty years before it."""
    earlier = [v for p, v in moved.items() if p < period and months_between(p, period) <= WINDOW_MONTHS]  # fmt: skip
    if not ind.ranked or len(earlier) < MIN_MOVES:
        return Size("unranked", None, None, len(earlier))
    usual = median(earlier)
    away, now = [abs(v - usual) for v in earlier], abs(moved[period] - usual)
    percentile = 100.0 * sum(a < now for a in away) / len(away)
    spread = float(median(away)) * MAD_SCALE
    z = float(moved[period] - usual) / spread if spread else None
    label: SizeClass = "large" if percentile >= LARGE else "moderate" if percentile >= MODERATE else "ordinary"  # fmt: skip
    return Size(label, round(percentile, 1), None if z is None else round(z, 2), len(earlier))


def value_percentile(values: Mapping[str, Decimal], period: str) -> float | None:
    """Share of the twenty years to `period`, itself included, at or below its value."""
    held = [v for p, v in values.items() if p <= period and months_between(p, period) <= WINDOW_MONTHS]  # fmt: skip
    if len(held) < MIN_MOVES:
        return None
    return round(100.0 * sum(v <= values[period] for v in held) / len(held), 1)


@dataclass(frozen=True)
class Standing:
    """Where a value stands among the earlier ones of the last twenty years. Equal ones are neither below nor above."""

    below: float  # percent
    above: float
    whole_window: bool  # the figures held reach back the twenty years


def standing(values: Mapping[str, Decimal], period: str) -> Standing | None:
    held = {p: v for p, v in values.items() if p < period and months_between(p, period) <= WINDOW_MONTHS}  # fmt: skip
    if len(held) < MIN_MOVES:
        return None
    now, n = values[period], len(held)
    return Standing(round(100.0 * sum(v < now for v in held.values()) / n, 1), round(100.0 * sum(v > now for v in held.values()) / n, 1),
                    months_between(min(held), period) >= WINDOW_MONTHS - 12)  # fmt: skip


def run_length(ind: Indicator, moved: Mapping[str, Decimal], period: str) -> int:
    """How many observations in a row, this one included, moved the same way. 0 for no movement."""
    if ind.move == "change" and ind.compare != ind.step:
        return (
            0  # overlapping comparisons share months, so a run would count the same movement again
        )
    n, sign = 0, _sign(moved.get(period))
    while sign and _sign(moved.get(period)) == sign:
        n, period = n + 1, add_months(period, -ind.step)
    return n


def _sign(value: Decimal | None) -> int:
    return 0 if value is None else (value > 0) - (value < 0)


def extreme_since(values: Mapping[str, Decimal], period: str) -> tuple[Literal["highest", "lowest"], str] | None:  # fmt: skip
    """The last earlier period with a value at least as high (or as low), when that is two years back or more."""
    now, earlier = values[period], sorted((p for p in values if p < period), reverse=True)
    for word, reached in (("highest", lambda v: v >= now), ("lowest", lambda v: v <= now)):
        last = next((p for p in earlier if reached(values[p])), None)
        if last not in (None, *earlier[:1]) and months_between(last, period) >= _EXTREME_MONTHS:
            return word, last  # type: ignore[return-value]
    return None


def record(
    values: Mapping[str, Decimal], period: str
) -> tuple[Literal["highest", "lowest"], str] | None:
    """The value was never reached before, in at least five years of figures; with the first period held, which dates the claim."""
    now, earlier = values[period], [p for p in values if p < period]
    if not earlier or months_between(min(earlier), period) < RECORD_MONTHS:
        return None
    if all(values[p] < now for p in earlier):
        return "highest", min(earlier)
    return ("lowest", min(earlier)) if all(values[p] > now for p in earlier) else None


def tail(values: Mapping[str, Decimal], period: str, n: int) -> Sequence[tuple[str, Decimal]]:
    return [(p, values[p]) for p in sorted(values) if p <= period][-n:]
