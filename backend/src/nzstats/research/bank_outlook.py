"""Official results beside the current forecasts of exactly the same measure, and what each institution covers (4AU).

Read-only and derived on each request. A forecast joins a measure only when its indicator, statistical basis,
adjustment, unit (always percent) and quarterly horizon are those of the official series drawn with it, so an end-of-quarter cash rate never
sits on the quarterly-average axis. Banks' figures are the ones the consensus uses; a figure held back there is held
back here too, and the coverage says why. Reference institutions are paths of their own and never count as a bank.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from nzstats.clock import to_utc_iso
from nzstats.ocr.store import current_ocr
from nzstats.research.bank_analytics import _prepare
from nzstats.research.bank_forecast import NormalizedForecast, derive_adjustment
from nzstats.research.bank_models import (
    OutlookCoverageOut,
    OutlookMeasureOut,
    OutlookOut,
    OutlookPathOut,
    OutlookPointOut,
)
from nzstats.research.bank_view import BankView
from nzstats.research.compare import basis_of, horizon_of
from nzstats.research.rbnz_mps import OCR_LABEL
from nzstats.research.registry import Institution
from nzstats.research.table_view import REFERENCE_KINDS
from nzstats.research.xlsx_anchor import MEASURES, official_history

ACTUAL_QUARTERS = 12
INDICATORS = ("gdp", "cpi_inflation", "unemployment", "ocr")
_NOT_PERMITTED = "This source's terms do not permit holding its reports, so nothing is collected."
_NO_FIGURES = "No current document from this institution states a figure that could be verified."


@dataclass(frozen=True)
class _Measure:
    key: str
    indicator: str
    basis: str
    title: str
    definition: str
    label: str
    decimals: int = 1


MEASURE_VIEWS = (
    _Measure("cpi_inflation:annual", "cpi_inflation", "annual_change", "Annual CPI inflation",
             "Change in the consumers price index from the same quarter a year earlier.",
             MEASURES["cpi_inflation:annual"].label),
    _Measure("ocr:quarterly_average", "ocr", "level_average", "Official Cash Rate, quarterly average",
             "Average of the rate in force on each business day of the quarter. Not the rate at the end of the quarter.",
             OCR_LABEL, 2),
    _Measure("gdp:quarterly", "gdp", "real_quarterly_change", "Quarterly GDP growth",
             "Change in real, seasonally adjusted production GDP from the previous quarter.",
             MEASURES["gdp:quarterly"].label),
    _Measure("gdp:annual", "gdp", "real_annual_change", "GDP growth on a year earlier",
             "Change in real, seasonally adjusted production GDP from the same quarter a year earlier.",
             MEASURES["gdp:annual"].label),
    _Measure("gdp:annual_average", "gdp", "real_annual_average_change", "Annual average GDP growth",
             "The latest four quarters of real production GDP against the four before them.",
             MEASURES["gdp:annual_average"].label),
    _Measure("unemployment:quarterly", "unemployment", "rate", "Unemployment rate",
             "Seasonally adjusted share of the labour force that is unemployed.",
             MEASURES["unemployment:quarterly"].label),
    _Measure("cpi_inflation:quarterly", "cpi_inflation", "quarterly_change", "Quarterly CPI inflation",
             "Change in the consumers price index from the previous quarter, not seasonally adjusted.",
             MEASURES["cpi_inflation:quarterly"].label),
)  # fmt: skip


def _identity(n: NormalizedForecast) -> tuple[str, str | None, str]:
    f = n.forecast
    return f.indicator, basis_of(f.indicator, f.indicator_label, f.horizon, f.unit), n.adjustment


def measure_view_of(n: NormalizedForecast) -> str | None:
    """The key of the measure a forecast states: the same statistic, adjustment and unit, or None."""
    if n.forecast.scenario is not None or n.forecast.unit != "percent":
        return None  # a growth basis alone does not settle the unit: 210 basis points is not 210%
    found = _identity(n)
    return next((m.key for m in MEASURE_VIEWS if (m.indicator, m.basis, derive_adjustment(m.label, "")) == found), None)  # fmt: skip


def quarter_stated(n: NormalizedForecast) -> str | None:
    found = horizon_of(n.forecast.horizon)
    if found is None or not found[0].startswith("quarter:"):
        return None
    return found[0].removeprefix("quarter:")


def _paths(m: _Measure, forecasts: list[NormalizedForecast]) -> list[OutlookPathOut]:
    """One path per institution. A quarter given in two documents keeps the newest one's figure."""
    by_institution: dict[str, dict[str, NormalizedForecast]] = defaultdict(dict)
    for n in forecasts:
        quarter = quarter_stated(n)
        if quarter is None or measure_view_of(n) != m.key:
            continue
        held = by_institution[n.institution_key].get(quarter)
        if held is None or (n.forecast.published_on or "") > (held.forecast.published_on or ""):
            by_institution[n.institution_key][quarter] = n
    out = []
    for key, points in by_institution.items():
        first = next(iter(points.values())).forecast
        out.append(OutlookPathOut(
            key=key, name=first.institution.name, kind=first.institution.kind,
            published_on=max((p.forecast.published_on or "" for p in points.values()), default="") or None,
            points=[OutlookPointOut(period=q, value=float(points[q].forecast.value or 0)) for q in sorted(points)],
        ))  # fmt: skip
    return sorted(out, key=lambda p: (p.kind != "bank", p.name))


def _actuals(conn: sqlite3.Connection, now: datetime) -> dict[str, tuple[str, dict[str, Decimal]]]:
    """Measure -> (source, quarter -> figure) from the newest stored release of each official series."""
    out: dict[str, tuple[str, dict[str, Decimal]]] = {}
    for v in official_history(conn, to_utc_iso(now)):  # newest first
        if v.points and v.measure not in out:
            out[v.measure] = ("Stats NZ", dict(v.points))
    rate = current_ocr(conn)
    if rate is not None and rate.quarters:
        cent = Decimal("0.01")
        points = {q.quarter: q.average.quantize(cent, rounding=ROUND_HALF_UP) for q in rate.quarters}  # fmt: skip
        out["ocr:quarterly_average"] = ("Reserve Bank of New Zealand", points)
    return out


def _coverage(
    registry: Mapping[str, Institution],
    current: list[NormalizedForecast],
    held: list[tuple[NormalizedForecast, str]],
) -> list[OutlookCoverageOut]:
    def newest(items: list[NormalizedForecast]) -> str | None:
        return max((n.forecast.published_on or "" for n in items), default="") or None

    out = []
    kinds = ("bank", *REFERENCE_KINDS)
    shown = [i for i in registry.values() if i.kind in kinds]
    for inst in sorted(shown, key=lambda i: (kinds.index(i.kind), i.name)):
        for indicator in INDICATORS:
            mine = [n for n in current if (n.institution_key, n.forecast.indicator) == (inst.key, indicator)]  # fmt: skip
            back = [(n, why) for n, why in held if (n.institution_key, n.forecast.indicator) == (inst.key, indicator)]  # fmt: skip
            if mine:
                state, figures, day, reason = "current", len(mine), newest(mine), None
            elif back:
                figures, day = len(back), newest([n for n, _ in back])
                state, reason = "held_back", back[-1][1]
            elif not inst.source_permitted:
                state, figures, day, reason = "not_permitted", 0, None, _NOT_PERMITTED
            else:
                state, figures, day, reason = "none", 0, None, _NO_FIGURES
            out.append(OutlookCoverageOut(
                institution_key=inst.key, institution_name=inst.name, kind=inst.kind, indicator=indicator,
                state=state, figures=figures, published_on=day, reason=reason,
            ))  # fmt: skip
    return out


def bank_outlook(
    conn: sqlite3.Connection, registry: Mapping[str, Institution], view: BankView, now: datetime
) -> OutlookOut:
    prepared = _prepare(view, outlook_only=True, dated_only=True, current=True)
    banks = [n for members in prepared.partitions.values() for n in members]
    current = banks + view.markers
    by_claim = {(n.forecast.summary_id, n.claim_path): n for n in view.forecasts}
    held = [
        (by_claim[(e.summary_id, e.claim_path)], e.reason)
        for e in prepared.excluded
        if (e.summary_id, e.claim_path) in by_claim
    ]
    actuals = _actuals(conn, now)
    measures = []
    for m in MEASURE_VIEWS:
        source, points = actuals.get(m.key, ("", {}))
        paths = _paths(m, current)
        if not paths:
            continue  # a measure nobody forecasts belongs on its own official page
        measures.append(OutlookMeasureOut(
            key=m.key, indicator=m.indicator, title=m.title, definition=m.definition, decimals=m.decimals,
            actual_source=source, paths=paths,
            actuals=[OutlookPointOut(period=q, value=float(points[q])) for q in sorted(points)[-ACTUAL_QUARTERS:]],
        ))  # fmt: skip
    return OutlookOut(measures=measures, coverage=_coverage(registry, current, held))
