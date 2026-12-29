import math

import numpy as np
import pytest

from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.inflation import bayes


def test_with_no_figures_the_posterior_is_the_prior():
    post = bayes.regression(np.empty((0, 2)), np.empty(0), [0.0, 1.0], [0.5, 0.25])
    a, b = bayes.error_prior()
    assert post.mean == pytest.approx([0.0, 1.0]) and (post.a, post.b) == (a, b)
    spread = np.sqrt(np.diag(post.cov) * b / (a - 1))
    assert spread == pytest.approx([0.5, 0.25])
    assert b / (a - 1) == pytest.approx(0.09)


def test_the_posterior_matches_a_sum_over_a_fine_grid():
    """One coefficient: the same posterior mean and predictive spread worked out by brute force."""
    rng = np.random.default_rng(0)
    x = rng.normal(0, 1, 12)
    y = 0.8 * x + rng.normal(0, 0.3, 12)
    a, b = bayes.error_prior()
    post = bayes.regression(x[:, None], y, [0.0], [0.5])
    beta = np.linspace(-1, 2.5, 1401)
    var = np.exp(np.linspace(math.log(0.005), math.log(3), 1200))
    v0 = 0.25 / 0.09
    ss = ((y[:, None] - x[:, None] * beta) ** 2).sum(axis=0)
    log_p = -(a + 1 + 6.5) * np.log(var)[:, None] - (b + (ss + beta**2 / v0) / 2) / var[:, None]
    p = np.exp(log_p - log_p.max()) * var[:, None]  # a grid in logarithms of the variance
    p /= p.sum()
    mean = float((p.sum(axis=0) * beta).sum())
    assert post.mean[0] == pytest.approx(mean, abs=1e-4)
    new = 1.5
    second = float((p * (var[:, None] + (new * beta) ** 2)).sum()) - (new * mean) ** 2
    out = post.predict(np.array([new]))
    assert out.scale**2 * out.df / (out.df - 2) == pytest.approx(second, rel=1e-3)


def test_more_figures_move_the_estimate_from_the_prior_to_the_data():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1, (400, 1))
    y = 2 * x[:, 0] + rng.normal(0, 0.3, 400)
    few, many = (bayes.regression(x[:n], y[:n], [0.0], [0.3]).mean[0] for n in (3, 400))
    assert 0 < few < many and many == pytest.approx(2, abs=0.05)


def test_a_missing_figure_is_refused():
    with pytest.raises(NotEnoughData):
        bayes.regression(np.array([[1.0], [math.nan]]), np.array([1.0, 2.0]), [0.0], [1.0])


def test_the_level_follows_a_step_and_forgets_the_past():
    out = bayes.local_level([0.0] * 20 + [1.0] * 40, 1)
    assert out.mean == pytest.approx(1.0, abs=0.02)
    assert bayes.local_level([0.0] * 20 + [1.0] * 2, 1).mean == pytest.approx(0.2, abs=0.06)


def test_a_forecast_further_ahead_is_less_certain_and_so_is_one_after_a_gap():
    series = [0.1, -0.2, 0.3, 0.0, 0.2, -0.1, 0.1, 0.0, 0.2, -0.3]
    one, two = bayes.local_level(series, 1), bayes.local_level(series, 2)
    assert two.scale > one.scale and two.mean == one.mean
    gap = bayes.local_level([*series, None], 1)
    assert gap.mean == one.mean and gap.scale > one.scale


def test_the_level_needs_eight_figures():
    with pytest.raises(NotEnoughData):
        bayes.local_level([0.1] * 7 + [None] * 9, 1)
