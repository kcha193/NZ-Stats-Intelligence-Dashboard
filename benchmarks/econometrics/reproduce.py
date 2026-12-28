"""A second implementation of the backtest, written from the design document and not from the package. It imports nothing from `nzstats`.

It reads the figures with its own SQL, builds each origin with its own calendar, fits with statsmodels, and compares every forecast error,
RMSE, ratio, test and range with those stored in the newest run. Read-only. Prints numbers about official figures only.

    .venv/bin/python reproduce.py PATH/TO/COPY/nzstats.db
"""

from __future__ import annotations

import json
import math
import sqlite3
import sys

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests

LAG = {"gdp": 79, "cpi": 27, "unemployment": 36, "total": 26, "fuel": 26}
KEYS = {
    "gdp": "gdp.production.cv.sa.pct_qoq", "index": "cpi.index.nsa.all_groups", "unemployment": "hlfs.rate.unemployment.sa",
    "total": "ect.m.sa.total.value", "fuel": "ect.m.sa.fuel.value",
}  # fmt: skip
FIRST, START = pd.Period("2003Q3", "Q"), pd.Period("2011Q1", "Q")
CALM = lambda q: not pd.Period("2020Q1", "Q") <= q <= pd.Period("2021Q4", "Q")
HOLDOUT = pd.Period("2022Q1", "Q")


def series(conn: sqlite3.Connection, key: str) -> pd.Series:
    """The copy from the latest release that was published."""
    vintage = conn.execute(
        "SELECT v.id FROM vintage v JOIN series s ON s.id = v.series_id JOIN release r ON r.id = v.release_id"
        " WHERE s.key = ? ORDER BY r.published_at DESC, v.id DESC LIMIT 1", (key,)).fetchone()[0]  # fmt: skip
    rows = conn.execute("SELECT period, value FROM observation WHERE vintage_id = ? ORDER BY period", (vintage,)).fetchall()
    monthly = key.startswith("ect")
    index = pd.PeriodIndex([p for p, _ in rows], freq="M")
    return pd.Series([v for _, v in rows], index=index if monthly else index.asfreq("Q-DEC"), dtype=float)


def origin(q: pd.Period, h: str, target: str) -> pd.Timestamp:
    if h == "h0":
        return q.start_time.normalize()
    if h == "h4":
        return q.end_time.normalize() + pd.Timedelta(days=LAG[target] - 1)
    month = q.asfreq("M", "start") + int(h[1]) - 1
    return month.end_time.normalize() + pd.Timedelta(days=26)


def known(s: pd.Series, lag: int, day: pd.Timestamp) -> pd.Series:
    return s[[p.end_time.normalize() + pd.Timedelta(days=lag) <= day for p in s.index]]


def card_growth(level: pd.Series, months_held: int, q: pd.Period) -> float:
    """100 x the log change in the quarter's average level. Months after the last held one repeat it."""
    months = [q.asfreq("M", "start") + i for i in range(-3, 3)]
    cut = months[2] + months_held
    values = [level[min(m, cut)] for m in months]
    return 100 * math.log(np.mean(values[3:]) / np.mean(values[:3]))


def recent(full: pd.Series, last: pd.Period) -> float:
    """The mean of the four quarters up to `last`. The design does not say what a missing one does; the package leaves it out."""
    held = [full.get(last - i, np.nan) for i in range(4)]
    return float(np.nanmean(held)) if np.isfinite(held).any() else math.nan


def inside(y: np.ndarray) -> np.ndarray:
    middle = np.median(y)
    return np.abs(y - middle) <= 5 * 1.4826 * np.median(np.abs(y - middle))


def forecasts(data: dict[str, pd.Series], target: str, h: str, q: pd.Period) -> dict[str, float]:
    day = origin(q, h, target)
    y = known(data[target], LAG[target], day)
    y = y[y.index >= FIRST]
    if target == "unemployment":
        return {"last": y.iloc[-1]}
    held = known(data["total"], 26, day).index[-1].ordinal - (q.asfreq("M", "start").ordinal - 1)
    gap = q.ordinal - y.index[-1].ordinal
    keep = inside(y.to_numpy())
    out = {"last": y.iloc[-1], "mean4": recent(data[target], y.index[-1])}
    if target == "gdp":
        out["mean"] = y[keep].mean()
        x = pd.DataFrame({"cards": [card_growth(data["total"], held, p) for p in y.index]}, index=y.index)
        now = [card_growth(data["total"], held, q)]
        name, base, own = "bridge_cards", pd.Series(0.0, index=y.index), 0.0
    else:
        # The season's usual figure comes off the predictor as well as the target: with December 2010 missing, it matters.
        means = y[keep].groupby(y[keep].index.quarter).mean()
        full = data["cpi"] - means.reindex(data["cpi"].index.quarter).to_numpy()
        x = pd.DataFrame({
            "fuel": [card_growth(data["fuel"], held, p) for p in y.index], "year": [recent(full, p - gap) for p in y.index],
        }, index=y.index)  # fmt: skip
        now = [card_growth(data["fuel"], held, q), recent(full, q - gap)]
        base, own, name = pd.Series(means.reindex(y.index.quarter).to_numpy(), index=y.index), means[q.quarter], "bridge_fuel"
        out["mean"] = own
    fit = sm.OLS((y - base)[keep], sm.add_constant(x[keep])).fit()
    out[name] = float(fit.predict([[1.0, *now]])[0]) + own
    return out


def dm(a: np.ndarray, b: np.ndarray, steps: int) -> float:
    """Diebold and Mariano on squared errors, small-sample corrected, through a regression on a constant with rectangular lags."""
    d, n = a**2 - b**2, len(a)
    centred = d - d.mean()
    var = sum((1 if k == 0 else 2) * float(centred[k:] @ centred[: n - k]) / n for k in range(steps)) / n
    if var <= 0:
        return math.nan
    fix = math.sqrt((n + 1 - 2 * steps + steps * (steps - 1) / n) / n)
    return float(2 * stats.t.sf(abs(d.mean() / math.sqrt(var) * fix), n - 1))


LEFT_OUT = ("last", "mean4", "seasonal_last", "ridge_wide")  # the design's words: never part of an ensemble


def ensembles(target: str, h: str, held: dict) -> int:
    """The four combinations and the range coverage again, from the members' errors alone. Returns the number of mismatches."""
    errors, bad, worst = held["errors"], 0, 0.0
    members = [m for m in errors if m not in LEFT_OUT and not m.startswith("ens_")]
    quarters = [pd.Period(q, "M").asfreq("Q-DEC") for q in held["actual"]]
    table = pd.DataFrame({m: list(errors[m].values()) for m in members}, index=quarters)
    out = np.array([q.end_time.normalize() + pd.Timedelta(days=LAG[target]) for q in quarters])
    made = {}
    for q in quarters:
        past = table[out <= origin(q, h, target)]
        inverse = 1 / (past**2).mean() if len(past) >= 8 else pd.Series(1.0, index=members)
        weight = inverse / inverse.sum()
        made[q] = {"ens_mean": table.loc[q].mean(), "ens_median": table.loc[q].median(), "ens_weighted": table.loc[q] @ weight,
                   "ens_shrunk": table.loc[q] @ (0.5 * weight + 0.5 / len(members))}  # fmt: skip
    for name in ("ens_mean", "ens_median", "ens_weighted", "ens_shrunk") if len(members) > 1 and "ens_mean" in errors else ():
        gap = max(abs(made[q][name] - e) for q, e in zip(quarters, errors[name].values(), strict=True))
        worst, bad = max(worst, gap), bad + (gap > 1e-9)
    for name, row in held["models"].items():
        e = pd.Series(list(errors[name].values()), index=quarters).abs()
        hits = total = 0
        for q in quarters:
            past = np.sort(e[out <= origin(q, h, target)])
            rank = math.ceil((len(past) + 1) * 0.8)
            if len(past) >= 20:
                hits, total = hits + bool(e[q] <= past[rank - 1]), total + 1
        if row["coverage"] and (hits, total) != (row["coverage"]["hits"], row["coverage"]["n"]):
            bad += 1
            print(f"{target}/{h} {name}: range held {hits} of {total}, stored {row['coverage']}")
    print(f"{target + '/' + h:16} ensembles     largest difference {worst:.1e}, ranges recounted for {len(held['models'])} models", "MISMATCH" if bad else "ok")
    return bad


def main(path: str) -> int:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    stored = json.loads(conn.execute("SELECT payload FROM research_econ_run ORDER BY id DESC LIMIT 1").fetchone()[0])["cells"]
    data = {k: series(conn, v) for k, v in KEYS.items()}
    data["cpi"] = (100 * data["index"].pct_change()).drop(pd.Period("2010Q4", "Q")).dropna()
    worst, bad = 0.0, 0
    for cell, held in stored.items():
        target, h = cell.split("/")
        mine: dict[str, dict[pd.Period, float]] = {}
        for text in held["actual"]:
            q = pd.Period(text, "M").asfreq("Q-DEC")
            for model, value in forecasts(data, target, h, q).items():
                mine.setdefault(model, {})[q] = value - data[target][q]
        for model, errors in mine.items():
            if model not in held["errors"]:
                continue
            theirs = {pd.Period(k, "M").asfreq("Q-DEC"): v for k, v in held["errors"][model].items()}
            gap = max(abs(errors[q] - theirs[q]) for q in theirs)
            missing = set(errors) ^ set(theirs)
            row = held["models"][model]
            own = np.array([errors[q] for q in sorted(errors) if q < HOLDOUT])
            late = np.array([errors[q] for q in sorted(errors) if q >= HOLDOUT])
            quiet = np.array([errors[q] for q in sorted(errors) if q < HOLDOUT and CALM(q)])
            checks = {
                "rmse": (np.sqrt(np.mean(own**2)), row["development"]["rmse"]), "holdout": (np.sqrt(np.mean(late**2)), row["holdout"]["rmse"]),
                "calm": (np.sqrt(np.mean(quiet**2)), row["calm"]["rmse"]), "mae": (np.mean(abs(own)), row["development"]["mae"]),
            }  # fmt: skip
            ref = held["reference"]
            if ref in mine and model != ref:
                base = np.array([mine[ref][q] for q in sorted(errors) if q < HOLDOUT])
                if row["dm_p"] is not None:
                    checks["dm_p"] = (dm(own, base, held["steps"]), row["dm_p"])
            off = {k: round(abs(a - b), 6) for k, (a, b) in checks.items() if not abs(a - b) < 1e-6}
            worst, bad = max(worst, gap), bad + bool(off or missing or gap > 1e-6)
            print(f"{cell:16} {model:13} n={len(errors)} largest difference {gap:.1e} rmse {checks['rmse'][0]:.3f} holdout {checks['holdout'][0]:.3f}",
                  "MISMATCH" if off or missing or gap > 1e-6 else "ok", off or "", len(missing) or "")  # fmt: skip
        bad += ensembles(target, h, held)
        raw = {k: m["dm_p"] for k, m in held["models"].items() if m["dm_p"] is not None and m["holm_p"] is not None}
        if raw:
            adjusted = multipletests(list(raw.values()), method="holm")[1]
            if max(abs(a - held["models"][k]["holm_p"]) for a, k in zip(adjusted, raw, strict=True)) > 1e-9:
                bad += 1
                print(f"{cell:16} MISMATCH in the adjusted p-values")
    print(f"largest difference in any forecast: {worst:.1e}; mismatches: {bad}")
    return int(bad > 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
