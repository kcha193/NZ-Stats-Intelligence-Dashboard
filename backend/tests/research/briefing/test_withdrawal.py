"""Figures read from a PDF table and from the Reserve Bank's Statement: used in a briefing, and gone when a permission or the document goes.

The other withdrawal tests use figures a model read from text. These two reach the same panel through other tables. The PDF is
SYNTHETIC; the Statement is the committed excerpt of the real December 2026 file."""

from __future__ import annotations

from dataclasses import replace
from functools import partial

import pytest

from nzstats.ocr.collect import import_ocr
from nzstats.research import rbnz_ingest
from nzstats.research.bank_view import bank_view
from nzstats.research.briefing import builder, store
from nzstats.research.manual_import import import_document
from nzstats.research.purge import apply_purge, plan_purge
from nzstats.research.rbnz_ingest import extract_statement
from nzstats.sources.artifacts import ArtifactStore
from tests.ocr.rbnz_support import DECISIONS, RATES
from tests.research.pdf_table_support import table_pdf
from tests.research.test_rbnz_ingest import URL, reserve_bank
from tests.research.test_rbnz_tracks import DEC, FILE, by_day
from tests.research.test_table_view import ADAPTERS, stored

from .support import NOW, seed
from .test_builder import World


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    w.artifacts = ArtifactStore(w.settings.data_dir / "raw")
    return w


def from_a_table(world, monkeypatch):
    # It was published before the September quarter's unemployment, which it forecast: the briefing states how far off it was.
    def across(
        y, label, cells
    ):  # wider than the shared helper: the label has to state its adjustment
        return [(40, y, label), *((330 + 60 * i, y, c) for i, c in enumerate(cells))]

    body = table_pdf([[(330, 714, "Actual"), (450, 714, "Forecast"), *across(700, "", ["Dec-25", "Mar-26", "Jun-26", "Sep-26"])[1:],
                       *across(672, "Unemployment rate, seasonally adjusted (%)", ["5.1", "5.2", "5.3", "5.4"]),
                       (40, 650, "Source: Example Research")]])  # fmt: skip
    world.registry, version = stored(world.conn, world.artifacts, body, kind="bank")
    monkeypatch.setattr(builder, "bank_view", partial(bank_view, adapters=ADAPTERS))
    assert world.conn.execute("SELECT COUNT(*) FROM research_table_forecast").fetchone()[0] > 0
    return "example", version


def from_the_statement(world, monkeypatch):
    monkeypatch.setattr(rbnz_ingest, "official_history", by_day)
    monkeypatch.setattr(rbnz_ingest, "average_history", lambda c, as_of: ())
    world.registry = {"rbnz": reserve_bank(automated=False)}
    version = import_document(world.conn, world.registry["rbnz"], body=FILE.read_bytes(), file_format="xlsx", url=URL, importer="T",
                              note="saved", now=NOW, artifacts=world.artifacts, title="Statement data", published_on=DEC).version_id  # fmt: skip
    import_ocr(world.conn, DECISIONS.encode(), RATES, world.artifacts, NOW)
    assert extract_statement(world.conn, version, world.artifacts, world.registry, NOW).status == "stored"  # fmt: skip
    return "rbnz", version


def forecasts(held):
    return [f for f in held.snapshot.facts if f.versions]


@pytest.mark.parametrize("route", [from_a_table, from_the_statement])
@pytest.mark.parametrize("how", ["permission", "display", "document"])
def test_the_briefing_goes_with_its_source(world, monkeypatch, route, how):
    key, version = route(world, monkeypatch)
    assert world.build() == "stored"
    held = world.latest()
    assert forecasts(held) and all(set(f.versions) == {version} for f in forecasts(held))
    assert held.snapshot.versions == (version,)
    if how == "permission":
        world.registry = {key: replace(world.registry[key], manual_import="denied")}
    elif how == "display":
        world.owner(auto_display=False)
    else:
        plan = plan_purge(world.conn, key, version_ids=(version,))
        apply_purge(world.conn, plan, world.artifacts, reason="takedown", purged_by="T", note="synthetic", now=NOW)  # fmt: skip
    assert world.latest() is None
    assert [e.title for e in store.history(world.conn, world.registry, world.stated())] == [None]
    assert world.build() == "stored" and forecasts(world.latest()) == []
