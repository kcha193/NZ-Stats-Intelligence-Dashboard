"""The briefing's routes: off by default, local dashboard only, read-only but for one guarded POST. SYNTHETIC."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.clock import AKL
from nzstats.research.briefing.api import briefing_router
from nzstats.research.briefing.builder import BriefingBuilder
from nzstats.research.contract import ProviderError
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.local_model import FakeJsonModel
from nzstats.research.private_api import CLIENT_HEADER
from nzstats.research.registry import RegistryError
from nzstats.signals.indicators import BY_KEY

from .support import NOV, NOW, seed, store_decisions
from .test_builder import GOOD, READ, YES, World

LOCAL = {"host": "127.0.0.1:8000", CLIENT_HEADER: "dashboard"}
ORIGIN = {"origin": "http://127.0.0.1:8000"}
BASE = "/api/internal/briefing"
GETS = ("", "/history", "/developments", "/1")
REFUSED = "Unemployment is 9.9%, REFUSED TEXT."


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    return w


def client(world, *, enabled=True, builder=True):
    routers = [internal_drafts_router(enabled=enabled, registry=lambda: world.registry, briefing=world.builder if builder else None)]  # fmt: skip
    return TestClient(create_app(world.settings, routers=routers))


def get(c, path="", **headers):
    return c.get(BASE + path, headers=LOCAL | headers)


def test_the_page_before_the_first_briefing(world):
    body = get(client(world)).json()
    assert body["briefing"] is None and body["status"]["outcome"] is None


def test_a_series_that_was_never_stored_is_named_as_missing(world):
    world.build()
    c = client(world)
    assert get(c).json()["missing"] == []
    slug = BY_KEY["net_migration"].slug
    world.conn.execute(
        "INSERT INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at, updated_at)"
        " VALUES ('m', ?, 'October migration', '2026-10', '2020-12-09T21:45:00Z', 'published', 't', 't')", (slug,))  # fmt: skip
    assert get(c).json()["missing"] == ["October migration"]


def test_a_stored_briefing_with_its_evidence(world):
    world.build()
    c = client(world)
    r = get(c)
    body = r.json()["briefing"]
    assert r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"]
    ids = {f["id"] for f in body["facts"]}
    statements = [s for x in body["sections"] + body["banking"] for s in x["statements"]]
    assert statements and all(set(s["fact_ids"]) <= ids for s in statements)
    jobs = next(f for f in body["facts"] if f["id"] == "unemployment")
    assert (jobs["signal"]["value"], jobs["published_on"]) == (5.7, "2026-11-04")
    assert body["readings"]["state"] == "not_configured"
    assert get(c, "/1").json()["title"] == body["title"]
    assert [i["id"] for i in get(c, "/history").json()["items"]] == [1]
    assert get(c, "/2").status_code == 404


def test_every_route_needs_the_local_dashboard_and_the_switch(world):
    world.build()
    c, off = client(world), client(world, enabled=False)
    for path in GETS:
        assert get(c, path).status_code == 200
        assert off.get(BASE + path, headers=LOCAL).status_code == 404
        assert c.get(BASE + path, headers={"host": "127.0.0.1:8000"}).status_code == 403
        assert get(c, path, host="evil.example").status_code == 403
        assert get(c, path, origin="http://evil.example").status_code == 403
    assert off.post(BASE + "/refresh", headers=LOCAL | ORIGIN).status_code == 404
    plain = TestClient(create_app(world.settings))
    assert plain.get(BASE, headers=LOCAL).status_code == 404


def test_only_the_page_itself_can_ask_for_a_briefing(world):
    c = client(world)
    assert c.post(BASE + "/refresh", headers=LOCAL).status_code == 403
    assert c.post(BASE + "/refresh", headers=LOCAL | {"origin": "http://localhost:8000"}).status_code == 403  # fmt: skip
    assert world.conn.execute("SELECT COUNT(*) FROM research_briefing").fetchone()[0] == 0
    assert c.post(BASE + "/refresh", headers=LOCAL | ORIGIN).status_code == 200
    world.builder.join(10)
    assert get(c).json()["briefing"]["id"] == 1


def test_reading_a_page_writes_nothing_and_calls_no_model(world):
    model = FakeJsonModel([READ])
    world.build()
    world.models = ("ready", (model, model))
    c = client(world)
    before = world.conn.execute("PRAGMA data_version").fetchone()[0]
    [get(c, p) for p in GETS]
    assert world.conn.execute("PRAGMA data_version").fetchone()[0] == before and not model.calls


def test_a_reading_is_shown_and_a_refused_one_is_only_counted(world):
    both = json.loads(READ)
    both["readings"].append({"fact_ids": ["unemployment"], "reading": REFUSED})
    world.models = ("ready", (FakeJsonModel([json.dumps(both), '{"readings": []}']), FakeJsonModel([YES])))  # fmt: skip
    world.build()
    r = get(client(world))
    readings = r.json()["briefing"]["readings"]
    assert (readings["state"], [i["text"] for i in readings["items"]]) == ("shown", [GOOD])
    assert readings["refused"]["number_in_reading"] == 1 and "REFUSED TEXT" not in r.text


def test_a_failed_model_says_so_and_costs_nothing_else(world):
    world.models = ("ready", (FakeJsonModel([ProviderError("timeout", retryable=True)]), FakeJsonModel([])))  # fmt: skip
    world.build()
    body = get(client(world)).json()["briefing"]
    assert body["readings"]["state"] == "failed" and body["leads"]


def test_an_unreadable_registry_shows_nothing(world):
    world.build()

    def broken():
        raise RegistryError("SECRET PATH")

    router = internal_drafts_router(enabled=True, registry=broken, briefing=world.builder)
    c = TestClient(create_app(world.settings, routers=[router]))
    r = get(c)
    assert r.json()["briefing"] is None and "SECRET" not in r.text
    assert get(c, "/1").status_code == 404


def test_developments_for_a_window_and_its_limits(world):
    c = client(world)

    def of(q):
        return get(c, f"/developments?{q}")  # fmt: skip

    body = of("start=2026-11-04&end=2026-11-04").json()
    assert {f["id"] for f in body["items"]} == {"unemployment", "employment", "wages"}
    assert (body["start"], body["end"]) == ("2026-11-04", "2026-11-04")
    assert of("start=2026-11-05&end=2026-11-30").json()["items"] == []
    for bad in ("start=2026-11-04", "start=2026-11-04&end=2026-11-01", "start=1990-01-01&end=2026-11-01", "days=0", "days=99999", "start=x&end=y"):  # fmt: skip
        assert of(bad).status_code == 422


def test_a_new_briefing_changes_the_version_the_open_page_watches(world):
    from nzstats.pipeline.refresh import refresh_status

    before = refresh_status(world.conn, ["x"], "on_open").data_version
    world.build()
    assert refresh_status(world.conn, ["x"], "on_open").data_version != before


def test_the_builder_runs_as_the_last_step_of_the_on_open_check(world, monkeypatch):
    """`serve` wires it, and only when the briefing can be read."""
    import uvicorn

    from nzstats import cli

    made = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **_: made.update(app=app))
    monkeypatch.setenv("NZSTATS_DATA_DIR", str(world.settings.data_dir))
    assert cli.main(["serve", "--internal-drafts"]) == 0
    last = made["app"].state.refresh._extras[-1]
    assert isinstance(last.__self__, BriefingBuilder)
    assert cli.main(["serve", "--no-internal-drafts"]) == 0
    assert not any(isinstance(getattr(x, "__self__", None), BriefingBuilder) for x in made["app"].state.refresh._extras)  # fmt: skip


def test_a_withdrawn_forecast_is_gone_from_every_route_at_once(world):
    world.forecasts()
    world.build()
    c = client(world)
    assert any(f["domain"] == "forecasts" for f in get(c).json()["briefing"]["facts"])
    world.owner(auto_display=None)
    assert get(c).json()["briefing"] is None and get(c, "/1").status_code == 404
    assert get(c, "/history").json()["items"] == [
        {"id": 1, "as_of": "2026-12-27T13:00:00+13:00", "title": None}
    ]


def test_a_release_that_is_only_due_is_not_said_to_be_published(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    add = "INSERT INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at, updated_at) VALUES (?,'labour-market-statistics',?,'x',?,?,'t','t')"  # fmt: skip
    w.conn.execute(add, ("a", "Seen", "2026-12-01T21:45:00Z", "published"))
    w.conn.execute(add, ("b", "Due", "2026-12-20T21:45:00Z", "scheduled"))
    w.conn.commit()
    page = get(client(w)).json()
    assert (page["missing"], page["due"]) == (["Seen"], ["Due"])


def test_the_last_days_are_whole_days_and_equal_the_same_dates(tmp_path):
    w = World(tmp_path)
    seed(w.conn)

    def gate(request: Request) -> None:
        return None

    router = briefing_router(gate=gate, load=lambda: w.registry, now_fn=lambda: NOW)
    c = TestClient(create_app(w.settings, routers=[router]))
    today = NOW.astimezone(AKL).date()
    days = (
        today - NOV.astimezone(AKL).date()
    ).days  # the first day is the one the labour figures came out on
    last = get(c, f"/developments?days={days}").json()
    dates = get(c, f"/developments?start={today - timedelta(days=days)}&end={today}").json()
    assert last["items"] == dates["items"] and "unemployment" in {i["id"] for i in last["items"]}
    ahead = today + timedelta(days=1)
    assert get(c, f"/developments?start={ahead}&end={ahead}").status_code == 422
    over = get(c, f"/developments?start={today}&end={ahead}").json()
    assert (over["start"], over["end"]) == (str(today), str(today))
    store_decisions(w.conn, [(date(2026, 7, 8), "2.50"), (NOV.astimezone(AKL).date(), "2.75")])
    assert "ocr_decision" in str(get(c, f"/developments?days={days}").json()["items"])
