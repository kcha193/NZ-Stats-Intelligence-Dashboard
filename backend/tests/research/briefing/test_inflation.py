"""Monthly prices and stored forecasts in the briefing: recalculated, labelled as what they are, never given to a model. SYNTHETIC."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest

from nzstats.research.briefing import analyst, inflation
from nzstats.research.briefing.check import reconcile
from nzstats.research.briefing.compose import check_text, compose
from nzstats.research.briefing.facts import collect_facts
from nzstats.research.briefing.nowcasts import NOTHING_PASSED
from nzstats.research.briefing.snapshot import build_snapshot
from nzstats.research.prospective.track import Judged, Outcome, Record, Track
from nzstats.store.db import connect, migrate
from tests.research.econometrics.support import NOW
from tests.research.prospective.support import forecasts, nowcasts, store_figures


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    conn = connect(folder / "nzstats.db")
    migrate(conn)
    store_figures(conn)
    nowcasts(folder).build(conn)
    assert forecasts().build(conn) == "stored"
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    return folder / "nzstats.db"


@pytest.fixture()
def held(path):
    """The stored world in memory, so a test may change it."""
    source, conn = connect(path), sqlite3.connect(":memory:", isolation_level=None)
    source.backup(conn)
    source.close()
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


LATER = NOW + timedelta(minutes=5)


def facts(conn, as_of=LATER):
    return {f.id: f for f in collect_facts(conn, as_of, None) if f.domain == "prices" or f.id.startswith("prospective.")}  # fmt: skip


def test_every_new_fact_reconciles_and_prints_only_its_own_numbers(held):
    found = facts(held)
    assert {"prices_month", "prices_largest", "prospective.record"} < set(found)
    assert any(k.startswith("prospective.rule.") for k in found) and any(k.startswith("prospective.components.") for k in found)  # fmt: skip
    for f in found.values():
        assert reconcile(held, f), f.id
        assert check_text(f"{f.headline} {f.text}", [f]) == (), f.id


def test_monthly_prices_are_never_called_the_cpi(held):
    text = facts(held)["prices_month"].text
    assert "so this is not the CPI" in text and "of the basket" in text


def test_prices_are_left_out_when_the_groups_have_no_sum(held):
    held.execute("DELETE FROM observation WHERE vintage_id IN (SELECT v.id FROM vintage v JOIN series s ON s.id = v.series_id WHERE s.key = 'spi.index.nsa.gas')")  # fmt: skip
    assert not [k for k in facts(held) if k.startswith("prices_")]


@pytest.mark.parametrize("key", ["prices_month", "prices_largest"])
def test_a_changed_figure_or_word_does_not_reconcile(held, key):
    f = facts(held)[key]
    other = f.text.replace("rose", "fell") if "rose" in f.text else f.text.replace("fell", "rose")
    assert other != f.text and not reconcile(held, replace(f, text=other))
    held.execute("UPDATE observation SET value = value * 1.2 WHERE period = ? AND vintage_id IN (SELECT v.id FROM vintage v JOIN series s ON s.id = v.series_id WHERE s.key = 'spi.index.nsa.food')", (f.dates[0],))  # fmt: skip
    assert not reconcile(held, f)


def test_the_experiment_is_never_stated_as_the_forecast(held):
    found = facts(held)
    rule = next(f for k, f in found.items() if k.startswith("prospective.rule."))
    trial = next(f for k, f in found.items() if k.startswith("prospective.components."))
    assert "This project's own forecast" in rule.text and "not an official figure" in rule.text
    assert trial.text.startswith("An experiment") and "It is not this project's forecast" in trial.text  # fmt: skip
    # Swapped sentences do not pass: each has to be what its own stored row says.
    assert not reconcile(held, replace(rule, source=trial.source))


def test_a_forecast_made_from_other_figures_is_not_stated(held):
    names = [r[0] for r in held.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'research_prospective_state'")]  # fmt: skip
    for name in names:
        held.execute(f"DROP TRIGGER {name}")
    held.execute("UPDATE research_prospective_state SET fingerprint = '" + "f" * 64 + "'")
    assert set(facts(held)) == {"prices_month", "prices_largest", "prospective.record"}


def test_before_a_result_the_briefing_says_nothing_is_shown(held):
    f = facts(held)["prospective.record"]
    assert f.text == inflation.NO_RESULT and f.shown == ()


def judged(conn, monkeypatch, offsets):
    """Pretend the first official figure of the open quarter was the forecast plus an offset."""
    from nzstats.research.prospective import archive

    row = next(r for r in archive.rows(conn) if r.shown and r.levels and 0.8 in r.levels)
    held = tuple(Judged(row, Outcome("2027-01-26T21:45:00Z", row.value + x, None, row.value + x)) for x in offsets)  # fmt: skip
    monkeypatch.setattr(inflation, "track", lambda c, d: Track((Record(row.target, row.horizon, row.model, "too_few", held, len(held)),), (), {}))  # fmt: skip


@pytest.mark.parametrize(("offsets", "words"), [((0.0,), "Of 1 result for the forecasts this project relied on, 1 fell"), ((0.0, 50.0), "Of 2 results for the forecasts this project relied on, 1 fell")])  # fmt: skip
def test_the_record_counts_results_inside_the_range_given_in_advance(held, monkeypatch, offsets, words):  # fmt: skip
    judged(held, monkeypatch, offsets)
    f = facts(held)["prospective.record"]
    assert f.text.startswith(words) and reconcile(held, f) and check_text(f.text, [f]) == ()
    assert not reconcile(held, replace(f, text=f.text.replace(", 1 fell", ", 0 fell")))


def without_range(conn, row_id):
    """The stored row as the archive writes it when no range was supported."""
    conn.execute("DROP TRIGGER IF EXISTS research_prospective_forecast_immutable")
    conn.execute("UPDATE research_prospective_forecast SET family = NULL, detail = json_set(detail, '$.levels', json('[]')) WHERE id = ?", (row_id,))  # fmt: skip


@pytest.mark.parametrize(("ranged", "words"), [
    (0, "Of 2 results for the forecasts this project relied on, none had an 80% range given in advance."),
    (1, "Of 2 results for the forecasts this project relied on, 1 had an 80% range given in advance, and 1 of those fell inside it."),
])  # fmt: skip
def test_a_result_without_a_range_is_still_a_result(held, monkeypatch, ranged, words):
    from nzstats.research.prospective import archive

    one, two = [r for r in archive.rows(held) if r.shown and 0.8 in r.levels][:2]
    for r in (one, two)[ranged:]:
        without_range(held, r.id)
    rows = {r.id: r for r in archive.rows(held)}
    found = tuple(Judged(rows[r.id], Outcome("2027-01-26T21:45:00Z", r.value, None, r.value)) for r in (one, two))  # fmt: skip
    monkeypatch.setattr(inflation, "track", lambda c, d: Track((Record("cpi", "h2", "mean4", "too_few", found, 2),), (), {}))  # fmt: skip
    f = facts(held)["prospective.record"]
    assert f.text == words and reconcile(held, f) and check_text(f.text, [f]) == ()
    assert not reconcile(held, replace(f, text=inflation.NO_RESULT))


def test_no_model_reads_them_and_none_leads(held):
    snapshot = build_snapshot(held, LATER, None)
    mine = [f for f in snapshot.facts if f.domain == "prices" or f.id.startswith("prospective.")]
    assert mine and analyst.permitted(mine, {}) == ()
    assert (
        analyst.permitted([replace(f, relevance=1) for f in mine], {}) == ()
    )  # by what they are, not how much they matter
    content = compose(snapshot, None)
    assert not {x.fact_id for x in content.leads} & {f.id for f in mine}
    by_key = {s.key: [i for x in s.statements for i in x.fact_ids] for s in content.sections}
    assert "prices_month" in by_key["inflation"] and "prospective.record" in by_key["nowcasts"]
    assert content.rejected == {}


def test_the_gap_does_not_contradict_the_rule_that_is_stated(held, monkeypatch):
    monkeypatch.setattr("nzstats.research.briefing.snapshot.why_none", lambda c, t: NOTHING_PASSED)
    texts = {g.key: g.text for g in build_snapshot(held, LATER, None).gaps}
    assert "only the simple rule" in texts["nowcasts"] and "so no nowcast is stated" not in texts["nowcasts"]  # fmt: skip


def test_a_new_forecast_is_listed_as_a_change(held):
    before = build_snapshot(held, LATER, None)
    key = next(k for k in before.by_id if k.startswith("prospective.rule."))
    old = replace(before.by_id[key], figures=(replace(before.by_id[key].figures[0], value="9.9"),), source=replace(before.by_id[key].source, published_at="2026-01-01T00:00:00Z"))  # fmt: skip
    earlier = replace(before, facts=tuple(old if f.id == key else f for f in before.facts))
    assert [(c.kind, c.fact_id) for c in compose(before, earlier).changes.items] == [("new", key)]
