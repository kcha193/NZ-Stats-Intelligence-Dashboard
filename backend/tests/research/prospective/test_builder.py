"""The step of the on-open check: what it stores, when it stores nothing, and what it says of its own inputs. SYNTHETIC."""

import json
import sqlite3
import threading
from datetime import UTC, datetime

import pytest

from nzstats.research.econometrics import design as econ
from nzstats.research.inflation import design
from nzstats.research.prospective import archive
from tests.research.econometrics.support import NOW, published
from tests.research.inflation.support import monthly, seed_prices, visible
from tests.research.inflation.support import published as price_day
from tests.research.prospective.support import (
    exploratory,
    forecasts,
    nowcasts,
    points,
    store_figures,
)
from tests.signals.support import store_series


@pytest.fixture
def built(conn: sqlite3.Connection, tmp_path):
    store_figures(conn)
    assert nowcasts(tmp_path).build(conn) == "stored"
    assert forecasts().build(conn) == "stored"
    return conn


def test_every_open_quarter_gets_a_forecast_from_every_model(built):
    rows = archive.rows(built)
    cpi = [r for r in rows if r.target == "cpi"]
    assert {r.quarter for r in cpi} == {"2026-12"} and {r.horizon for r in cpi} == {"h2"}
    assert {r.model for r in cpi} == {*design.FROZEN, *design.MODELS}
    assert {r.target for r in rows} == {"gdp", "cpi", "unemployment"}
    assert [sum(r.shown for r in rows if r.target == t) for t in econ.TARGETS] == [1, 1, 1]
    assert all(r.counts and r.reason is None for r in rows)
    assert all(r.annual is not None for r in cpi)


def test_the_state_names_every_copy_it_read(built):
    state = archive.read_state(built, 1)
    assert state.cutoff == max(i["published_at"] for i in state.inputs.values())
    assert state.inputs[design.PREFIX + "food"]["last"] == "2026-11"
    vintages = {r[0] for r in built.execute("SELECT id FROM vintage")}
    assert {i["vintage"] for i in state.inputs.values()} <= vintages
    assert state.payload["exploratory"]["primary"][0]["hypothesis"] == "H1"
    assert {v["slug"] for v in state.payload["vintages"]} >= {"selected-price-indexes"}


def test_the_frozen_models_give_what_phase_5b_gave(built):
    stored = {(r[0], r[1]): r[2] for r in built.execute("SELECT target, model, value FROM research_econ_nowcast")}  # fmt: skip
    ours = {(r.target, r.model): r.value for r in archive.rows(built)}
    same = stored.keys() & ours.keys()
    assert len(same) > 10
    for key in same:
        assert ours[key] == stored[key]


def test_a_forecast_carries_its_parts_and_events(built):
    rows = {(r.target, r.model): r for r in archive.rows(built)}
    parts = rows["cpi", "components"].extra["parts"]
    total = sum(p["share"] * p["change"] for p in parts["parts"]) + parts["rest_share"] * parts["rest_change"]  # fmt: skip
    assert total / 100 == pytest.approx(rows["cpi", "components"].value)
    shown = next(r for r in rows.values() if r.target == "cpi" and r.shown)
    assert {e["event"] for e in shown.extra["events"]} == {"inflation_above_3", "inflation_eases"}
    for r in rows.values():
        for e in r.extra.get("events", ()):
            assert (e["probability"] is None) == (e["withheld"] is not None)
            assert e["probability"] is None or 0.05 <= e["probability"] <= 0.95


def test_the_same_figures_are_not_worked_out_twice(built):
    def never(*_):
        raise AssertionError("evaluated again")

    before = built.execute("SELECT COUNT(*) FROM research_prospective_forecast").fetchone()[0]
    assert forecasts(run=never).build(built) == "unchanged"
    assert (
        built.execute("SELECT COUNT(*) FROM research_prospective_forecast").fetchone()[0] == before
    )


def test_a_quarter_that_begins_adds_its_forecasts_only(built, tmp_path):
    later = datetime(2027, 1, 3, tzinfo=UTC)
    nowcasts(tmp_path, later).build(built)
    old = [
        tuple(r) for r in built.execute("SELECT * FROM research_prospective_forecast ORDER BY id")
    ]
    assert forecasts(later).build(built) == "stored"
    now = [
        tuple(r) for r in built.execute("SELECT * FROM research_prospective_forecast ORDER BY id")
    ]
    assert now[: len(old)] == old
    added = [r for r in archive.rows(built) if r.quarter == "2027-03"]
    assert {r.target for r in added} == {"gdp", "cpi", "unemployment"}
    assert {r.horizon for r in added if r.target == "cpi"} == {"h0"}
    assert archive.read_state(built, 2) is None  # the same state, not another
    shown = next(r for r in added if r.target == "cpi" and r.shown)
    assert all(e["probability"] is None for e in shown.extra["events"])  # two unknown quarters


def test_new_prices_make_a_new_state(conn, tmp_path):
    store_figures(conn, last="2026-10")
    nowcasts(tmp_path).build(conn)
    assert forecasts().build(conn) == "stored"
    assert {r.horizon for r in archive.rows(conn) if r.target == "cpi"} == {"h1"}
    seed_prices(conn, visible(monthly()))
    assert forecasts().build(conn) == "stored"
    assert {r.horizon for r in archive.rows(conn, state_id=2) if r.target == "cpi"} == {"h2"}


def test_without_prices_only_the_price_models_are_missing(conn, tmp_path):
    store_figures(conn, prices=False)
    nowcasts(tmp_path).build(conn)
    assert forecasts().build(conn) == "stored"
    models = {r.model for r in archive.rows(conn) if r.target == "cpi"}
    assert {"mean", "mean4", "ar", "last"} <= models
    assert not models & {"components", "bridge_prices", "bridge_petrol", "bayes_prices", "ridge_prices"}  # fmt: skip
    assert archive.read_state(conn, 1).payload["exploratory"] is None


def test_prices_that_are_late_do_not_count(conn, tmp_path):
    """It is mid-January, the CPI is not out, and only October's prices were collected."""
    now = datetime(2027, 1, 25, tzinfo=UTC)
    store_figures(conn, last="2026-10")
    nowcasts(tmp_path, now).build(conn)
    forecasts(now).build(conn)
    rows = [r for r in archive.rows(conn) if r.target == "cpi" and r.quarter == "2026-12"]
    assert {r.horizon for r in rows} == {"h1"}  # what is held decides, not the day


def test_a_quarter_whose_result_is_out_never_counts(conn, tmp_path):
    """The release is in the calendar as published, but its figures were not collected yet."""
    store_figures(conn)
    out = published("consumers-price-index", "2026-12")
    conn.execute("INSERT INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at, updated_at)"
                 " VALUES ('cpi:late', 'consumers-price-index', 'SYNTHETIC', '2026-12', ?, 'published', 't', 't')",
                 (out.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),))  # fmt: skip
    now = datetime(2027, 1, 28, tzinfo=UTC)
    nowcasts(tmp_path, now).build(conn)
    forecasts(now).build(conn)
    rows = [r for r in archive.rows(conn) if r.target == "cpi" and r.quarter == "2026-12"]
    assert rows and {r.reason for r in rows} == {"already_published"}
    assert not any(r.counts for r in rows)


def test_a_failure_is_recorded_and_changes_nothing(built, tmp_path):
    before = built.execute("SELECT COUNT(*) FROM research_prospective_state").fetchone()[0]
    key = design.PREFIX + "food"  # a corrected copy of the same release
    store_series(built, "selected-price-indexes", key, visible(monthly(4))["food"], price_day("2026-11"), captured=NOW, name="2026-11")  # fmt: skip

    def broken(*_):
        raise RuntimeError("secret detail")

    b = forecasts(run=broken)
    assert b.source(built, NOW, threading.Event()) == (0, [{"key": "forecast_archive", "outcome": "failed", "error_class": "unexpected"}])  # fmt: skip
    assert archive.last_check(built)["outcome"] == "failed"
    assert built.execute("SELECT COUNT(*) FROM research_prospective_state").fetchone()[0] == before


def test_nothing_is_done_before_the_nowcasts_or_when_stopped(conn):
    store_figures(conn)
    assert forecasts().build(conn) == "no_data"
    stop = threading.Event()
    stop.set()
    assert forecasts().source(conn, NOW, stop) == (0, [])


def test_one_damaged_price_series_leaves_the_others(conn, tmp_path):
    levels = visible(monthly())
    levels["petrol"] = {}
    store_figures(conn, prices=False)
    seed_prices(conn, {k: v for k, v in levels.items() if v})
    nowcasts(tmp_path).build(conn)
    assert forecasts().build(conn) == "stored"
    models = {r.model for r in archive.rows(conn) if r.target == "cpi"}
    assert "bridge_petrol" not in models and {"mean4", "ar", "bridge_fuel"} <= models


def test_the_payload_has_no_figure_that_is_not_a_number(built):
    for table, column in (
        ("research_prospective_state", "payload"),
        ("research_prospective_forecast", "detail"),
    ):
        for (text,) in built.execute(f"SELECT {column} FROM {table}"):
            json.loads(text, parse_constant=lambda c: pytest.fail(c))


def test_the_support_world_is_the_same_each_time():
    assert points()[econ.CPI] == points()[econ.CPI] and exploratory().records


def test_a_late_price_series_holds_up_only_the_models_that_read_it(conn, tmp_path):
    """Rents end in October, everything else in November, as in two official releases."""
    store_figures(conn, prices=False)
    levels = visible(monthly())
    levels["rents_stock"] = {m: v for m, v in levels["rents_stock"].items() if m <= "2026-10"}
    seed_prices(conn, levels)
    assert nowcasts(tmp_path).build(conn) == "stored" and forecasts().build(conn) == "stored"
    cpi = {r.model: r for r in archive.rows(conn) if r.target == "cpi"}
    readers = {*design.SINGLE, *design.COMBINED} - {"bayes_ar", "dlm_level"}
    assert {m for m, r in cpi.items() if r.reason == "inputs_differ"} >= readers & cpi.keys()
    assert all(cpi[m].counts for m in ("bayes_ar", "dlm_level"))
    assert {r.target for r in archive.rows(conn) if r.shown} == {"gdp", "cpi", "unemployment"}


def _late(conn, tmp_path, slug, end="2026-10"):
    store_figures(conn, prices=False)
    levels = visible(monthly())
    del levels["domestic_air"][
        "2020-06"
    ]  # as in the official file: no share until eight quarters after
    levels[slug] = {m: v for m, v in levels[slug].items() if m <= end}
    seed_prices(conn, levels)
    assert nowcasts(tmp_path).build(conn) == "stored" and forecasts().build(conn) == "stored"
    return {(r.target, r.model): r for r in archive.rows(conn)}


ADDS_UP = {"components", "comb_prices", "comb_bench"}  # the models that read every group


def test_a_group_that_ends_early_keeps_the_models_that_add_it_up_from_counting(conn, tmp_path):
    """Electricity is not one of the five that set the origin, and the sum projects its missing month."""
    rows = {m: r for (t, m), r in _late(conn, tmp_path, "electricity").items() if t == "cpi"}
    assert rows["components"].horizon == "h2"
    assert "electricity" in {p["slug"] for p in rows["components"].extra["parts"]["parts"]}
    assert {m for m, r in rows.items() if r.reason == "inputs_differ"} == ADDS_UP


def test_a_group_left_out_because_it_stopped_keeps_them_from_counting(conn, tmp_path):
    """Without its last quarter it falls into the rest of the basket, which no test did with it."""
    rows = {m: r for (t, m), r in _late(conn, tmp_path, "electricity", "2026-05").items() if t == "cpi"}  # fmt: skip
    assert "electricity" not in {p["slug"] for p in rows["components"].extra["parts"]["parts"]}
    assert {m for m, r in rows.items() if r.reason == "inputs_differ"} == ADDS_UP


def test_a_late_group_that_no_model_reads_changes_nothing(conn, tmp_path):
    rows = _late(conn, tmp_path, "domestic_air")
    assert "domestic_air" not in {p["slug"] for p in rows["cpi", "components"].extra["parts"]["parts"]}  # fmt: skip
    assert all(r.counts for r in rows.values())


def test_a_forecast_from_other_inputs_states_no_range_but_keeps_its_quantiles(conn, tmp_path):
    rows = _late(conn, tmp_path, "rents_stock")
    other = [r for r in rows.values() if r.reason == "inputs_differ"]
    assert other and all(r.family is None and r.levels == () for r in other)
    assert any(r.quantiles for r in other)
    assert any(r.levels for r in rows.values() if r.counts)


def test_a_chosen_phase_5b_model_that_is_not_made_again_is_still_archived(conn, tmp_path, monkeypatch):  # fmt: skip
    """Phase 5B may one day show `ridge` for the CPI. Its stored nowcast is then the forecast shown, with its record and events."""
    from dataclasses import replace

    from nzstats.research.econometrics import store as econ_store

    store_figures(conn)
    assert nowcasts(tmp_path).build(conn) == "stored"
    read = econ_store.read

    def chosen(c, run_id):
        """The run as if `ridge` had been evaluated, with the figures of `bridge_fuel`, and chosen."""
        run = read(c, run_id)
        fuel = next(n for n in run.nowcasts if (n.target, n.model) == ("cpi", "bridge_fuel"))
        others = [replace(n, headline=False) if n.target == "cpi" else n for n in run.nowcasts]
        cells = {
            k: replace(x, errors={**x.errors, "ridge": x.errors["bridge_fuel"]}) if "bridge_fuel" in x.errors else x
            for k, x in run.cells.items()
        }  # fmt: skip
        return replace(run, cells=cells, nowcasts=[*others, replace(fuel, model="ridge", headline=True)])  # fmt: skip

    monkeypatch.setattr(econ_store, "read", chosen)
    assert forecasts().build(conn) == "stored"
    want = next(n for n in chosen(conn, 1).nowcasts if n.target == "cpi" and n.headline)
    (row,) = [r for r in archive.rows(conn) if r.target == "cpi" and r.shown]
    assert (row.model, row.horizon, row.value, row.annual) == ("ridge", want.horizon, want.value, want.annual)  # fmt: skip
    assert row.counts and row.model_version == "econ-design-1/" + econ_store.CODE_VERSION
    assert row.quantiles and len(row.extra["events"]) == 2
