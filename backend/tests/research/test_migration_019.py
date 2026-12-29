"""Migration 019 (Phase 5A) adds the briefing tables only, and rolls back to what was there."""

from pathlib import Path

from nzstats.store.db import connect, migrate

from .test_migration import _apply_up_to
from .test_migration_018 import _objects

ROLLBACK = Path(__file__).resolve().parents[3] / "scripts" / "rollback" / "019_briefing_down.sql"


def test_it_adds_only_its_own_tables_and_rolls_back_cleanly(tmp_path):
    conn = connect(tmp_path / "old.db")
    _apply_up_to(conn, 18)
    before = _objects(conn)
    assert migrate(conn) >= 19
    after = _objects(conn)
    assert {k: after[k] for k in before} == before
    later = ("research_econ", "research_prospective")  # migrations 020 and 021
    added = {n for n in set(after) - set(before) if not any(x in n for x in later)}
    assert added and all("research_briefing" in n for n in added)
    conn.executescript(ROLLBACK.read_text(encoding="utf-8"))
    assert {k: v for k, v in _objects(conn).items() if not any(x in k for x in later)} == before
    assert migrate(conn) >= 19  # and it can be applied again
