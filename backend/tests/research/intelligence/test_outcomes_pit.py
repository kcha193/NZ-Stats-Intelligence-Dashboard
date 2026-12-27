"""What was known on a given day: first published, revised and latest figures of one quarter (Phase 4AV). SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from nzstats.research.intelligence.outcomes import Outcomes
from nzstats.research.rbnz_tracks import GDP_AVERAGE_SA
from tests.research.intelligence.support import OCR_QUARTERS, QUARTERS, store_rate, store_release

NOW = datetime(2026, 12, 27, tzinfo=UTC)
GDP, CPI, JOBS, OCR = "gdp:quarterly", "cpi_inflation:annual", "unemployment:quarterly", "ocr:quarterly_average"  # fmt: skip


@pytest.fixture()
def gdp(conn):
    """Two releases: June 2026 on 17 September, and September 2026 on 17 December, which revised June."""
    first = {q: 0.5 for q in QUARTERS if q <= "2026-06"}
    store_release(conn, GDP, "2026-06", date(2026, 9, 17), first)
    store_release(
        conn, GDP, "2026-09", date(2026, 12, 17), first | {"2026-06": 0.3, "2026-09": 0.4}
    )
    return conn


def test_the_first_and_the_latest_figure_of_a_revised_quarter(gdp):
    o = Outcomes(gdp, NOW)
    first, latest = o.first(GDP, "2026-06"), o.latest(GDP, "2026-06")
    assert (first.value, first.released_on, first.basis) == (
        Decimal("0.5"),
        date(2026, 9, 17),
        "first_release",
    )
    assert (latest.value, latest.released_on, latest.basis) == (
        Decimal("0.3"),
        date(2026, 12, 17),
        "latest",
    )
    assert o.revised(GDP, "2026-06") == Decimal("-0.2")
    assert o.first(GDP, "2026-12") is None and o.latest(GDP, "2026-12") is None


def test_a_late_capture_is_never_called_the_first_publication(conn):
    points = {q: 0.5 for q in QUARTERS if q <= "2026-06"}
    store_release(conn, GDP, "2026-06", date(2026, 9, 17), points, captured_on=date(2026, 11, 2))
    assert Outcomes(conn, NOW).first(GDP, "2026-06").basis == "own_release_captured_late"
    assert (
        Outcomes(conn, NOW).first(GDP, "2026-03").basis == "later_release"
    )  # its own release is not held


def test_known_before_is_strict_about_the_day(gdp):
    o = Outcomes(gdp, NOW)
    on_the_day = o.known_before(GDP, date(2026, 12, 17))
    assert (on_the_day.through, on_the_day.points["2026-06"], on_the_day.basis) == (
        "2026-06",
        Decimal("0.5"),
        "as_published",
    )
    after = o.known_before(GDP, date(2026, 12, 18))
    assert (after.through, after.points["2026-06"]) == ("2026-09", Decimal("0.3"))


def test_without_a_vintage_of_the_day_revised_data_are_cut_at_the_publication_lag(gdp):
    known = Outcomes(gdp, NOW).known_before(GDP, date(2026, 9, 2))
    assert (known.basis, known.through) == (
        "revised_data",
        "2026-03",
    )  # June was not out on 2 September
    assert Outcomes(gdp, NOW).known_before(GDP, date(1980, 1, 1)) is None


def test_release_days(gdp):
    o = Outcomes(gdp, NOW)
    assert o.release_day(GDP, "2026-09") == date(2026, 12, 17)
    assert o.release_day(GDP, "2026-12") is None


def test_the_cash_rate_counts_only_quarters_that_are_over(conn):
    store_rate(conn, OCR_QUARTERS)
    o = Outcomes(conn, NOW)
    last = max(OCR_QUARTERS)
    assert o.first(OCR, last).basis == o.latest(OCR, last).basis == "not_revised"
    assert o.release_day(OCR, "2026-09") == date(2026, 10, 1)
    assert o.known_before(OCR, date(2026, 9, 30)).through == "2026-06"
    assert o.known_before(OCR, date(2026, 10, 1)).through == "2026-09"


def test_annual_inflation_is_computed_from_the_index_of_the_same_release(conn):
    index = {q: 1000 + 10 * i for i, q in enumerate(QUARTERS) if q <= "2026-09"}
    store_release(conn, CPI, "2026-09", date(2026, 10, 22), index)
    o = Outcomes(conn, NOW)
    expected = round(100 * (index["2026-09"] / index["2025-09"] - 1), 1)
    assert float(o.latest(CPI, "2026-09").value) == expected
    assert o.latest(CPI, QUARTERS[0]) is None  # a year earlier is not held


def test_the_two_annual_averages_are_different_measures(conn):
    levels = {
        q: 100 + i + (3 if q.endswith("12") else 0)
        for i, q in enumerate(QUARTERS)
        if q <= "2026-06"
    }
    store_release(conn, GDP_AVERAGE_SA, "2026-06", date(2026, 9, 17), levels)
    o = Outcomes(conn, NOW)
    qs = sorted(levels)
    expected = round(
        100 * (sum(levels[q] for q in qs[-4:]) / sum(levels[q] for q in qs[-8:-4]) - 1), 1
    )
    assert float(o.latest(GDP_AVERAGE_SA, "2026-06").value) == expected
    assert o.latest("gdp:annual_average", "2026-06") is None


def test_a_missing_quarter_is_missing_and_not_filled(conn):
    points = {q: 0.5 for q in QUARTERS if q <= "2026-06" and q != "2026-03"}
    store_release(conn, GDP, "2026-06", date(2026, 9, 17), points)
    o = Outcomes(conn, NOW)
    assert (
        o.latest(GDP, "2026-03") is None
        and "2026-03" not in o.known_before(GDP, date(2026, 10, 1)).points
    )


def test_a_correction_captured_later_is_not_known_before_it(gdp):
    """The same release read again in November with June changed: a forecast of October could not have seen that."""
    corrected = {q: 0.5 for q in QUARTERS if q <= "2026-06"} | {"2026-06": 0.9}
    store_release(gdp, GDP, "2026-06", date(2026, 9, 17), corrected, captured_on=date(2026, 11, 2))
    o = Outcomes(gdp, NOW)
    assert o.known_before(GDP, date(2026, 10, 15)).points["2026-06"] == Decimal("0.5")
    assert o.first(GDP, "2026-06").value == Decimal("0.5")


def test_a_copy_taken_after_the_day_is_not_called_as_published(conn):
    """The only copy of the September release dates from November and may hold a correction made in between."""
    points = {q: 0.5 for q in QUARTERS if q <= "2026-06"}
    store_release(conn, GDP, "2026-06", date(2026, 9, 17), points, captured_on=date(2026, 11, 2))
    o = Outcomes(conn, NOW)
    october, november = (
        o.known_before(GDP, date(2026, 10, 15)),
        o.known_before(GDP, date(2026, 11, 3)),
    )
    assert (october.through, october.basis) == ("2026-06", "revised_data")
    assert (november.through, november.basis) == ("2026-06", "as_published")
