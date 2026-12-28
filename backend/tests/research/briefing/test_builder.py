"""Building, storing, purging and reading briefings, on their own and with no approval step. SYNTHETIC."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import replace
from datetime import timedelta

import pytest

from nzstats.config import load_settings
from nzstats.research.briefing import builder as b
from nzstats.research.briefing import store
from nzstats.research.contract import ProviderError
from nzstats.research.local_model import FakeJsonModel
from nzstats.research.purge import apply_purge, plan_purge
from nzstats.research.registry import RegistryError, ReviewStatus
from nzstats.sources.artifacts import ArtifactStore
from nzstats.store.db import connect, migrate
from tests.research.bank_support import synthetic_registry
from tests.research.test_bank_api import AUTO_FILE, quarterly
from tests.signals.support import store as release

from .support import NOV, NOW, seed

GOOD = "Higher unemployment and weaker employment suggest a softer labour market."
READ = json.dumps({"readings": [{"fact_ids": ["unemployment", "employment"], "reading": GOOD}]})
YES = json.dumps({"verdicts": [{"reading": 1, "verdict": "supported"}]})


class World:
    def __init__(self, tmp_path):
        self.settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path)})
        self.conn = connect(self.settings.db_path)
        migrate(self.conn)
        (tmp_path / "internal-drafts.json").write_text(json.dumps(AUTO_FILE))
        self.registry, self.now, self.models = synthetic_registry(), NOW, ("not_configured", None)
        self.builder = b.BriefingBuilder(self.settings, registry=lambda: self.registry, models=lambda: self.models,
                                         now_fn=lambda: self.now)  # fmt: skip

    def build(self):
        out = self.builder.build(self.conn)
        self.builder.join(10)
        return out

    def latest(self):
        return store.load(self.conn, self.registry, self.stated())

    def stated(self):
        return b.stated_now(self.conn, self.settings, self.registry)

    def owner(self, **change):
        path = self.settings.data_dir / "internal-drafts.json"
        path.write_text(json.dumps(AUTO_FILE | change))

    def forecasts(self):
        quarterly(
            self.conn, "ref_central", 2.0, doc="research/outlook/i3", published_on="2026-07-02"
        )
        quarterly(self.conn, "ref_central", 2.4, doc="research/outlook/i4", published_on="2026-11-02")  # fmt: skip


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    return w


def test_a_briefing_is_stored_once_and_again_only_when_something_changed(world):
    assert (world.build(), world.build()) == ("stored", "unchanged")
    world.now = NOW + timedelta(days=3)
    assert world.build() == "unchanged"
    check = store.last_check(world.conn)
    assert (check["outcome"], check["checked_at"]) == ("unchanged", "2026-12-30T00:00:00Z")
    release(world.conn, "unemployment", {"2026-09": 5.7, "2026-12": 5.8}, NOV + timedelta(days=30))
    assert world.build() == "stored"
    assert [i.fact_id for i in world.latest().content.changes.items] == ["unemployment"]
    assert (
        world.latest().previous_id == 1
        and len(store.history(world.conn, world.registry, world.stated())) == 2
    )


def test_figures_that_return_to_an_earlier_state_are_a_new_briefing(world):
    world.build()
    release(world.conn, "wages", {"2026-06": 2.0, "2026-09": 2.4}, NOV, captured=NOW - timedelta(hours=2))  # fmt: skip
    assert world.build() == "stored"
    points = {r[0]: r[1] for r in world.conn.execute("SELECT o.period, o.value FROM observation o WHERE o.vintage_id = 4")}  # fmt: skip
    release(world.conn, "wages", points, NOV, captured=NOW - timedelta(hours=1))
    assert world.build() == "stored"


def test_a_failure_keeps_the_last_briefing_and_is_recorded(world):
    world.build()

    def broken():
        raise RegistryError("SECRET PATH")

    good, world.builder._registry = world.builder._registry, broken
    world.now = NOW + timedelta(days=1)
    assert world.build() == "failed"
    check = store.last_check(world.conn)
    assert (check["outcome"], check["confirmed_at"]) == ("failed", "2026-12-27T00:00:00Z")
    assert world.latest().id == 1
    assert world.builder.source(world.conn, NOW, threading.Event())[1][0]["error_class"] == "unexpected"  # fmt: skip
    world.builder._registry = good
    assert world.build() == "unchanged"


def test_an_unreadable_owner_file_costs_the_forecasts_only(world, tmp_path):
    world.forecasts()
    world.build()
    assert any(f.domain == "forecasts" for f in world.latest().snapshot.facts)
    (tmp_path / "internal-drafts.json").write_text("{")
    assert world.build() == "stored"
    held = world.latest().snapshot
    assert held.facts and not any(f.domain == "forecasts" for f in held.facts)
    assert "forecasts" in {g.key for g in held.gaps}


def test_a_figure_the_database_does_not_confirm_is_left_out(world, monkeypatch):
    monkeypatch.setattr(b, "reconcile", lambda _c, f: f.id != "wages")
    world.build()
    held = world.latest()
    assert held.unreconciled == 1 and "wages" not in held.snapshot.by_id
    assert "unreconciled" in {g.key for g in held.snapshot.gaps}


def test_two_starts_store_one_briefing(world):
    conns = [connect(world.settings.db_path) for _ in range(4)]
    builders = [b.BriefingBuilder(world.settings, registry=lambda: world.registry, models=lambda: world.models, now_fn=lambda: NOW)
                for _ in conns]  # fmt: skip
    # Each connection belongs to its thread's work only; SQLite's own lock decides between separate processes.
    errors = []

    def go(x):
        try:
            x.start()
            x.join(20)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=go, args=(x,)) for x in builders]
    [t.start() for t in threads]
    [t.join() for t in threads]
    [c.close() for c in conns]
    assert not errors and world.conn.execute("SELECT COUNT(*) FROM research_briefing").fetchone()[0] == 1  # fmt: skip


def test_a_second_build_in_the_same_process_waits_for_nobody(world):
    world.builder._build.acquire()
    assert world.builder.build(world.conn) is None
    world.builder._build.release()


def test_readings_are_added_after_the_briefing_and_only_once(world):
    first, second = FakeJsonModel([READ] * 3), FakeJsonModel([YES] * 3)
    world.models = ("ready", (first, second))
    world.build()
    run = store.latest_run(world.conn, 1)
    assert (run.status, [r.text for r in run.readings]) == ("stored", [GOOD])
    world.build()
    assert len(first.calls) == 1  # nothing changed, so nothing is asked again


def test_only_official_figures_reach_a_model_when_the_source_denies_it(world):
    world.forecasts()
    world.registry = {k: replace(i, llm_processing=type(i.llm_processing).DENIED) for k, i in world.registry.items()}  # fmt: skip
    first = FakeJsonModel([READ])
    world.models = ("ready", (first, FakeJsonModel([YES])))
    world.build()
    prompt = first.calls[0][1]
    assert "[unemployment]" in prompt
    assert not any(word in prompt for word in ("projection", "revision", "surprise", "Example Central", "forecast"))  # fmt: skip


def test_a_model_that_fails_is_tried_again_only_after_a_pause(world):
    first = FakeJsonModel([ProviderError("timeout", retryable=True)] * 2 + [READ])
    world.models = ("ready", (first, FakeJsonModel([YES])))
    assert world.build() == "stored" and world.latest() is not None
    world.build()
    assert len(first.calls) == 1
    world.now = NOW + b.RETRY_AFTER
    world.build()
    world.now = NOW + 2 * b.RETRY_AFTER
    world.build()
    assert len(first.calls) == 3 and store.latest_run(world.conn, 1).status == "stored"


def test_a_withdrawn_permission_hides_a_stored_briefing_and_the_next_one_goes_without(world):
    world.forecasts()
    world.build()
    world.registry = world.registry | {"ref_central": replace(world.registry["ref_central"], review_status=ReviewStatus.NEEDS_REVIEW)}  # fmt: skip
    assert world.latest() is None
    assert [e.title for e in store.history(world.conn, world.registry, world.stated())] == [None]
    assert world.build() == "stored"
    assert not any(f.institution == "ref_central" for f in world.latest().snapshot.facts)


def test_a_purge_empties_every_briefing_that_used_the_document(world, tmp_path):
    world.forecasts()
    world.models = ("ready", (FakeJsonModel([READ]), FakeJsonModel([YES])))
    world.build()
    used = world.latest().snapshot.versions
    plan = plan_purge(world.conn, "ref_central", version_ids=used)
    apply_purge(world.conn, plan, ArtifactStore(tmp_path / "raw"), reason="takedown", purged_by="Test Owner", note="synthetic", now=NOW)  # fmt: skip
    row = world.conn.execute("SELECT * FROM research_briefing").fetchone()
    assert (row["snapshot"], row["content"]) == (None, None) and row["facts"] > 0
    assert world.conn.execute("SELECT COUNT(*) FROM research_briefing_reading").fetchone()[0] == 0
    assert world.latest() is None and world.build() == "stored"


def test_a_stored_briefing_cannot_be_changed(world):
    world.models = ("ready", (FakeJsonModel([READ]), FakeJsonModel([YES])))
    world.build()
    for sql in ("UPDATE research_briefing SET content = 'x'", "UPDATE research_briefing SET content = NULL, snapshot = NULL",
                "DELETE FROM research_briefing", "UPDATE research_briefing_reading SET codes = '[]'",
                "DELETE FROM research_briefing_reading", "DELETE FROM research_briefing_reading_run"):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError):
            world.conn.execute(sql)


def test_a_model_address_off_this_machine_is_never_used():
    env = {"NZSTATS_TABLE_LLM_BASE_URL": "http://example.org/v1", "NZSTATS_TABLE_LLM_MODEL": "m"}
    assert b.local_models(env) == ("unavailable", None)
    assert b.local_models({}) == ("not_configured", None)


def test_an_owner_withdrawal_hides_the_stored_briefing_that_used_it(world):
    world.forecasts()
    world.build()
    assert world.latest().id == 1
    newest = world.conn.execute("SELECT MAX(id) FROM research_summary").fetchone()[0]
    world.owner(withdrawn=[{"summary_id": newest, "withdrawn_by": "owner", "withdrawn_on": "2026-12-27", "note": "wrong"}])  # fmt: skip
    assert world.latest() is None
    assert [e.title for e in store.history(world.conn, world.registry, world.stated())] == [None]
    assert world.build() == "stored" and world.latest().id == 2
    kept = [
        f.signal["points"]
        for f in world.latest().snapshot.facts
        if f.signal.get("kind") == "projection"
    ]
    assert kept and all(
        "2.4" not in point for points in kept for point in points
    )  # the earlier document still counts


@pytest.mark.parametrize("text", ["{", json.dumps({"drafts": []})])
def test_forecasts_switched_off_or_an_unreadable_file_hide_it_too(world, text):
    world.forecasts()
    world.build()
    (world.settings.data_dir / "internal-drafts.json").write_text(text)
    assert world.latest() is None
    world.build()
    assert world.latest().id == 2 and not any(f.versions for f in world.latest().snapshot.facts)


def test_a_briefing_without_forecasts_never_depends_on_the_owner_file(world):
    world.build()
    (world.settings.data_dir / "internal-drafts.json").write_text("{")
    assert world.latest().id == 1
