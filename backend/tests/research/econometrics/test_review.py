"""Defects found by an independent review of the whole phase, each with the state of the figures that showed it. SYNTHETIC."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.config import load_settings
from nzstats.research.briefing import nowcasts as briefing
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.econometrics import (
    api,
    api_models,
    design,
    evaluate,
    features,
    nowcast,
    store,
)
from nzstats.research.econometrics.data import Copy, Dataset, load
from nzstats.research.econometrics.errors import NotEnoughData
from nzstats.research.econometrics.nowcast import Nowcast
from nzstats.store.db import connect, migrate
from tests.research.econometrics.support import NOW, dataset, economy, seed
from tests.research.econometrics.test_api import BASE, LOCAL
from tests.research.econometrics.test_nowcast import CUTS, builder, once, seed_gdp
from tests.research.econometrics.test_robustness import READS, live

NO_REGIMES = {"growth": None, "inflation": None, "factor": []}


def passing(cell: evaluate.Cell, *models: str) -> evaluate.Cell:
    """The same cell, as if these models had passed every test on past data."""
    marked = {m: replace(r, status="candidate") if m in models else r for m, r in cell.models.items()}  # fmt: skip
    return replace(cell, models=marked, headline=evaluate.headline(marked, cell.reference))


# --- the origin a nowcast is judged at ------------------------------------------------------------------------------


def test_a_second_month_of_cards_does_not_outrun_the_last_result():
    """From about 12 to 17 December two months of cards are out and GDP for September is not. The tests at two months knew it."""
    points = economy()
    del points[design.GDP]["2026-09"]
    now = datetime(2026, 12, 14, tzinfo=UTC)
    assert nowcast.live_quarters(dataset(points), "gdp", now) == [("2026-09", "h4"), ("2026-12", "h1")]  # fmt: skip
    rows = nowcast.nowcasts(dataset(points), once(), now)
    assert rows and all(n.detail["usual_gap"] for n in rows if n.target == "gdp")


@pytest.mark.parametrize("target", design.TARGETS)
def test_no_origin_assumes_a_result_that_is_not_held(target):
    points = economy()
    key = design.TARGETS[target]
    for last in ("2026-09", "2026-06"):
        held = points | {key: {q: v for q, v in points[key].items() if q <= last}}
        for quarter, horizon in nowcast.live_quarters(dataset(held), target, NOW):
            day = design.origin_day(target, quarter, horizon)
            assumed = max(q for q in points[key] if design.available_on(key, q) <= day)
            assert assumed <= last or horizon == "h0"


# --- which model is shown -------------------------------------------------------------------------------------------


@pytest.fixture()
def two_passed():
    """`dfm` leads. It reads fuel cards, and `bridge_cards` does not."""
    cell = passing(once()["gdp", "h2"], "bridge_cards")
    bridge = cell.models["bridge_cards"]
    models = cell.models | {"dfm": replace(bridge, model="dfm", calm=replace(bridge.calm, rmse=bridge.calm.rmse / 2))}  # fmt: skip
    return {**once(), ("gdp", "h2"): replace(cell, models=models, headline="dfm")}


def _without_a_fuel_month():
    points = economy()
    del points[design.FUEL]["2026-10"]
    return points


def test_the_next_model_that_passed_is_shown_when_the_first_cannot_be_worked_out(two_passed):
    whole = {n.model for n in nowcast.nowcasts(dataset(), two_passed, NOW) if n.headline and n.target == "gdp"}  # fmt: skip
    assert whole == {"dfm"}
    rows = nowcast.nowcasts(dataset(_without_a_fuel_month()), two_passed, NOW)
    (shown,) = [n for n in rows if n.headline and n.target == "gdp"]
    assert (shown.model, shown.status) == ("bridge_cards", "candidate")


def _stored(conn, cells, model, status):
    seed(conn, cuts=CUTS)
    row = Nowcast("gdp", "2026-12", "h2", model, status, True, 0.5, None, None, {"base": 0.5, "contributions": {}, "usual_gap": False, "path": [], "steps": 3})  # fmt: skip
    store.save_run(conn, load(conn, NOW).fingerprint, cells, NO_REGIMES, {}, 1.0, NOW, [row])


def test_the_briefing_does_not_say_none_passed_when_one_did_but_could_not_be_used(conn, two_passed):  # fmt: skip
    _stored(conn, two_passed, "mean", "benchmark")
    assert briefing.why_none(conn, NOW) == briefing.NOT_USABLE


def test_the_briefing_says_none_passed_when_none_did(conn):
    cells = {k: passing(c) for k, c in once().items()}
    plain = {k: replace(c, models={m: replace(r, status="experimental") for m, r in c.models.items()}) for k, c in cells.items()}  # fmt: skip
    _stored(conn, plain, "mean", "benchmark")
    assert briefing.why_none(conn, NOW) == briefing.NOTHING_PASSED


# --- evidence -------------------------------------------------------------------------------------------------------


def test_a_quarter_whose_own_release_was_never_stored_is_no_evidence(conn):
    """The release of December was missed. The next one carries it, so its day says nothing about when December came out."""
    seed(conn, cuts=CUTS)
    builder().build(conn)
    points = economy()
    points[design.GDP] |= {"2026-12": 1.5, "2027-03": 0.4}
    seed_gdp(conn, points)
    got = store.prospective(conn, load(conn, datetime(2027, 7, 1, tzinfo=UTC)))
    assert not [k for k, v in got.items() if k[0] == "gdp" and "2026-12" in v]


# --- gaps -----------------------------------------------------------------------------------------------------------


def test_one_old_gap_in_unemployment_does_not_take_every_model():
    points = economy()
    del points[design.UNEMPLOYMENT]["2009-06"]
    assert {"last", "ar", "bridge_cards"} <= set(live(dataset(points), "unemployment"))


def test_a_gap_in_unemployment_at_the_forecast_is_still_refused():
    points = economy()
    del points[design.UNEMPLOYMENT]["2026-06"]
    assert "bridge_cards" not in live(dataset(points), "unemployment")


def test_the_page_says_which_figures_a_nowcast_learned_from(conn):
    points = economy()
    points[design.GDP] = {q: v for q, v in points[design.GDP].items() if q >= "2008-03"}
    seed(conn, points)
    data = load(conn, NOW)
    rows = [n for n in nowcast.nowcasts(data, once(), NOW) if n.target == "gdp" and n.headline]
    store.save_run(conn, data.fingerprint, once(), NO_REGIMES, {"series": [], "real_time": {}}, 1.0, NOW, rows)  # fmt: skip
    shown = api_models.nowcast_out(rows[0], store.latest(conn), None, None)
    assert (shown.training.first, shown.training.last) == ("2008-03", "2026-09")


# --- figures that go back to an earlier state -----------------------------------------------------------------------


def test_the_run_of_the_figures_held_now_is_the_one_shown(conn):
    seed(conn, cuts=CUTS)
    now_held = load(conn, NOW).fingerprint
    store.save_run(conn, now_held, once(), NO_REGIMES, {}, 1.0, NOW)
    store.save_run(conn, "f" * 64, once(), NO_REGIMES, {}, 1.0, NOW)
    assert store.latest(conn).fingerprint == "f" * 64
    assert store.current(conn, NOW).fingerprint == now_held


def test_a_run_of_other_figures_is_shown_until_there_is_one_of_these(conn):
    seed(conn, cuts=CUTS)
    assert store.current(conn, NOW) is None
    store.save_run(conn, "f" * 64, once(), NO_REGIMES, {}, 1.0, NOW)
    assert store.current(conn, NOW).fingerprint == "f" * 64


# --- second round: old inputs ---------------------------------------------------------------------------------------


def test_the_series_of_each_column_are_the_ones_it_reads():
    assert {k: set(v) for k, v in features.SERIES_OF.items()} == READS


def _shown(points, target, horizon, model):
    """(the row shown, the row of `model`), as if only `model` had passed."""
    cells = {**once(), (target, horizon): passing(once()[target, horizon], model)}
    rows = [n for n in nowcast.nowcasts(dataset(points), cells, NOW) if n.target == target and n.quarter == "2026-12"]  # fmt: skip
    return next(n for n in rows if n.headline), next(n for n in rows if n.model == model)


def test_a_model_on_older_inputs_than_it_was_tested_with_is_not_shown_as_passed():
    points = economy()
    shown, own = _shown(points, "cpi", "h2", "bridge_fuel")
    assert (shown.model, own.status, own.half_width is not None) == ("bridge_fuel", "candidate", True)  # fmt: skip
    points[design.FUEL] = {m: v for m, v in points[design.FUEL].items() if m <= "2026-06"}
    shown, own = _shown(points, "cpi", "h2", "bridge_fuel")
    assert shown.status == "benchmark" and shown.half_width is not None
    assert (own.status, own.half_width, own.detail["usual_gap"]) == ("experimental", None, False)


def test_an_old_series_that_a_model_does_not_read_changes_nothing_for_it():
    points = economy()
    points[design.EMPLOYED] = {q: v for q, v in points[design.EMPLOYED].items() if q <= "2024-12"}
    shown, _ = _shown(points, "cpi", "h2", "bridge_fuel")
    assert (shown.model, shown.status) == ("bridge_fuel", "candidate")


def test_an_ensemble_is_as_old_as_its_oldest_member():
    points = economy()
    points[design.EMPLOYED] = {q: v for q, v in points[design.EMPLOYED].items() if q <= "2024-12"}
    data = dataset(points)
    assert not nowcast.up_to_date(data, "gdp", "2026-12", "h2", "ens_mean")
    assert nowcast.up_to_date(dataset(), "gdp", "2026-12", "h2", "ens_mean")
    assert nowcast.up_to_date(data, "gdp", "2026-12", "h2", "bridge_cards")


# --- second round: evidence and history -----------------------------------------------------------------------------


def _copy(i, name, stored, points):
    return Copy(i, name, "2027-03-20T00:00:00Z", stored, points)


def test_a_first_figure_stays_the_first_after_a_correction_is_taken_back(conn):
    """A, then a correction B, then A again: copies come in the order they were last put in use."""
    seed(conn, cuts=CUTS)
    builder().build(conn)
    data, points = load(conn, NOW), economy()[design.GDP]
    a = _copy(1, "march", "2027-03-20T01:00:00Z", points | {"2026-12": 1.5})
    b = _copy(2, "march", "2027-03-21T01:00:00Z", points | {"2026-12": 9.0})
    plain, back = (Dataset({**data.copies, design.GDP: (*data.copies[design.GDP], *c)}) for c in ((a, b), (b, a)))  # fmt: skip
    assert store.prospective(conn, plain)["gdp", "h2", "mean"]
    assert store.prospective(conn, back) == store.prospective(conn, plain)
    events = nowcast._path(back, "gdp", "2027-03", nowcast._any_cell("gdp"), datetime(2027, 4, 1, tzinfo=UTC))  # fmt: skip
    assert not [e for e in events if set(e["releases"]) & set(e["corrected"])]


def test_a_nowcast_not_made_as_tested_is_no_evidence_for_the_origin(conn):
    row = Nowcast("gdp", "2026-12", "h2", "mean", "benchmark", True, 0.5, None, None, {"as_tested": False})  # fmt: skip
    seed(conn, cuts=CUTS)
    data = load(conn, NOW)
    store.save_run(conn, data.fingerprint, once(), NO_REGIMES, {}, 1.0, NOW, [row, replace(row, model="last", detail={"as_tested": True})])  # fmt: skip
    out = _copy(9, "march", "2027-03-20T01:00:00Z", economy()[design.GDP] | {"2026-12": 1.5})
    later = Dataset({**data.copies, design.GDP: (*data.copies[design.GDP], out)})
    assert set(store.prospective(conn, later)) == {("gdp", "h2", "last")}


@pytest.fixture()
def went_back(tmp_path):
    """Figures A, then B, then A again. Run 1 is of A, run 2 of B."""
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path)})
    conn = connect(settings.db_path)
    migrate(conn)
    seed(conn, cuts=CUTS)
    b = builder()
    assert b.build(conn) == "stored"
    first = store.latest(conn)
    other = [replace(n, value=n.value + 1) for n in first.nowcasts]
    store.save_run(conn, "f" * 64, {}, NO_REGIMES, first.data, 1.0, NOW, other)
    return settings, conn, first


def test_the_page_and_its_backtest_belong_to_the_figures_held(went_back, monkeypatch):
    settings, _, first = went_back
    monkeypatch.setattr(api, "utc_now", lambda: NOW)
    page = TestClient(create_app(settings, routers=[internal_drafts_router(enabled=True, registry=dict)]))  # fmt: skip
    body = page.get(BASE, headers=LOCAL).json()["run"]
    assert body["id"] == first.id
    assert all(n["previous"]["value"] == pytest.approx(n["value"] + 1) for n in body["nowcasts"])
    read = []
    monkeypatch.setattr(store, "read", lambda c, run_id: read.append(run_id))
    url = BASE + "/backtest/gdp/h2"
    assert page.get(url, headers=LOCAL, params={"run": 99}).status_code == 404 and read == [99]


def test_a_new_quarter_is_added_to_the_run_of_the_figures_held(went_back):
    _, conn, first = went_back
    assert builder(datetime(2027, 1, 5, tzinfo=UTC)).build(conn) == "stored"
    assert "2027-03" in {n.quarter for n in store.read(conn, first.id).nowcasts}


# --- second round: values that cannot be ----------------------------------------------------------------------------


def test_a_price_level_of_zero_gives_no_annual_inflation():
    index = {"2025-12": 100.0, "2026-09": 0.0}
    assert nowcast._annual(index, "2026-12", {"2026-12": 1.0}) is None


def test_only_prices_may_lack_the_quarter_of_the_tax_rise():
    points = economy()
    last = {q: v for q, v in points[design.UNEMPLOYMENT].items() if q <= "2011-03" and q != "2010-12"}  # fmt: skip
    f = features.Frame(dataset(points | {design.UNEMPLOYMENT: last}).known(NOW.date()), "unemployment", "2011-06")  # fmt: skip
    with pytest.raises(NotEnoughData):
        f.column("last")


# --- third round: neither older nor newer than the tests ------------------------------------------------------------


def _cut_to(**last):
    """The synthetic economy with some series ending earlier."""
    points = economy()
    for name, end in last.items():
        key = getattr(design, name)
        points[key] = {p: v for p, v in points[key].items() if p <= end}
    return dataset(points)


@pytest.mark.parametrize(
    ("target", "model", "series", "full", "short"),
    [
        ("cpi", "bridge_fuel", "FUEL", "2026-11", "2026-10"),
        ("gdp", "ridge", "EMPLOYED", "2026-09", "2026-06"),
        ("cpi", "bridge_multi", "FOOD", "2026-09", "2026-06"),
        ("cpi", "ridge", "WAGES", "2026-09", "2026-06"),
        ("gdp", "ridge_wide", "CASH_RATE", "2026-09", "2026-06"),
        ("gdp", "ridge_wide", "MIGRATION", "2026-10", "2026-09"),
    ],
)
def test_one_period_short_is_already_older_than_the_tests(target, model, series, full, short):
    assert nowcast.up_to_date(_cut_to(**{series: full}), target, "2026-12", "h2", model)
    assert not nowcast.up_to_date(_cut_to(**{series: short}), target, "2026-12", "h2", model)


def _rows(data, now, target):
    return {(n.quarter, n.model): n for n in nowcast.nowcasts(data, once(), now) if n.target == target}  # fmt: skip


def test_a_nowcast_with_more_cards_than_its_origin_had_is_not_its_evidence():
    """Judged at one month of cards because September GDP is not out, but it read two."""
    ahead = _rows(_cut_to(GDP="2026-06"), datetime(2026, 12, 14, tzinfo=UTC), "gdp")
    bridge, rule = ahead["2026-12", "bridge_cards"], ahead["2026-12", "mean"]
    assert (bridge.horizon, bridge.detail["usual_gap"], bridge.detail["as_tested"]) == ("h1", True, False)  # fmt: skip
    assert rule.detail["as_tested"]  # it reads GDP alone
    exact = _rows(_cut_to(GDP="2026-06", CARDS="2026-10"), datetime(2026, 12, 1, tzinfo=UTC), "gdp")
    assert exact["2026-12", "bridge_cards"].detail["as_tested"]


def test_a_nowcast_with_a_newer_result_than_its_origin_had_is_not_its_evidence():
    """The tests at the start of a quarter are two quarters from the last unemployment rate. In November it is one."""
    start = _rows(_cut_to(UNEMPLOYMENT="2026-06", CARDS="2026-08"), datetime(2026, 10, 5, tzinfo=UTC), "unemployment")  # fmt: skip
    later = _rows(_cut_to(CARDS="2026-09"), datetime(2026, 11, 6, tzinfo=UTC), "unemployment")
    assert start["2026-12", "last"].horizon == later["2026-12", "last"].horizon == "h0"
    assert start["2026-12", "last"].detail["as_tested"]
    assert not later["2026-12", "last"].detail["as_tested"]


@pytest.mark.parametrize(("gdp", "origin"), [("2026-09", "h2"), ("2026-06", "h1"), ("2020-03", "h2")])  # fmt: skip
def test_unemployment_waits_for_the_gdp_its_tests_knew(gdp, origin):
    """GDP is an input here. A week without it costs one origin; GDP missing for years costs only the models that read it."""
    data = _cut_to(GDP=gdp)
    assert nowcast.live_quarters(data, "unemployment", NOW) == [("2026-12", origin)]
    assert nowcast.up_to_date(data, "unemployment", "2026-12", origin, "ridge") is (gdp > "2026")


def test_a_run_number_the_database_cannot_hold_is_refused(went_back):
    settings, _, _ = went_back
    page = TestClient(create_app(settings, routers=[internal_drafts_router(enabled=True, registry=dict)]))  # fmt: skip
    got = page.get(BASE + "/backtest/gdp/h2", headers=LOCAL, params={"run": 2**63})
    assert got.status_code == 422
