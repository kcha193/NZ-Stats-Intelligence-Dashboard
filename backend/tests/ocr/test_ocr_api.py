"""`/api/ocr`, the offline import and what serves them (Phase 4AU). Real excerpts, no network."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.cli import main
from nzstats.config import load_settings
from nzstats.ocr.collect import import_ocr
from nzstats.ocr.source import OcrSourceError
from nzstats.ocr.store import current_ocr
from nzstats.sources.artifacts import ArtifactStore
from nzstats.store.db import connect, migrate

from .rbnz_support import DECISIONS, RATES, page

NOW = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)


@pytest.fixture()
def app(tmp_path):
    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path / "data")})
    built = create_app(settings)
    built.state.now = lambda: NOW
    return built, settings


def stored(settings, now=NOW):
    conn = connect(settings.db_path)
    try:
        return import_ocr(conn, DECISIONS.encode(), RATES, ArtifactStore(settings.raw_dir), now)
    finally:
        conn.close()


def test_nothing_collected_is_an_empty_answer_not_an_error(app):
    r = TestClient(app[0]).get("/api/ocr")
    assert r.status_code == 200 and r.json() is None


def test_the_current_rate_with_its_dates_history_and_source(app):
    assert stored(app[1]) is True
    body = TestClient(app[0]).get("/api/ocr").json()
    assert (body["rate"], body["announced_on"], body["effective_on"]) == (
        3.0,
        "2026-12-09",
        "2026-12-10",
    )
    assert body["pending"] is None and body["stale"] is False and body["corrected"] == 0
    last = body["decisions"][-1]
    assert (last["rate"], last["announced_on"]) == (3.0, "2026-12-09")
    assert body["decisions"] == sorted(body["decisions"], key=lambda d: d["announced_on"])
    assert body["quarters"][-1]["period"] == "2026-09" and body["series_id"] == "INM.DP1.N"
    assert body["source"] == "Reserve Bank of New Zealand"
    assert body["checked_at"].endswith("+13:00")


def test_a_rate_not_confirmed_for_a_week_says_so(app):
    stored(app[1], NOW - timedelta(days=8))
    assert TestClient(app[0]).get("/api/ocr").json()["stale"] is True


def test_importing_the_same_files_again_changes_nothing(app):
    assert (stored(app[1]), stored(app[1])) == (True, False)


def test_files_that_disagree_store_nothing(tmp_path):
    conn = connect(tmp_path / "x.db")
    migrate(conn)
    wrong = page(("9 December 2026", "3.25")).encode()
    with pytest.raises(OcrSourceError):
        import_ocr(conn, wrong, RATES, ArtifactStore(tmp_path / "raw"), NOW)
    assert current_ocr(conn) is None
    assert conn.execute("SELECT COUNT(*) FROM raw_artifact").fetchone()[0] == 0


def test_the_import_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NZSTATS_DATA_DIR", str(tmp_path / "data"))
    a, b = tmp_path / "d.html", tmp_path / "r.xlsx"
    a.write_text(DECISIONS)
    b.write_bytes(RATES)
    assert main(["ocr-import", str(a), str(b)]) == 0
    assert "stored" in capsys.readouterr().out
    assert main(["ocr-import", str(b), str(a)]) == 1  # the files the wrong way round
    assert "refused: " in capsys.readouterr().out
    assert main(["ocr-import", str(tmp_path / "none"), str(b)]) == 2


def test_the_public_snapshot_never_asks_for_it():
    from pathlib import Path

    import nzstats.publish.snapshot as snapshot

    assert "/ocr" not in Path(snapshot.__file__).read_text()
