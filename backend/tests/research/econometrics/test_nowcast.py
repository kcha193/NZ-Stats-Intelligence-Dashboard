"""Live nowcasts, their revision path, what is stored, and when it is worked out again. SYNTHETIC figures."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import cache

import pytest

from nzstats.research.econometrics import backtest, design, evaluate, nowcast, store
from nzstats.research.econometrics.builder import EconometricsBuilder
from nzstats.research.econometrics.data import load
from nzstats.stats.periods import add_months
from tests.research.econometrics.support import NOW, dataset, economy, published, seed
from tests.signals.support import store_series

CUTS = {
    "electronic-card-transactions": ("2026-09", "2026-10", "2026-11"),
    "gross-domestic-product": ("2026-06", "2026-09"),
}
FEW = ("mean", "last", "mean4", "ar", "bridge_cards", "bridge_fuel")


def quick(data, prospective):
    """The real loop and rules, on a few models, to keep the tests short."""
    records = [r for t in design.TARGETS for r in backtest.run(data, (t,), models=tuple(m for m in FEW if m in backtest.MODELS[t]), last="2026-09")]  # fmt: skip
    return evaluate.evaluate(records, prospective=prospective)


@cache
def once():
    return quick(dataset(), {})


def ready(data, prospective):
    """For tests that are not about the evaluation: one made earlier."""
    return once()


@pytest.fixture(scope="module")
def cells():
    return once()


def builder(now=NOW, evaluation=ready) -> EconometricsBuilder:
    return EconometricsBuilder(None, evaluation=evaluation, study=lambda data: {"growth": None, "inflation": None, "factor": []}, now_fn=lambda: now)  # fmt: skip


# --- which quarters, which origin -----------------------------------------------------------------------------------


def test_the_quarter_in_progress_and_its_origin():
    assert nowcast.live_quarters(dataset(), "gdp", NOW) == [("2026-12", "h2")]


def test_two_quarters_are_open_between_a_quarters_end_and_its_release():
    later = datetime(2027, 1, 10, tzinfo=UTC)
    assert nowcast.live_quarters(dataset(), "gdp", later) == [("2026-12", "h2"), ("2027-03", "h0")]


def test_labour_figures_for_the_quarter_mark_the_last_origin_of_gdp():
    points = economy()
    for key in design.CARD_SERIES:
        points[key]["2026-12"] = points[key]["2026-11"]
    assert nowcast.live_quarters(dataset(points), "gdp", datetime(2027, 1, 28, tzinfo=UTC))[0] == ("2026-12", "h3")  # fmt: skip
    for key in (design.EMPLOYED, design.UNEMPLOYMENT, design.WAGES):
        points[key]["2026-12"] = points[key]["2026-09"]
    assert nowcast.live_quarters(dataset(points), "gdp", datetime(2027, 2, 5, tzinfo=UTC))[0] == ("2026-12", "h4")  # fmt: skip


def test_a_release_missing_for_months_gives_a_plain_benchmark_without_an_interval(cells):
    points = economy()
    points[design.GDP] = {q: v for q, v in points[design.GDP].items() if q <= "2025-12"}
    rows = [n for n in nowcast.nowcasts(dataset(points), cells, NOW) if n.target == "gdp"]
    assert {n.quarter for n in rows} == {"2026-03", "2026-06", "2026-09", "2026-12"}
    late = [n for n in rows if n.quarter == "2026-12"]
    assert all(n.half_width is None and n.status in ("benchmark", "experimental") for n in late)
    assert [n.status for n in late if n.headline] == ["benchmark"]


def test_one_nowcast_is_shown_for_each_open_quarter(cells):
    rows = nowcast.nowcasts(dataset(), cells, datetime(2027, 1, 10, tzinfo=UTC))
    shown = [(n.target, n.quarter) for n in rows if n.headline]
    assert sorted(shown) == sorted((t, q) for t in design.TARGETS for q in ("2026-12", "2027-03"))


def test_annual_inflation_extends_the_published_index(cells):
    points = economy()
    rows = nowcast.nowcasts(dataset(points), cells, datetime(2027, 1, 10, tzinfo=UTC))
    index = points[design.CPI]
    a, b = (next(n for n in rows if (n.target, n.quarter, n.model) == ("cpi", q, "mean4")) for q in ("2026-12", "2027-03"))  # fmt: skip
    december = index["2026-09"] * (1 + a.value / 100)
    assert a.annual == pytest.approx(100 * (december / index["2025-12"] - 1))
    assert b.annual == pytest.approx(100 * (december * (1 + b.value / 100) / index["2026-03"] - 1))


def test_an_ensemble_says_what_each_model_added(cells):
    data = dataset()
    rows = nowcast.nowcasts(data, evaluate.evaluate(backtest.run(data, ("unemployment",), last="2026-09")), NOW)  # fmt: skip
    ens = next(n for n in rows if n.model == "ens_weighted")
    values = {n.model: n.value for n in rows if n.target == "unemployment"}
    assert sum(w * values[m] for m, w in ens.detail["weights"].items()) == pytest.approx(ens.value)


# --- the path -------------------------------------------------------------------------------------------------------


def test_the_path_ends_at_the_nowcast_and_each_step_names_its_release(conn: sqlite3.Connection, cells):  # fmt: skip
    seed(conn, cuts=CUTS)
    data = load(conn, NOW)
    path = next(p for p in nowcast.paths(data, NOW) if p["target"] == "gdp" and p["quarter"] == "2026-12")  # fmt: skip
    live = {n.model: n.value for n in nowcast.nowcasts(data, cells, NOW) if n.target == "gdp"}
    assert path["events"][-1]["values"]["bridge_cards"] == pytest.approx(live["bridge_cards"])
    named = [r for e in path["events"] for r in e["releases"]]
    assert named.count("electronic-card-transactions") == 3 and "gross-domestic-product" in named
    assert path["events"][0]["releases"] == [] and path["events"][0]["day"] == "2026-10-01"
    days = [e["day"] for e in path["events"]]
    assert days == sorted(set(days))


def test_a_corrected_release_is_a_step_of_its_own(conn: sqlite3.Connection, cells):
    """A correction keeps the release's date, so it is dated by the day this project stored it."""
    seed(conn, cuts=CUTS)
    slug, key = "gross-domestic-product", design.GDP
    points = economy()[key]
    fixed = points | {"2026-09": points["2026-09"] + 2.0}
    store_series(
        conn,
        slug,
        key,
        fixed,
        published(slug, "2026-09"),
        captured=datetime(2026, 12, 22, tzinfo=UTC),
        name="2026-09",
    )
    data = load(conn, NOW)
    events = next(p for p in nowcast.paths(data, NOW) if p["target"] == "gdp" and p["quarter"] == "2026-12")["events"]  # fmt: skip
    live = {n.model: n.value for n in nowcast.nowcasts(data, cells, NOW) if n.target == "gdp"}
    at = [e["day"] for e in events].index("2026-12-22")
    assert (events[at]["releases"], events[at]["corrected"]) == ([], [slug])
    assert events[at]["values"]["last"] == pytest.approx(events[at - 1]["values"]["last"] + 2.0)
    assert events[-1]["values"]["last"] == pytest.approx(live["last"])
    assert [e["day"] for e in events if e["corrected"]] == ["2026-12-22"]


def test_an_earlier_step_does_not_weigh_models_by_a_result_that_came_later(conn: sqlite3.Connection):  # fmt: skip
    """The September result comes out during the December quarter. Before that day its error is unknown."""
    slug = "labour-market-statistics"
    seed(conn, cuts=CUTS | {slug: ("2026-06", "2026-09")})
    data = load(conn, NOW)
    cell = evaluate.evaluate(backtest.run(data, ("unemployment",), last="2026-09"))["unemployment", "h2"]  # fmt: skip
    spoiled = {**cell.errors, "ar": {**cell.errors["ar"], "2026-09": 1000.0}}
    a, b = (nowcast._path(data, "unemployment", "2026-12", c, NOW) for c in (cell, replace(cell, errors=spoiled)))  # fmt: skip
    out = next(i for i, e in enumerate(a) if slug in e["releases"])
    for kind in ("ens_weighted", "ens_shrunk"):
        before, after = ([e["values"][kind] for e in p] for p in (a, b))
        assert out > 0 and before[:out] == after[:out]
        assert before[out] != after[out]  # from its own day on, it counts


def test_the_same_figures_stored_again_are_not_a_correction(conn: sqlite3.Connection):
    seed(conn, cuts=CUTS)
    slug, key = "gross-domestic-product", design.GDP
    store_series(
        conn,
        slug,
        key,
        economy()[key],
        published(slug, "2026-09"),
        captured=datetime(2026, 12, 22, tzinfo=UTC),
        name="2026-09",
    )
    path = next(p for p in nowcast.paths(load(conn, NOW), NOW) if p["target"] == "gdp" and p["quarter"] == "2026-12")  # fmt: skip
    assert not any(e["corrected"] for e in path["events"])


# --- storing --------------------------------------------------------------------------------------------------------


def test_nothing_is_worked_out_twice_for_the_same_figures(conn):
    seed(conn, cuts=CUTS)
    calls = []

    def counted(data, prospective):
        calls.append(1)
        return once()

    b = builder(evaluation=counted)
    assert b.build(conn) == "stored" and b.build(conn) == "unchanged"
    assert len(calls) == 1 and conn.execute("SELECT COUNT(*) FROM research_econ_run").fetchone()[0] == 1  # fmt: skip


def test_a_new_quarter_adds_its_nowcast_without_a_new_evaluation(conn):
    seed(conn, cuts=CUTS)
    assert builder().build(conn) == "stored"
    before = conn.execute("SELECT COUNT(*) FROM research_econ_nowcast").fetchone()[0]
    assert builder(datetime(2027, 1, 5, tzinfo=UTC)).build(conn) == "stored"
    quarters = {r[0] for r in conn.execute("SELECT DISTINCT quarter FROM research_econ_nowcast WHERE target='gdp'")}  # fmt: skip
    assert quarters == {"2026-12", "2027-03"}
    assert conn.execute("SELECT COUNT(*) FROM research_econ_run").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM research_econ_nowcast").fetchone()[0] > before


def test_a_corrected_release_makes_a_new_nowcast_and_keeps_the_old_one(conn):
    seed(conn, cuts=CUTS)
    b = builder()
    b.build(conn)
    points = economy()
    points[design.GDP]["2026-09"] += 1.0

    when = published("gross-domestic-product", "2026-09")
    store_series(conn, "gross-domestic-product", design.GDP, points[design.GDP], when, name="2026-09b")  # fmt: skip
    assert b.build(conn) == "stored"
    rows = conn.execute("SELECT value FROM research_econ_nowcast WHERE target='gdp' AND quarter='2026-12' AND model='last' ORDER BY id").fetchall()  # fmt: skip
    assert len(rows) == 2 and rows[1][0] == pytest.approx(rows[0][0] + 1.0)


def test_stored_rows_cannot_change(conn):
    seed(conn, cuts=CUTS)
    builder().build(conn)
    for sql in ("UPDATE research_econ_nowcast SET value = 9", "DELETE FROM research_econ_nowcast",
                "UPDATE research_econ_run SET payload = '{}'", "DELETE FROM research_econ_run"):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute(sql)


def test_a_failure_keeps_the_last_run_and_is_recorded(conn):
    seed(conn, cuts=CUTS)
    builder().build(conn)
    points = economy()

    store_series(conn, "gross-domestic-product", design.GDP, points[design.GDP] | {"2026-09": 9.0},
                 published("gross-domestic-product", "2026-09"), name="2026-09b")  # fmt: skip

    def broken(data, prospective):
        raise RuntimeError("no")

    b = builder(evaluation=broken)
    assert b.source(conn, NOW, threading.Event()) == (0, [{"key": "econometrics", "outcome": "failed", "error_class": "unexpected"}])  # fmt: skip
    assert store.latest(conn) is not None
    assert conn.execute("SELECT outcome FROM research_econ_check").fetchone()[0] == "failed"


@pytest.mark.parametrize("keep", [(), (design.CPI,), (design.GDP, design.CARDS)])
def test_an_empty_or_half_filled_database_is_no_failure(conn, keep):
    seed(conn, {k: v for k, v in economy().items() if k in keep})
    outcome = builder(evaluation=quick).build(conn)
    assert outcome == ("stored" if keep else "no_data")


def test_what_is_stored_can_be_read_back(conn):
    seed(conn, cuts=CUTS)
    builder().build(conn)
    run = store.latest(conn)
    assert run.cells["gdp", "h2"].reference in ("mean", "last", "mean4", "ar")
    assert {n.target for n in run.nowcasts if n.headline} == set(design.TARGETS)


# --- prospective evidence -------------------------------------------------------------------------------------------


def test_a_stored_nowcast_counts_only_if_made_before_the_result(conn):
    seed(conn, cuts=CUTS)
    builder().build(conn)
    points = economy()
    points[design.GDP]["2026-12"] = 1.5
    assert store.prospective(conn, load(conn, NOW)) == {}
    seed_gdp(conn, points)
    after = datetime(2027, 4, 1, tzinfo=UTC)
    got = store.prospective(conn, load(conn, after))
    made = conn.execute("SELECT value FROM research_econ_nowcast WHERE target='gdp' AND quarter='2026-12' AND model='mean'").fetchone()[0]  # fmt: skip
    assert got["gdp", "h2", "mean"] == {"2026-12": pytest.approx(made - 1.5)}


def test_a_nowcast_made_after_the_result_is_no_evidence(conn):
    seed(conn, cuts=CUTS)
    late = datetime(2027, 6, 1, tzinfo=UTC)
    builder(late).build(
        conn
    )  # written late, although the quarter was still open in the figures held
    points = economy()
    points[design.GDP]["2026-12"] = 1.5
    seed_gdp(conn, points)
    assert ("gdp", "h2", "mean") not in store.prospective(conn, load(conn, late + timedelta(days=1)))  # fmt: skip


def seed_gdp(conn, points):

    when = published("gross-domestic-product", "2026-12")
    store_series(conn, "gross-domestic-product", design.GDP, points[design.GDP], when, name="2026-12")  # fmt: skip


def test_quarters_are_consecutive():
    assert add_months("2026-12", 3) == "2027-03"
