"""Rows, models and the backtest loop, on a SYNTHETIC economy. The contamination tests are the heart of this file."""

from __future__ import annotations

import math

import numpy as np
import pytest

from nzstats.research.econometrics import backtest, design, ensemble
from nzstats.research.econometrics.features import Frame
from nzstats.research.econometrics.models import MEMBERS, MODELS, forecast
from nzstats.stats.periods import add_months
from tests.research.econometrics.support import dataset, economy


def frame(target="gdp", quarter="2019-06", horizon="h2", points=None, **kw) -> Frame:
    data = dataset(points)
    return Frame(data.known(design.origin_day(target, quarter, horizon)), target, quarter, **kw)


# --- rows -----------------------------------------------------------------------------------------------------------


def test_training_rows_end_at_the_last_known_result():
    f = frame(horizon="h0")
    assert f.quarters[0] == design.TRAIN_FROM and f.quarters[-1] == "2018-12" and f.steps == 2
    assert frame(horizon="h2").quarters[-1] == "2019-03" and frame(horizon="h2").steps == 1


def test_a_missing_month_takes_the_last_known_level_in_the_forecast_and_in_training():
    points = economy()
    level = points[design.CARDS]

    def by_hand(q, known):
        months = [add_months(q, -k) for k in (2, 1, 0)]
        now = [level[m] if m <= known else level[known] for m in months]
        before = [level[add_months(m, -3)] for m in months]
        return 100 * math.log(sum(now) / sum(before))

    f = frame(points=points, horizon="h2")  # two of three months are out
    train, new = f.column("cards")
    assert new == pytest.approx(by_hand("2019-06", "2019-05"))
    row = f.quarters.index("2015-03")
    assert train[row] == pytest.approx(by_hand("2015-03", "2015-02"))


def test_a_quarterly_series_is_read_as_late_in_training_as_at_the_forecast():
    points = economy()
    f = frame(
        points=points, horizon="h1"
    )  # the March quarter's jobs came out 36 days after it ended
    train, new = f.column("employment")
    jobs = points[design.EMPLOYED]
    assert new == pytest.approx(100 * math.log(jobs["2019-03"] / jobs["2018-12"]))
    assert train[f.quarters.index("2015-06")] == pytest.approx(100 * math.log(jobs["2015-03"] / jobs["2014-12"]))  # fmt: skip


def test_the_last_known_result_is_as_old_in_training_as_at_the_forecast():
    points = economy()
    f = frame(points=points, horizon="h0")
    train, new = f.column("last")
    assert new == points[design.GDP]["2018-12"]
    assert train[f.quarters.index("2015-06")] == points[design.GDP]["2014-12"]


def test_the_quarter_of_the_tax_rise_is_missing_from_prices():
    f = frame("cpi", "2012-03", "h1")
    assert design.MISSING_CPI not in f.quarters and "2010-09" in f.quarters
    f.column("last")  # the row after it has no last figure, and still has a value
    assert np.isfinite(f.column("last")[0]).all()


def test_prices_are_compared_with_the_same_season():
    points = economy()
    index, level = {}, 1000.0
    for q in points[design.CPI]:
        level *= 1.02 if q.endswith("03") else 1.0
        index[q] = level
    points[design.CPI] = index
    assert forecast("mean", frame("cpi", "2019-03", "h2", points)).value == pytest.approx(2.0)
    assert forecast("mean", frame("cpi", "2019-06", "h2", points)).value == pytest.approx(0.0, abs=1e-9)  # fmt: skip


# --- models ---------------------------------------------------------------------------------------------------------

EVERY = [(t, m, h) for t in design.TARGETS for m in MODELS[t] for h in design.HORIZONS[t]]


@pytest.mark.parametrize(("target", "model", "horizon"), EVERY)
def test_every_model_gives_a_forecast_at_every_origin(target, model, horizon):
    for quarter in (design.FIRST_TARGET, "2020-06", "2026-09"):
        assert math.isfinite(forecast(model, frame(target, quarter, horizon)).value)


def test_contributions_add_up_to_the_forecast():
    for target in design.TARGETS:
        for model in MODELS[target]:
            f = forecast(model, frame(target))
            assert f.base + sum(f.contributions.values()) == pytest.approx(f.value)


def test_a_model_with_cards_beats_the_mean_when_cards_carry_the_signal():
    records = backtest.run(dataset(), ("gdp",), models=("mean", "bridge_cards"), last="2021-12")
    err = {m: np.sqrt(np.mean([(r.value - r.actual) ** 2 for r in records if r.model == m and r.horizon == "h3"])) for m in ("mean", "bridge_cards")}  # fmt: skip
    assert err["bridge_cards"] < 0.8 * err["mean"]


def test_simple_rules_by_hand():
    points = economy()
    f = frame(points=points)
    y = points[design.GDP]
    assert forecast("last", f).value == y["2019-03"]
    assert forecast("mean4", f).value == pytest.approx(np.mean([y[q] for q in ("2018-06", "2018-09", "2018-12", "2019-03")]))  # fmt: skip
    rate = points[design.UNEMPLOYMENT]
    assert forecast("last", frame("unemployment", points=points)).value == rate["2019-03"]


def test_an_extreme_result_is_not_learned_from_unless_asked():
    points = economy()
    points[design.GDP] |= {"2018-06": -30.0}
    calm, all_rows = frame(points=points), frame(points=points, outliers=None)
    assert "2018-06" not in [q for q, k in zip(calm.quarters, calm.keep, strict=True) if k]
    assert forecast("mean", calm).value > forecast("mean", all_rows).value + 0.3


# --- contamination --------------------------------------------------------------------------------------------------


def _poison(points, origin, value):
    """Every figure released after the origin is replaced."""
    return {k: {p: (v if design.available_on(k, p) <= origin else value) for p, v in s.items()} for k, s in points.items()}  # fmt: skip


@pytest.mark.parametrize("target", list(design.TARGETS))
@pytest.mark.parametrize("bad", [1e6, 1e-3])
def test_no_model_sees_a_figure_released_after_the_origin(target, bad):
    points = economy()
    for horizon in design.HORIZONS[target]:
        origin = design.origin_day(target, "2018-09", horizon)
        clean, dirty = dataset(points).known(origin), dataset(_poison(points, origin, bad)).known(origin)  # fmt: skip
        for model in MODELS[target]:
            a, b = (forecast(model, Frame(i, target, "2018-09")).value for i in (clean, dirty))
            assert a == b, (model, horizon)


def test_removing_the_future_changes_no_backtest_record():
    """The whole loop, ensembles included: cutting the data at an origin leaves every earlier record as it was."""
    points = economy()
    end = "2014-12"
    origin = design.origin_day("gdp", end, "h4")
    cut = {k: {p: v for p, v in s.items() if design.available_on(k, p) <= origin or (k == design.GDP and p == end)} for k, s in points.items()}  # fmt: skip
    full = [r for r in backtest.run(dataset(points), ("gdp",), last=end)]
    short = [r for r in backtest.run(dataset(cut), ("gdp",), last=end)]
    assert {r.quarter for r in full} == set(design.quarter_range("2011-03", end))
    assert full == short and any(r.model == "ens_weighted" for r in full)


def test_a_forecast_never_depends_on_its_own_result():
    points = economy()
    changed = {k: dict(v) for k, v in points.items()}
    changed[design.GDP]["2014-12"] = 50.0
    a, b = (backtest.run(dataset(p), ("gdp",), last="2014-12") for p in (points, changed))
    assert [r.value for r in a if r.quarter == "2014-12"] == [r.value for r in b if r.quarter == "2014-12"]  # fmt: skip


# --- ensembles ------------------------------------------------------------------------------------------------------


def test_ensemble_weights_by_hand():
    values = {"a": 1.0, "b": 3.0}
    past = {"a": [1.0] * 8, "b": [2.0] * 8}
    assert ensemble.combine("ens_mean", values, past) == (2.0, {"a": 0.5, "b": 0.5})
    value, weights = ensemble.combine("ens_weighted", values, past)
    assert weights == pytest.approx({"a": 0.8, "b": 0.2}) and value == pytest.approx(1.4)
    assert ensemble.combine("ens_shrunk", values, past)[1] == pytest.approx({"a": 0.65, "b": 0.35})


def test_an_ensemble_with_too_few_past_errors_weighs_equally():
    past = {"a": [1.0] * 7, "b": [2.0] * 7}
    assert ensemble.combine("ens_weighted", {"a": 1.0, "b": 3.0}, past)[0] == 2.0


def test_the_median_ensemble_ignores_one_wild_model():
    assert ensemble.combine("ens_median", {"a": 1.0, "b": 1.2, "c": 90.0}, {})[0] == 1.2


def test_ensembles_use_only_errors_of_results_already_out():
    records = backtest.run(dataset(), ("gdp",), last="2016-12")
    known = {(r.model, r.horizon, r.quarter): r for r in records}
    q, h = "2016-12", "h0"
    origin = design.origin_day("gdp", q, h)
    past = {m: [known[m, h, p].value - known[m, h, p].actual for p in design.quarter_range("2011-03", "2016-09")
                if design.available_on(design.GDP, p) <= origin] for m in MEMBERS["gdp"]}  # fmt: skip
    assert len(past["mean"]) == 22  # to June 2016: September is not out on 1 October
    values = {m: known[m, h, q].value for m in MEMBERS["gdp"]}
    assert known["ens_weighted", h, q].value == pytest.approx(ensemble.combine("ens_weighted", values, past)[0])  # fmt: skip


def test_the_diagnostic_model_and_the_naive_rules_are_in_no_ensemble():
    for members in MEMBERS.values():
        assert not {"ridge_wide", "last", "mean4", "seasonal_last"} & set(members)


def test_the_holdout_is_not_run_unless_asked():
    records = backtest.run(dataset(), ("cpi",), models=("mean",))
    assert max(r.quarter for r in records) < design.HOLDOUT_FROM
    assert max(r.quarter for r in backtest.run(dataset(), ("cpi",), models=("mean",), last="2026-09")) == "2026-09"  # fmt: skip


def test_an_error_is_positive_when_the_forecast_was_too_high():
    assert backtest.Record("gdp", "2020-06", "h0", "2020-04-01", "mean", 1.5, 1.0, 1).error == 0.5


@pytest.mark.parametrize("behind", [design.FACTOR_PANEL[0], design.FACTOR_PANEL[-1]])
def test_an_industry_that_lags_the_others_does_not_stop_the_factor_model(behind):
    """The factor then ends with the slowest industry, as if the last month were not out for any."""
    points = economy()
    del points[behind]["2026-11"]
    got = backtest.forecasts_at(dataset(points).known(design.origin_day("gdp", "2026-12", "h2")), "gdp", "2026-12", ("dfm", "mean"))  # fmt: skip
    for key in design.FACTOR_PANEL:
        points[key].pop("2026-11", None)
    even = backtest.forecasts_at(dataset(points).known(design.origin_day("gdp", "2026-12", "h2")), "gdp", "2026-12", ("dfm",))  # fmt: skip
    assert "mean" in got and got["dfm"] == pytest.approx(even["dfm"])
