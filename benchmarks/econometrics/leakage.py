"""Does a forecast change when the future does? A test on the stored figures themselves, below every line of the package.

For each origin tried, a copy of the database is made in memory and every figure that this script's own calendar says was not out yet
is replaced by nonsense. The package then reads that copy. All forecasts must equal the stored ones to the last digit. As a control,
one figure that was out is changed: a check that never fails proves nothing.

    PYTHONPATH=../../backend/src .venv/bin/python leakage.py PATH/TO/COPY/nzstats.db
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
from datetime import date, datetime, timedelta

import pandas as pd
from nzstats.research.econometrics import backtest
from nzstats.research.econometrics.data import load
from reproduce import origin

LAG = {"gdp.": 79, "cpi.": 27, "hlfs": 36, "lci.": 36, "ect.": 26, "mig.": 53}
TRIED = {"gdp": ("2012-06", "2020-06", "2022-03", "2026-09"), "cpi": ("2013-03", "2020-09", "2023-06", "2026-06"), "unemployment": ("2014-12", "2021-03", "2026-09")}


def end(period: str) -> date:
    return pd.Period(period, "M").end_time.date()


def tampered(path: str, day: date, *, control: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    sqlite3.connect(f"file:{path}?mode=ro", uri=True).backup(conn)
    conn.row_factory = sqlite3.Row
    for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        conn.execute(f'DROP TRIGGER "{trigger}"')
    spoiled = 0
    for vintage, key in conn.execute("SELECT v.id, s.key FROM vintage v JOIN series s ON s.id = v.series_id").fetchall():
        lag = LAG.get(key[:4])
        if lag is None:
            continue
        for i, (period,) in enumerate(conn.execute("SELECT period FROM observation WHERE vintage_id = ?", (vintage,)).fetchall()):
            if end(period) + timedelta(days=lag) > day:
                conn.execute("UPDATE observation SET value = ? WHERE vintage_id = ? AND period = ?", (1000.0 + 37 * (i % 11), vintage, period))
                spoiled += 1
        if control and key == control:
            conn.execute("UPDATE observation SET value = value * 1.05 WHERE vintage_id = ? AND period = (SELECT max(period) FROM observation"
                         " WHERE vintage_id = ? AND period <= ?)", (vintage, vintage, (day - timedelta(days=lag + 31)).isoformat()[:7]))  # fmt: skip
    conn.execute("UPDATE ocr_quarter SET average = 99 WHERE quarter >= ?", (day.isoformat()[:7],))
    assert spoiled
    return conn


def main(path: str) -> int:
    logging.disable(logging.WARNING)
    run = sqlite3.connect(f"file:{path}?mode=ro", uri=True).execute("SELECT created_at, payload FROM research_econ_run ORDER BY id DESC LIMIT 1").fetchone()
    now, cells = datetime.fromisoformat(run[0]), json.loads(run[1])["cells"]
    bad = compared = moved = controls = 0
    for target, quarters in TRIED.items():
        key = {"gdp": "ect.m.sa.total.value", "cpi": "ect.m.sa.fuel.value", "unemployment": "hlfs.rate.unemployment.sa"}[target]
        for quarter in quarters:
            for h in ("h0", "h2"):
                day = origin(pd.Period(quarter, "M").asfreq("Q-DEC"), h, target).date()
                stored = cells[f"{target}/{h}"]
                models = [m for m in stored["errors"] if not m.startswith("ens_")]
                got = backtest.forecasts_at(load(tampered(path, day), now).known(day), target, quarter, models)
                want = {m: stored["errors"][m][quarter] + stored["actual"][quarter] for m in models}
                off = {m for m in models if abs(got.get(m, 1e9) - want[m]) > 1e-9}
                compared, bad = compared + len(models), bad + len(off)
                other = backtest.forecasts_at(load(tampered(path, day, control=key), now).known(day), target, quarter, models)
                controls, moved = controls + 1, moved + any(abs(other[m] - want[m]) > 1e-6 for m in other)
                print(f"{target:13} {quarter} {h} origin {day}: {len(models) - len(off)} of {len(models)} unchanged", sorted(off) or "")
    print(f"{compared - bad} of {compared} forecasts unchanged by a spoiled future; control noticed in {moved} of {controls}")
    return int(bad > 0 or moved < controls)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
