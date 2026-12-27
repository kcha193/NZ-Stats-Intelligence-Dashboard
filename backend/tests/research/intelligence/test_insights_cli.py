"""`nzstats research insights`: codes and counts only, and a refusal when no source permits a model. SYNTHETIC."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from nzstats.config import load_settings
from nzstats.research import cli
from nzstats.research.intelligence.facts import Fact, facts_sha256
from nzstats.research.intelligence.interpret import permitted_facts
from nzstats.research.local_model import FakeJsonModel
from nzstats.research.purge import apply_purge, plan_purge
from nzstats.research.registry import ManualImport
from nzstats.sources.artifacts import ArtifactStore
from nzstats.store.db import connect
from tests.research.bank_support import synthetic_registry
from tests.research.test_bank_api import AUTO_FILE, quarterly

from .support import QUARTERS, store_release

FACT = Fact(
    "r1",
    "revision",
    "gdp",
    "gdp:annual",
    "ref_central",
    "Example Central Bank",
    "x",
    (),
    (),
    "up",
    (1,),
    ("manual",),
)
CPI = "cpi_inflation:annual"
GOOD = "The annual inflation forecast for the June 2027 quarter was raised to 2.4%."


@pytest.fixture()
def world(conn, tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / "internal-drafts.json").write_text(json.dumps(AUTO_FILE))
    quarterly(conn, "ref_central", 2.0, doc="research/outlook/i3", published_on="2026-07-02")
    quarterly(conn, "ref_central", 2.4, doc="research/outlook/i4", published_on="2026-10-02")
    points = {q: 1000.0 * 1.005**i for i, q in enumerate(QUARTERS) if q <= "2026-09"}
    store_release(conn, CPI, "2026-09", date(2026, 10, 22), points)
    monkeypatch.setenv("NZSTATS_DATA_DIR", str(data))
    monkeypatch.setenv("NZSTATS_TABLE_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("NZSTATS_TABLE_LLM_MODEL", "m")
    monkeypatch.setattr(cli, "_open", lambda _s: conn)

    def run(registry, reply):
        prompts = []

        def answer(_system, user):
            prompts.append(user)
            return json.dumps(reply(user))

        monkeypatch.setattr(cli, "_local_models", lambda _l: (FakeJsonModel(answer), None))
        code = cli._insights(argparse.Namespace(again=False), load_settings(), registry)
        return code, capsys.readouterr().out, prompts

    return run


def _raised(prompt):
    fact = next(line for line in prompt.splitlines() if line.startswith("[revision"))
    ids = [fact[1 : fact.index("]")]]
    return {"insights": [
        {"fact_ids": ids, "statement": GOOD, "interpretation": "This may suggest inflation stays higher for longer."},
        {"fact_ids": ids, "statement": GOOD.replace("2.4", "2.9"), "interpretation": "This may matter."},
    ]}  # fmt: skip


def test_a_checked_insight_is_stored_without_review_and_never_printed(world, conn, tmp_path):
    code, out, prompts = world(synthetic_registry(), _raised)
    assert code == 0 and len(prompts) == 1
    assert "accepted 1, refused for: number_not_in_facts 1" in out
    assert GOOD not in out


def test_every_document_behind_a_fact_is_recorded(world, tmp_path):
    """A revision quotes the older report too, so purging that one alone must remove the text (security review)."""
    world(synthetic_registry(), _raised)
    conn = connect(tmp_path / "t.db")
    rows = conn.execute(
        "SELECT DISTINCT s.version_id FROM research_insight_source s JOIN research_document_version v ON v.id=s.version_id"
        " ORDER BY s.version_id"
    )  # fmt: skip
    older, newer = [r[0] for r in rows]
    assert conn.execute("SELECT COUNT(*) FROM research_insight").fetchone()[0] == 1
    plan = plan_purge(conn, "ref_central", version_ids=(older,))
    apply_purge(conn, plan, ArtifactStore(tmp_path / "raw"), reason="takedown", purged_by="Test Owner",
                note="synthetic", now=datetime(2026, 12, 27, tzinfo=UTC))  # fmt: skip
    assert older < newer
    assert conn.execute("SELECT COUNT(*) FROM research_insight").fetchone()[0] == 0


def test_one_document_without_permission_withholds_the_fact():
    old_and_new = replace(FACT, versions=(1, 2), acquisitions=("crawler", "manual"))
    registry = synthetic_registry()
    crawled_only = {
        "ref_central": replace(
            registry["ref_central"],
            manual_import=ManualImport.DENIED,
        )
    }
    assert permitted_facts((replace(FACT, acquisitions=("manual",)),), registry)
    assert permitted_facts((old_and_new,), crawled_only) == ()


def test_the_documents_are_part_of_the_facts_identity():
    assert facts_sha256((FACT,)) != facts_sha256((replace(FACT, versions=(2,)),))


def test_no_permission_means_no_call(world):
    denied = {
        k: replace(i, llm_processing=type(i.llm_processing).DENIED)
        for k, i in synthetic_registry().items()
    }
    code, out, prompts = world(denied, lambda _u: {"insights": []})
    assert code == 1 and "no source of forecasts permits a model" in out and prompts == []
