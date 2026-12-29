import argparse

import pytest

from nzstats.research import cli
from nzstats.store.db import connect, migrate
from tests.research.econometrics.support import NOW
from tests.research.prospective.support import forecasts, nowcasts, store_figures


@pytest.fixture
def world(tmp_path, monkeypatch):
    path = tmp_path / "nzstats.db"
    conn = connect(path)
    migrate(conn)
    store_figures(conn)
    nowcasts(tmp_path).build(conn)
    forecasts().build(conn)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    return argparse.Namespace(db_path=path)


def test_the_commands_read_only(world, capsys):
    before = world.db_path.read_bytes()
    assert cli._track_record(argparse.Namespace(), world, {}) == 0
    assert "forecasts wait for their result; 0 were judged" in capsys.readouterr().out
    assert cli._inflation(argparse.Namespace(), world, {}) == 0
    out = capsys.readouterr().out
    assert "(not the CPI)" in out and "exploratory, on quarters already seen" in out
    assert world.db_path.read_bytes() == before


def test_the_commands_say_why_they_cannot_run(tmp_path, capsys):
    missing = argparse.Namespace(db_path=tmp_path / "none.db")
    assert cli._track_record(argparse.Namespace(), missing, {}) == 3
    empty = connect(tmp_path / "empty.db")
    migrate(empty)
    empty.close()
    assert cli._inflation(argparse.Namespace(), argparse.Namespace(db_path=tmp_path / "empty.db"), {}) == 3  # fmt: skip
    assert "no monthly prices" in capsys.readouterr().out
