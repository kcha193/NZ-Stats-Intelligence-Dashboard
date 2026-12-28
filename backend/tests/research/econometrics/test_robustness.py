"""Damaged and thin data: what depends on it goes, everything else stays exactly as it was. SYNTHETIC figures.

The heart is a matrix: each series is damaged in each way, and every model that does not read it must give the same forecast to
the last digit. A model that does read it either gives a finite forecast or is left out by name.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from functools import cache

import numpy as np
import pytest

from nzstats.research import cli
from nzstats.research.briefing import nowcasts as briefing
from nzstats.research.econometrics import (
    api_models,
    backtest,
    design,
    evaluate,
    factor,
    linear,
    nowcast,
    regimes,
    run,
    store,
)
from nzstats.research.econometrics.backtest import Record
from nzstats.research.econometrics.builder import EconometricsBuilder
from nzstats.research.econometrics.data import Copy, Dataset, load
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.features import Frame
from nzstats.research.econometrics.models import ENSEMBLES, MODELS, forecast
from tests.research.econometrics.support import NOW, dataset, economy, published, seed
from tests.research.econometrics.test_evaluate import QUARTERS, base, records
from tests.research.econometrics.test_nowcast import CUTS, builder, once
from tests.signals.support import store_series

Points = dict[str, float]

# The official series behind each column of a model, written out here and not read from the package.
READS = {
    "cards": {design.CARDS}, "core": {design.CORE}, "services": {design.SERVICES}, "momentum": {design.CARDS},
    "employment": {design.EMPLOYED}, "unemployment": {design.UNEMPLOYMENT}, "gap": {design.UNEMPLOYMENT}, "wages": {design.WAGES},
    "gdp_last": {design.GDP}, "gdp_mean4": {design.GDP}, "cpi_annual": {design.CPI}, "fuel": {design.FUEL},
    "consumables": {design.CONSUMABLES}, "food": {design.FOOD}, "petrol": {design.PETROL}, "non_tradables": {design.NON_TRADABLES},
    "factor": set(design.FACTOR_PANEL), "cash_rate": {design.CASH_RATE}, "migration": {design.MIGRATION}, "last": set(), "mean4": set(),
}  # fmt: skip


def reads(target: str, model: str) -> set[str]:
    out = {design.TARGETS[target]}
    for c in MODELS[target][model].columns:
        out |= ({design.FUEL} if target == "cpi" else {design.CARDS}) if c.startswith("path") else READS[c]  # fmt: skip
    return out


def _without(points: Points, *positions: int) -> Points:
    order = sorted(points)
    gone = {order[i] for i in positions}
    return {p: v for p, v in points.items() if p not in gone}


def _part(points: Points, first: int | None, last: int | None) -> Points:
    return {p: points[p] for p in sorted(points)[first:last]}


DAMAGE: dict[str, Callable[[Points], Points]] = {
    "absent": lambda s: {},
    "one figure": lambda s: _part(s, -1, None),
    "starts late": lambda s: _part(s, len(s) // 2, None),
    "stopped years ago": lambda s: _part(s, None, len(s) // 2),
    "ends one early": lambda s: _part(s, None, -1),
    "ends five early": lambda s: _part(s, None, -5),
    "gap in the middle": lambda s: _without(s, len(s) // 2),
    "gap at the start": lambda s: _without(s, 1),
    "gap just before the end": lambda s: _without(s, -2),
    "never changes": lambda s: dict.fromkeys(s, 5.0),
    "all zero": lambda s: dict.fromkeys(s, 0.0),
    "one zero": lambda s: s | {sorted(s)[-3]: 0.0},
    "one negative": lambda s: s | {sorted(s)[len(s) // 2]: -4.0},
}
SERIES = tuple(design._LAG)


def damaged(key: str, how: str) -> Dataset:
    points = economy()
    points[key] = DAMAGE[how](points[key])
    return dataset(points)


def live(data: Dataset, target: str) -> dict[str, float]:
    """Every model on everything held, as a live nowcast of the December 2026 quarter."""
    return backtest.forecasts_at(nowcast._newest(data, date(2026, 12, 28)), target, "2026-12", MODELS[target])  # fmt: skip


@cache
def whole(target: str) -> dict[str, float]:
    return live(dataset(), target)


# --- the matrix -----------------------------------------------------------------------------------------------------


def test_every_column_is_listed_with_its_series():
    named = {c for models in MODELS.values() for m in models.values() for c in m.columns if not c.startswith("path")}  # fmt: skip
    assert named <= READS.keys()
    assert all(whole(t).keys() == MODELS[t].keys() for t in design.TARGETS)


@pytest.mark.parametrize("how", DAMAGE)
@pytest.mark.parametrize("key", SERIES)
def test_damage_to_one_series_reaches_only_the_models_that_read_it(key, how):
    data = damaged(key, how)
    for target in design.TARGETS:
        if key == design.TARGETS[target]:
            assert all(math.isfinite(v) for v in live(data, target).values())
            continue
        got = live(data, target)
        assert all(math.isfinite(v) for v in got.values())
        for model, value in whole(target).items():
            if key not in reads(target, model):
                assert got[model] == value, (target, model)


@pytest.mark.parametrize("missing", [(design.FOOD,), (design.PETROL,), (design.FOOD, design.PETROL, design.NON_TRADABLES)])  # fmt: skip
@pytest.mark.parametrize("how", ["absent", "one figure", "starts late", "gap in the middle"])
def test_prices_keep_every_model_that_does_not_read_the_missing_component(missing, how):
    """Codex finding 5071093784: one component without four seasons used to remove the autoregression of the CPI itself."""
    points = economy()
    for key in missing:
        points[key] = DAMAGE[how](points[key])
    got, full = live(dataset(points), "cpi"), whole("cpi")
    for model in ("mean", "last", "mean4", "seasonal_last", "ar", "bridge_fuel", "phillips", "midas"):  # fmt: skip
        assert got[model] == full[model]
    if how in ("absent", "one figure"):
        assert not {"ridge", "lasso", "enet", "ridge_wide"} & got.keys()


def test_each_price_component_is_judged_by_its_own_history():
    points = economy()
    points[design.FOOD] = DAMAGE["starts late"](points[design.FOOD])
    f = Frame(nowcast._newest(dataset(points), date(2026, 12, 28)), "cpi", "2026-12")
    want = Frame(nowcast._newest(dataset(), date(2026, 12, 28)), "cpi", "2026-12")
    for name in ("petrol", "non_tradables", "last"):
        assert f.column(name)[1] == want.column(name)[1]
    with pytest.raises(NotEnoughData, match="food"):
        f.column("food")


def test_an_absent_component_changes_no_past_forecast_either():
    points = economy()
    points[design.FOOD] = {}
    kept = ("ar", "bridge_fuel", "phillips")
    a, b = (backtest.run(dataset(p), ("cpi",), models=kept, first="2019-03", last="2020-06") for p in (economy(), points))  # fmt: skip
    assert a == b and {r.model for r in a} == set(kept)


# --- nothing is invented --------------------------------------------------------------------------------------------


def test_a_figure_missing_at_the_forecast_itself_is_never_replaced():
    """The usual figure of the column used to stand in, without a word, for one the forecast needs."""
    points = economy()
    del points[design.FOOD]["2026-06"]
    assert "bridge_multi" not in live(dataset(points), "cpi")


@pytest.mark.parametrize(("order", "stays"), [(1, True), (2, False)])
def test_the_autoregression_needs_only_the_lags_it_uses(monkeypatch, order, stays):
    """All four lags are compared to choose the order. The result two quarters back matters only if the second is used."""
    monkeypatch.setattr("nzstats.research.econometrics.linear.best_order", lambda x, y: order)
    points = economy()
    del points[design.GDP]["2026-06"]
    assert ("ar" in live(dataset(points), "gdp")) is stays


def test_the_quarter_of_the_tax_rise_still_takes_the_usual_figure():
    """The one gap the design knows. March 2011 is the first target, and its last quarter is the one left out."""
    f = Frame(dataset().known(design.origin_day("cpi", "2011-03", "h1")), "cpi", "2011-06")
    held, new = f.column("lag1") if f.last == "2010-09" else f.column("lag0")
    assert np.isfinite(held).all() and math.isfinite(new)


def test_a_penalty_is_not_chosen_without_a_row_to_test_it_on():
    x, y = np.arange(8.0).reshape(4, 2), np.arange(4.0)
    with pytest.raises(NotEnoughData, match="penalty"):
        linear.choose_penalty(x, y, 0.0, gap=3)


@pytest.mark.parametrize("panel", [np.zeros((80, 8)), np.ones((1, 8)), np.empty((0, 8))])
def test_a_panel_that_never_moves_has_no_factor(panel):
    with pytest.raises(NotEnoughData):
        factor.fit(panel)


def test_industries_that_never_overlap_have_no_factor():
    points = economy()
    a, b = design.FACTOR_PANEL[:2]
    points[a] = {m: v for m, v in points[a].items() if m < "2010-01"}
    points[b] = {m: v for m, v in points[b].items() if m > "2012-01"}
    got = live(dataset(points), "gdp")
    assert "dfm" not in got and got["bridge_cards"] == whole("gdp")["bridge_cards"]
    assert regimes._factor(dataset(points)) == []


@pytest.mark.parametrize("columns", ["same", "constant"])
def test_copies_of_a_predictor_and_a_constant_one_give_a_finite_fit(columns):
    rng = np.random.default_rng(3)
    a, y = rng.normal(size=40), rng.normal(size=40)
    x = np.column_stack([a, a if columns == "same" else np.full(40, 2.0), a * 2])
    new = np.array([0.3, 0.3 if columns == "same" else 2.0, 0.6])
    alone = linear.ols(x[:, :1], y).predict(new[:1])
    assert linear.ols(x, y).predict(new) == pytest.approx(alone)
    for mixing in (0.0, 0.5, 1.0):
        fit = linear.penalised(x, y, linear.choose_penalty(x, y, mixing, gap=1), mixing)
        assert math.isfinite(fit.predict(new))


def test_figures_that_are_not_numbers_are_not_read(conn: sqlite3.Connection):
    points = economy()
    points[design.CARDS]["2015-05"] = math.inf
    seed(conn, points)
    held = load(conn, NOW).newest(design.CARDS)
    assert "2015-05" not in held and "2015-06" in held


# --- the CPI across a gap -------------------------------------------------------------------------------------------


def test_annual_inflation_starts_from_the_index_before_the_quarter():
    """With June missing and September published, June's annual rate was taken from the September index."""
    points = economy()
    del points[design.CPI]["2026-06"]
    data = dataset(points)
    assert [q for q, _ in nowcast.live_quarters(data, "cpi", NOW)] == ["2026-06", "2026-12"]
    rows = {(n.quarter, n.model): n for n in nowcast.nowcasts(data, once(), NOW) if n.target == "cpi"}  # fmt: skip
    index, june = points[design.CPI], rows["2026-06", "mean4"]
    want = 100 * (index["2026-03"] * (1 + june.value / 100) / index["2025-06"] - 1)
    assert june.annual == pytest.approx(want)
    december = rows["2026-12", "mean4"]
    assert december.annual == pytest.approx(100 * (index["2026-09"] * (1 + december.value / 100) / index["2025-12"] - 1))  # fmt: skip


# --- scores that do not exist ---------------------------------------------------------------------------------------


def perfect(**extra) -> evaluate.Cell:
    """The last figure is always right, so its error is zero."""
    return evaluate.evaluate(records(base(last=0.0, **extra), wobble=0.0))["gdp", "h2"]


def test_a_rule_without_error_gives_no_ratio_and_no_claim():
    c = perfect(bridge_cards=0.2)
    m = c.models["bridge_cards"]
    assert c.reference == c.headline == "last" and c.models["last"].development.rmse == 0
    assert (m.ratio, m.calm_ratio, m.holdout_ratio, m.ratio_interval) == (None,) * 4
    assert not m.better and m.status == "experimental" and "not_comparable" in m.reasons
    assert not {"worse_without_exceptional", "worse_holdout"} & set(m.reasons)


def test_a_range_of_no_width_is_not_given():
    """Five in six figures did not move, so the usual error is zero. The store refuses a width of zero."""
    moved = {q: 0.3 for i, q in enumerate(QUARTERS) if i % 6 == 5}
    c = evaluate.evaluate(records(base(last=moved | {"else": 0.0}), wobble=0.0))["gdp", "h2"]
    last = c.models["last"]
    assert last.coverage.shown and last.coverage.width == 0 and last.half_width is None


def few_calm() -> list[Record]:
    """Development quarters enough for an average, but only four outside 2020 and 2021."""
    return records(base(bridge_cards=0.3), quarters=design.quarter_range("2019-03", "2026-09"))


def test_too_few_calm_quarters_are_called_that_and_not_a_worse_result():
    m = evaluate.evaluate(few_calm())["gdp", "h2"].models["bridge_cards"]
    assert m.calm is None and m.calm_ratio is None and m.ratio is not None
    assert "not_comparable" in m.reasons and "worse_without_exceptional" not in m.reasons


def test_forecasts_without_a_benchmark_make_no_cell(caplog):
    held = records({"bridge_cards": 0.3})
    with caplog.at_level(logging.WARNING):
        assert evaluate.evaluate(held) == {}
    assert "no benchmark" in caplog.text


def test_nothing_to_evaluate_gives_nothing():
    assert evaluate.evaluate([]) == {}
    late = [r for r in records(base()) if r.quarter >= design.HOLDOUT_FROM]
    assert evaluate.evaluate(late) == {}


# --- the command ----------------------------------------------------------------------------------------------------


def command(cells, conn, tmp_path, monkeypatch, capsys) -> tuple[str, dict]:
    """The command from its arguments to its output, on a database file, with these results."""
    path, out = tmp_path / "copy.db", tmp_path / "out.json"
    seed(conn, {design.GDP: economy()[design.GDP]})
    target = sqlite3.connect(path)
    conn.backup(target)
    target.close()
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    monkeypatch.setattr(run, "evaluate_all", lambda *a, **k: cells)
    args = argparse.Namespace(holdout=True, json=str(out), readiness=False, target=None)
    assert cli._econometrics(args, argparse.Namespace(db_path=path), {}) == 0
    return capsys.readouterr().out, json.loads(out.read_text())["cells"]


def _line(text: str, model: str) -> str:
    return next(x for x in text.splitlines() if x.startswith(f"  {model}:"))


def test_the_command_prints_a_missing_calm_ratio(conn, tmp_path, monkeypatch, capsys):
    """Codex finding 5071093793: this ended in a TypeError before the JSON was written."""
    text, body = command(evaluate.evaluate(few_calm()), conn, tmp_path, monkeypatch, capsys)
    line = _line(text, "bridge_cards")
    assert "ratio 0.6" in line and "n/a without exceptional quarters" in line
    assert body["gdp/h2"]["models"]["bridge_cards"]["calm_ratio"] is None


def test_the_command_prints_no_ratio_against_a_rule_without_error(conn, tmp_path, monkeypatch, capsys):  # fmt: skip
    text, body = command({("gdp", "h2"): perfect(bridge_cards=0.2)}, conn, tmp_path, monkeypatch, capsys)  # fmt: skip
    line = _line(text, "bridge_cards")
    assert "(ratio n/a, n/a without exceptional quarters, n 44)" in line
    assert "holdout 0.200 (ratio n/a, n 19)" in line
    held = body["gdp/h2"]["models"]["bridge_cards"]
    assert (held["ratio"], held["calm_ratio"], held["holdout_ratio"]) == (None, None, None)


def test_the_command_keeps_a_ratio_of_zero(conn, tmp_path, monkeypatch, capsys):
    cells = evaluate.evaluate(records(base(bridge_cards=0.0), wobble=0.0))
    text, body = command(cells, conn, tmp_path, monkeypatch, capsys)
    line = _line(text, "bridge_cards")
    assert "(ratio 0.00, 0.00 without exceptional quarters" in line
    assert "holdout 0.000 (ratio 0.00, n 19)" in line
    assert body["gdp/h2"]["models"]["bridge_cards"]["holdout_ratio"] == 0


def test_the_command_tells_too_few_forecasts_from_an_incomplete_model(conn, tmp_path, monkeypatch, capsys):  # fmt: skip
    held = records(base(bridge_cards=0.1), quarters=design.quarter_range("2021-06", "2026-09"))
    gone = [r for r in held if (r.model, r.quarter) != ("bridge_cards", "2024-03")]
    text, _ = command(evaluate.evaluate(gone), conn, tmp_path, monkeypatch, capsys)
    assert _line(text, "bridge_cards").endswith("incomplete")
    assert "fewer than 8 development forecasts" in _line(text, "mean")
    assert "holdout 0.500 (ratio 1.00, n 19)" in _line(text, "mean")


def test_the_command_says_when_no_target_could_be_judged(conn, tmp_path, monkeypatch, capsys):
    text, body = command({}, conn, tmp_path, monkeypatch, capsys)
    assert "no target has enough past results" in text and body == {}


# --- the revision path ----------------------------------------------------------------------------------------------


def _copy(i: int, name: str, out: str, stored: str, points: Points) -> Copy:
    return Copy(i, name, f"{out}T00:00:00Z", f"{stored}T01:00:00Z", points)


def test_several_corrections_of_one_day_each_get_their_step_and_the_last_one_stands():
    """Three releases with one publication date, stored on three days, under two names."""
    points = economy()
    full = dataset(points).copies
    gdp = points[design.GDP]
    old = {q: v for q, v in gdp.items() if q < "2026-09"}
    copies = (
        _copy(90, "june", "2026-09-17", "2026-09-17", old),
        _copy(91, "september", "2026-12-17", "2026-12-17", gdp),
        _copy(92, "september", "2026-12-17", "2026-12-20", gdp | {"2026-09": 3.0}),
        _copy(93, "september-corrected", "2026-12-17", "2026-12-23", gdp | {"2026-09": 1.7}),
    )
    data = Dataset({**full, design.GDP: copies})
    events = nowcast._path(data, "gdp", "2026-12", once()["gdp", "h2"], NOW)
    last = {e["day"]: (e["values"]["last"], bool(e["corrected"])) for e in events}
    assert last["2026-12-17"] == (gdp["2026-09"], False)
    assert last["2026-12-20"] == (3.0, True) and last["2026-12-23"] == (1.7, True)
    assert events[-1]["values"]["last"] == 1.7


def test_the_path_of_every_model_ends_at_its_nowcast(conn: sqlite3.Connection):
    """Two open quarters, a correction and a cash rate that became known between releases."""
    seed(conn, cuts=CUTS)
    slug, later = "gross-domestic-product", datetime(2027, 1, 10, tzinfo=UTC)
    fixed = economy()[design.GDP] | {"2026-09": 2.5}
    store_series(conn, slug, design.GDP, fixed, published(slug, "2026-09"), captured=datetime(2026, 12, 22, tzinfo=UTC), name="2026-09")  # fmt: skip
    held = load(conn, later)
    rate = economy()[design.CASH_RATE] | {"2026-12": 9.0}
    ocr = Copy(0, "official-cash-rate", "1999-01-01T00:00:00Z", "1999-01-01T00:00:00Z", rate)
    data = Dataset({**held.copies, design.CASH_RATE: (ocr,)})
    cells = {(t, h): nowcast._any_cell(t) for t in design.TARGETS for h in design.HORIZONS[t]}
    for p in nowcast.paths(data, later, cells):
        info = nowcast._newest(data, later.date())
        values, _ = nowcast._all_values(info, p["target"], p["quarter"], cells[p["target"], "h2"])
        assert "ridge" in values and p["events"][-1]["values"] == pytest.approx(values)


def test_a_step_never_depends_on_a_copy_that_came_later(conn: sqlite3.Connection):
    """Every copy published on a day or later is replaced by nonsense: the steps before that day stay."""
    seed(conn, cuts={
        "electronic-card-transactions": ("2026-08", "2026-09", "2026-10", "2026-11"), "gross-domestic-product": ("2026-06", "2026-09"),
        "consumers-price-index": ("2026-06", "2026-09"), "labour-market-statistics": ("2026-06", "2026-09"),
        "international-migration": ("2026-07", "2026-08", "2026-09", "2026-10"),
    })  # fmt: skip
    data, cell = load(conn, NOW), nowcast._any_cell("gdp")
    events = nowcast._path(data, "gdp", "2026-12", cell, NOW)
    assert (
        len(events) > 6 and len(events[0]["values"]) >= len(MODELS["gdp"]) - 1
    )  # no cash rate here

    def spoil(c: Copy, day: str) -> Copy:
        late = nowcast.from_utc_iso(c.published_at).astimezone(nowcast.AKL).date().isoformat() >= day  # fmt: skip
        return replace(c, points={p: 1000.0 + 37 * (i % 11) for i, p in enumerate(c.points)}) if late else c  # fmt: skip

    for cut in (events[1], events[len(events) // 2], events[-1]):
        dirty = Dataset({k: tuple(spoil(c, cut["day"]) for c in v) for k, v in data.copies.items()})
        got = nowcast._path(dirty, "gdp", "2026-12", cell, NOW)
        before = [e["values"] for e in events if e["day"] < cut["day"]]
        assert [e["values"] for e in got if e["day"] < cut["day"]] == before
        assert got[-1]["values"] != events[-1]["values"]


# --- diagnostics and storing ----------------------------------------------------------------------------------------


def _broken(*args):
    raise RuntimeError("a programming error")


def test_a_broken_diagnostic_is_reported_and_the_others_stand(monkeypatch, caplog):
    monkeypatch.setattr(regimes, "_growth", _broken)
    with caplog.at_level(logging.ERROR):
        out = regimes.analyse(dataset())
    assert out["growth"] is None and out["failed"] == ["growth"] and out["factor"]
    assert "a programming error" in caplog.text  # still there to be found


def test_a_diagnostic_that_is_not_a_number_is_a_failed_one(monkeypatch):
    monkeypatch.setattr(regimes, "_factor", lambda data: [{"month": "2026-11", "value": math.nan}])
    out = regimes.analyse(dataset())
    assert out["factor"] == [] and out["failed"] == ["factor"]
    json.dumps(out, allow_nan=False)


def test_a_broken_diagnostic_does_not_stop_the_nowcasts(conn, monkeypatch):
    seed(conn, cuts=CUTS)
    monkeypatch.setattr(regimes, "_factor", _broken)
    b = EconometricsBuilder(None, evaluation=lambda d, p: once(), now_fn=lambda: NOW)
    assert b.build(conn) == "stored"
    held = store.latest(conn)
    assert {n.target for n in held.nowcasts if n.headline} == set(design.TARGETS)
    assert api_models.run_out(held, []).failed == ["factor"]


def test_regimes_do_not_read_across_a_missing_quarter():
    from tests.research.econometrics.test_regimes import long_economy

    points = long_economy()
    for key in (design.GDP, design.CPI):
        del points[key]["2015-06"]
    data = dataset(points)
    assert regimes._growth(data) is None and regimes._inflation(data) is None


def test_the_first_month_of_the_panel_must_be_held_too():
    points = economy()
    late, other = design.FACTOR_PANEL[:2]
    points[late] = {m: v for m, v in points[late].items() if m >= "2003-05"}
    del points[other]["2003-05"]
    assert regimes._factor(dataset(points)) == []


def test_nowcasts_that_cannot_be_made_leave_no_half_stored_run(conn, monkeypatch):
    """The evaluation used to be stored first, so the page changed to a run without a single nowcast."""
    seed(conn, cuts=CUTS)
    builder().build(conn)
    before = store.latest(conn)
    points = economy()[design.GDP] | {"2026-09": 9.0}
    store_series(conn, "gross-domestic-product", design.GDP, points, published("gross-domestic-product", "2026-09"), name="2026-09b")  # fmt: skip
    with monkeypatch.context() as m:
        m.setattr(nowcast, "nowcasts", _broken)
        assert builder().build(conn) == "failed"
    assert store.latest(conn) == before
    assert builder().build(conn) == "stored" and store.latest(conn).nowcasts


def test_a_row_the_database_refuses_takes_the_run_back_with_it(conn, monkeypatch):
    seed(conn, cuts=CUTS)
    made = nowcast.nowcasts
    monkeypatch.setattr(nowcast, "nowcasts", lambda *a: [replace(n, half_width=0.0) for n in made(*a)])  # fmt: skip
    assert builder().build(conn) == "failed" and store.latest(conn) is None


def test_a_target_without_results_to_judge_by_is_not_tried_again_at_every_visit(conn, monkeypatch):
    seed(conn, cuts=CUTS)
    some = {k: c for k, c in once().items() if k[0] != "unemployment"}
    b = builder(evaluation=lambda d, p: some)
    assert b.build(conn) == "stored"
    monkeypatch.setattr(nowcast, "nowcasts", _broken)
    assert b.build(conn) == "unchanged"


def test_a_benchmark_or_nothing_is_shown():
    """Without its benchmark a model that did not pass must not become the page's figure."""
    cells = {k: replace(c, reference="ar", headline="ar", models={"bridge_cards": replace(c.models["bridge_cards"], status="experimental")})
             for k, c in once().items() if k[0] == "gdp"}  # fmt: skip
    rows = nowcast.nowcasts(dataset(), cells, NOW)
    assert rows and not any(n.headline for n in rows)


def test_the_briefing_does_not_speak_of_models_when_there_is_no_nowcast(conn):
    seed(conn, cuts=CUTS)
    assert builder(evaluation=lambda d, p: {}).build(conn) == "stored"
    assert briefing.why_none(conn, NOW) is None


# --- whole runs -----------------------------------------------------------------------------------------------------


def _from(points: dict[str, Points], first: str) -> dict[str, Points]:
    return {k: {p: v for p, v in s.items() if p >= first} for k, s in points.items()}


def _only(points: dict[str, Points], *keys: str) -> dict[str, Points]:
    return {k: v for k, v in points.items() if k in keys}


def _change(key: str, how: str) -> Callable[[dict[str, Points]], dict[str, Points]]:
    return lambda p: p | {key: DAMAGE[how](p[key])}


# scenario: (the figures, targets that must still have a nowcast on the page)
WHOLE: dict[str, tuple[Callable[[dict[str, Points]], dict[str, Points]], set[str]]] = {
    "complete": (lambda p: p, {"gdp", "cpi", "unemployment"}),
    "no secondary series at all": (lambda p: _only(p, *design.TARGETS.values()), {"gdp", "cpi", "unemployment"}),
    "prices without components": (lambda p: _only(p, design.CPI, design.FUEL), {"cpi"}),
    "no GDP": (_change(design.GDP, "absent"), {"cpi", "unemployment"}),
    "no CPI": (_change(design.CPI, "absent"), {"gdp", "unemployment"}),
    "one GDP figure": (_change(design.GDP, "one figure"), {"cpi", "unemployment"}),
    "GDP of zero": (_change(design.GDP, "all zero"), {"gdp", "cpi", "unemployment"}),
    "CPI of zero": (_change(design.CPI, "all zero"), {"gdp", "unemployment"}),
    "unemployment never moves": (_change(design.UNEMPLOYMENT, "never changes"), {"gdp", "cpi", "unemployment"}),
    "GDP with a gap": (_change(design.GDP, "gap just before the end"), {"gdp", "cpi", "unemployment"}),
    "CPI with a gap": (_change(design.CPI, "gap just before the end"), {"gdp", "cpi", "unemployment"}),
    "everything ends with the development years": (
        lambda p: {k: {q: v for q, v in s.items() if q <= "2021-12"} for k, s in p.items()}, {"gdp", "cpi", "unemployment"}),
    "everything begins after them": (lambda p: _from(p, "2022-03"), set()),
    "everything begins in 2017": (lambda p: _from(p, "2017-03"), set()),
}  # fmt: skip


@cache
def _short(name: str):
    """The real loop over the last development and first later quarters: enough to cross every stage."""
    data = dataset({k: v for k, v in WHOLE[name][0](economy()).items() if v})
    held = [r for t in design.TARGETS for r in backtest.run(data, (t,), first="2021-06", last="2022-03")]  # fmt: skip
    return data, evaluate.evaluate(held, labels=evaluate.condition_labels(data))


@pytest.mark.parametrize("name", WHOLE)
def test_a_whole_run_goes_through_every_stage(conn, name):
    points, must = WHOLE[name][0](economy()), WHOLE[name][1]
    seed(conn, {k: v for k, v in points.items() if v})
    b = EconometricsBuilder(None, evaluation=lambda d, p: _short(name)[1], now_fn=lambda: NOW)
    assert b.build(conn) == "stored"
    held = store.latest(conn)
    assert held.regimes["failed"] == []
    shown = [n for n in held.nowcasts if n.headline]
    assert must <= {n.target for n in shown}
    assert all(math.isfinite(n.value) and n.status == "benchmark" for n in shown)
    page = api_models.run_out(held, [api_models.nowcast_out(n, held, None, None) for n in shown])
    json.dumps(page.model_dump(), allow_nan=False)
    for n in shown:
        assert n.detail["path"][-1]["value"] == pytest.approx(n.value)


def test_a_cell_counts_its_own_quarters():
    """The averages need eight forecasts, so their counts cannot say how many quarters there were."""
    c = evaluate.evaluate(records(base(), quarters=design.quarter_range("2021-06", "2022-09")))["gdp", "h2"]  # fmt: skip
    out = api_models.cell_out("gdp", "h2", c)
    assert (out.development_n, out.holdout_n) == (3, 3) and out.models[0].n is None


def test_an_ensemble_needs_every_member():
    """A combination of whichever models are left would be another model in every quarter."""
    data = damaged(design.FACTOR_PANEL[3], "absent")
    got = backtest.run(data, ("gdp",), first="2021-12", last="2021-12")
    names = {r.model for r in got}
    assert "dfm" not in names and "bridge_cards" in names and not names & ENSEMBLES.keys()


def test_the_training_window_of_a_variant_is_the_one_its_steps_are_counted_on():
    got = backtest.run(dataset(), ("cpi",), models=("mean",), first="2021-12", last="2021-12", rows=40, outliers=None)  # fmt: skip
    assert {r.steps for r in got} == {1, 2}


def test_every_model_of_the_design_is_defined_for_a_full_set():
    f = Frame(nowcast._newest(dataset(), date(2026, 12, 28)), "cpi", "2026-12")
    assert math.isfinite(forecast("seasonal_last", f).value)
