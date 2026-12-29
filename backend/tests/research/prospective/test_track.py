"""The archive cannot be changed, and what it says about a model rests only on forecasts made in advance. SYNTHETIC."""

import json
import sqlite3
from datetime import timedelta

import pytest

from nzstats.clock import to_utc_iso
from nzstats.research.econometrics import design as econ
from nzstats.research.econometrics.data import Copy, Dataset
from nzstats.research.prospective import archive
from nzstats.research.prospective.track import outcomes, track
from nzstats.stats.periods import add_months
from tests.research.econometrics.support import published

SLUG = "gross-domestic-product"
QUARTERS = econ.quarter_range("2017-03", "2026-09")


def gdp(quarter: str) -> float:
    return round(0.5 + 0.3 * ((int(quarter[:4]) * 4 + int(quarter[5:]) // 3) % 3 - 1), 1)


def results(quarters=QUARTERS, *, revised: float = 0.0) -> Dataset:
    """One release a quarter. Each later one revises everything before it by `revised`."""
    copies = []
    for i, q in enumerate(quarters):
        held = {p: gdp(p) + revised * (p != q) for p in quarters[: i + 1]}
        at = to_utc_iso(published(SLUG, q))
        copies.append(Copy(i + 1, f"gdp:{q}", at, at, held))
    return Dataset({econ.GDP: tuple(copies)})


@pytest.fixture
def db(conn: sqlite3.Connection) -> sqlite3.Connection:
    conn.execute("INSERT INTO research_econ_run(id, fingerprint, design_version, code_version, created_at, seconds, payload)"
                 " VALUES (1, ?, 'x', 'x', 't', 1, '{}')", ("0" * 64,))  # fmt: skip
    return conn


def put(conn, quarter, model, value, *, days_before=30, reason=None, horizon="h2", width=0.3, detail=None):  # fmt: skip
    state = conn.execute("SELECT COUNT(*) FROM research_prospective_state").fetchone()[0] + 1
    made = to_utc_iso(published(SLUG, quarter) - timedelta(days=days_before))
    conn.execute("INSERT INTO research_prospective_state VALUES (?, ?, 'd', 'c', ?, ?, 1, '{}', 1, '{}')", (state, f"{state:064d}", made, made))  # fmt: skip
    q = {"0.25": value - width / 2, "0.75": value + width / 2, "0.1": value - width, "0.9": value + width, "0.5": value}  # fmt: skip
    conn.execute(
        "INSERT INTO research_prospective_forecast(state_id, created_at, target, quarter, horizon, model, model_version, shown, value, family, quantiles,"
        " detail, counts, reason) VALUES (?, ?, 'gdp', ?, ?, ?, 'v', 0, ?, 'gaussian', ?, ?, ?, ?)",
        (state, made, quarter, horizon, model, value, json.dumps({"gaussian": q}),
         detail or json.dumps({"errors": 40, "levels": [0.5, 0.8]}), int(reason is None), reason),
    )  # fmt: skip


def one(t, model):
    return next(r for r in t.records if r.model == model)


@pytest.mark.parametrize("table", ["research_prospective_forecast", "research_prospective_state"])
def test_a_stored_forecast_can_be_neither_changed_nor_deleted(db, table):
    put(db, "2026-09", "mean", 0.5)
    for sql in (f"UPDATE {table} SET created_at = 'x'", f"DELETE FROM {table}"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(sql)


def test_a_reason_and_counting_cannot_both_be_stored(db):
    put(db, "2026-09", "mean", 0.5, reason="inputs_differ")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO research_prospective_forecast SELECT 99, state_id, created_at, target, quarter, horizon, 'other', model_version, shown,"
                   " value, annual, family, quantiles, detail, 1, reason FROM research_prospective_forecast")  # fmt: skip


def test_the_first_figure_is_the_result_and_later_ones_are_kept_apart():
    data = results(revised=0.2)
    o = outcomes(data, "gdp")["2026-06"]
    assert o.first == gdp("2026-06") and o.latest == pytest.approx(gdp("2026-06") + 0.2)
    assert o.corrected is None
    c = data.copies[econ.GDP][-1]
    fixed = Copy(99, c.release_key, c.published_at, to_utc_iso(published(SLUG, "2026-09") + timedelta(days=2)), {**c.points, "2026-09": 9.9})  # fmt: skip
    again = outcomes(Dataset({econ.GDP: (*data.copies[econ.GDP], fixed)}), "gdp")["2026-09"]
    assert (again.first, again.corrected, again.latest) == (gdp("2026-09"), 9.9, 9.9)


def test_a_result_known_only_from_a_later_release_is_not_used(db):
    data = results()
    kept = tuple(c for c in data.copies[econ.GDP] if c.release_key != "gdp:2026-06")
    put(db, "2026-06", "mean", 0.5)
    t = track(db, Dataset({econ.GDP: kept}))
    assert t.records == () and t.left_out == {"release_not_stored": 1}


def test_a_revision_never_changes_a_score(db):
    for q in QUARTERS[-10:]:
        put(db, q, "mean", 0.5)
        put(db, q, "ar", gdp(q))
    plain, revised = (one(track(db, results(revised=r)), "mean") for r in (0.0, 0.4))
    assert plain.rmse == revised.rmse and plain.coverage == revised.coverage


def test_only_the_last_forecast_before_the_result_counts(db):
    q = "2026-09"
    put(db, q, "mean", 0.1, days_before=50)
    put(db, q, "mean", 0.2, days_before=20)
    put(db, q, "mean", 9.0, days_before=0)  # at the very minute of the release
    put(db, q, "mean", 9.0, days_before=-3)
    put(db, q, "mean", 9.0, reason="inputs_differ")
    t = track(db, results())
    assert [j.row.value for j in one(t, "mean").judged] == [0.2]
    assert t.left_out == {"already_published": 2, "inputs_differ": 1}


def test_many_forecasts_of_one_quarter_are_one_quarter(db):
    for i in range(12):
        for m in ("mean", "ar"):
            put(db, "2026-09", m, 0.5 + i / 100, days_before=60 - i)
    r = one(track(db, results()), "ar")
    assert (len(r.judged), r.pairs, r.status, r.rmse) == (1, 1, "too_few", None)


def fill(db, n, model_error, base_error=0.4):
    for i, q in enumerate(QUARTERS[-n:]):
        sign = (-1) ** i
        put(db, q, "mean", gdp(q) + sign * base_error * (1 + 0.1 * (i % 5)))
        put(db, q, "ar", gdp(q) + sign * model_error * (1 + 0.1 * (i % 3)))
        put(db, q, "last", gdp(q) + sign * base_error * 1.5)


@pytest.mark.parametrize(
    ("n", "error", "status"),
    [(7, 0.1, "too_few"), (8, 0.1, "supported"), (8, 0.8, "experimental"), (29, 0.1, "supported"), (30, 0.1, "better"), (30, 0.8, "experimental")],
)  # fmt: skip
def test_a_status_needs_its_number_of_quarters(db, n, error, status):
    fill(db, n, error)
    t = track(db, results())
    assert one(t, "ar").status == status
    assert one(t, "mean").status == ("too_few" if n < 8 else "benchmark")
    assert (one(t, "ar").p_value is not None) == (n >= 30)


def test_a_model_is_only_compared_where_the_reference_was_judged_too(db):
    for q in QUARTERS[-12:]:
        put(db, q, "ar", gdp(q))
    for q in QUARTERS[-5:]:
        put(db, q, "mean", 0.5)
    assert (one(track(db, results()), "ar").pairs, one(track(db, results()), "ar").status) == (5, "too_few")  # fmt: skip


def test_coverage_needs_twenty_quarters_and_uses_the_range_stored_then(db):
    for q in QUARTERS[-19:]:
        put(db, q, "mean", gdp(q))
    assert one(track(db, results()), "mean").coverage == {}
    put(db, QUARTERS[-20], "mean", gdp(QUARTERS[-20]) + 5)
    assert one(track(db, results()), "mean").coverage == {0.5: (19, 20), 0.8: (19, 20)}


def test_an_open_quarter_waits(db):
    put(db, "2026-12", "mean", 0.5)
    t = track(db, results())
    assert [r.quarter for r in t.waiting] == ["2026-12"] and t.records == ()


def test_a_damaged_row_takes_away_only_itself(db):
    put(db, "2026-06", "mean", 0.5, detail="{")
    put(db, "2026-09", "mean", 0.5)
    assert [j.row.quarter for j in one(track(db, results()), "mean").judged] == ["2026-09"]
    db.execute("INSERT INTO research_prospective_state VALUES (90, ?, 'd', 'c', 't', 't', 1, '{}', 1, 'broken')", ("9" * 64,))  # fmt: skip
    assert archive.current(db, "0" * 64).id == 2  # the newest that can be read


def test_origins_are_never_pooled(db):
    for i, q in enumerate(QUARTERS[-8:]):
        put(db, q, "mean", 0.5, horizon="h1" if i % 2 else "h2")
    assert {(r.horizon, len(r.judged)) for r in track(db, results()).records} == {("h1", 4), ("h2", 4)}  # fmt: skip
    assert add_months("2026-09", 3) == "2026-12"
