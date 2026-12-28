"""The run, its payload, the readiness audit and the command. SYNTHETIC figures."""

from __future__ import annotations

import argparse
import json
import sqlite3

import pytest

from nzstats.research import cli
from nzstats.research.econometrics import design, readiness, run
from nzstats.research.econometrics.data import load
from tests.research.econometrics.support import NOW, dataset, economy, seed


@pytest.fixture(scope="module")
def small():
    return run.evaluate_all(dataset(), ("unemployment",), holdout=True)


def test_a_payload_survives_json_and_comes_back_the_same(small):
    body = json.loads(json.dumps(run.to_payload(small)))
    assert run.from_payload(body) == small


def test_the_holdout_stays_closed_unless_asked():
    cells = run.evaluate_all(dataset(), ("unemployment",))
    assert all(c.holdout is None for c in cells.values())
    assert all(
        "no_holdout" in m.reasons
        for c in cells.values()
        for m in c.models.values()
        if m.status == "experimental"
    )


def test_the_holdout_ends_with_the_last_result(small):
    assert small["unemployment", "h2"].holdout == ("2022-03", "2026-09")


def test_two_runs_on_the_same_data_agree(small):
    assert run.evaluate_all(dataset(), ("unemployment",), holdout=True) == small


def test_readiness_counts_what_is_held(conn: sqlite3.Connection):
    points = economy()
    points[design.GDP].pop("2015-06")
    seed(conn, points)
    rows = {r.key: r for r in readiness.audit(conn, load(conn, NOW))}
    gdp = rows[design.GDP]
    assert (gdp.first, gdp.last, gdp.missing) == ("2000-03", "2026-09", 1)
    assert gdp.frequency == "quarterly" and gdp.copies == 1 and gdp.lag == 79
    assert rows[design.CARDS].missing == 0 and rows[design.CARDS].frequency == "monthly"


def test_readiness_measures_revisions_between_two_releases(conn: sqlite3.Connection):
    from nzstats.research.econometrics.data import Copy, Dataset

    a = Copy(
        1, "a", "2026-06-17T22:45:00Z", "2026-06-17T23:00:00Z", {"2025-12": 0.2, "2026-03": 0.5}
    )
    b = Copy(
        2,
        "b",
        "2026-09-16T22:45:00Z",
        "2026-09-16T23:00:00Z",
        {"2025-12": 0.2, "2026-03": 0.8, "2026-06": 0.1},
    )
    revised, size = readiness.revisions(Dataset({design.GDP: (a, b)}).copies[design.GDP])
    assert (revised, size) == (1, pytest.approx(0.3))


def test_real_time_origins_need_every_copy_captured_in_time():
    counts = readiness.real_time_origins(dataset())
    assert counts["gdp"][1] == 63 * 5 and 0 <= counts["gdp"][0] <= counts["gdp"][1]


def test_the_command_reads_only_and_writes_the_payload(conn, tmp_path, capsys, monkeypatch):
    seed(conn, economy())
    path = tmp_path / "copy.db"
    target = sqlite3.connect(path)
    conn.backup(target)
    target.close()
    before = path.read_bytes()
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    out = tmp_path / "out.json"
    args = argparse.Namespace(holdout=False, json=str(out), readiness=True, target=["unemployment"])
    settings = argparse.Namespace(db_path=path)
    assert cli._econometrics(args, settings, {}) == 0
    assert path.read_bytes() == before
    assert "unemployment/h0" in json.loads(out.read_text())["cells"]
    assert "holdout: not run" in capsys.readouterr().out


def test_the_command_explains_an_empty_database(conn, tmp_path, capsys, monkeypatch):
    path = tmp_path / "empty.db"
    target = sqlite3.connect(path)
    conn.backup(target)
    target.close()
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    args = argparse.Namespace(holdout=False, json=None, readiness=False, target=None)
    assert cli._econometrics(args, argparse.Namespace(db_path=path), {}) == 3
    assert "no official figures" in capsys.readouterr().out
