import pytest

from nzstats.research.inflation import design
from nzstats.research.inflation.monthly import summary
from tests.research.inflation.support import SHARES, monthly, price_data, visible

LEVELS = visible(monthly())


def test_the_groups_add_up_to_the_change_of_all_together():
    m = summary(price_data(LEVELS))
    assert m.month == "2026-11" and m.share == pytest.approx(sum(SHARES.values()))
    assert sum(g.points for g in m.groups) == pytest.approx(m.together_monthly)
    assert m.together_annual is not None and min(m.together) == "2025-01"


def test_a_change_is_what_the_index_says():
    m = summary(price_data(LEVELS))
    food = next(g for g in m.groups if g.slug == "food")
    x = LEVELS["food"]
    assert food.monthly == pytest.approx(100 * (x["2026-11"] / x["2026-10"] - 1))
    assert food.annual == pytest.approx(100 * (x["2026-11"] / x["2025-11"] - 1))
    assert len(food.history) == 36


def test_no_monthly_comparison_reaches_a_repeated_quarterly_figure():
    m = summary(price_data(LEVELS))
    electricity = next(g for g in m.groups if g.slug == "electricity")
    assert (
        min(electricity.history) == "2025-10"
    )  # twelve months after it was first measured each month


def test_together_is_not_given_when_a_group_is_missing_or_the_basket_changed():
    fewer = {k: v for k, v in LEVELS.items() if k != "gas"}
    m = summary(price_data(fewer))
    assert m.missing == ("gas",) and m.together_monthly is None and m.groups[0].monthly is not None
    changed = summary(price_data(LEVELS, {**SHARES, "food": 19.5}))
    assert changed.together_monthly is None and all(g.points is None for g in changed.groups)
    assert next(g for g in changed.groups if g.slug == "food").share == 19.5


def test_a_missing_month_is_not_bridged():
    gap = {s: {m: v for m, v in x.items() if m != "2026-10"} for s, x in LEVELS.items()}
    m = summary(price_data(gap))
    assert m.together_monthly is None and all(g.monthly is None for g in m.groups)
    assert m.groups[0].annual is not None


def test_no_prices_no_summary():
    assert summary(price_data({})) is None
    assert len(design.COMPONENTS) == 10
