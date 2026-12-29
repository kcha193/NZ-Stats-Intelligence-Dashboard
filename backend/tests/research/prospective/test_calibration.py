from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from nzstats.research.econometrics.design import period_end, quarter_range
from nzstats.research.prospective import events
from nzstats.research.prospective.calibration import (
    Past,
    best_with_cdf,
    calibrate,
    known_at,
    replay,
)


def history(n: int = 60, *, spread: float = 0.4, seed: int = 0, last: str = "2026-09") -> list[Past]:  # fmt: skip
    rng = np.random.default_rng(seed)
    out = []
    for q in quarter_range("2000-03", last)[-n:]:
        value = float(rng.normal(0.5, 0.2))
        out.append(Past(q, period_end(q) - timedelta(days=5), period_end(q) + timedelta(days=27), value, value + float(rng.normal(0, spread))))  # fmt: skip
    return out


def test_a_range_is_never_built_from_a_result_that_was_not_out():
    h = history()
    changed = [replace(p, actual=p.actual + 100) if p.quarter >= "2024-03" else p for p in h]
    before, after = replay(h), replay(changed)
    checked = 0
    for family in before:
        # Its own result is not used for its own range either, so March 2024 itself must not move.
        a, b = ({p.quarter: d.quantiles for p, d in x[family] if p.quarter <= "2024-03"} for x in (before, after))  # fmt: skip
        assert a == b
        checked += len(a)
    assert checked > 100
    assert [p.quarter for p in known_at(h, date(2026, 9, 25))][-1] == "2026-06"


def test_good_ranges_are_supported_and_the_best_family_is_shown():
    c = calibrate(history())
    assert c.chosen in c.families and c.families[c.chosen].supported
    assert all(c.families[c.chosen].wis <= r.wis for r in c.families.values() if r.supported)
    assert {0.5, 0.8} <= set(c.shown_levels())
    assert best_with_cdf(c) in ("empirical", "gaussian", "student_t")


def test_ranges_that_miss_too_often_are_not_shown():
    """Errors that grow four times: the past says little about the present."""
    h = history(60, spread=0.1)
    broken = [replace(p, actual=p.value + 12 * p.residual) if i >= 20 else p for i, p in enumerate(h)]  # fmt: skip
    drifting = [replace(p, actual=p.value + 0.05 * 1.2**i) for i, p in enumerate(h)]
    c = calibrate(drifting)
    assert c.chosen is None and c.shown_levels() == ()
    assert calibrate(broken).families["gaussian"].n == 40


def test_too_few_quarters_support_nothing():
    c = calibrate(history(39))
    assert c.families["gaussian"].n == 19 and c.chosen is None
    assert calibrate(history(19)).families == {} and calibrate([]).chosen is None


def test_all_families_are_scored_on_the_same_quarters():
    c = calibrate(history(63))
    assert len({r.n for r in c.families.values()}) == 1
    assert sum(c.families["gaussian"].pit) == 43
    assert [r.n for r in c.families["gaussian"].levels] == [43, 43, 23]


def test_groups_need_eight_quarters():
    c = calibrate(history(63), {"late": lambda q: q >= "2025-01", "early": lambda q: q < "2025-01"})  # fmt: skip
    assert "late" not in c.groups and set(c.groups["early"]) == {0.5, 0.8}


# --- events -----------------------------------------------------------------------------------------------------------

FALL = events.EVENTS[0]


def assess(h, now=(0.5, 0.0), family="gaussian"):
    return events.assess(FALL, family, h, {p.quarter: 0.0 for p in h}, now)


def informative(spread: float) -> list[Past]:
    """The forecast swings around zero, so it says whether a fall is coming."""
    rng = np.random.default_rng(3)
    return [replace(p, value=(v := float(rng.normal(0.3, 1))), actual=v + float(rng.normal(0, spread))) for p in history(63)]  # fmt: skip


def uninformative() -> list[Past]:
    """The forecast swings, but not with the result."""
    swings = np.random.default_rng(9).normal(0.5, 1, 63)
    return [replace(p, value=float(v)) for p, v in zip(history(63, spread=1.0), swings, strict=True)]  # fmt: skip


def test_a_probability_with_a_record_is_given_and_never_extreme():
    a = assess(informative(0.3))
    assert a.withheld is None and a.brier < a.history_brier and 0.05 < a.probability < 0.1
    assert assess(informative(0.3), now=(-3.0, 0.0)).probability == 0.95
    assert assess(informative(0.3), now=(3.0, 0.0)).probability == 0.05


@pytest.mark.parametrize(
    ("h", "now", "reason"),
    [
        (history(39), (0.5, 0.0), events.FEW),
        ([replace(p, actual=abs(p.actual) + 0.1) for p in history(63)], (0.5, 0.0), events.RARE),
        (uninformative(), (0.5, 0.0), events.NO_BETTER),
        (informative(0.3), None, events.NOT_TESTED),
    ],
)
def test_a_probability_is_withheld_with_a_reason(h, now, reason):
    a = assess(h, now)
    assert (a.probability, a.withheld) == (None, reason)


def test_no_event_covers_more_than_one_quarter_or_a_decision():
    assert {e.name for e in events.EVENTS} == {"gdp_falls", "inflation_above_3", "inflation_eases", "unemployment_rises"}  # fmt: skip
