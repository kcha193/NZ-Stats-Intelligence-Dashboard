"""The package's own estimators against statsmodels and scikit-learn, on the real figures.

First the whole backtest is run again with the libraries put in place of `linear` and of the factor's filter, and every forecast is
compared with the stored one. Then the regime models are compared: likelihood, live and hindsight probabilities at the same
parameters, and whether the library's own search finds a better fit.

    PYTHONPATH=../../backend/src .venv/bin/python -W ignore estimators.py PATH/TO/COPY/nzstats.db gdp|cpi|unemployment|regimes
"""

from __future__ import annotations

import json
import sqlite3
import sys
import warnings
from dataclasses import replace
from datetime import UTC, datetime

import numpy as np
import statsmodels.api as sm
from nzstats.research.econometrics import backtest, design, factor, linear, markov
from nzstats.research.econometrics.data import load
from sklearn.decomposition import PCA
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.statespace.mlemodel import MLEModel

warnings.simplefilter("ignore")


def ols(x: np.ndarray, y: np.ndarray) -> linear.Fit:
    fit = sm.OLS(y, sm.add_constant(x, has_constant="add")).fit()
    return linear.Fit(float(y.mean()), np.asarray(fit.params[1:]), x.mean(axis=0))


def paths(x: np.ndarray, y: np.ndarray, penalties: np.ndarray, mixing: float) -> np.ndarray:
    scale = StandardScaler().fit(x)
    z, spread = scale.transform(x), float(y.std()) or 1.0
    t = (y - y.mean()) / spread
    out = []
    for p in penalties:
        model = Ridge(alpha=p * len(y), fit_intercept=False) if mixing == 0 else ElasticNet(
            alpha=p, l1_ratio=mixing, fit_intercept=False, tol=1e-10, max_iter=100_000)  # fmt: skip
        out.append(model.fit(z, t).coef_ * spread / scale.scale_)
    return np.array(out)


class OneFactor(MLEModel):
    def __init__(self, z, loadings, noise, phi, q):
        super().__init__(z, k_states=1, k_posdef=1)
        self["design"], self["obs_cov"] = loadings[:, None], np.diag(noise)
        self["transition"], self["selection"], self["state_cov"] = np.array([[phi]]), np.eye(1), np.array([[q]])
        self.initialize_stationary()


def kalman(z, loadings, noise, phi, q) -> np.ndarray:
    return OneFactor(z, loadings, noise, phi, q).ssm.filter().filtered_state[0]


def one_factor(panel: np.ndarray) -> factor.Factor:
    """The two-step factor with scikit-learn's components and the library filter."""
    middle = np.median(panel, axis=0)
    z = (panel - middle) / (np.median(np.abs(panel - middle), axis=0) * 1.4826)
    calm = np.clip(z, -5, 5)
    calm = calm - calm.mean(axis=0)
    pca = PCA(n_components=1).fit(calm)
    direction = pca.components_[0] * np.sign(pca.components_[0].sum())
    scores = calm @ direction
    f, loadings = scores / scores.std(), direction * scores.std()
    noise = np.maximum((calm - np.outer(f, loadings)).var(axis=0), 1e-3)
    phi = float(np.clip(sm.OLS(f[1:], f[:-1]).fit().params[0], -0.95, 0.95))
    q = max(float((f[1:] - phi * f[:-1]).var()), 1e-3)
    return factor.Factor(kalman(z, loadings, noise, phi, q), loadings, phi, float(pca.explained_variance_ratio_[0]))


def swapped(data, target: str, cells: dict) -> int:
    linear.ols, linear._paths, factor.fit = ols, paths, one_factor
    records = backtest.run(data, (target,), last=max(cells[f"{target}/h1"]["actual"]))
    worst: dict[str, float] = {}
    for r in records:
        stored = cells[f"{target}/{r.horizon}"]["errors"][r.model][r.quarter]
        worst[r.model] = max(worst.get(r.model, 0.0), abs(r.error - stored))
    for model, gap in worst.items():
        print(f"{target:13} {model:13} {sum(r.model == model for r in records)} forecasts, largest difference {gap:.1e}", "ok" if gap < 1e-3 else "MISMATCH")
    return sum(g >= 1e-3 for g in worst.values())


def regimes(data) -> int:
    growth = {q: v for q, v in data.newest(design.GDP).items() if q >= "1987-06"}
    y = np.array(list(growth.values()))
    middle = np.median(y)
    y = np.clip(y, *(middle + s * 5 * 1.4826 * np.median(np.abs(y - middle)) for s in (-1, 1)))
    print(f"growth: {len(y)} quarters")
    bad = 0
    for name, states, ar in (("hmm2", 2, False), ("hmm3", 3, False), ("msar", 2, True)):
        ours = markov.fit(y, states, ar=ar)
        endog, exog = (y[1:], y[:-1, None]) if ar else (y, None)
        model = sm.tsa.MarkovRegression(endog, k_regimes=states, exog=exog, switching_variance=True, switching_exog=False)
        # The library starts two steps earlier, so the same model is compared with the start moved on by two.
        model.initialize_known(ours.start)
        here = replace(ours, start=ours.start @ ours.transition @ ours.transition)
        known = {n: ours.transition[int(n[2]), int(n[5])] for n in model.param_names if n.startswith("p[")}
        known |= {f"const[{k}]": ours.means[k] for k in range(states)} | {f"sigma2[{k}]": ours.sds[k] ** 2 for k in range(states)} | {n: ours.phi for n in model.param_names if n.startswith("x1")}
        params = np.array([known[n] for n in model.param_names])
        same = model.smooth(params)
        live, late = markov.filtered(y, here), markov.smoothed(y, here)
        gaps = [abs(same.llf - live.loglik), np.abs(same.filtered_marginal_probabilities - live.probabilities).max(), np.abs(same.smoothed_marginal_probabilities - late).max()]
        best = [-np.inf, {}]
        rng = np.random.default_rng(1)
        for start in (0, 1):  # which state the sample begins in is free in ours, so the library tries each
            for _ in range(12):
                model.initialize_known(np.eye(states)[start] * 0.98 + 0.02 / states)
                move = rng.uniform(0.6, 0.97, states)
                guess = dict(known)
                for n in known:
                    if n.startswith("p["):
                        i, j = int(n[2]), int(n[5])
                        guess[n] = move[i] if i == j else (1 - move[i]) / (states - 1)
                guess |= {f"const[{k}]": v for k, v in enumerate(np.sort(rng.choice(y, states, replace=False)))}
                guess |= {f"sigma2[{k}]": y.var() * rng.uniform(0.3, 1.2) for k in range(states)}
                try:
                    found = model.fit(start_params=np.array([guess[n] for n in model.param_names]), disp=False, em_iter=20)
                except (ValueError, np.linalg.LinAlgError):
                    continue
                if found.llf > best[0]:
                    best = [found.llf, dict(zip(model.param_names, found.params, strict=True))]
        ok = max(gaps) < 1e-6 and best[0] < ours.loglik + 0.01
        bad += not ok
        print(f"{name}: at the same parameters, difference in likelihood {gaps[0]:.1e}, live {gaps[1]:.1e}, hindsight {gaps[2]:.1e}", "ok" if ok else "MISMATCH")
        print(f"   likelihood: ours {ours.loglik:.3f}, the library's best of 24 searches {best[0]:.3f}")
        print("   ours   ", {k: round(float(v), 3) for k, v in known.items()})
        print("   library", {k: round(float(v), 3) for k, v in best[1].items()})
    return bad


if __name__ == "__main__":
    conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    run = conn.execute("SELECT created_at, payload FROM research_econ_run ORDER BY id DESC LIMIT 1").fetchone()
    data = load(conn, datetime.fromisoformat(run["created_at"]).astimezone(UTC))
    what = sys.argv[2]
    sys.exit(int(bool(regimes(data) if what == "regimes" else swapped(data, what, json.loads(run["payload"])["cells"]))))
