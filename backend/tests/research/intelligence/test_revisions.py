"""Revisions of the same forecast, and nothing that only looks like one. SYNTHETIC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from nzstats.research.intelligence.measures import quarter_at, quarter_index
from nzstats.research.intelligence.revisions import material_threshold, revision_tables

from .support import row

GDP, CPI, OCR = "gdp:quarterly", "cpi_inflation:annual", "ocr:quarterly_average"
MAR, JUN, SEP = date(2026, 3, 4), date(2026, 6, 3), date(2026, 9, 2)
FLAT = {
    quarter_at(i): Decimal("2.0")
    for i in range(quarter_index("2010-03"), quarter_index("2026-06") + 1)
}
STEPS = {q: Decimal(i % 2) * Decimal("0.6") for i, q in enumerate(sorted(FLAT))}


def tables(*rows, history=None):
    return revision_tables(rows, lambda m: history or STEPS)


def test_changes_are_between_consecutive_forecasts_of_the_same_quarter():
    rows = [
        row("ref_x", GDP, MAR, "2027-03", "0.5"), row("ref_x", GDP, JUN, "2027-03", "0.7"), row("ref_x", GDP, SEP, "2027-03", "0.2"),
        row("ref_x", GDP, JUN, "2027-06", "0.8"), row("ref_x", GDP, SEP, "2027-06", "0.8"),
        row("ref_x", GDP, SEP, "2029-09", "0.6"),
    ]  # fmt: skip
    (t,) = tables(*rows)
    assert (t.vintages, t.targets) == ((MAR, JUN, SEP), ("2027-03", "2027-06", "2029-09"))
    assert [(c.target, c.from_day, c.to_day, str(c.change)) for c in t.changes] == [
        ("2027-03", MAR, JUN, "0.2"), ("2027-03", JUN, SEP, "-0.5"), ("2027-06", JUN, SEP, "0.0")]  # fmt: skip
    assert t.cumulative == {"2027-03": Decimal("-0.3"), "2027-06": Decimal("0.0")}
    s = t.summary
    assert (s.n, s.up, s.down, s.unchanged) == (3, 1, 1, 1)
    assert round(s.mean_absolute, 4) == round(0.7 / 3, 4)
    assert (s.largest.target, str(s.largest.change)) == ("2027-03", "-0.5")


def test_a_quarter_that_enters_the_projection_is_not_a_revision():
    (t,) = tables(row(target="2027-03", published_on=JUN), row(target="2027-06", published_on=SEP))
    assert t.changes == () and t.summary is None
    assert t.targets == ("2027-03", "2027-06")


def test_another_measure_or_institution_is_never_a_revision():
    rows = [row("ref_x", GDP, JUN), row("ref_x", CPI, SEP), row("bank_a", GDP, SEP)]
    assert [(t.institution, t.measure, t.changes) for t in tables(*rows)] == [
        ("bank_a", GDP, ()), ("ref_x", CPI, ()), ("ref_x", GDP, ())]  # fmt: skip


def test_figures_whose_history_is_unproven_are_left_out():
    assert tables(row(published_on=JUN), row(published_on=SEP, in_history=False))[0].changes == ()


def test_the_materiality_threshold_comes_from_the_official_series():
    assert material_threshold(GDP, STEPS).value == Decimal("0.6")
    assert material_threshold(GDP, FLAT).value == Decimal("0.2")  # never below two rounding steps
    assert material_threshold(OCR, STEPS).value == Decimal("0.25")
    assert material_threshold(GDP, {}) is None
    rows = [
        row(target="2027-03", published_on=JUN, value="0.1"),
        row(target="2027-03", published_on=SEP, value="0.7"),
    ]
    (t,) = tables(*rows)
    assert t.changes[0].material is True and t.summary.material == 1
