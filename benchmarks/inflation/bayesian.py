"""Are the priors sensible, do the Bayesian models describe the data, and does the answer hang on the prior? Shares no code with the package.

    ../econometrics/.venv/bin/python -W ignore bayesian.py PATH/TO/COPY/nzstats.db
"""

from __future__ import annotations

import math
import sys

import numpy as np
import pandas as pd
from scipy import integrate, stats

from second import Origin, change_of, read, regression

RNG = np.random.default_rng(20261229)
DRAWS = 20_000


def prior_draws(n: int, mean: np.ndarray, sd: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coefficients and error spreads from the prior: an inverse gamma variance with mean 0.3^2 and 6 degrees of freedom."""
    v = stats.invgamma.rvs(3, scale=0.3**2 * 2, size=n, random_state=RNG)
    return mean + RNG.standard_normal((n, len(mean))) * sd / 0.3 * np.sqrt(v)[:, None], np.sqrt(v)


def posterior_draws(x: np.ndarray, y: np.ndarray, mean: np.ndarray, sd: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    rows, results = np.vstack([x, np.diag(0.3 / sd)]), np.concatenate([y, 0.3 / sd * mean])
    b, *_ = np.linalg.lstsq(rows, results, rcond=None)
    left = float(((results - rows @ b) ** 2).sum())
    v = stats.invgamma.rvs((6 + len(y)) / 2, scale=(0.36 + left) / 2, size=n, random_state=RNG)
    root = np.linalg.cholesky(np.linalg.inv(rows.T @ rows))
    return b + RNG.standard_normal((n, len(b))) @ root.T * np.sqrt(v)[:, None], np.sqrt(v)


def autocorrelation(e: np.ndarray) -> np.ndarray:
    d = e - e.mean(axis=-1, keepdims=True)
    return (d[..., 1:] * d[..., :-1]).sum(axis=-1) / (d**2).sum(axis=-1)


def closed_form(x, y, new, mean, sd) -> float:
    """The predictive distribution against numerical integration over the error variance: a mixture of normals."""
    m, s, df = regression(x, y, new, mean, sd)
    rows, results = np.vstack([x, np.diag(0.3 / sd)]), np.concatenate([y, 0.3 / sd * mean])
    b, *_ = np.linalg.lstsq(rows, results, rcond=None)
    post = stats.invgamma((6 + len(y)) / 2, scale=(0.36 + float(((results - rows @ b) ** 2).sum())) / 2)
    reach = 1 + new @ np.linalg.inv(rows.T @ rows) @ new
    worst = 0.0
    for p in (0.025, 0.1, 0.5, 0.9, 0.975):
        at = stats.t.ppf(p, df, m, s)
        got = integrate.quad(lambda v: post.pdf(v) * stats.norm.cdf(at, new @ b, math.sqrt(v * reach)), 0, post.ppf(1 - 1e-12), limit=400, points=[post.mean()])[0]
        worst = max(worst, abs(got - p))
    return worst


def main(path: str) -> int:
    index, prices = read(path)
    result = change_of(index)
    now = result.index[-1]
    bad = 0
    for model in ("bayes_prices", "bayes_ar"):
        o = Origin(index, prices, now, "h2")
        x, y, new, mean, sd = o.bayes_table(model)
        off = closed_form(x, y, new, mean, sd)
        bad += off > 1e-6
        print(f"{model}: predictive distribution against numerical integration, largest difference {off:.1e}")
        b, s = prior_draws(DRAWS, mean, sd)
        season = o.season.reindex(o.y.index[o.keep].quarter).to_numpy()[: len(y)]
        prior = b @ x.T + s[:, None] * RNG.standard_normal((DRAWS, len(y))) + season
        low, high = np.quantile(prior, [0.025, 0.975])
        beyond = float((np.abs(prior) > 10).mean())
        print(f"  prior predictive: 95% of quarters between {low:.1f}% and {high:.1f}%; beyond 10% in {100 * beyond:.2f}%; observed {(y + season).min():.1f} to {(y + season).max():.1f}")
        b, s = posterior_draws(x, y, mean, sd, DRAWS)
        fitted = b @ x.T
        copy = fitted + s[:, None] * RNG.standard_normal(fitted.shape)
        for name, stat, own in (
            ("spread", lambda z: z.std(axis=-1), lambda z: z), ("largest rise", lambda z: z.max(axis=-1), lambda z: z), ("largest fall", lambda z: z.min(axis=-1), lambda z: z),
        ):
            p = float((stat(copy) >= stat(own(y))).mean())
            print(f"  posterior predictive, {name}: {100 * p:.0f}% of repeated histories are at least as high", "  <- outside the middle 95%" if not 0.025 <= p <= 0.975 else "")
        # Residuals against residuals: is there memory the model leaves out?
        p = float((autocorrelation(copy - fitted) >= autocorrelation(y - fitted)).mean())
        print(f"  posterior predictive, memory of the errors: {100 * p:.0f}%", "  <- outside the middle 95%" if not 0.025 <= p <= 0.975 else "")

    print("prior spread of every coefficient halved, as designed, doubled: RMSE on 2017-06 to 2026-09, and the newest forecast")
    quarters = pd.period_range("2017Q2", now, freq="Q-DEC")
    for model in ("bayes_prices", "bayes_ar"):
        for h in ("h1", "h2", "h3"):
            errors = {k: [] for k in (0.5, 1.0, 2.0)}
            values = {}
            for q in quarters:
                o = Origin(index, prices, q, h)
                for k in errors:
                    values[k], *_ = o.bayes(model, k)
                    errors[k].append(values[k] - result[q])
            print(f"  {model:13} {h}", "  ".join(f"x{k:g} {np.sqrt(np.mean(np.square(e))):.3f}" for k, e in errors.items()), "  newest", " ".join(f"{values[k]:.2f}" for k in errors))
    return int(bad > 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
