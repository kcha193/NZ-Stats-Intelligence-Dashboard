"""ADF and KPSS for each target and main predictor, over the development years only. A description: no model choice used it.

    .venv/bin/python -W ignore stationarity.py PATH/TO/COPY/nzstats.db
"""

import sqlite3
import sys
import warnings

import numpy as np
import pandas as pd
from reproduce import KEYS, series
from statsmodels.tsa.stattools import adfuller, kpss

warnings.simplefilter("ignore")
conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
held = {k: series(conn, v) for k, v in KEYS.items()}
quarterly = {k: np.log(held[k].groupby(held[k].index.asfreq("Q-DEC")).mean()).diff() * 100 for k in ("total", "fuel")}
inflation = (100 * held["index"].pct_change()).drop(pd.Period("2010Q4", "Q"))
shown = {
    "GDP growth, quarterly": held["gdp"], "CPI change, quarterly": inflation, "CPI change, season removed": inflation - inflation.groupby(inflation.index.quarter).transform("mean"),
    "Unemployment rate": held["unemployment"], "Unemployment rate, change": held["unemployment"].diff(),
    "Card spending growth": quarterly["total"], "Fuel card spending growth": quarterly["fuel"],
}  # fmt: skip


def kp(p: float) -> str:
    """The library's table ends at 0.01 and 0.10."""
    return "≤0.01" if p <= 0.01 else "≥0.10" if p >= 0.1 else f"{p:.2f}"


print("| Series | Quarters | ADF p (null: unit root) | KPSS p (null: stationary) | Reading |\n|---|---|---|---|---|")
for name, s in shown.items():
    s = s.dropna()
    s = s[(s.index >= "2003Q3") & (s.index <= "2021Q4")]
    calm = s[(s.index < "2020Q1")]
    cells = []
    for sample in (s, calm):
        cells.append((adfuller(sample, autolag="BIC")[1], kpss(sample, nlags="auto")[1]))
    (a, k), (ac, kc) = cells
    says = "stationary" if ac < 0.05 and kc >= 0.05 else "not stationary" if ac >= 0.05 and kc < 0.05 else "the two disagree"
    print(f"| {name} | {len(s)} ({len(calm)}) | {a:.3f} ({ac:.3f}) | {kp(k)} ({kp(kc)}) | {says} |")
