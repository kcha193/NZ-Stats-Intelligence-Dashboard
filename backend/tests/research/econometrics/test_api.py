"""The nowcast page's routes: off by default, local dashboard only, read-only but for one guarded POST. SYNTHETIC."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.config import load_settings
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.econometrics.builder import EconometricsBuilder
from nzstats.research.private_api import CLIENT_HEADER
from nzstats.store.db import connect, migrate
from tests.research.econometrics.support import NOW, seed
from tests.research.econometrics.test_nowcast import CUTS, once

LOCAL = {"host": "127.0.0.1:8000", CLIENT_HEADER: "dashboard"}
ORIGIN = {"origin": "http://127.0.0.1:8000"}
BASE = "/api/internal/econometrics"
GETS = ("", "/backtest/gdp/h2")


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path_factory.mktemp("data"))})
    conn = connect(settings.db_path)
    migrate(conn)
    seed(conn, cuts=CUTS)
    b = EconometricsBuilder(settings, evaluation=lambda d, p: once(), study=lambda d: {"growth": None, "inflation": None, "factor": []}, now_fn=lambda: NOW)  # fmt: skip
    assert b.build(conn) == "stored"
    return settings, b


def client(world, *, enabled=True) -> TestClient:
    settings, b = world
    return TestClient(create_app(settings, routers=[internal_drafts_router(enabled=enabled, registry=dict, econometrics=b)]))  # fmt: skip


def test_the_page_shows_one_nowcast_for_each_target(world):
    body = client(world).get(BASE, headers=LOCAL).json()
    shown = {n["target"]: n for n in body["run"]["nowcasts"]}
    assert set(shown) == {"gdp", "cpi", "unemployment"}
    gdp = shown["gdp"]
    assert (gdp["quarter"], gdp["horizon"]) == ("2026-12", "h2")
    assert gdp["base"] + sum(p["value"] for p in gdp["parts"]) == pytest.approx(gdp["value"])
    assert gdp["path"][0]["change"] is None and gdp["path"][-1]["value"] == pytest.approx(gdp["value"])  # fmt: skip
    assert gdp["reserve_bank"] is None and gdp["previous"] is None
    assert gdp["training"]["last"] == "2026-09"


def test_the_backtest_gives_results_and_forecasts(world):
    body = client(world).get(BASE + "/backtest/gdp/h2", headers=LOCAL).json()
    assert len(body["points"]) == 63 and {"mean", "bridge_cards"} <= set(
        body["points"][0]["values"]
    )
    assert client(world).get(BASE + "/backtest/cpi/h4", headers=LOCAL).status_code == 404
    assert client(world).get(BASE + "/backtest/house/h1", headers=LOCAL).status_code == 422


def test_nothing_is_served_when_off_or_to_anyone_else(world):
    for path in GETS:
        assert client(world, enabled=False).get(BASE + path, headers=LOCAL).status_code == 404
        assert client(world).get(BASE + path, headers={"host": "127.0.0.1:8000"}).status_code != 200
        assert client(world).get(BASE + path, headers=LOCAL | {"host": "evil.example"}).status_code != 200  # fmt: skip


def test_a_refresh_needs_the_pages_own_origin(world):
    c = client(world)
    assert c.post(BASE + "/refresh", headers=LOCAL).status_code == 403
    assert c.post(BASE + "/refresh", headers=LOCAL | {"origin": "http://evil.example"}).status_code == 403  # fmt: skip
    got = c.post(BASE + "/refresh", headers=LOCAL | ORIGIN)
    assert got.status_code == 200
    world[1].join(20)
    assert c.get(BASE, headers=LOCAL).json()["status"]["outcome"] == "unchanged"


def test_responses_are_not_cached(world):
    got = client(world).get(BASE, headers=LOCAL)
    assert "no-store" in got.headers["cache-control"]


def test_the_page_before_the_first_run(tmp_path):
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path)})
    migrate(connect(settings.db_path))
    app = create_app(settings, routers=[internal_drafts_router(enabled=True, registry=dict)])
    body = TestClient(app).get(BASE, headers=LOCAL).json()
    assert body == {"run": None, "status": {"building": False, "checked_at": None, "outcome": None}, "history": []}  # fmt: skip


def test_a_damaged_run_is_passed_over(world, tmp_path):
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path)})
    conn = connect(settings.db_path)
    migrate(conn)
    conn.execute("INSERT INTO research_econ_run(fingerprint, design_version, code_version, created_at, seconds, payload)"
                 " VALUES (?, 'x', 'x', '2026-12-27T00:00:00Z', 1, ?)", ("0" * 64, json.dumps({"cells": 3})))  # fmt: skip
    app = create_app(settings, routers=[internal_drafts_router(enabled=True, registry=dict)])
    assert TestClient(app).get(BASE, headers=LOCAL).json()["run"] is None
