"""Regimes: the rule by hand, real-time states without the future, and the bar a model has to clear. SYNTHETIC figures."""

from __future__ import annotations

import json
from functools import cache

import numpy as np
import pytest

from nzstats.research.econometrics import design, regimes
from tests.research.econometrics.support import dataset, economy

Q = design.quarter_range("1987-06", "2026-09")


def switching(seed: int = 5, *, gap: float = 3.0) -> list[float]:
    """Long spells of two kinds, clearly apart."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(len(Q)):
        low = (i // 14) % 3 == 2
        out.append(float((0.9 - gap * low) + rng.normal(0, 0.45)))
    return out


NOISE = tuple(float(v) for v in np.random.default_rng(2).normal(0.7, 0.6, len(Q)))


@cache
def of(values: tuple[float, ...], *, seasonal: bool = False) -> regimes.Study:
    """A study takes seconds, so tests that ask about the same figures share one."""
    return regimes.study(Q[: len(values)], values, seasonal=seasonal)


def test_the_rule_by_hand():
    growth = [1.0] * 40
    level = [100 + i for i in range(40)]
    assert regimes.growth_rule([*growth, -0.5, -0.5], [*level, 139, 138]) == "contraction"
    assert regimes.growth_rule([*growth, -2.0, 2.2], [*level, 120, 125]) == "recovery"
    assert regimes.growth_rule([*growth, 0.4, 0.4], [*level, 140, 141]) == "slowdown"
    assert regimes.growth_rule([*growth, 0.6, 0.6], [*level, 140, 141]) == "expansion"
    assert regimes.growth_rule([1.0] * 10, [100.0] * 10) is None


def test_the_inflation_rule_by_hand():
    assert regimes.inflation_rule([2.0, 2.5, 3.4]) == ("above", "rising")
    assert regimes.inflation_rule([4.0, 3.5, 3.0]) == ("inside", "falling")
    assert regimes.inflation_rule([0.9, 0.7, 0.9]) == ("below", "steady")
    assert regimes.inflation_rule([2.0, 2.0]) is None


def test_a_real_time_state_does_not_change_when_later_figures_arrive():
    y = switching()
    full, cut = of(tuple(y)), of(tuple(y[:-20]))
    m = full.models["hmm2"].filtered
    n = cut.models["hmm2"].filtered
    assert n == pytest.approx({q: m[q] for q in n}, abs=1e-9) and len(m) == len(n) + 20


def test_smoothed_states_do_use_later_figures():
    y = switching(gap=1.2)
    full, cut = of(tuple(y)), of(tuple(y[:-20]))
    a, b = full.models["hmm2"].smoothed, cut.models["hmm2"].smoothed
    assert any(abs(a[q] - b[q]) > 1e-6 for q in b)


def test_the_usual_season_is_learned_only_from_the_past():
    y = [v + (1.5 if q.endswith("03") else 0) for q, v in zip(Q, switching(), strict=True)]
    changed = [*y[:-8], *(v + 5 * q.endswith("03") for q, v in zip(Q[-8:], y[-8:], strict=True))]
    a, b = (of(tuple(v), seasonal=True).models["hmm2"].filtered for v in (y, changed))
    assert {q: a[q] for q in Q[80:-8]} == pytest.approx({q: b[q] for q in Q[80:-8]}, abs=1e-9)


def test_clear_spells_earn_a_model_and_noise_does_not():
    assert of(tuple(switching())).models["hmm2"].supported
    assert not any(m.supported for m in of(NOISE).models.values())


def test_one_wild_quarter_does_not_become_a_regime():
    noise = list(NOISE)
    noise[Q.index("2020-06")], noise[Q.index("2020-09")] = -10.0, 13.0
    study = of(tuple(noise))
    assert study.models["hmm2"].means[0] > -4


def test_the_chosen_model_is_named_only_when_one_is_supported():
    assert of(tuple(switching())).chosen in ("hmm2", "hmm3", "msar")
    assert of(NOISE).chosen is None


def test_change_points_are_quarters():
    y = [0.2] * 60 + [1.4] * (len(Q) - 60)
    y = [v + 0.1 * np.sin(i) for i, v in enumerate(y)]
    assert of(tuple(y)).breaks == (Q[60],)


def long_economy():
    """The synthetic economy with GDP and prices from 1987."""
    points = economy()
    rng = np.random.default_rng(9)
    early = design.quarter_range("1987-06", "1999-12")
    points[design.GDP] |= {q: round(float(rng.normal(0.7, 0.5)), 1) for q in early}
    for key in (design.GDP_LEVEL, design.CPI):
        value = points[key]["2000-03"]
        for q in reversed(early):
            value /= 1.005 + float(rng.normal(0, 0.001))
            points[key][q] = value
    return points


def test_the_whole_analysis_is_plain_json_and_never_looks_past_the_data():
    points = long_economy()
    out = regimes.analyse(dataset(points))
    json.dumps(out)
    assert out["growth"]["last"] == "2026-09"
    assert out["growth"]["path"][-1]["quarter"] == "2026-09"
    assert {p["rule"] for p in out["growth"]["path"]} <= {
        "contraction",
        "recovery",
        "slowdown",
        "expansion",
    }
    assert out["inflation"]["path"][-1]["annual"] == pytest.approx(
        100 * (points[design.CPI]["2026-09"] / points[design.CPI]["2025-09"] - 1)
    )
    assert out["factor"][-1]["month"] == "2026-11"


def test_too_little_history_gives_nothing_and_no_error():
    points = {k: {p: v for p, v in s.items() if p >= "2022-01"} for k, s in economy().items()}
    out = regimes.analyse(dataset(points))
    assert out["growth"] is None and out["inflation"] is None
