"""Forecast error statistics against hand calculations and published tables (Phase 4AV)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from nzstats.research.intelligence.metrics import (
    MIN_DM,
    MIN_INTERVAL,
    MIN_METRIC,
    block_length,
    bootstrap_interval,
    diebold_mariano,
    directional,
    error_summary,
    long_run_variance,
    student_t_two_sided,
)

ERRORS = [0.2, -0.1, 0.4, 0.0, -0.3, 0.1, 0.5, -0.2]  # sums to 0.6; absolute 1.8; squares 0.60


def test_the_summary_equals_the_hand_calculation():
    s = error_summary(ERRORS)
    assert s.n == 8
    assert s.bias == pytest.approx(0.075)
    assert s.mae == pytest.approx(0.225)
    assert s.rmse == pytest.approx(math.sqrt(0.60 / 8))
    assert s.median_ae == pytest.approx(0.2)  # 0, .1, .1, .2, .2, .3, .4, .5


def test_below_the_minimum_no_metric_is_given():
    assert MIN_METRIC == 8
    assert error_summary(ERRORS[:7]) is None
    assert error_summary([]) is None


def test_direction_counts_only_forecasts_and_outcomes_that_moved():
    # (forecast change, actual change) from the last figure known when the forecast was made
    pairs = [(0.3, 0.1), (0.2, -0.1), (-0.4, -0.2), (0.0, 0.5), (0.2, 0.0), (0.1, 0.4)]
    d = directional(pairs)
    assert (d.n, d.hits, d.no_change) == (4, 3, 2)
    assert directional([(0.0, 0.1)]).n == 0


@pytest.mark.parametrize(
    ("t", "df", "p"),
    # Two-sided critical values from the standard t table.
    [(12.706, 1, 0.05), (2.228, 10, 0.05), (3.169, 10, 0.01), (2.042, 30, 0.05), (1.697, 30, 0.10), (1.984, 100, 0.05)],
)  # fmt: skip
def test_the_t_distribution_matches_the_table(t, df, p):
    assert student_t_two_sided(t, df) == pytest.approx(p, abs=2e-4)
    assert student_t_two_sided(-t, df) == pytest.approx(p, abs=2e-4)
    assert student_t_two_sided(0.0, df) == pytest.approx(1.0)


def test_the_long_run_variance_uses_overlap_lags_only():
    x = np.array([1.0, 2.0, 3.0, 4.0])
    centred = x - 2.5
    gamma0 = float(np.sum(centred**2)) / 4
    gamma1 = float(np.sum(centred[1:] * centred[:-1])) / 4
    assert long_run_variance(x, 0) == pytest.approx(gamma0)
    assert long_run_variance(x, 1) == pytest.approx(gamma0 + 2 * gamma1)


def test_diebold_mariano_one_step_is_the_corrected_t_statistic():
    rng = np.random.default_rng(1)
    d = rng.normal(0.1, 1.0, 40)
    n, mean = 40, float(np.mean(d))
    dm = mean / math.sqrt(float(np.mean((d - mean) ** 2)) / n)
    expected = dm * math.sqrt((n - 1) / n)  # Harvey, Leybourne and Newbold (1997) with h = 1
    result = diebold_mariano(d, 1)
    assert result.statistic == pytest.approx(expected)
    assert result.p_value == pytest.approx(student_t_two_sided(expected, n - 1))
    assert (result.n, result.lags) == (40, 0)


def test_diebold_mariano_is_withheld_when_it_would_mean_nothing():
    assert MIN_DM == 30
    assert diebold_mariano(np.ones(29), 1) is None  # too few
    assert diebold_mariano(np.zeros(40), 1) is None  # no variation
    alternating = np.array([1.0, -1.0] * 20)
    assert diebold_mariano(alternating, 2) is None  # the estimated variance is not positive


def test_block_length_covers_the_overlap():
    assert block_length(40, 1) == 4  # the cube root of n, rounded up
    assert block_length(40, 5) == 5
    assert block_length(8, 9) == 8


def test_the_interval_is_repeatable_and_holds_the_estimate():
    errors = np.random.default_rng(3).normal(0.1, 0.4, 60)
    lo, hi = bootstrap_interval(errors, "mae", block_length(60, 1))
    assert (lo, hi) == bootstrap_interval(errors, "mae", block_length(60, 1))
    assert lo < float(np.mean(np.abs(errors))) < hi
    assert MIN_INTERVAL == 20 and bootstrap_interval(errors[:19], "mae", 3) is None


def test_the_interval_widens_when_errors_persist():
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 1, 200)
    persistent = np.zeros(200)
    for i in range(1, 200):
        persistent[i] = 0.8 * persistent[i - 1] + noise[i]
    single = bootstrap_interval(persistent, "bias", 1)
    blocks = bootstrap_interval(persistent, "bias", 12)
    assert blocks[1] - blocks[0] > 1.3 * (single[1] - single[0])


def test_the_interval_covers_the_truth_about_as_often_as_it_says():
    rng = np.random.default_rng(11)
    hits = sum(
        lo <= 0.2 <= hi
        for lo, hi in (bootstrap_interval(rng.normal(0.2, 1, 80), "bias", 1, reps=400) for _ in range(200))
    )  # fmt: skip
    assert 0.88 <= hits / 200 <= 0.98


def test_diebold_mariano_equals_a_reference_implementation():
    """Pinned from scipy.stats.t and numpy.correlate autocovariances, computed outside this package."""
    d = np.round(np.sin(np.arange(40) * 0.35) + 0.25, 3)
    result = diebold_mariano(d, 3)
    assert result.statistic == pytest.approx(1.2318654134970635, rel=1e-10)
    assert result.p_value == pytest.approx(0.22537532795415033, rel=1e-9)
