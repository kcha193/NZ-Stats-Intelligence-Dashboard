"""The measures forecasts are compared on. Two figures share a measure only when the statistic is the same."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from nzstats.research.bank_outlook import MEASURE_VIEWS
from nzstats.research.rbnz_tracks import GDP_AVERAGE_MEASURE, GDP_AVERAGE_SA
from nzstats.research.xlsx_anchor import MEASURES as OFFICIAL
from nzstats.research.xlsx_anchor import Measure as OfficialMeasure

OCR = "ocr:quarterly_average"


@dataclass(frozen=True)
class MeasureSpec:
    key: str
    indicator: str
    title: str
    definition: str
    decimals: int
    source: str
    lag_days: int  # this many days after the quarter ends its official figure is out, with slack
    official: OfficialMeasure | None  # None: the cash rate, which has its own store


_LAG = {"gdp": 85, "cpi_inflation": 28, "unemployment": 42, "ocr": 0}


def _specs() -> dict[str, MeasureSpec]:
    out = {
        m.key: MeasureSpec(m.key, m.indicator, m.title, m.definition, m.decimals,
                           "Reserve Bank of New Zealand" if m.key == OCR else "Stats NZ", _LAG[m.indicator],
                           OFFICIAL.get(m.key))
        for m in MEASURE_VIEWS
    }  # fmt: skip
    out[GDP_AVERAGE_SA] = MeasureSpec(
        GDP_AVERAGE_SA, "gdp", "Annual average GDP growth, seasonally adjusted basis",
        "The latest four quarters of real, seasonally adjusted production GDP against the four before them. Stats NZ's"
        " own annual average uses unadjusted figures and can differ by 0.1 point.",
        1, "Computed from Stats NZ seasonally adjusted levels", _LAG["gdp"], GDP_AVERAGE_MEASURE,
    )  # fmt: skip
    return out


SPECS: Mapping[str, MeasureSpec] = _specs()


def quarter_index(quarter: str) -> int:
    """Quarters since year 0, so that differences are horizons."""
    return int(quarter[:4]) * 4 + int(quarter[5:]) // 3 - 1


def quarter_at(index: int) -> str:
    return f"{index // 4:04d}-{(index % 4 + 1) * 3:02d}"
