"""Transforms and sizes, against figures worked out by hand (SYNTHETIC)."""

from decimal import Decimal

import pytest

from nzstats.signals import measure
from nzstats.signals.indicators import BY_KEY

from .support import months_back


def d(values):
    return {p: Decimal(str(v)) for p, v in values.items()}


def test_a_published_percentage_is_not_recalculated():
    assert measure.transform(BY_KEY["gdp_quarterly"], {"2026-09": 0.3}) == {"2026-09": Decimal("0.3")}  # fmt: skip


def test_an_annual_change_needs_the_same_quarter_a_year_earlier():
    out = measure.transform(BY_KEY["cpi_annual"], {"2025-09": 1000.0, "2026-06": 1020.0, "2026-09": 1037.0})  # fmt: skip
    assert out == {"2026-09": Decimal("3.7")}


def test_half_rounds_away_from_zero_as_official_tables_do():
    out = measure.transform(BY_KEY["cpi_annual"], {"2025-09": 1000.0, "2026-09": 1022.5})
    assert out["2026-09"] == Decimal("2.3")


def test_three_months_are_summed_before_they_are_compared():
    points = dict(zip(months_back("2026-11", 6, 1), [100, 100, 100, 101, 102, 103], strict=True))
    assert measure.transform(BY_KEY["cards_three_months"], points) == {"2026-11": Decimal("2.0")}


def test_a_missing_month_gives_no_figure():
    points = dict(zip(months_back("2026-11", 6, 1), [100, 100, 100, 101, 102, 103], strict=True))
    del points["2026-08"]
    assert measure.transform(BY_KEY["cards_three_months"], points) == {}


def test_a_tiny_fall_is_not_a_negative_zero():
    assert str(measure.transform(BY_KEY["cards_monthly"], {"2026-10": 10000.0, "2026-11": 9999.0})["2026-11"]) == "0.0"  # fmt: skip


def test_the_same_change_is_large_for_a_calm_series_and_ordinary_for_a_volatile_one():
    ind = BY_KEY["unemployment"]
    periods = months_back("2026-06", 40, 3)
    calm = d({p: 0.1 if i % 2 else -0.1 for i, p in enumerate(periods)} | {"2026-09": 0.6})
    wild = d({p: (i % 9) - 4 for i, p in enumerate(periods)} | {"2026-09": 0.6})
    assert measure.size_of(ind, calm, "2026-09").label == "large"
    assert measure.size_of(ind, wild, "2026-09").label == "ordinary"


def test_too_little_history_is_unranked_and_so_is_a_seasonal_series():
    short = d({p: 0.1 for p in months_back("2026-06", 19, 3)} | {"2026-09": 5})
    size = measure.size_of(BY_KEY["unemployment"], short, "2026-09")
    assert (size.label, size.percentile, size.n) == ("unranked", None, 19)
    long = d({p: 0.1 for p in months_back("2026-06", 60, 3)} | {"2026-09": 5})
    assert measure.size_of(BY_KEY["cpi_median"], long, "2026-09").label == "unranked"


def test_only_twenty_years_are_compared_and_never_a_later_one():
    moved = d({p: 0.1 for p in months_back("2027-06", 120, 3)})
    assert measure.size_of(BY_KEY["unemployment"], moved, "2026-09").n == 80


def test_no_spread_gives_no_robust_distance():
    moved = d({p: 0 for p in months_back("2026-06", 30, 3)} | {"2026-09": 1})
    size = measure.size_of(BY_KEY["unemployment"], moved, "2026-09")
    assert size.robust_z is None and size.label == "large"


@pytest.mark.parametrize(("moves", "expected"), [([1, 1, 1], 3), ([1, -1, 1], 1), ([1, 1, 0], 0)])
def test_a_run_counts_movements_the_same_way(moves, expected):
    moved = d(dict(zip(months_back("2026-09", 3, 3), moves, strict=True)))
    assert measure.run_length(BY_KEY["unemployment"], moved, "2026-09") == expected


def test_overlapping_year_on_year_changes_have_no_run():
    moved = d(dict(zip(months_back("2026-10", 3, 1), [1, 1, 1], strict=True)))
    assert measure.run_length(BY_KEY["net_migration"], moved, "2026-10") == 0


def test_highest_since_names_the_last_time_it_was_as_high():
    values = d({"2015-09": 5.7, "2015-12": 5.0, "2026-06": 5.6, "2026-09": 5.7})
    assert measure.extreme_since(values, "2026-09") == ("highest", "2015-09")
    assert measure.extreme_since(d({"2025-09": 5.7, "2026-06": 5.6, "2026-09": 5.7}), "2026-09") is None  # fmt: skip


def test_a_record_high_with_no_earlier_equal_is_not_dated():
    values = d({"2015-09": 5.0, "2020-09": 5.1, "2026-06": 5.2, "2026-09": 5.7})
    assert measure.extreme_since(values, "2026-09") is None


def test_a_gap_in_the_series_is_not_an_extreme():
    assert measure.extreme_since(d({"2015-09": 5.0, "2026-09": 5.7}), "2026-09") is None
