"""Phase 5C: monthly prices are read for the local pages. The public snapshot stays as it was, and stays publishable."""

import json
import shutil
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.config import load_settings
from nzstats.publish.snapshot import export_snapshot
from tests.publish.conftest import _ingest
from tests.spi_support import NOW, seed_spi

LATER = datetime(2026, 12, 20, tzinfo=UTC)


def test_a_price_release_never_blocks_or_enters_the_public_snapshot(full_dir, tmp_path):
    shutil.copytree(full_dir, tmp_path / "data")
    _ingest(tmp_path / "data", lambda rt, site, _: seed_spi(rt, site), ("2026-11",), NOW)
    out = tmp_path / "snapshot"
    export_snapshot(tmp_path / "data", out, now=LATER, allow_fixtures=True)  # it validates it
    listed = json.loads((out / "releases.json").read_text())["payload"]
    (mine,) = [r for r in listed if r["series_slug"] == "selected-price-indexes" and r["status"] == "published"]  # fmt: skip
    assert mine["has_analysis"] is False
    assert not [f for f in out.rglob("*.json") if "spi.index" in f.read_text()]


def test_the_local_dashboard_still_collects_what_it_does_not_explain(tmp_path):
    app = create_app(load_settings({"NZSTATS_DATA_DIR": str(tmp_path)}))
    with TestClient(app):
        assert app.state.collected_slugs - app.state.analysable_slugs == {"selected-price-indexes"}
