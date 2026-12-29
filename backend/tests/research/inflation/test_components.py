import pytest

from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.features import rates
from nzstats.research.inflation import design
from nzstats.research.inflation.components import base_for, breakdown, project, rest_history
from nzstats.stats.periods import add_months, month_range
from tests.research.inflation.support import (
    cpi,
    econ_dataset,
    economy,
    monthly,
    price_data,
    visible,
    world,
)


def at(quarter, horizon, data, prices):
    day = econ.origin_day("cpi", quarter, horizon)
    return data.known(day), prices.known(day)


def test_the_sum_of_the_parts_gives_back_the_index_when_nothing_is_left_to_guess():
    """All three months known and the rest of the basket growing evenly: the published index follows exactly."""
    data, prices = world(rest={})
    actual = rates(data.newest(econ.CPI))
    for quarter in ("2025-06", "2025-12", "2026-06", "2026-09"):
        out = breakdown(*at(quarter, "h3", data, prices), quarter)
        assert out.value == pytest.approx(actual[quarter], abs=1e-9)
        assert out.rest_change == pytest.approx(0.5, abs=1e-9)
        assert all(p.known_months == 3 for p in out.parts)
    assert len(out.parts) == 10 and out.coverage + out.rest_share == pytest.approx(100)


def test_the_parts_and_the_rest_add_up_to_the_forecast():
    data, prices = world()
    out = breakdown(*at("2026-09", "h2", data, prices), "2026-09")
    assert sum(p.points for p in out.parts) + out.rest_share * out.rest_change / 100 == pytest.approx(out.value)  # fmt: skip
    assert {p.known_months for p in out.parts} == {2}


@pytest.mark.parametrize(
    ("quarter", "missing"),
    [
        # Measured monthly from October 2024: at that quarter electricity enters, one quarter earlier it does not.
        ("2024-09", {"electricity"}),
        ("2024-12", set()),
        ("2021-12", {"electricity", "accommodation"}),
        ("2016-12", {"electricity", "gas", "domestic_air", "international_air", "accommodation"}),
    ],
)  # fmt: skip
def test_a_component_waits_until_it_is_measured_monthly_and_has_eight_quarters(quarter, missing):
    data, prices = world()
    assert set(breakdown(*at(quarter, "h2", data, prices), quarter).left_out) == missing


def test_a_quarter_with_a_missing_month_keeps_the_component_out_for_two_years():
    data, prices = world()
    levels = {s: dict(prices.newest(s)) for s in prices.copies}
    del levels["food"]["2022-05"]
    held = price_data(levels)
    # The changes into and out of June 2022 are missing, so eight whole changes are held once September 2024 is out.
    assert "food" in breakdown(*at("2024-09", "h1", data, held), "2024-09").left_out
    assert "food" not in breakdown(*at("2024-12", "h1", data, held), "2024-12").left_out


def test_without_a_price_at_the_weight_base_a_component_waits_for_the_next_base():
    """Domestic flights had no prices in June 2020, the base of the 2020 weights, so their share after it is not known."""
    data, prices = world()
    levels = {s: dict(prices.newest(s)) for s in prices.copies}
    del levels["domestic_air"]["2020-05"]
    held = price_data(levels)
    assert "domestic_air" not in breakdown(*at("2020-06", "h0", data, held), "2020-06").left_out
    for quarter in ("2020-12", "2024-12", "2026-09"):
        assert "domestic_air" in breakdown(*at(quarter, "h1", data, held), quarter).left_out


def test_new_weights_are_used_only_once_the_cpi_that_first_used_them_is_out():
    assert base_for("2025-03", "2024-12") == 2
    assert base_for("2025-06", "2025-03") == 3
    assert base_for("2024-12", "2025-03") == 2  # an old quarter keeps the weights of its time
    assert base_for("2012-03", "2016-06") == 0


def test_fuel_stays_at_its_last_level_and_other_prices_take_their_usual_move():
    months = month_range("2020-01", "2026-10")
    levels = {m: 100.0 for m in months}
    for m in months:  # every November is 2% dearer than its October, and every December goes back
        if m[5:] == "11":
            levels[m] = 102.0
    out = project("food", levels, "2026-12")
    assert out["2026-11"] == pytest.approx(102.0) and out["2026-12"] == pytest.approx(100.0)
    assert project("petrol", levels, "2026-12")["2026-12"] == 100.0


def test_a_projection_never_reads_a_repeated_quarterly_figure():
    levels = {m: 100.0 + i for i, m in enumerate(month_range("2020-01", "2024-10"))}
    # Every month before October 2024 only repeats a quarter, so electricity has no usual move and stays unchanged.
    assert project("electricity", levels, "2024-12")["2024-12"] == levels["2024-10"]


def test_the_rest_is_compared_with_the_same_basket_in_every_quarter():
    data, prices = world(rest={q: 0.4 + 0.1 * (q[5:] == "03") for q in econ.quarter_range("1999-06", "2026-09")})  # fmt: skip
    info, held = at("2026-09", "h1", data, prices)
    history = rest_history(["food", "petrol"], held, info.values(econ.CPI), "2026-06")
    assert len(history) == 20
    assert {round(s) for s, _ in history.values()} <= {75, 76, 77, 78, 79}


def test_a_later_price_or_index_changes_nothing_at_an_earlier_origin():
    full = monthly()
    points = economy()
    points[econ.CPI] = cpi(full, {})
    day = econ.origin_day("cpi", "2025-09", "h2")
    before = breakdown(econ_dataset(points).known(day), price_data(visible(full)).known(day), "2025-09")  # fmt: skip
    later = {s: {m: v * (3 if m > "2025-08" else 1) for m, v in x.items()} for s, x in visible(full).items()}  # fmt: skip
    points[econ.CPI] = {q: v * (3 if q >= "2025-09" else 1) for q, v in points[econ.CPI].items()}
    after = breakdown(econ_dataset(points).known(day), price_data(later).known(day), "2025-09")
    assert after == before


def test_a_quarter_with_a_result_is_not_forecast():
    data, prices = world()
    info, held = at("2026-09", "h2", data, prices)
    with pytest.raises(NotEnoughData):
        breakdown(info, held, "2026-06")


def test_the_design_covers_each_part_of_the_basket_once():
    assert sum(c.printed for c in design.COMPONENTS) == pytest.approx(design.PRINTED_TOTAL, abs=0.06)  # fmt: skip
    assert add_months(design.BASES[-1], 3) == design.FIRST_USED[-1]


@pytest.mark.parametrize(("slug", "moves"), [("petrol", False), ("diesel", False), ("food", True)])
def test_fuel_stays_where_it_is_and_other_prices_follow_their_season(slug, moves):
    """Prices that rose two percent every December, known to November."""
    levels, level = {}, 1000.0
    for month in month_range("2015-01", "2026-11"):
        level *= 1.02 if month[5:] == "12" else 1.0
        levels[month] = level
    assert project(slug, levels, "2026-12")["2026-12"] == pytest.approx(
        level * (1.02 if moves else 1.0)
    )
