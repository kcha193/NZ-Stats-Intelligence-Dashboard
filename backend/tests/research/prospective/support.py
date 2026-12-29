"""SYNTHETIC figures stored as releases, and one evaluation shared by the tests. No figure here is real."""

from __future__ import annotations

import sqlite3
from functools import cache

from nzstats.config import load_settings
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.builder import EconometricsBuilder
from nzstats.research.inflation import backtest
from nzstats.research.prospective.builder import ForecastBuilder
from tests.research.econometrics.support import NOW, economy, seed
from tests.research.econometrics.test_nowcast import CUTS, once
from tests.research.inflation.support import cpi, monthly, seed_prices, visible, world

STUDY = {"growth": None, "inflation": None, "factor": []}


@cache
def exploratory() -> backtest.Run:
    return backtest.run(*world())


def points() -> dict[str, dict[str, float]]:
    out = economy()
    out[econ.CPI] = cpi(monthly(), {})
    return out


def store_figures(conn: sqlite3.Connection, *, prices: bool = True, last: str = "2026-11") -> None:
    seed(conn, points(), cuts=CUTS)
    if prices:
        seed_prices(conn, visible(monthly()), last=last)


def nowcasts(tmp_path, now=NOW) -> EconometricsBuilder:
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path)})
    return EconometricsBuilder(settings, evaluation=lambda d, p: once(), study=lambda d: STUDY, now_fn=lambda: now)  # fmt: skip


def forecasts(now=NOW, run=None) -> ForecastBuilder:
    return ForecastBuilder(exploratory=run or (lambda d, p: exploratory()), now_fn=lambda: now)
