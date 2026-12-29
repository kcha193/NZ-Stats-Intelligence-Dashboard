"""The two Phase 5C routes: off by default, local dashboard only, read-only, and honest when there is nothing. SYNTHETIC."""

import json

import pytest
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.config import load_settings
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.private_api import CLIENT_HEADER
from nzstats.research.prospective import api
from nzstats.store.db import connect, migrate
from tests.research.econometrics.support import NOW
from tests.research.prospective.support import forecasts, nowcasts, store_figures

LOCAL = {"host": "127.0.0.1:8000", CLIENT_HEADER: "dashboard"}
INFLATION, TRACK = "/api/internal/econometrics/inflation", "/api/internal/econometrics/track-record"  # fmt: skip


def make(path):
    settings = load_settings({"NZSTATS_DATA_DIR": str(path)})
    conn = connect(settings.db_path)
    migrate(conn)
    return settings, conn


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    path = tmp_path_factory.mktemp("data")
    settings, conn = make(path)
    store_figures(conn)
    nowcasts(path).build(conn)
    assert forecasts().build(conn) == "stored"
    return settings


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(api, "utc_now", lambda: NOW)


def client(settings, *, enabled=True):
    return TestClient(create_app(settings, routers=[internal_drafts_router(enabled=enabled, registry=dict)]))  # fmt: skip


def get(settings, route):
    r = client(settings).get(route, headers=LOCAL)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_inflation_view(world):
    body = get(world, INFLATION)
    assert body["status"]["outcome"] == "stored" and body["state"]["design_version"] == "infl-design-1"  # fmt: skip
    assert body["monthly"]["month"] == "2026-11" and len(body["monthly"]["groups"]) == 10
    (q,) = body["quarters"]
    assert q["quarter"] == "2026-12" and q["horizon"] == "h2"
    assert [f["shown"] for f in q["forecasts"]].count(True) == 1
    parts = q["parts"]
    components = next(f for f in q["forecasts"] if f["model"] == "components")
    assert sum(p["points"] for p in parts["parts"]) + parts["rest_points"] == pytest.approx(components["value"])  # fmt: skip
    assert q["lowest"] <= components["value"] <= q["highest"]
    assert {p["model"] for p in q["paths"]} == {
        next(f["model"] for f in q["forecasts"] if f["shown"]),
        "components",
    }
    assert body["exploratory"]["references"]["h0"] == "ar"
    assert {r["sample"] for r in body["exploratory"]["rows"]} == {"all", "calm", "recent"}


def test_a_range_is_given_only_with_its_family_and_in_order(world):
    for f in get(world, INFLATION)["quarters"][0]["forecasts"]:
        assert bool(f["ranges"]) == (f["family"] is not None)
        lows = [r["low"] for r in f["ranges"]]
        assert lows == sorted(lows, reverse=True)
        assert all(r["low"] <= f["value"] <= r["high"] for r in f["ranges"] if r["level"] >= 0.8)


def test_events_have_a_number_or_a_reason(world):
    events = get(world, INFLATION)["events"]
    assert {e["event"] for e in events} == {"gdp_falls", "inflation_above_3", "inflation_eases", "unemployment_rises"}  # fmt: skip
    assert all((e["probability"] is None) != (e["withheld"] is None) for e in events)


def test_the_track_record_before_any_result(world):
    body = get(world, TRACK)
    assert body["needs"] == {"supported": 8, "coverage": 20, "test": 30}
    assert body["records"] == [] and body["judged"] == [] and body["archived"] > 20
    assert {w["target"] for w in body["waiting"]} == {"gdp", "cpi", "unemployment"}
    assert {c["target"] for c in body["calibration"]} == {"gdp", "cpi", "unemployment"}
    assert len(body["vintages"]) == 5


def test_nothing_is_served_when_off_or_to_anyone_else(world):
    for path in (INFLATION, TRACK):
        assert client(world, enabled=False).get(path, headers=LOCAL).status_code == 404
        assert client(world).get(path, headers={"host": "127.0.0.1:8000"}).status_code != 200
        assert client(world).get(path, headers=LOCAL | {"host": "evil.example"}).status_code != 200
        assert "no-store" in client(world).get(path, headers=LOCAL).headers["cache-control"]


def test_both_views_before_anything_is_stored(tmp_path):
    settings, _ = make(tmp_path)
    body = get(settings, INFLATION)
    assert (body["state"], body["monthly"], body["quarters"], body["events"]) == (None, None, [], [])  # fmt: skip
    body = get(settings, TRACK)
    assert (body["began"], body["archived"], body["waiting"], body["calibration"]) == (None, 0, [], [])  # fmt: skip


def test_a_damaged_state_takes_away_only_what_it_holds(tmp_path):
    settings, conn = make(tmp_path)
    store_figures(conn)
    nowcasts(tmp_path).build(conn)
    forecasts().build(conn)
    row = dict(conn.execute("SELECT * FROM research_prospective_state").fetchone())
    payload = json.loads(row["payload"]) | {"exploratory": {"rows": 3}, "calibration": {"x": 1}}
    conn.execute("DROP TRIGGER research_prospective_state_immutable")
    conn.execute("UPDATE research_prospective_state SET payload = ?", (json.dumps(payload),))
    body = get(settings, INFLATION)
    assert body["exploratory"] is None and body["quarters"] and body["monthly"]
    assert get(settings, TRACK)["calibration"] == [] and get(settings, TRACK)["vintages"]
    conn.execute("UPDATE research_prospective_state SET payload = '{'")
    assert get(settings, INFLATION)["monthly"] and get(settings, INFLATION)["state"] is None


def test_the_nowcast_page_also_makes_the_archive(tmp_path):
    settings, conn = make(tmp_path)
    store_figures(conn)
    b = nowcasts(tmp_path)
    b._then = forecasts().build
    b.start()
    b.join(60)
    assert conn.execute("SELECT outcome FROM research_prospective_check").fetchone()[0] == "stored"
