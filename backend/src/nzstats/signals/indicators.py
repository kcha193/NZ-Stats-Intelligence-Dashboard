"""The official indicators a briefing follows, and how each one is transformed and compared (Phase 5A).

Each choice below is editorial or statistical and is stated once, here:

- `transform` turns the stored series into the figure people quote. A published percentage is never recalculated.
- `move` says what a movement is. For a growth rate the rate itself is the movement; for a level such as the unemployment
  rate, or for annual inflation, the movement is the change since the observation `compare` months before.
- `relevance` is 1 for the figure a release is known for, 2 for a figure that explains or qualifies it, 3 for a component.
- `ranked` is False where earlier movements are no guide: an unadjusted quarterly series has a seasonal pattern.
- `polarity` is 1 where a higher figure means stronger demand or activity, -1 where it means weaker, 0 where neither.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Domain = Literal["growth", "inflation", "labour", "consumption", "population"]
Transform = Literal["published", "change", "three_months"]


@dataclass(frozen=True)
class Indicator:
    key: str
    subject: str  # the word family a checker looks for in text about it
    domain: Domain
    slug: str  # the Stats NZ release series
    series: str
    title: str
    noun: str  # inside a sentence
    transform: Transform
    lag: int  # months, for `change`
    move: Literal["value", "change"]
    compare: int  # months back to the observation a reader compares with
    step: int  # months between observations
    unit: Literal["percent", "people"]
    decimals: int
    relevance: Literal[1, 2, 3]
    polarity: Literal[-1, 0, 1]
    note: str
    ranked: bool = True


_GDP, _CPI, _HLFS = "gross-domestic-product", "consumers-price-index", "labour-market-statistics"
_ECT, _MIG = "electronic-card-transactions", "international-migration"


def _growth(key: str, series: str, title: str, noun: str, transform: Transform, lag: int, relevance: Literal[1, 2, 3], note: str) -> Indicator:  # fmt: skip
    return Indicator(key, "gdp", "growth", _GDP, series, title, noun, transform, lag, "value", 3, 3, "percent", 1, relevance, 1, note)  # fmt: skip


def _prices(key: str, group: str, title: str, noun: str, relevance: Literal[1, 2, 3], note: str = "") -> Indicator:  # fmt: skip
    return Indicator(
        key, "cpi_inflation", "inflation", _CPI, f"cpi.index.nsa.{group}", title, noun, "change", 12, "change", 3, 3,
        "percent", 1, relevance, 0, note or "Change from the same quarter a year earlier, from the published index.",
    )  # fmt: skip


def _jobs(key: str, series: str, title: str, noun: str, relevance: Literal[1, 2, 3], polarity: Literal[-1, 0, 1], note: str) -> Indicator:  # fmt: skip
    return Indicator(key, key, "labour", _HLFS, series, title, noun, "published", 0, "change", 3, 3, "percent", 1, relevance, polarity, note)  # fmt: skip


INDICATORS: tuple[Indicator, ...] = (
    _growth("gdp_quarterly", "gdp.production.cv.sa.pct_qoq", "Quarterly GDP growth", "GDP", "published", 0, 1,
            "Production measure, real, seasonally adjusted, against the quarter before."),
    Indicator("gdp_annual_average", "gdp", "growth", _GDP, "gdp.production.cv.nsa.pct_annual_avg", "Annual average GDP growth",
              "annual average GDP growth", "published", 0, "change", 3, 3, "percent", 1, 2, 1,
              "The latest four quarters against the four before them, as Stats NZ publishes it."),
    _growth("gdp_per_person", "gdp.per_capita.production.cv.sa", "Quarterly growth in GDP per person", "GDP per person",
            "change", 3, 2, "Real, seasonally adjusted, calculated here from the published dollar figures."),
    _growth("gdp_expenditure", "gdp.expenditure.cv.sa.pct_qoq", "Quarterly GDP growth, expenditure measure",
            "the expenditure measure of GDP", "published", 0, 3,
            "A second official estimate of the same economy. The two differ from quarter to quarter."),
    _prices("cpi_annual", "all_groups", "Annual CPI inflation", "annual CPI inflation", 1),
    _prices("cpi_non_tradables", "non_tradables", "Annual non-tradables inflation", "annual non-tradables inflation", 2,
            "Goods and services that do not face foreign competition. Not a measure of core inflation."),
    _prices("cpi_tradables", "tradables", "Annual tradables inflation", "annual tradables inflation", 2,
            "Goods and services that face foreign competition."),
    Indicator("cpi_median", "cpi_inflation", "inflation", _CPI, "cpi.underlying.median", "Weighted median price change, quarterly",
              "the weighted median price change", "published", 0, "change", 3, 3, "percent", 1, 2, 0,
              "An underlying measure Stats NZ publishes. It limits the effect of extreme price changes.", ranked=False),
    _prices("cpi_food", "food", "Annual food price inflation", "annual food price inflation", 3),
    _prices("cpi_electricity", "electricity", "Annual electricity price inflation", "annual electricity price inflation", 3),
    _prices("cpi_petrol", "petrol", "Annual petrol price inflation", "annual petrol price inflation", 3),
    _prices("cpi_rents", "actual_rentals", "Annual rent inflation", "annual rent inflation", 3),
    _prices("cpi_new_housing", "purchase_of_housing", "Annual inflation in the purchase of housing",
            "annual inflation in the purchase of housing", 3,
            "Mainly the cost of building a new home, without land. It is not a house price index."),
    _prices("cpi_rates", "local_authority_rates", "Annual inflation in local authority rates",
            "annual inflation in local authority rates", 3),
    _jobs("unemployment", "hlfs.rate.unemployment.sa", "Unemployment rate", "the unemployment rate", 1, -1,
          "Share of the labour force, seasonally adjusted, from a sample survey."),
    _jobs("underutilisation", "hlfs.rate.underutilisation.sa", "Underutilisation rate", "the underutilisation rate", 2, -1,
          "Also counts people who want more hours and people available but not looking."),
    _jobs("participation", "hlfs.rate.participation.sa", "Labour force participation rate", "the participation rate", 2, 1,
          "Share of people aged 15 and over who work or look for work."),
    Indicator("employment", "employment", "labour", _HLFS, "hlfs.level.employed.sa", "Quarterly growth in people employed",
              "the number of people employed", "change", 3, "value", 3, 3, "percent", 1, 2, 1,
              "Seasonally adjusted, calculated here from the published thousands."),
    Indicator("wages", "wages", "labour", _HLFS, "lci.all_wages.pct_yoy", "Annual wage inflation (Labour Cost Index)",
              "annual wage inflation", "published", 0, "change", 3, 3, "percent", 1, 2, 0,
              "All salary and wage rates for the same work of the same quality."),
    Indicator("cards_three_months", "spending", "consumption", _ECT, "ect.m.sa.core.value",
              "Core retail card spending, three months on three months", "core retail card spending", "three_months", 3,
              "value", 1, 1, "percent", 1, 1, 1,
              "Seasonally adjusted dollars, not adjusted for prices. Core retail leaves out fuel and vehicles."),
    Indicator("cards_monthly", "spending", "consumption", _ECT, "ect.m.sa.core.value", "Core retail card spending, monthly",
              "core retail card spending", "change", 1, "value", 1, 1, "percent", 1, 2, 1,
              "Seasonally adjusted dollars, not adjusted for prices. One month is noisy."),
    Indicator("net_migration", "migration", "population", _MIG, "mig.ry.net", "Net migration, year ended", "net migration",
              "published", 0, "change", 12, 1, "people", 0, 1, 1,
              "Provisional: recent months are estimates and are revised for well over a year."),
)  # fmt: skip
BY_KEY = {i.key: i for i in INDICATORS}
FOLLOWED_SLUGS = tuple(dict.fromkeys(i.slug for i in INDICATORS))
