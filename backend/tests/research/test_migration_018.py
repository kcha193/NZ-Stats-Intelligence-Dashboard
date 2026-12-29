"""Migration 018 (Phase 4AV) adds the forecast vintage and interpretation tables only, and rolls back to what was there."""

from pathlib import Path

from nzstats.store.db import connect, migrate

from .test_migration import _apply_up_to

ROLLBACK = Path(__file__).resolve().parents[3] / "scripts" / "rollback" / "018_forecast_vintages_down.sql"  # fmt: skip


def _objects(conn):
    return {r[0]: r[1] for r in conn.execute("SELECT name, sql FROM sqlite_master")}


def test_it_adds_only_its_own_tables_and_rolls_back_cleanly(tmp_path):
    conn = connect(tmp_path / "old.db")
    _apply_up_to(conn, 17)
    before = _objects(conn)
    assert migrate(conn) >= 18
    after = _objects(conn)
    assert {k: after[k] for k in before} == before
    later = ("research_briefing", "research_econ", "research_prospective")  # migrations 019 to 021
    added = {n for n in set(after) - set(before) if not any(x in n for x in later)}
    assert added and all("research_vintage_" in n or "research_insight" in n for n in added)
    conn.executescript(ROLLBACK.read_text(encoding="utf-8"))
    assert {k: v for k, v in _objects(conn).items() if not any(x in k for x in later)} == before
    assert migrate(conn) >= 18  # and it can be applied again
