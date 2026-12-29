import math
from statistics import NormalDist

import numpy as np
import pytest

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation.bayes import StudentT
from nzstats.research.prospective import scoring
from nzstats.research.prospective.distribution import (
    FAMILIES,
    WITH_CDF,
    build,
    checked,
    of_t,
    t_cdf,
    t_quantile,
    t_scale,
)

RNG = np.random.default_rng(5)
ERRORS = list(RNG.normal(0, 0.4, 60))


@pytest.mark.parametrize("family", FAMILIES)
def test_a_family_centres_near_the_forecast_and_widens_with_the_level(family):
    d = build(family, 1.0, ERRORS)
    widths = [high - low for level in (0.5, 0.8, 0.95) for low, high in [d.range(level)]]
    assert widths == sorted(widths) and abs(d.quantiles[0.5] - 1.0) < 0.15


@pytest.mark.parametrize("family", FAMILIES)
def test_the_number_of_past_errors_decides_which_ranges_exist(family):
    with pytest.raises(NotEnoughData):
        build(family, 1.0, ERRORS[:19])
    assert build(family, 1.0, ERRORS[:20]).range(0.8) and build(family, 1.0, ERRORS[:39]).range(0.95) is None  # fmt: skip
    assert build(family, 1.0, ERRORS[:40]).range(0.95) is not None


def test_errors_without_spread_or_with_a_gap_give_no_distribution():
    for family in ("gaussian", "robust", "student_t"):
        with pytest.raises(NotEnoughData):
            build(family, 1.0, [0.0] * 30)
    with pytest.raises(NotEnoughData):
        build("empirical", 1.0, [*ERRORS[:30], math.nan])
    with pytest.raises(NotEnoughData):
        build("gaussian", math.inf, ERRORS)


def test_quantiles_that_cross_are_refused_not_sorted():
    assert checked({0.75: 2.0, 0.25: 1.0}) == {0.25: 1.0, 0.75: 2.0}
    for wrong in ({0.25: 2.0, 0.75: 1.0}, {0.25: math.nan, 0.75: 1.0}):
        with pytest.raises(NotEnoughData):
            checked(wrong)


def test_student_t_against_tables():
    assert t_quantile(0.975, 5) == pytest.approx(2.570582, abs=1e-6)
    assert t_quantile(0.9, 5) == pytest.approx(1.475884, abs=1e-6)
    assert t_quantile(0.025, 5) == -t_quantile(0.975, 5)
    assert t_cdf(1.0, 1) == pytest.approx(0.75, abs=1e-12)
    assert t_quantile(0.9, 1e6) == pytest.approx(NormalDist().inv_cdf(0.9), abs=1e-5)


def test_the_scale_of_t_errors_is_recovered():
    draws = np.random.default_rng(1).standard_t(5, 200_000) * 0.7
    assert t_scale(draws) == pytest.approx(0.7, abs=0.01)


@pytest.mark.parametrize("family", WITH_CDF)
def test_crps_is_the_integral_of_the_squared_distance_between_distributions(family):
    d = build(family, 0.8, ERRORS[:25])
    x = np.linspace(-12, 12, 60_001)
    cdf = np.array([d.cdf(float(v)) for v in x])
    for y in (0.3, 1.9):
        assert d.crps(y) == pytest.approx(float(np.trapezoid((cdf - (x >= y)) ** 2, x)), abs=2e-3)


def test_the_posterior_gives_the_same_scores_as_a_simulation():
    t = StudentT(0.5, 0.3, 9.0)
    d = of_t(t, "posterior")
    draws = np.random.default_rng(2).standard_t(9, 400_000) * 0.3 + 0.5
    pairs = np.abs(draws[:200_000] - draws[200_000:]).mean() / 2
    assert d.crps(0.9) == pytest.approx(float(np.abs(draws - 0.9).mean() - pairs), abs=2e-3)
    assert d.quantiles[0.9] == pytest.approx(float(np.quantile(draws, 0.9)), abs=5e-3)


def test_the_conformal_width_is_the_right_order_statistic():
    d = build("conformal", 0.0, [i / 10 for i in range(1, 25)])
    assert d.range(0.8) == (-2.0, 2.0)  # ceil(25 x 0.8) = 20th of 24
    assert d.range(0.5) == (-1.3, 1.3)


def test_the_adaptive_range_widens_after_misses():
    calm = [0.02 * i * (-1) ** i for i in range(1, 31)]
    wild = [*calm, 0.7, 0.75, 0.8]
    after = build("adaptive", 0.0, wild).range(0.8)
    assert after[1] > build("conformal", 0.0, wild).range(0.8)[1]


def test_adaptive_ranges_that_cross_are_dropped():
    """After ten misses in a row the 80% range is wider than the 95% one, which has not been tested yet."""
    wild = [0.1 * (-1) ** i for i in range(30)] + [1.0 + 0.1 * i for i in range(10)]
    with pytest.raises(NotEnoughData, match="cross"):
        build("adaptive", 0.0, wild)


def test_scores_worked_by_hand():
    assert scoring.pinball(0.9, 1.0, 2.0) == pytest.approx(0.9)
    assert scoring.pinball(0.9, 2.0, 1.0) == pytest.approx(0.1)
    assert scoring.interval_score(0.8, 0.0, 1.0, 1.5) == pytest.approx(1 + 10 * 0.5)
    q = {0.1: 0.0, 0.25: 0.4, 0.5: 0.5, 0.75: 0.6, 0.9: 1.0}
    by_hand = (0.5 * abs(1.5 - 0.5) + 0.25 * (0.2 + 4 * 0.9) + 0.1 * (1 + 10 * 0.5)) / 2.5
    assert scoring.wis(q, 1.5, (0.5, 0.8)) == pytest.approx(by_hand)
    # The score is also twice the mean pinball loss of the five quantiles.
    assert by_hand == pytest.approx(2 * np.mean([scoring.pinball(p, v, 1.5) for p, v in q.items()]))
    assert scoring.binomial_band(20, 0.8) == (12, 19)
    assert scoring.brier([0.2, 0.9], [False, True]) == pytest.approx(0.025)
