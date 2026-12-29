import logging

import numpy as np
import pytest

from nzstats.research.econometrics import backtest as econ_backtest
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.data import Info
from nzstats.research.inflation import backtest, design
from nzstats.research.inflation.models import PriceFrame, forecasts
from nzstats.research.inflation.prices import Prices
from tests.research.inflation.support import price_data, world

QUARTER = "2026-06"


@pytest.fixture(scope="module")
def held():
    return world()


def origin(held, quarter=QUARTER, horizon="h2"):
    data, prices = held
    day = econ.origin_day("cpi", quarter, horizon)
    return data.known(day), prices.known(day)


def test_every_model_gives_a_forecast_and_the_frozen_ones_are_those_of_phase_5b(held):
    info, prices = origin(held)
    out = forecasts(info, prices, QUARTER)
    assert set(out) == {*design.FROZEN, *design.MODELS}
    assert {m: out[m].value for m in design.FROZEN} == econ_backtest.forecasts_at(info, "cpi", QUARTER, design.FROZEN)  # fmt: skip


@pytest.mark.parametrize("horizon", design.HORIZONS)
def test_the_future_cannot_change_a_forecast_or_its_distribution(held, horizon):
    data, prices = held
    day = econ.origin_day("cpi", QUARTER, horizon)
    info, known = data.known(day), prices.known(day)
    before = forecasts(info, known, QUARTER)
    wrong = {s: {m: v * (1 if m in known.levels[s] else 5) for m, v in prices.newest(s).items()} for s in prices.copies}  # fmt: skip
    after = forecasts(info, price_data(wrong).known(day), QUARTER)
    assert {m: (f.value, f.posterior) for m, f in after.items()} == {m: (f.value, f.posterior) for m, f in before.items()}  # fmt: skip


def test_training_rows_know_only_as_many_months_as_the_forecast(held):
    """With two months known, a row must not use the third month of its own quarter either."""
    data, prices = held
    info, known = origin(held)
    f = PriceFrame(info, known, QUARTER)
    rows, _ = f.price("petrol", weighted=False, demean=False)
    third = {s: {m: v * (7 if m[5:] in ("03", "06", "09", "12") and m == "2024-06" else 1) for m, v in x.items()} for s, x in known.levels.items()}  # fmt: skip
    changed, _ = PriceFrame(info, Prices(third), QUARTER).price("petrol", weighted=False, demean=False)  # fmt: skip
    at = f.frame.quarters.index("2024-06")
    assert changed[at] == rows[at]
    assert (
        changed[at + 1] != rows[at + 1]
    )  # it is the quarter before for the next row, and known by then


def test_the_first_price_row_is_december_2011(held):
    f = PriceFrame(*origin(held), QUARTER)
    rows, _ = f.price("petrol", weighted=False, demean=False)
    assert f.frame.quarters[0] == "2011-09" and np.isnan(rows[0]) and np.isfinite(rows[1:]).all()


@pytest.mark.parametrize(
    ("slug", "lost"),
    [
        ("petrol", {"bridge_petrol", "bridge_prices", "ridge_prices", "bayes_prices", "comb_prices"}),
        ("electricity", set()),
        ("food", {"bridge_prices", "ridge_prices", "bayes_prices", "comb_prices"}),
    ],
)  # fmt: skip
def test_a_damaged_series_takes_away_only_the_models_that_need_it(held, slug, lost, caplog):
    info, prices = origin(held)
    caplog.set_level(logging.CRITICAL)
    out = forecasts(info, Prices({s: v for s, v in prices.levels.items() if s != slug}), QUARTER)
    assert {*design.FROZEN, *design.MODELS} - out.keys() == lost
    if slug != "electricity" or not lost:
        assert slug in out["components"].parts.left_out  # it moves to the rest of the basket


def test_a_price_history_that_ends_early_or_starts_late_gives_no_error(held):
    info, prices = origin(held)
    for cut in (lambda m: m < "2013-01", lambda m: m > "2025-10", lambda m: False):
        levels = {s: {m: v for m, v in x.items() if cut(m)} for s, x in prices.levels.items()}
        out = forecasts(info, Prices(levels), QUARTER)
        assert set(design.FROZEN) <= out.keys() and "bridge_petrol" not in out


def test_without_a_cpi_there_is_no_forecast(held):
    info, prices = origin(held)
    none = Info(info.day, {k: v for k, v in info.points.items() if k != econ.CPI})
    assert forecasts(none, prices, QUARTER) == {}


def test_new_basket_weights_stop_the_models_that_use_shares(held):
    out = forecasts(*origin(held), QUARTER, weights_ok=False)
    assert {*design.FROZEN, *design.MODELS} - out.keys() == {"components", "bridge_prices", "bayes_prices", *design.COMBINED}  # fmt: skip


def test_a_backtest_keeps_every_pair_apart_and_compares_equal_quarters(held):
    data, prices = held
    out = backtest.run(data, prices, first="2023-03", last="2026-09")
    assert {r.horizon for r in out.records} == set(design.HORIZONS)
    c = backtest.compare(out.records, "components", "mean4", "h3")
    assert c is not None and c.n == 15 and 0 < c.wins <= 15
    assert c.rmse_ratio < 0.8  # by construction: the prices are the index
    assert backtest.compare(out.records, "components", "mean4", "h3", lambda q: q > "2025-12") is None  # fmt: skip
    assert set(backtest.primary_tests(out.records).values()) == {
        None
    }  # fifteen quarters are too few for a test


def test_no_backtest_forecast_is_made_from_a_result_or_price_out_after_its_origin(held):
    data, prices = held
    seen = []

    def known(day):
        info, p = data.known(day), prices.known(day)
        seen.append((day, max(info.values(econ.CPI)), max(p.levels["food"])))
        return info, p

    out = backtest.run(data, prices, first="2026-06", known=known)
    assert len(seen) == 8 and {r.quarter for r in out.records} == {"2026-06", "2026-09"}
    for day, quarter, month in seen:
        assert econ.available_on(econ.CPI, quarter) <= day
        assert (day - econ.period_end(month)).days >= design.LAG
