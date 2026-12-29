"""Explicit supported series of the monthly Selected price indexes release (Phase 5C).

The release is a selection of what households buy, not the CPI: its parts cover about 47% of the CPI basket. Metadata is pinned
exactly as in the November 2026 file (docs/data-sources/selected-price-indexes.md).
"""

from __future__ import annotations

from dataclasses import dataclass

from nzstats.domain import Adjustment, Frequency, SeriesDef

SLUG = "selected-price-indexes"
CSV_FILE, WORKBOOK_FILE = "spi_csv", "spi_workbook"
SUBJECT = "Consumers Price Index - CPI"
BASE_MONTH, BASE_TEXT = "2017-06", "June 2017 month (=1000)"
RENT_BASE_MONTH, RENT_BASE_TEXT = {"S": "2006-12", "F": "2006-11"}, {"S": "December 2006 month (=1000)", "F": "November 2006 month (=1000)"}  # fmt: skip
CATEGORY = "prices:selected"

_FOOD, _CPI = "Food Price Index", "CPI"
_L1, _L2, _L3 = "Level 1 Groups for New Zealand Monthly", "Level 2 Subgroups for New Zealand", "Level 3 Classes for New Zealand"  # fmt: skip
_ITEMS = "Level 6 Items for New Zealand"
# (reference after "CPIM.", key slug, official name, official group)
_PLAIN = (
    ("SE901", "food", "Food", f"{_FOOD} {_L1}"),
    ("SE9011", "fruit_vegetables", "Fruit and vegetables", f"{_FOOD} {_L2}"),
    ("SE9012", "meat_poultry_fish", "Meat, poultry and fish", f"{_FOOD} {_L2}"),
    ("SE9013", "grocery_food", "Grocery food", f"{_FOOD} {_L2}"),
    ("SE9014", "non_alcoholic_beverages", "Non-alcoholic beverages", f"{_FOOD} {_L2}"),
    ("SE9015", "restaurant_meals", "Restaurant meals and ready-to-eat food", f"{_FOOD} {_L2}"),
    ("SE902", "alcohol_tobacco", "Alcoholic beverages and tobacco", f"{_CPI} {_L1}"),
    ("SE9021", "alcohol", "Alcoholic beverages", f"{_CPI} {_L2}"),
    ("SE9022", "tobacco", "Cigarettes and tobacco", f"{_CPI} {_L2}"),
    ("SE904501", "electricity", "Electricity", f"{_CPI} {_L3}"),
    ("SE904502", "gas", "Gas", f"{_CPI} {_L3}"),
    ("SE9072020000", "petrol", "Petrol", f"{_CPI} {_ITEMS}"),
    ("SE9072030001", "diesel", "Diesel", f"{_CPI} {_ITEMS}"),
    ("SE907303", "domestic_air", "Domestic air transport", f"{_CPI} {_L3}"),
    ("SE907304", "international_air", "International air transport", f"{_CPI} {_L3}"),
    ("SE9096", "accommodation", "Accommodation services", f"{_CPI} {_L2}"),
    ("SE909601", "domestic_accommodation", "Domestic accommodation services", f"{_CPI} {_L3}"),
    ("SE909602", "overseas_accommodation", "Overseas accommodation prepaid in New Zealand", f"{_CPI} {_L3}"),
)  # fmt: skip
# Only repeated or absent figures before these months: one quarterly figure stands for all three months in many quarters.
# Month 1 then already holds the whole quarter, so a model must not read it as a month (see `research/inflation`).
MONTHLY_FROM = {
    "electricity": "2024-10",
    "gas": "2021-04",
    "international_air": "2020-10",
    "accommodation": "2022-01",
    "domestic_accommodation": "2021-04",
    "overseas_accommodation": "2022-01",
}
_NOTE = (
    " Before {month} the file repeats one quarterly figure for all three months in many quarters."
)
FOOD, FOOD_MONTH, FOOD_YEAR = "spi.index.nsa.food", "CPIM.SE901PC", "CPIM.SE901AC"
WEIGHT_PREFIX = "spi.weight."


@dataclass(frozen=True)
class Pinned:
    reference: str
    definition: SeriesDef
    group: str
    titles: tuple[str, str, str]
    base: tuple[str, float]  # the month and value the index is expressed on


def _index(key: str, name: str, text: str, base: str) -> SeriesDef:
    return SeriesDef(
        key=key, name=name, unit="index", frequency=Frequency.MONTHLY,
        adjustment=Adjustment.SEASONALLY_ADJUSTED if ".sa." in key else Adjustment.NONE,
        definition=f"Stats NZ Selected price indexes: {text}, New Zealand, monthly index, base {base}. A part of the CPI basket, not the CPI.",
        definition_id=key, category=CATEGORY,
    )  # fmt: skip


def _plain(ref: str, slug: str, name: str, group: str) -> Pinned:
    text = f"{name.lower()}, not seasonally adjusted"
    d = _index(f"spi.index.nsa.{slug}", f"{name}, monthly price index", text, BASE_TEXT)
    if month := MONTHLY_FROM.get(slug):
        d = SeriesDef(**{**d.__dict__, "definition": d.definition + _NOTE.format(month=month)})
    return Pinned(f"CPIM.{ref}", d, group, (name, "NA", "NA"), (BASE_MONTH, 1000.0))


def _rent(kind: str, slug: str, what: str) -> Pinned:
    d = _index(f"spi.index.nsa.{slug}", f"Rents, {what}, monthly price index", f"actual rentals for housing, {what}", RENT_BASE_TEXT[kind])  # fmt: skip
    title = ("National", "Actual rentals for housing", "Stock" if kind == "S" else "Flow")
    return Pinned(f"CPIM.SE9041{kind}", d, "CPI Monthly Rents (National)", title, (RENT_BASE_MONTH[kind], 1000.0))  # fmt: skip


PINNED = (
    *(_plain(*row) for row in _PLAIN),
    _rent("S", "rents_stock", "all rental homes"),
    _rent("F", "rents_flow", "newly let homes"),
)
BY_REFERENCE = {p.reference: p for p in PINNED}
BY_KEY = {p.definition.key: p for p in PINNED}
KEYS = tuple(BY_KEY)

# The parts whose share of the CPI basket the workbook prints: (reference in the workbook, key slug).
SHARES = {
    "SE901": "food", "SE902": "alcohol_tobacco", "SE9041S": "rents_stock", "SE904501": "electricity", "SE904502": "gas",
    "SE9072020000": "petrol", "SE9072030001": "diesel", "SE907303": "domestic_air", "SE907304": "international_air", "SE9096": "accommodation",
}  # fmt: skip


def share_definition(slug: str) -> SeriesDef:
    what = "All selected price indexes" if slug == "total" else BY_KEY[f"spi.index.nsa.{slug}"].definition.name.removesuffix(", monthly price index")  # fmt: skip
    key = WEIGHT_PREFIX + slug
    return SeriesDef(
        key=key, name=f"{what}, share of the CPI basket", unit="percent", frequency=Frequency.MONTHLY, adjustment=Adjustment.NONE,
        definition="Share of the quarterly CPI expenditure weights that Stats NZ prints beside the index in this release (workbook, table 1.02).",
        definition_id=key, category=CATEGORY,
    )  # fmt: skip
