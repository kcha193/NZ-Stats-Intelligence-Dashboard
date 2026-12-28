"""A briefing while releases arrive, builds overlap, rows are damaged and models misbehave (SYNTHETIC). Every interleaving is forced."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from nzstats.research.briefing import api, store
from nzstats.research.briefing import builder as b
from nzstats.research.local_model import FakeJsonModel
from nzstats.signals import engine
from nzstats.store.db import connect, transaction
from tests.signals.support import store as release

from .support import NOV, NOW, seed
from .test_api import BASE, client, get
from .test_builder import READ, YES, World

LATER = NOV + timedelta(days=30)


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    return w


def newer(conn, unemployment=5.8):
    release(conn, "unemployment", {"2026-09": 5.7, "2026-12": unemployment}, LATER)


def periods(held):
    return {
        k: held.snapshot.by_id[k].signal["period"] for k in ("unemployment", "employment", "wages")
    }


def test_a_release_stored_while_the_facts_are_read_is_wholly_in_or_wholly_out(world, monkeypatch):
    real, other, done = engine._signal, connect(world.settings.db_path), []

    def signal(reader, indicator, *rest):
        found = real(reader, indicator, *rest)
        if indicator.key == "unemployment" and not done:
            done.append(1)
            with transaction(other):
                newer(other, 6.9)
                release(other, "employment", {"2026-09": 2900.0, "2026-12": 2800.0}, LATER)
                release(other, "wages", {"2026-09": 2.1, "2026-12": 2.2}, LATER)
        return found

    monkeypatch.setattr(engine, "_signal", signal)
    assert world.build() == "stored" and done
    assert set(periods(world.latest()).values()) == {"2026-09"}
    assert world.build() == "stored" and set(periods(world.latest()).values()) == {"2026-12"}


def test_the_checks_own_build_waits_for_an_older_one_and_then_looks_again(world, monkeypatch):
    """The page's build has read the figures when the check stores a release: the check's last step may not rely on it."""
    world.build()
    real, read, go = b.current_snapshot, threading.Event(), threading.Event()

    def slow(*args):
        found = real(*args)
        if threading.current_thread().name == "briefing":
            read.set()
            go.wait(10)
        return found

    monkeypatch.setattr(b, "current_snapshot", slow)
    world.builder.start()
    assert read.wait(10)
    newer(world.conn)
    conn = connect(world.settings.db_path)
    check = threading.Thread(target=world.builder.source, args=(conn, NOW, threading.Event()))
    check.start()
    go.set()
    check.join(10)
    world.builder.join(10)
    assert world.latest().snapshot.by_id["unemployment"].signal["period"] == "2026-12"


def test_a_request_made_during_a_build_is_not_lost(world, monkeypatch):
    world.build()
    real, read, go = b.current_snapshot, threading.Event(), threading.Event()

    def slow(*args):
        found = real(*args)
        read.set()
        go.wait(10)
        return found

    monkeypatch.setattr(b, "current_snapshot", slow)
    world.builder.start()
    assert read.wait(10)
    newer(world.conn)
    world.builder.start()
    go.set()
    world.builder.join(10)
    assert world.latest().snapshot.by_id["unemployment"].signal["period"] == "2026-12"
    assert not world.builder.building()


def gated_models():
    gate, started = threading.Event(), threading.Event()

    class Slow(FakeJsonModel):
        def complete(self, *args):
            started.set()
            gate.wait(10)
            return super().complete(*args)

    return Slow([READ] * 6), FakeJsonModel([YES] * 6), gate, started


def test_a_briefing_stored_while_an_older_one_is_read_is_read_next(world):
    first, second, gate, started = gated_models()
    world.models = ("ready", (first, second))
    world.builder.build(world.conn)
    assert started.wait(10)
    newer(world.conn)
    assert world.builder.build(world.conn) == "stored"
    assert world.builder.being_read() == {1, 2}
    gate.set()
    world.builder.join(10)
    assert not world.builder.being_read()
    read = world.conn.execute("SELECT briefing_id FROM research_briefing_reading_run ORDER BY id")
    assert [r[0] for r in read] == [1, 2]


def test_a_poll_that_meets_the_end_of_a_build_never_calls_the_old_briefing_final(world, monkeypatch):  # fmt: skip
    """The page stops asking when nothing is being built, so that answer must hold what the build stored."""
    world.build()
    newer(world.conn)
    c, real, done = client(world), store.load, []

    def load(*args, **kwargs):
        found = real(*args, **kwargs)
        if not done:
            done.append(1)
            assert world.builder.build(world.conn) == "stored"
        return found

    monkeypatch.setattr(api.store, "load", load)
    monkeypatch.setattr(world.builder, "building", lambda: not done)
    body = get(c).json()
    assert body["status"]["building"] or body["briefing"]["id"] == 2
    assert body["briefing"]["id"] == 2 or body["status"]["confirmed_at"] == body["briefing"]["as_of"]  # fmt: skip


def test_a_poll_that_meets_the_end_of_a_reading_asks_again_or_shows_it(world, monkeypatch):
    first, second, gate, started = gated_models()
    world.models = ("ready", (first, second))
    world.builder.build(world.conn)
    assert started.wait(10)
    c, real = client(world), store.latest_run

    def run(*args):
        found = real(*args)
        gate.set()
        world.builder.join(10)
        return found

    monkeypatch.setattr(api.store, "latest_run", run)
    assert get(c).json()["briefing"]["readings"]["state"] in ("running", "shown")


def damage(world, briefing_id, edit):
    """As a fault, or another version of the program, would leave a row."""
    guard = world.conn.execute("SELECT sql FROM sqlite_master WHERE name = 'research_briefing_immutable'").fetchone()[0]  # fmt: skip
    text = world.conn.execute("SELECT snapshot FROM research_briefing WHERE id = ?", (briefing_id,)).fetchone()[0]  # fmt: skip
    world.conn.execute("DROP TRIGGER research_briefing_immutable")
    world.conn.execute("UPDATE research_briefing SET snapshot = ? WHERE id = ?", (edit(text), briefing_id))  # fmt: skip
    world.conn.execute(guard)


def _facts(change):
    def edit(text):
        held = json.loads(text)
        for f in held["facts"]:
            change(f)
        return json.dumps(held)

    return edit


DAMAGE = {
    "not json": lambda _: "{", "not a mapping": lambda _: "[]", "unknown field": _facts(lambda f: f.update(later=1)),
    "missing field": _facts(lambda f: f.pop("rank")), "missing list": _facts(lambda f: f.pop("dates")),
    # These can be read, and only fail when the page is made from them.
    "signal without a field": _facts(lambda f: f["signal"].pop("decimals", None)), "a note that is null": _facts(lambda f: f["signal"].update(note=None)),
    "a figure that is a word": _facts(lambda f: f["signal"].update(value="abc")), "an unknown status": _facts(lambda f: f.update(status="other")),
    "a date that is a word": _facts(lambda f: f["source"].update(published_at="junk")), "nested without end": lambda _: "[" * 200_000,
    "an order that is a word": _facts(lambda f: f.update(relevance="")),
    "half a letter": _facts(lambda f: f.update(headline="\ud800")), "the end of time": _facts(lambda f: f["source"].update(published_at="9999-12-31T23:59:59Z")),
}  # fmt: skip


@pytest.mark.parametrize("edit", DAMAGE.values(), ids=DAMAGE)
@pytest.mark.parametrize("which", [1, 2])
def test_one_unreadable_row_costs_only_itself(world, edit, which):
    world.build()
    newer(world.conn)
    world.build()
    damage(world, which, edit)
    c = TestClient(client(world).app, raise_server_exceptions=False)
    assert [get(c, p).status_code for p in ("", "/history", f"/{which}")] == [200, 200, 404]
    assert get(c).json()["briefing"]["id"] == 3 - which
    # The newest row is replaced although nothing changed; an older one is no reason to write.
    assert world.build() == ("stored" if which == 2 else "unchanged")
    assert get(c).json()["briefing"]["id"] == (3 if which == 2 else 2)


def rewrite(world, table, column, value):
    guard = world.conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (f"{table}_immutable",)).fetchone()[0]  # fmt: skip
    world.conn.execute(f"DROP TRIGGER {table}_immutable")
    world.conn.execute(f"UPDATE {table} SET {column} = ?", (value,))
    world.conn.execute(guard)


@pytest.mark.parametrize("value", [None, "guess"])
def test_unreadable_sentences_cost_only_their_own_briefing(world, value):
    world.build()
    text = json.loads(world.conn.execute("SELECT content FROM research_briefing").fetchone()[0])
    if value is None:
        text["title"] = None
    else:
        text["sections"][0]["statements"][0]["level"] = value
    rewrite(world, "research_briefing", "content", json.dumps(text))
    c = TestClient(client(world).app, raise_server_exceptions=False)
    assert get(c).status_code == 200 and get(c).json()["briefing"] is None
    assert world.build() == "stored" and get(c).json()["briefing"]["id"] == 2


def test_an_unreadable_time_costs_only_its_own_briefing(world):
    world.build()
    rewrite(world, "research_briefing", "as_of", "junk")
    c = TestClient(client(world).app, raise_server_exceptions=False)
    assert [get(c, p).status_code for p in ("", "/history", "/1")] == [200, 200, 404]
    assert world.build() == "stored"
    assert get(c).json()["briefing"]["changed_since"] is None
    assert [i["id"] for i in get(c, "/history").json()["items"]] == [2]


@pytest.mark.parametrize("value", ["{", "7", "[7]"])
def test_an_unreadable_reading_costs_only_the_readings(world, value):
    world.models = ("ready", (FakeJsonModel([READ]), FakeJsonModel([YES])))
    world.build()
    c = TestClient(client(world).app, raise_server_exceptions=False)
    assert get(c).json()["briefing"]["readings"]["state"] == "shown"
    rewrite(world, "research_briefing_reading", "fact_ids", value)
    body = get(c)
    assert body.status_code == 200 and body.json()["briefing"]["readings"]["items"] == []


def test_a_models_words_reach_neither_the_log_nor_an_endless_column(world, caplog):
    def loud(system, user):
        raise RuntimeError("SECRET WORDS OF A MODEL")

    world.models = ("ready", (FakeJsonModel(loud), FakeJsonModel(loud)))
    world.build()
    assert "SECRET WORDS" not in caplog.text and "RuntimeError" in caplog.text
    huge = json.dumps({"readings": [{"fact_ids": ["x" * 500_000] * 3, "reading": "Unemployment may be rising."}]})  # fmt: skip
    newer(world.conn)
    world.models = ("ready", (FakeJsonModel([huge, huge]), FakeJsonModel([YES])))
    world.build()
    assert world.conn.execute("SELECT MAX(LENGTH(fact_ids)) FROM research_briefing_reading").fetchone()[0] < 1_000  # fmt: skip


def test_an_older_briefing_shown_in_place_of_a_withdrawn_one_is_not_called_confirmed(world):
    world.build()
    world.forecasts()
    newer(world.conn)
    world.now = NOW + timedelta(days=1)
    world.build()
    c = client(world)
    body = get(c).json()
    assert (body["briefing"]["id"], body["newer_hidden"]) == (2, False)
    assert body["status"]["confirmed_at"] is not None
    world.owner(auto_display=None)
    body = get(c).json()
    assert (body["briefing"]["id"], body["newer_hidden"]) == (1, True)
    assert body["status"]["confirmed_at"] is None


def test_any_failure_of_a_build_is_recorded(world, monkeypatch):
    world.build()

    def broken(*_):
        raise TypeError("SECRET")

    monkeypatch.setattr(b, "current_snapshot", broken)
    assert world.build() == "failed"
    assert store.last_check(world.conn)["outcome"] == "failed"


def test_a_locked_database_fails_the_build_and_not_the_caller(world, monkeypatch):
    world.build()

    def locked(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(b.store, "store", locked)
    monkeypatch.setattr(b.store, "record_check", locked)
    assert world.build() == "failed"
    monkeypatch.undo()
    assert world.build() == "unchanged"


@pytest.mark.parametrize("reply", ["[" * 200_000, json.dumps({"readings": [{"fact_ids": ["wages"], "reading": "\ud800 may rise"}]})],
                         ids=["nested", "surrogate"])  # fmt: skip
def test_a_broken_reply_is_recorded_and_not_asked_for_at_every_opening(world, reply):
    first = FakeJsonModel([reply] * 8)
    world.models = ("ready", (first, FakeJsonModel([YES] * 8)))
    world.build()
    calls = len(first.calls)
    assert store.latest_run(world.conn, 1) is not None
    world.build()
    assert len(first.calls) == calls


def test_an_unexpected_model_fault_is_recorded(world):
    class Broken(FakeJsonModel):
        def complete(self, *args):
            self.calls.append(args)
            raise RuntimeError("SECRET")

    first = Broken([])
    world.models = ("ready", (first, FakeJsonModel([])))
    world.build()
    world.build()
    run = world.conn.execute("SELECT status, error FROM research_briefing_reading_run").fetchall()
    assert [tuple(r) for r in run] == [("analyst_failed", "unexpected")] and len(first.calls) == 1


def test_a_clock_that_moved_back_does_not_stop_the_model_being_tried(world):
    first = FakeJsonModel(["{", READ])
    world.models = ("ready", (first, FakeJsonModel([YES])))
    world.now = NOW + timedelta(days=400)
    world.build()
    world.now = NOW
    world.build()
    assert store.latest_run(world.conn, 1).status == "stored"


@pytest.mark.parametrize(("path", "status"), [("/99", 404), ("/abc", 422), ("/developments?start=2031-01-01", 422)])  # fmt: skip
def test_a_refusal_is_never_kept_by_a_browser(world, path, status):
    r = get(client(world), path)
    assert (r.status_code, r.headers.get("cache-control")) == (status, "no-store")


def test_a_refused_client_is_not_cached_either(world):
    r = client(world).get(BASE, headers={"host": "127.0.0.1:8000"})
    assert (r.status_code, r.headers.get("cache-control")) == (403, "no-store")


@pytest.mark.parametrize("days", ["start=0001-01-01&end=0001-01-02", "start=9999-12-30&end=9999-12-31"])  # fmt: skip
def test_dates_at_the_ends_of_the_calendar_are_refused(world, days):
    c = TestClient(client(world).app, raise_server_exceptions=False)
    assert get(c, f"/developments?{days}").status_code == 422
