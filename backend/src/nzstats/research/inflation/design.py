"""Phase 5C constants, copied from docs/superpowers/specs/2026-12-29-phase-5c-experimental-design.md, which was committed first.

The Phase 5B design (`research/econometrics/design.py`) stays as it is. Changing a number here needs a new `DESIGN_VERSION` and
an entry in that document."""

from __future__ import annotations

from dataclasses import dataclass

DESIGN_VERSION = "infl-design-1"

PREFIX = "spi.index.nsa."
SHARE_PREFIX = "spi.weight."
LAG = 19  # days from the end of a month to its prices: the longest in the stored calendar


@dataclass(frozen=True)
class Component:
    slug: str
    name: str
    weights: tuple[float | None, ...]  # share of the CPI basket at each base, percent
    printed: float  # the share Stats NZ prints beside the monthly index, November 2026
    monthly_from: str | None = None  # before this month the file repeats quarterly figures
    fuel: bool = False


# Weight bases and the first quarter that uses each (CPI workbook, table 8).
BASES = ("2014-06", "2017-09", "2020-06", "2024-12")
FIRST_USED = ("2014-09", "2017-12", "2020-09", "2025-03")

COMPONENTS = (
    Component("food", "Food", (18.84, 19.25, 18.72, 18.45), 18.45),
    Component("alcohol_tobacco", "Alcohol and tobacco", (6.96, 7.11, 7.49, 5.31), 5.31),
    Component("rents_stock", "Rents", (9.22, 9.20, 10.26, 11.21), 10.73),  # the monthly index leaves out a part of the class
    Component("electricity", "Electricity", (4.03, 3.62, 3.16, 2.66), 2.66, "2024-10"),
    Component("gas", "Gas", (0.41, 0.41, 0.34, 0.35), 0.35, "2021-04"),
    Component("petrol", "Petrol", (5.03, 4.06, 3.57, 3.50), 3.50, fuel=True),
    Component("diesel", "Diesel", (0.36, 0.25, 0.25, 0.44), 0.41, fuel=True),  # class of other vehicle fuels
    Component("domestic_air", "Domestic flights", (0.68, 0.56, 0.53, 0.51), 0.51),
    Component("international_air", "International flights", (1.45, 1.82, 0.60, 1.90), 1.90, "2020-10"),
    Component("accommodation", "Accommodation", (0.48, 1.71, 1.08, 2.68), 2.68, "2022-01"),
)  # fmt: skip
BY_SLUG = {c.slug: c for c in COMPONENTS}
ALWAYS_MONTHLY = ("food", "alcohol_tobacco", "rents_stock", "petrol", "diesel")
PRINTED_TOTAL = 46.5

TRAIN_FROM, FIRST_TARGET = "2011-09", "2016-12"
MIN_ROWS = 20
MIN_QUARTERS = 8  # complete quarters before a component is used
SEASON_YEARS = 5

# Priors (spec section 6). Shares are in percent of the basket, so a share-weighted change is in points of the CPI.
PRIOR_DF, PRIOR_SD = 6.0, 0.3
PRIOR_PRICE = (1.0, 0.5)
PRIOR_MEAN4 = (0.3, 0.3)
PRIOR_CONSTANT = (0.0, 0.5)
LEVEL_DISCOUNT, VARIANCE_DISCOUNT = 0.9, 0.95

HORIZONS = ("h0", "h1", "h2", "h3")
FROZEN = ("mean", "mean4", "ar", "last", "seasonal_last", "bridge_fuel")
SINGLE = ("bridge_petrol", "bridge_prices", "components", "ridge_prices", "bayes_prices", "bayes_ar", "dlm_level")  # fmt: skip
COMBINED = {
    "comb_prices": ("components", "bridge_prices", "bayes_prices"),
    "comb_bench": ("components", "mean4"),
}
MODELS = (*SINGLE, *COMBINED)
TITLES = {
    "bridge_petrol": "Bridge: petrol price",
    "bridge_prices": "Bridge: five price groups",
    "components": "Sum of components",
    "ridge_prices": "Ridge on prices",
    "bayes_prices": "Bayesian bridge on prices",
    "bayes_ar": "Bayesian autoregression",
    "dlm_level": "Local level model",
    "comb_prices": "Average of the three price models",
    "comb_bench": "Average of components and the last four quarters",
}
# The benchmark each origin is judged against, frozen from Phase 5B.
REFERENCE = {"h0": "ar", "h1": "mean4", "h2": "mean4", "h3": "mean4"}
PRIMARY = (
    ("H1", "components", "mean4", "h2"),
    ("H1", "components", "mean4", "h3"),
    ("H2", "bridge_petrol", "bridge_fuel", "h1"),
    ("H2", "bridge_petrol", "bridge_fuel", "h2"),
    ("H2", "bridge_petrol", "bridge_fuel", "h3"),
)
