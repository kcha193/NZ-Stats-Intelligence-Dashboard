"""Consensus only from banks, one forecast each, none of them stale. SYNTHETIC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from nzstats.research.intelligence.dispersion import consensus_at

from .support import row

CPI = "cpi_inflation:annual"
DAY = date(2026, 9, 30)


def forecasts(*values, day=date(2026, 9, 2)):
    return [row(f"bank_{i}", CPI, day, "2027-06", v) for i, v in enumerate(values)]


def one(rows, as_of=DAY):
    (c,) = consensus_at(rows, as_of)
    return c


def test_the_statistics_match_a_hand_calculation():
    c = one(forecasts("2.0", "2.2", "2.4", "3.0"))
    assert c.state == "consensus" and c.n == 4
    assert (c.median, c.mean) == (pytest.approx(2.3), pytest.approx(2.4))
    assert (c.low, c.high) == (Decimal("2.0"), Decimal("3.0"))
    assert (c.lower_quartile, c.upper_quartile) == (
        pytest.approx(2.15),
        pytest.approx(2.55),
    )  # linear, as numpy
    assert c.standard_deviation == pytest.approx((0.56 / 3) ** 0.5)  # n - 1
    assert (c.youngest_days, c.oldest_days) == (28, 28)


@pytest.mark.parametrize(("n", "state"), [(1, "one_bank"), (2, "two_banks"), (3, "consensus")])
def test_the_state_names_how_many_banks_there_are(n, state):
    c = one(forecasts(*("2.0", "2.2", "2.6")[:n]))
    assert c.state == state
    assert (c.median is not None) == (n >= 3) and c.lower_quartile is None
    assert len(c.contributors) == n


def test_a_bank_counts_once_with_its_latest_forecast_of_the_day():
    rows = [*forecasts("2.0", "2.2", "2.4"), row("bank_0", CPI, date(2026, 9, 20), "2027-06", "2.8"),
            row("bank_0", CPI, date(2026, 10, 5), "2027-06", "9.9")]  # fmt: skip
    c = one(rows)
    assert c.n == 3 and c.high == Decimal("2.8")  # the October figure did not exist yet
    assert one(rows, date(2026, 9, 10)).high == Decimal("2.4")


def test_a_stale_forecast_is_left_out_and_named():
    rows = [*forecasts("2.0", "2.2"), row("bank_old", CPI, date(2026, 4, 2), "2027-06", "4.0")]
    c = one(rows)
    assert (c.state, c.stale) == ("two_banks", ("Example bank_old",))
    assert one(rows, date(2026, 9, 29)).state == "consensus"  # day 180 still counts


def test_a_reference_institution_is_shown_and_never_counted():
    c = one(
        [row("ref_x", CPI, date(2026, 9, 2), "2027-06", "9.0"), *forecasts("2.0", "2.2", "2.4")]
    )
    assert c.n == 3 and c.high == Decimal("2.4")
    assert [r.institution for r in c.references] == ["ref_x"]
    assert one([row("ref_x", CPI, date(2026, 9, 2), "2027-06")]).state == "no_bank"


def test_measures_and_quarters_are_never_mixed():
    rows = [row("bank_0", CPI, target="2027-06"), row("bank_1", "cpi_inflation:quarterly", target="2027-06"),
            row("bank_2", CPI, target="2027-09")]  # fmt: skip
    assert {(c.measure, c.target, c.n) for c in consensus_at(rows, DAY)} == {
        (CPI, "2027-06", 1), ("cpi_inflation:quarterly", "2027-06", 1), (CPI, "2027-09", 1)}  # fmt: skip


def test_a_figure_that_is_not_the_banks_current_view_can_be_left_out():
    rows = [
        *forecasts("2.0", "2.2"),
        row("bank_2", CPI, date(2026, 9, 2), "2027-06", "2.4", current=False),
    ]
    assert consensus_at(rows, DAY, current_only=True)[0].state == "two_banks"
