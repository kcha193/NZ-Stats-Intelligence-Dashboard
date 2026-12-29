"""Migration 017 (Phase 4AU) adds the cash rate tables and nothing else, and its rollback removes exactly them."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from nzstats.ocr.collect import import_ocr
from nzstats.sources.artifacts import ArtifactStore
from nzstats.store.db import connect, migrate
from tests.research.test_migration import _apply_up_to

from .rbnz_support import DECISIONS, RATES

ROLLBACK = Path(__file__).resolve().parents[3] / "scripts" / "rollback" / "017_ocr_down.sql"


def _objects(conn):
    """Everything but the tables of migrations 018 to 021, which have their own tests."""
    later = (
        "research_vintage_",
        "research_insight",
        "research_briefing",
        "research_econ",
        "research_prospective",
    )
    return {
        r[0]: r[2]
        for r in conn.execute("SELECT name, tbl_name, sql FROM sqlite_master")
        if not r[1].startswith(later)
    }


def test_it_adds_only_its_own_tables_and_rolls_back_cleanly(tmp_path):
    conn = connect(tmp_path / "old.db")
    _apply_up_to(conn, 16)
    before = _objects(conn)
    assert migrate(conn) >= 17
    import_ocr(
        conn,
        DECISIONS.encode(),
        RATES,
        ArtifactStore(tmp_path / "raw"),
        datetime(2026, 12, 27, tzinfo=UTC),
    )
    after = _objects(conn)
    assert {k: after[k] for k in before} == before
    assert all("ocr_" in name for name in set(after) - set(before))
    conn.executescript(ROLLBACK.read_text(encoding="utf-8"))
    assert _objects(conn) == before
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert migrate(conn) >= 17  # and it can be applied again
