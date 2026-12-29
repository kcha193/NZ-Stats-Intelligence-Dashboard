"""Migration 020 (Phase 5B) adds the econometrics tables only, and rolls back to what was there."""

from pathlib import Path

from nzstats.store.db import connect, migrate

from .test_migration import _apply_up_to
from .test_migration_018 import _objects

ROLLBACK = (
    Path(__file__).resolve().parents[3] / "scripts" / "rollback" / "020_econometrics_down.sql"
)


def test_it_adds_only_its_own_tables_and_rolls_back_cleanly(tmp_path):
    conn = connect(tmp_path / "old.db")
    _apply_up_to(conn, 19)
    before = _objects(conn)
    assert migrate(conn) >= 20
    after = _objects(conn)
    assert {k: after[k] for k in before} == before
    added = {
        n for n in set(after) - set(before) if "research_prospective" not in n
    }  # migration 021
    assert added and all("research_econ" in n for n in added)
    conn.executescript(
        ROLLBACK.with_name("021_prospective_forecasts_down.sql").read_text(encoding="utf-8")
    )
    conn.executescript(ROLLBACK.read_text(encoding="utf-8"))
    assert _objects(conn) == before
    assert migrate(conn) >= 20  # and it can be applied again
