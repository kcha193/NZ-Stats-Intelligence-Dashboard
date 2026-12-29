"""Do two implementations agree? Forecasts, errors, tests, ranges and scores, against what the package stored.

    PYTHONPATH=../../backend/src ../econometrics/.venv/bin/python -W ignore reproduce.py PATH/TO/COPY/nzstats.db DUMP.json
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import integrate, optimize, stats
from statsmodels.stats.multitest import multipletests

from second import LAG, Origin, change_of, dm, origin, read

SINGLE = ("components", "bridge_petrol", "bridge_prices", "bayes_prices", "bayes_ar", "dlm_level")
Z = {p: stats.norm.ppf(p) for p in (0.025, 0.1, 0.25, 0.75, 0.9, 0.975)}


def quarter(text: str) -> pd.Period:
    return pd.Period(text, "M").asfreq("Q-DEC")


def forecasts(path: str, dump: dict) -> int:
    index, prices = read(path)
    result = change_of(index)
    theirs = {(q, h, m): v for q, h, m, v, _ in dump["forecasts"]}
    spreads = {(q, h, m): (a, b, c) for q, h, m, a, b, c in dump["posteriors"]}
    worst, count, bad = defaultdict(float), defaultdict(int), 0
    for text in sorted({q for q, *_ in theirs}):
        q = quarter(text)
        for h in ("h0", "h1", "h2", "h3"):
            o = Origin(index, prices, q, h)
            mine = {}
            for m in SINGLE:
                try:
                    if m in ("bayes_prices", "bayes_ar", "dlm_level"):
                        t = o.level() if m == "dlm_level" else o.bayes(m)
                        mine[m] = t[0]
                        gap = max(abs(a - b) for a, b in zip(t, spreads[text, h, m], strict=True))
                        worst["predictive " + m] = max(worst["predictive " + m], gap)
                    else:
                        mine[m] = getattr(o, m)()
                except ValueError:
                    pass
            for name, members in {"comb_prices": ("components", "bridge_prices", "bayes_prices")}.items():
                if all(m in mine for m in members):
                    mine[name] = np.mean([mine[m] for m in members])
            for m in (*SINGLE, "comb_prices"):
                if (m in mine) != ((text, h, m) in theirs):
                    bad += 1
                    print("only one of the two has", text, h, m)
                elif m in mine:
                    worst[m], count[m] = max(worst[m], abs(mine[m] - theirs[text, h, m])), count[m] + 1
    for m, gap in worst.items():
        bad += gap > 1e-8
        print(f"{m:26} {count[m] or '':>4} largest difference {gap:.1e}", "" if gap <= 1e-8 else "MISMATCH")
    off = max(abs(a - result[quarter(q)]) for q, _, _, _, a in dump["forecasts"])
    print(f"results                         largest difference {off:.1e}")
    return bad + (off > 1e-9)


def comparisons(dump: dict) -> int:
    e = defaultdict(dict)
    for q, h, m, v, a in dump["forecasts"]:
        e[h, m][quarter(q)] = v - a
    bad = checked = 0
    for r in dump["payload"]["exploratory"]["rows"]:
        a, b = e[r["horizon"], r["model"]], e[r["horizon"], r["reference"]]
        both = sorted(a.keys() & b.keys())
        if r["sample"] == "calm":
            both = [q for q in both if not pd.Period("2020Q1") <= q <= pd.Period("2021Q4")]
        elif r["sample"] != "all":
            both = [q for q in both if q >= pd.Period("2022Q1")]
        x, y = (np.array([s[q] for q in both]) for s in (a, b))
        own = (len(both), np.sqrt(np.mean(x**2)), np.mean(np.abs(x)), np.mean(x), np.sqrt(np.sum(x**2) / np.sum(y**2)), int(np.sum(np.abs(x) < np.abs(y))))
        want = tuple(r[k] for k in ("n", "rmse", "mae", "bias", "rmse_ratio", "wins"))
        checked, bad = checked + 1, bad + (not np.allclose(own, want, atol=1e-9))
    primary = dump["payload"]["exploratory"]["primary"]
    raw = []
    for r in primary:
        a, b = e[r["horizon"], r["model"]], e[r["horizon"], r["reference"]]
        both = sorted(a.keys() & b.keys())
        raw.append(dm(np.array([a[q] for q in both]), np.array([b[q] for q in both]), 1))
    adjusted = multipletests(raw, method="holm")[1]
    off = max(abs(a - r["p_value"]) for a, r in zip(adjusted, primary, strict=True))
    print(f"{checked} rows of comparison, {bad} different; adjusted p-values differ by at most {off:.1e}")
    return bad + (off > 1e-8)


def half_widths(family: str, r: np.ndarray, levels: list[float]) -> dict[float, float]:
    size, n = np.sort(np.abs(r)), len(r)
    if family in ("gaussian", "robust"):
        s = math.sqrt(np.mean(r**2)) if family == "gaussian" else 1.4826 * np.median(size)
        return {lv: s * stats.norm.ppf((1 + lv) / 2) for lv in levels}
    if family == "student_t":
        found = optimize.minimize_scalar(lambda s: -stats.t.logpdf(r, 5, scale=math.exp(s)).sum(), bounds=(-10, 5), method="bounded", options={"xatol": 1e-11})
        return {lv: math.exp(found.x) * stats.t.ppf((1 + lv) / 2, 5) for lv in levels}
    if family == "conformal":
        return {lv: size[math.ceil(round((n + 1) * lv, 9)) - 1] for lv in levels}
    out = {}
    for lv in levels:  # adaptive
        now, plain = lv, np.abs(r)
        for i in range(40 if lv == 0.95 else 20, n):
            k = min(max(math.ceil(round((i + 1) * now, 9)), 1), i)
            now = min(max(now + 0.05 * (float(plain[i] > np.sort(plain[:i])[k - 1]) - (1 - lv)), 0), 1)
        out[lv] = size[min(max(math.ceil(round((n + 1) * now, 9)), 1), n) - 1]
    return out


def ranges(dump: dict) -> int:
    """Hits, widths and scores of every family for every model with a stored calibration."""
    own = defaultdict(dict)
    for q, h, m, v, a in dump["forecasts"]:
        own["cpi", h, m][quarter(q)] = (v, a)
    spread = {(h, m, quarter(q)): (a, b, c) for q, h, m, a, b, c in dump["posteriors"]}
    bad = cells = families = chosen = 0
    cells5b = dump["cells"]
    for key, held in dump["payload"]["calibration"].items():
        target, h, model = key.split("/")
        cell = cells5b.get(f"{target}/{h}")
        if cell and model in cell["errors"]:
            past = {quarter(q): (e + cell["actual"][q], cell["actual"][q]) for q, e in cell["errors"][model].items()}
        else:
            past = own[target, h, model]
        out = {q: q.end_time.normalize() + pd.Timedelta(days=LAG[target]) for q in past}
        cells += 1
        mine = {}
        for f in held["families"]:
            hits, widths, wis, n = defaultdict(int), defaultdict(list), [], 0
            for q in sorted(past):
                r = np.array([past[p][1] - past[p][0] for p in sorted(past) if out[p] <= origin(q, h, target)])
                if len(r) < 20:
                    continue
                n += 1
                value, actual = past[q]
                levels = [0.5, 0.8] + ([0.95] if len(r) >= 40 else [])
                if f["family"] == "posterior":
                    m, s, df = spread[h, model, q]
                    ends = {lv: stats.t.interval(lv, df, m, s) for lv in (0.5, 0.8, 0.95)}
                elif f["family"] == "empirical":
                    ends = {lv: tuple(value + np.quantile(r, [(1 - lv) / 2, (1 + lv) / 2])) for lv in levels}
                    value += np.median(r)
                else:
                    ends = {lv: (value - w, value + w) for lv, w in half_widths(f["family"], r, levels).items()}
                score = abs(actual - value) / 2
                for lv, (lo, hi) in ends.items():
                    hits[lv] += lo <= actual <= hi
                    widths[lv].append(hi - lo)
                    if lv < 0.9:
                        score += (1 - lv) / 2 * (hi - lo + 2 / (1 - lv) * (max(lo - actual, 0) + max(actual - hi, 0)))
                wis.append(score / 2.5)
            families += 1
            same = n == f["n"] and abs(np.mean(wis) - f["wis"]) < 1e-6
            ok = {}
            for lv in f["levels"]:
                w = widths[lv["level"]]
                low, high = stats.binom.interval(0.95, len(w), lv["level"])
                ok[lv["level"]] = len(w) >= 20 and low <= hits[lv["level"]] <= high
                same &= (len(w), hits[lv["level"]], ok[lv["level"]]) == (lv["n"], lv["hits"], lv["supported"]) and abs(np.mean(w) - lv["width"]) < 1e-6
            if not same:
                bad += 1
                print("MISMATCH", key, f["family"], n, dict(hits), f["levels"], np.mean(wis), f["wis"])
            if ok.get(0.5) and ok.get(0.8):
                mine[f["family"]] = np.mean(wis)
        pick = min(mine, key=lambda k: (round(mine[k], 9), k)) if mine else None
        chosen += pick == held["chosen"]
        bad += pick != held["chosen"]
    print(f"{cells} models, {families} ways of making a range, {chosen} choices the same; mismatches {bad}")
    return bad


def crps_check() -> int:
    """The closed form for Student's t against the integral that defines the score."""
    from nzstats.research.inflation.bayes import StudentT
    from nzstats.research.prospective.distribution import t_crps, t_quantile

    worst = 0.0
    for m, s, df in ((0.0, 1.0, 6.0), (0.9, 0.31, 26.0), (0.4, 0.5, 11.3)):
        for y in (-1.0, 0.4, 0.9, 2.5):
            low = integrate.quad(lambda x: stats.t.cdf(x, df, m, s) ** 2, -60, y, limit=400, points=[m])[0] if y > m else integrate.quad(lambda x: stats.t.cdf(x, df, m, s) ** 2, -60, y, limit=400)[0]
            high = integrate.quad(lambda x: stats.t.sf(x, df, m, s) ** 2, y, 60, limit=400, points=[m] if y < m else None)[0]
            worst = max(worst, abs(low + high - t_crps(y, StudentT(m, s, df))))
        worst = max(worst, *(abs(t_quantile(p, df) - stats.t.ppf(p, df)) for p in (0.1, 0.25, 0.9, 0.975)))
    print(f"score and quantiles of Student's t: largest difference {worst:.1e}")
    return int(worst > 1e-7)


def main(path: str, dumped: str) -> int:
    with open(dumped) as f:
        dump = json.load(f)
    with ProcessPoolExecutor(2) as pool:  # the two slow parts do not depend on each other
        slow = pool.submit(forecasts, path, dump), pool.submit(ranges, dump)
        bad = comparisons(dump) + crps_check() + sum(x.result() for x in slow)
    print("mismatches:", bad)
    return int(bad > 0)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
