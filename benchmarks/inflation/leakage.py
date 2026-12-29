"""Can the future, or one damaged input, reach a forecast or a range it should not? Tested on the stored figures, below the package.

1. For each origin, every figure that this script's own calendar says was not out yet is replaced by nonsense in a copy in memory. The
   forecast and every range made at that origin must not change. As a control, one figure that was out is changed.
2. One price series at a time is removed or damaged. Only the models that read it may change.

    PYTHONPATH=../../backend/src ../econometrics/.venv/bin/python -W ignore leakage.py PATH/TO/COPY/nzstats.db
"""

from __future__ import annotations

import logging
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta

import pandas as pd
from nzstats.research.econometrics.data import load
from nzstats.research.inflation import backtest, prices
from nzstats.research.inflation.models import forecasts
from nzstats.research.prospective.calibration import distributions, known_at
from nzstats.research.prospective.live import price_history

from second import origin

LAG = {"gdp.": 79, "cpi.": 27, "hlfs": 36, "lci.": 36, "ect.": 26, "mig.": 53, "spi.": 19}
TRIED = ("2017-06", "2020-06", "2021-09", "2023-03", "2024-12", "2025-03", "2026-09")
READS = {  # the design: which models read each monthly price
    **{s: {"bridge_prices", "ridge_prices", "bayes_prices", "components", "comb_prices", "comb_bench"} for s in ("food", "alcohol_tobacco", "rents_stock", "diesel")},
    "petrol": {"bridge_petrol", "bridge_prices", "ridge_prices", "bayes_prices", "components", "comb_prices", "comb_bench"},
    **{s: {"components", "comb_prices", "comb_bench"} for s in ("electricity", "gas", "domestic_air", "international_air", "accommodation")},
}  # fmt: skip


def end(period: str) -> date:
    return pd.Period(period, "M").end_time.date()


def copy(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    sqlite3.connect(f"file:{path}?mode=ro", uri=True).backup(conn)
    conn.row_factory = sqlite3.Row
    for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        conn.execute(f'DROP TRIGGER "{trigger}"')
    return conn


def spoil(conn: sqlite3.Connection, day: date) -> int:
    n = 0
    for vintage, key in conn.execute("SELECT v.id, s.key FROM vintage v JOIN series s ON s.id = v.series_id").fetchall():
        if key.startswith("spi.weight") or key[:4] not in LAG:
            continue
        rows = [p for (p,) in conn.execute("SELECT period FROM observation WHERE vintage_id = ?", (vintage,)) if end(p) + timedelta(days=LAG[key[:4]]) > day]
        conn.executemany("UPDATE observation SET value = ? WHERE vintage_id = ? AND period = ?", [(1000.0 + 37 * (i % 11), vintage, p) for i, p in enumerate(rows)])
        n += len(rows)
    return n


def edges(history: dict, quarter: str, h: str, day: date, only: set[str]) -> dict[str, dict]:
    """Every quantile of every family the forecast of `quarter` would have had."""
    out = {}
    for (_, horizon, model), past in history.items():
        now = next((p for p in past if p.quarter == quarter), None)
        if horizon == h and model in only and now:
            for family, d in distributions(now.value, [p.residual for p in known_at(past, day)], now.posterior).items():
                out[f"{model}/{family}"] = d.quantiles
    return out


def future(job: tuple[str, str, str, str]) -> tuple[str, int, int, int, int, bool]:
    path, now, quarter, h = job
    logging.disable(logging.CRITICAL)
    moment, day = datetime.fromisoformat(now), origin(pd.Period(quarter, "M").asfreq("Q-DEC"), h, "cpi").date()
    out = {}
    for name in ("clean", "spoiled", "control"):
        conn = copy(path)
        if name != "clean" and not spoil(conn, day):
            raise SystemExit("nothing was spoiled")
        if name == "control":  # the newest petrol price that was out
            conn.execute("UPDATE observation SET value = value * 1.05 WHERE period = ? AND vintage_id IN (SELECT v.id FROM vintage v JOIN series s ON"
                         " s.id = v.series_id WHERE s.key = 'spi.index.nsa.petrol')", ((pd.Period(day - timedelta(days=19), "M") - 1).strftime("%Y-%m"),))  # fmt: skip
        data, held = load(conn, moment), prices.load(conn, moment)
        made = {m: f.value for m, f in forecasts(data.known(day), held.known(day), quarter).items()}
        first = max("2016-12", str(int(quarter[:4]) - 9) + quarter[4:])
        run = backtest.run(data, held, first=first, last=quarter)
        out[name] = made, edges(price_history(run), quarter, h, day, set(made))
    (clean, ranges), (spoiled, late), (control, _) = out["clean"], out["spoiled"], out["control"]
    same = sum(abs(clean[m] - spoiled.get(m, 1e9)) < 1e-9 for m in clean)
    held_ranges = sum(k in late and all(abs(v - late[k].get(q, 1e9)) < 1e-9 for q, v in e.items()) for k, e in ranges.items())
    return f"{quarter} {h} origin {day}", same, len(clean), held_ranges, len(ranges), any(abs(control[m] - clean[m]) > 1e-6 for m in clean)


def damage(path: str, now: str) -> int:
    """The forecasts of the open quarter with one series gone, or ending in a figure ten times too high."""
    logging.disable(logging.CRITICAL)
    moment, bad = datetime.fromisoformat(now), 0

    def made(conn: sqlite3.Connection) -> dict[str, float]:
        data, held = load(conn, moment), prices.load(conn, moment)
        return {m: f.value for m, f in forecasts(data.known(moment.date()), held.held(), "2026-12", weights_ok=not held.weights_changed).items()}

    clean = made(copy(path))
    for slug, readers in READS.items():
        for kind, change in (("gone", "DELETE FROM observation"), ("last figure x10", "UPDATE observation SET value = value * 10")):
            conn = copy(path)
            where = " WHERE vintage_id IN (SELECT v.id FROM vintage v JOIN series s ON s.id = v.series_id WHERE s.key = ?)"
            conn.execute(change + where + (" AND period = '2026-11'" if kind != "gone" else ""), (f"spi.index.nsa.{slug}",))
            other = made(conn)
            moved = {m for m in clean if m not in other or abs(other[m] - clean[m]) > 1e-9}
            bad += bool(moved - readers)
            print(f"  {slug:17} {kind:16} touched {len(moved)} of {len(clean)}: {', '.join(sorted(moved)) or 'none'}", "WRONG " + str(moved - readers) if moved - readers else "")
    return bad


def main(path: str) -> int:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    now = conn.execute("SELECT created_at FROM research_prospective_state ORDER BY id DESC LIMIT 1").fetchone()[0]
    jobs = [(path, now, q, h) for q in TRIED for h in ("h0", "h2")]
    with ProcessPoolExecutor(5) as pool:
        results = list(pool.map(future, jobs))
    for name, same, n, held, ranges, noticed in results:
        print(f"{name}: {same} of {n} forecasts and {held} of {ranges} ranges unchanged; control", "noticed" if noticed else "NOT NOTICED")
    bad = sum(s != n or h != r or not c for _, s, n, h, r, c in results)
    print(f"{sum(r[1] for r in results)} of {sum(r[2] for r in results)} forecasts, {sum(r[3] for r in results)} of {sum(r[4] for r in results)} ranges unchanged by a spoiled future")
    print("one damaged price series at a time, the December 2026 quarter:")
    return int(bad + damage(path, now) > 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
