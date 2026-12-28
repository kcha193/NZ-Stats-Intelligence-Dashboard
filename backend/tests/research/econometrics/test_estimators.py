"""Estimators against hand-worked numbers, optimality conditions and brute force. No economic figure here."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from nzstats.research.econometrics import factor, linear, markov


def _data(n: int = 60, p: int = 4, seed: int = 3) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, p)) * np.arange(1, p + 1)
    return x, 1.5 + 2 * x[:, 0] - 0.5 * x[:, 1] + rng.normal(0, 0.5, n)


def test_ols_by_hand():
    fit = linear.ols(np.array([[0.0], [1.0], [2.0]]), np.array([1.0, 3.0, 5.0]))
    assert fit.predict(np.array([4.0])) == pytest.approx(9.0)
    assert fit.contributions(np.array([4.0])) == pytest.approx([6.0])  # 2 x (4 - mean of 1)


def test_a_constant_predictor_gets_no_weight_and_the_forecast_stays_finite():
    x = np.column_stack([np.ones(20), np.arange(20.0)])
    y = 3 * np.arange(20.0)
    for fit in (linear.ols(x, y), linear.penalised(x, y, 0.1, 0.0), linear.penalised(x, y, 0.1, 1.0)):  # fmt: skip
        assert fit.coef[0] == 0 and np.isfinite(fit.predict(np.array([5.0, 3.0])))


def test_ridge_solves_its_normal_equations():
    x, y = _data()
    fit = linear.penalised(x, y, 0.3, 0.0)
    z, t = (x - x.mean(0)) / x.std(0), (y - y.mean()) / y.std()
    b = fit.coef * x.std(0) / y.std()
    assert z.T @ (t - z @ b) / len(y) == pytest.approx(0.3 * b)


@pytest.mark.parametrize("mixing", [0.5, 1.0])
def test_lasso_and_elastic_net_meet_their_optimality_conditions(mixing):
    x, y = _data()
    lam = 0.2
    fit = linear.penalised(x, y, lam, mixing)
    z, t = (x - x.mean(0)) / x.std(0), (y - y.mean()) / y.std()
    b = fit.coef * x.std(0) / y.std()
    slack = z.T @ (t - z @ b) / len(y) - lam * (1 - mixing) * b
    for g, c in zip(slack, b, strict=True):
        assert g == pytest.approx(lam * mixing * np.sign(c), abs=1e-6) if c else abs(g) <= lam * mixing + 1e-6  # fmt: skip
    assert (b == 0).any()


def test_the_penalty_choice_ignores_rows_a_forecaster_did_not_have():
    """With two quarters between the last result and the target, a validation row may learn only from rows two before it."""
    rng = np.random.default_rng(3)
    x, y = (
        rng.normal(size=(40, 6)),
        rng.normal(size=40),
    )  # noise: a row that saw its own result would ask for no penalty

    def best(rows_held_back: int) -> float:
        errors = []
        for lam in linear.grid(0.0):
            e = [y[i] - linear.penalised(x[: i - rows_held_back], y[: i - rows_held_back], lam, 0.0).predict(x[i]) for i in range(len(y) - 12, len(y))]  # fmt: skip
            errors.append(float(np.mean(np.square(e))))
        return float(linear.grid(0.0)[int(np.argmin(errors))])

    assert linear.choose_penalty(x, y, 0.0, gap=2) == pytest.approx(best(1))
    assert best(1) != pytest.approx(best(-1))  # else this test could not notice


def test_outliers_are_far_from_the_training_median_only():
    y = np.array([0.5, 0.6, 0.7, 0.8, 0.9, 1.0, -10.0, 13.0])
    assert linear.keep_rows(y).tolist() == [True] * 6 + [False] * 2
    assert linear.keep_rows(np.ones(5)).all()  # no spread: nothing can be called far


def test_information_criterion_picks_the_true_lag():
    rng = np.random.default_rng(0)
    y = np.zeros(400)
    for i in range(2, 400):
        y[i] = 0.1 * y[i - 1] + 0.6 * y[i - 2] + rng.normal()
    lags = np.column_stack([y[4 - k - 1 : 400 - k - 1] for k in range(4)])
    assert linear.best_order(lags, y[4:]) == 2


# --- factor ---------------------------------------------------------------------------------------------------------


def test_the_filter_equals_the_exact_conditional_mean():
    rng = np.random.default_rng(5)
    loadings, noise, phi, q = np.array([0.9, 0.7, 0.5]), np.array([0.3, 0.4, 0.5]), 0.6, 0.8
    t = 6
    z = rng.normal(size=(t, 3))
    states = factor.kalman(z, loadings, noise, phi, q)
    var = np.array([[q / (1 - phi**2) * phi ** abs(i - j) for j in range(t)] for i in range(t)])
    for s in range(t):  # E[f_s | z_0..z_s] from the joint normal distribution
        h = np.kron(np.eye(s + 1), loadings[:, None])
        v = h @ var[: s + 1, : s + 1] @ h.T + np.diag(np.tile(noise, s + 1))
        exact = var[s, : s + 1] @ h.T @ np.linalg.solve(v, z[: s + 1].ravel())
        assert states[s] == pytest.approx(exact)


def test_the_factor_finds_a_common_movement_with_a_positive_sign():
    rng = np.random.default_rng(2)
    f = np.zeros(200)
    for i in range(1, 200):
        f[i] = 0.7 * f[i - 1] + rng.normal()
    panel = np.outer(f, [1.0, 0.8, 1.2, 0.9]) + rng.normal(0, 0.5, (200, 4))
    fit = factor.fit(panel)
    assert np.corrcoef(fit.states, f)[0, 1] > 0.95 and (fit.loadings > 0).all()
    assert fit.share > 0.6


def test_a_later_month_does_not_change_an_earlier_filtered_state():
    rng = np.random.default_rng(2)
    z = rng.normal(size=(30, 3))
    args = (np.array([0.9, 0.7, 0.5]), np.array([0.3, 0.4, 0.5]), 0.6, 0.8)
    changed = z.copy()
    changed[20:] = 99
    assert factor.kalman(z, *args)[:20].tolist() == factor.kalman(changed, *args)[:20].tolist()


# --- regimes --------------------------------------------------------------------------------------------------------


def _brute(y, m):
    """P(state | y) by summing over every path: (filtered at each date, smoothed at each date)."""
    k, n = len(m.means), len(y)

    def dens(i, s):
        mean = m.means[s] + (m.phi * y[i - 1] if i and m.ar else 0.0)
        return np.exp(-((y[i] - mean) ** 2) / (2 * m.sds[s] ** 2)) / (m.sds[s] * np.sqrt(2 * np.pi))

    first = 1 if m.ar else 0

    def marginal(end, at):
        out = np.zeros(k)
        for path in itertools.product(range(k), repeat=end - first):
            p = m.start[path[0]] * dens(first, path[0])
            for j in range(1, len(path)):
                p *= m.transition[path[j - 1], path[j]] * dens(first + j, path[j])
            out[path[at - first]] += p
        return out / out.sum()

    return ([marginal(i + 1, i) for i in range(first, n)], [marginal(n, i) for i in range(first, n)])  # fmt: skip


@pytest.mark.parametrize("ar", [False, True])
def test_filtered_and_smoothed_probabilities_equal_brute_force(ar):
    y = np.array([0.5, 0.7, -1.0, -0.8, 0.9, 0.6])
    m = markov.Hmm(np.array([-0.7, 0.6]), np.array([0.5, 0.4]), np.array([[0.7, 0.3], [0.1, 0.9]]), np.array([0.25, 0.75]), 0.2 if ar else 0.0, ar, 0.0)  # fmt: skip
    filtered, smoothed = _brute(y, m)
    assert markov.filtered(y, m).probabilities == pytest.approx(np.array(filtered))
    assert markov.smoothed(y, m) == pytest.approx(np.array(smoothed))


def test_fitting_recovers_two_separate_states_ordered_by_mean():
    rng = np.random.default_rng(4)
    state, y = 1, []
    for _ in range(400):
        state = state if rng.random() < (0.85 if state == 0 else 0.95) else 1 - state
        y.append(rng.normal([-1.0, 1.0][state], 0.4))
    m = markov.fit(np.array(y), 2)
    assert m.means == pytest.approx([-1.0, 1.0], abs=0.15)
    assert m.transition[0, 0] == pytest.approx(0.85, abs=0.1)
    one = markov.fit(np.array(y), 1)
    assert markov.bic(m, 400) < markov.bic(one, 400)


def test_one_state_is_the_normal_distribution():
    y = np.array([0.1, 0.4, 0.2, 0.9, 0.5])
    m = markov.fit(y, 1)
    assert m.means[0] == pytest.approx(y.mean()) and m.sds[0] == pytest.approx(y.std())
    assert m.loglik == pytest.approx(float(np.sum(-0.5 * np.log(2 * np.pi * y.var()) - (y - y.mean()) ** 2 / (2 * y.var()))))  # fmt: skip


def test_the_predictive_density_of_the_next_figure_uses_the_past_only():
    y = np.array([0.5, 0.7, -1.0, -0.8])
    m = markov.Hmm(np.array([-0.7, 0.6]), np.array([0.5, 0.4]), np.array([[0.7, 0.3], [0.1, 0.9]]), np.array([0.25, 0.75]), 0.0, False, 0.0)  # fmt: skip
    now = markov.filtered(y, m).probabilities[-1] @ m.transition
    dens = [np.exp(-((0.2 - a) ** 2) / (2 * s * s)) / (s * np.sqrt(2 * np.pi)) for a, s in zip(m.means, m.sds, strict=True)]  # fmt: skip
    assert markov.predictive_logscore(y, 0.2, m) == pytest.approx(np.log(now @ dens))


def test_change_points_find_a_break_and_none_in_noise():
    rng = np.random.default_rng(8)
    noise = rng.normal(0, 0.5, 120)
    broken = noise + np.where(np.arange(120) >= 70, 2.0, 0.0)
    assert markov.change_points(noise) == []
    found = markov.change_points(broken)
    assert len(found) == 1 and abs(found[0] - 70) <= 1
