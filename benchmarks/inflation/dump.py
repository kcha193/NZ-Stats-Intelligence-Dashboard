"""What the package forecasts for every past quarter, as JSON for `reproduce.py`. The only script here that runs the code under test.

    PYTHONPATH=../../backend/src ../econometrics/.venv/bin/python dump.py PATH/TO/COPY/nzstats.db OUT.json
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
from datetime import datetime

from nzstats.research.econometrics.data import load
from nzstats.research.inflation import backtest, prices

if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    state = conn.execute("SELECT created_at, payload FROM research_prospective_state ORDER BY id DESC LIMIT 1").fetchone()
    now = datetime.fromisoformat(state["created_at"])
    run = backtest.run(load(conn, now), prices.load(conn, now))
    body = {
        "forecasts": [[r.quarter, r.horizon, r.model, r.value, r.actual] for r in run.records],
        "posteriors": [[*k, t.mean, t.scale, t.df] for k, t in run.posteriors.items()],
        "payload": json.loads(state["payload"]),
        "cells": json.loads(conn.execute("SELECT payload FROM research_econ_run ORDER BY id DESC LIMIT 1").fetchone()[0])["cells"],
    }
    with open(sys.argv[2], "w") as out:
        json.dump(body, out)
    print(len(body["forecasts"]), "forecasts")
