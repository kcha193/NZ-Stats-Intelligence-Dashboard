"""The experimental design as constants (Phase 5B). Each number is copied from
`docs/superpowers/specs/2026-12-28-phase-5b-experimental-design.md`, which was committed before any model existed.
Changing one needs a new `DESIGN_VERSION` and an entry in that file."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from functools import lru_cache
from typing import Literal

from nzstats.stats.periods import add_months

DESIGN_VERSION = "econ-design-1"

Target = Literal["gdp", "cpi", "unemployment"]
Horizon = Literal["h0", "h1", "h2", "h3", "h4"]

GDP, GDP_LEVEL = "gdp.production.cv.sa.pct_qoq", "gdp.production.cv.sa"
CPI, FOOD, PETROL, NON_TRADABLES = (f"cpi.index.nsa.{g}" for g in ("all_groups", "food", "petrol", "non_tradables"))  # fmt: skip
EMPLOYED, UNEMPLOYMENT = "hlfs.level.employed.sa", "hlfs.rate.unemployment.sa"
WAGES, MIGRATION, CASH_RATE = "lci.all_wages.pct_yoy", "mig.ry.net", "ocr.quarterly_average"
CARDS, CORE, FUEL, CONSUMABLES, SERVICES = (f"ect.m.sa.{g}.value" for g in ("total", "core", "fuel", "consumables", "services"))  # fmt: skip
FACTOR_PANEL = tuple(f"ect.m.sa.{g}.value" for g in (
    "apparel", "consumables", "durables", "fuel", "hospitality", "motor_vehicles", "non_retail", "services"))  # fmt: skip
CARD_SERIES = (CARDS, CORE, *FACTOR_PANEL)
PRICE_SERIES = (CPI, FOOD, PETROL, NON_TRADABLES)

SLUGS: dict[str, tuple[str, ...]] = {
    "gross-domestic-product": (GDP, GDP_LEVEL),
    "consumers-price-index": PRICE_SERIES,
    "labour-market-statistics": (EMPLOYED, UNEMPLOYMENT, WAGES),
    "electronic-card-transactions": CARD_SERIES,
    "international-migration": (MIGRATION,),
}
# Days from the end of a period to its release: the longest in the stored calendar (Auckland dates, 2026 and 2027).
LAGS = {
    "gross-domestic-product": 79,
    "consumers-price-index": 27,
    "labour-market-statistics": 36,
    "electronic-card-transactions": 26,
    "international-migration": 53,
}
_LAG = {k: LAGS[slug] for slug, keys in SLUGS.items() for k in keys} | {CASH_RATE: 0}

TARGETS: dict[Target, str] = {"gdp": GDP, "cpi": CPI, "unemployment": UNEMPLOYMENT}
HORIZONS: dict[Target, tuple[Horizon, ...]] = {
    "gdp": ("h0", "h1", "h2", "h3", "h4"),
    "cpi": ("h0", "h1", "h2", "h3"),
    "unemployment": ("h0", "h1", "h2", "h3"),
}
TRAIN_FROM, FIRST_TARGET, HOLDOUT_FROM = "2003-09", "2011-03", "2022-03"
EXCEPTIONAL = ("2020-03", "2021-12")  # first and last quarter, both included
MISSING_CPI = "2010-12"  # GST rose on 1 October 2010; the change was announced in May 2010
ROLLING_ROWS = 40
OUTLIER_MADS, MAD_SCALE = 5.0, 1.4826
VALIDATION_ROWS = 12
L1_GRID = (
    0.01,
    1.0,
    12,
)  # smallest, largest, count; evenly spaced logarithms, on standardised data
RIDGE_GRID = (0.01, 100.0, 12)
ENET_MIXING = 0.5
MIDAS_LAGS = 6
MIN_ENSEMBLE_ERRORS = 8

MIN_DEVELOPMENT, MIN_HOLDOUT, MIN_PROSPECTIVE = 30, 8, 8
COMPLEX_ENSEMBLE_GAIN = 0.02
SIGNIFICANCE = 0.05
INTERVAL_LEVEL, MIN_INTERVAL_ERRORS, MIN_COVERAGE_TARGETS = 0.8, 20, 20
ROLLING_EVALUATION = 12


@lru_cache(maxsize=4096)
def period_end(period: str) -> date:
    year, month = int(period[:4]), int(period[5:])
    return date(year, month, calendar.monthrange(year, month)[1])


@lru_cache(maxsize=65536)
def available_on(key: str, period: str) -> date:
    """The day a figure counts as known in a backtest."""
    return period_end(period) + timedelta(days=_LAG[key])


def origin_day(target: Target, quarter: str, horizon: Horizon) -> date:
    """The day a forecast for `quarter` is made: always before the day its result counts as known."""
    if horizon == "h0":
        return period_end(add_months(quarter, -3)) + timedelta(days=1)
    if horizon == "h4":
        return available_on(TARGETS[target], quarter) - timedelta(days=1)
    return available_on(CARDS, add_months(quarter, int(horizon[1]) - 3))


def quarter_range(first: str, last: str) -> list[str]:
    out = []
    while first <= last:
        out.append(first)
        first = add_months(first, 3)
    return out


def is_exceptional(quarter: str) -> bool:
    return EXCEPTIONAL[0] <= quarter <= EXCEPTIONAL[1]
