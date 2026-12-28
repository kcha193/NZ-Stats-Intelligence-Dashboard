"""Which stored forecasts a briefing rests on, figure by figure, from the panel to the page. SYNTHETIC."""

from __future__ import annotations

import json
from dataclasses import replace
from functools import partial

import pytest
from fastapi.testclient import TestClient

from nzstats.api.app import create_app
from nzstats.research.bank_view import bank_view
from nzstats.research.briefing import builder, snapshot, store
from nzstats.research.briefing.snapshot import Gap, freeze
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.private_api import CLIENT_HEADER
from nzstats.research.registry import ReviewStatus
from tests.research.bank_support import SYNTH_ADAPTERS
from tests.research.llm_support import SECTIONS, draft, seed_version
from tests.research.test_drafts_auto import store_hosted

from .support import NOW, fact, seed
from .test_builder import World

CPI = "cpi_inflation:annual"
UNCHANGED = f"revision.{CPI}.ref_central"
OLD, NEW = ("research/outlook/i3", "2026-07-02"), ("research/outlook/i4", "2026-11-02")
OUT = "September 2026 quarter"  # its result is out
JUN, SEP, DEC = "June 2027 quarter", "September 2027 quarter", "December 2027 quarter"


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    return w


def reading(version, figures, ordinals=None):
    """What a model read: a CPI forecast for each quarter in `figures`, each on a page of its own."""
    out = draft(version)
    example = out["forecasts"].pop()
    for i, (quarter, value) in enumerate(figures.items(), 1):
        page = ordinals[quarter] if ordinals else i
        quote = f"forecast to fall to {value}% in the {quarter}"
        evidence = [example["evidence"][0] | {"section_ordinal": page, "page": page + 1, "quote": quote}]  # fmt: skip
        out["forecasts"].append(example | {"value": value, "horizon": quarter, "evidence": evidence})  # fmt: skip
    first = next(iter(figures))
    out["outlook"]["evidence"][1] |= {
        "section_ordinal": ordinals[first] if ordinals else 1, "page": (ordinals[first] if ordinals else 1) + 1,
        "quote": f"Annual CPI inflation is forecast to fall to {figures[first]}%",
    }  # fmt: skip
    return out


def publish(world, issue, figures, key="ref_central"):
    """(document version, summary) of one report that forecasts annual inflation for each quarter."""
    pages = [f"Annual CPI inflation is forecast to fall to {v}% in the {q}." for q, v in figures.items()]  # fmt: skip
    version = seed_version(world.conn, (SECTIONS[0], *pages), key=key, doc=issue[0], published_on=issue[1])  # fmt: skip
    return version, store_hosted(world.conn, version, output=reading(version, figures))


def withdraw(world, summary):
    world.owner(withdrawn=[{"summary_id": summary, "withdrawn_by": "owner", "withdrawn_on": "2026-12-27", "note": "wrong"}])  # fmt: skip


def titles(world):
    return [e.title for e in store.history(world.conn, world.registry, world.stated())]


def api(world, path=""):
    router = internal_drafts_router(enabled=True, registry=lambda: world.registry, briefing=world.builder)  # fmt: skip
    client = TestClient(create_app(world.settings, routers=[router]))
    return client.get(f"/api/internal/briefing{path}", headers={"host": "127.0.0.1:8000", CLIENT_HEADER: "dashboard"})  # fmt: skip


def without_forecasts(text):
    """A snapshot as it was stored before the figures behind a forecast were kept."""
    body = json.loads(text)
    for f in body["facts"]:
        f.pop("forecasts")
    return json.dumps(body, sort_keys=True)


def as_stored_before(world, sha=None):
    """Replaces nothing: adds the newest briefing again, in the old form and, for forecasts, under the old identity."""
    r = world.conn.execute("SELECT * FROM research_briefing ORDER BY id DESC LIMIT 1").fetchone()
    new = world.conn.execute(
        "INSERT INTO research_briefing(snapshot_sha256, template_version, as_of, created_at, previous_id, snapshot, content, facts,"
        " unreconciled, rejected) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (sha or r["snapshot_sha256"], r["template_version"], r["as_of"], r["created_at"], r["id"], without_forecasts(r["snapshot"]),
         r["content"], r["facts"], r["unreconciled"], r["rejected"]),
    ).lastrowid  # fmt: skip
    world.conn.execute("INSERT INTO research_briefing_source SELECT ?, version_id FROM research_briefing_source WHERE briefing_id = ?",
                       (new, r["id"]))  # fmt: skip
    return new


def test_an_unchanged_forecast_is_shown_from_the_build_to_the_page(world):
    old, _ = publish(world, OLD, {JUN: 2.4, SEP: 2.2})
    new, _ = publish(world, NEW, {JUN: 2.4, SEP: 2.2})
    assert (world.build(), world.build()) == ("stored", "unchanged")
    f = world.latest().snapshot.by_id[UNCHANGED]
    assert "left its forecasts of annual CPI inflation unchanged" in f.text
    assert f.forecasts == tuple(
        (CPI, v, q, x) for v in (old, new) for q, x in (("2027-06", "2.4"), ("2027-09", "2.2"))
    )
    body = api(world).json()["briefing"]
    assert body["id"] == 1 and f.text in {x["text"] for x in body["facts"]}
    assert api(world, "/1").status_code == 200
    assert [i["title"] for i in api(world, "/history").json()["items"]] == [body["title"]]
    assert "forecasts" not in body["facts"][0]  # provenance stays on the server


def test_every_single_figure_behind_a_briefing_has_to_be_permitted_still(world, monkeypatch):
    """Two publications with different horizons, and three banks: no combination of what is left stands in for what is gone."""
    monkeypatch.setattr(builder, "bank_view", partial(bank_view, adapters=SYNTH_ADAPTERS))
    publish(world, OLD, {OUT: 3.5, JUN: 2.4, SEP: 2.2})
    publish(world, NEW, {JUN: 2.4, SEP: 2.2, DEC: 2.1})
    for key, value in (("bank_a", 2.0), ("bank_b", 2.3), ("bank_c", 2.8)):
        publish(world, NEW, {JUN: value}, key)
    world.build()
    held, stated = world.latest().snapshot, world.stated()
    needed = {k for f in held.facts for k in f.forecasts}
    assert {f.signal["kind"] for f in held.facts if f.versions} == {"surprise", "revision", "projection", "disagreement"}  # fmt: skip
    # The quarter only the newer report covers supports no sentence, so its withdrawal costs nothing.
    assert len(needed) == 8 and needed < stated and (CPI, 2, "2027-12", "2.1") in stated - needed
    assert store.load(world.conn, world.registry, needed) is not None
    unrelated = {(CPI, v, "2029-03", "2") for v in held.versions}
    for gone in needed:
        assert store.load(world.conn, world.registry, (stated - {gone}) | unrelated) is None, gone


def test_two_documents_with_a_quarter_each_do_not_vouch_for_each_other():
    """The old test asked for some version for each quarter and some quarter for each version. This passes it."""
    f = replace(fact("projection", versions=(1, 2), domain="forecasts", institution="ref_central", measure=CPI),
                dates=("2027-06", "2028-06"), forecasts=((CPI, 1, "2027-06", "2.4"), (CPI, 2, "2028-06", "2")))  # fmt: skip
    held = freeze((f,), (), NOW)
    assert store._still_stated(held, set(f.forecasts))
    assert not store._still_stated(held, {(CPI, 1, "2028-06", "2"), (CPI, 2, "2027-06", "2.4")})


@pytest.mark.parametrize("change", [
    {"forecasts": ()}, {"forecasts": ((CPI, 1, "2027-06", "2.4"),)}, {"forecasts": (), "versions": ()},
])  # fmt: skip
def test_a_forecast_that_does_not_name_all_its_documents_is_never_shown(change):
    f = replace(fact("revision", versions=(1, 2), domain="forecasts", institution="ref_central", measure=CPI),
                forecasts=tuple((CPI, v, "2027-06", "2.4") for v in (1, 2)))  # fmt: skip
    stated = set(f.forecasts)
    assert store._still_stated(freeze((f,), (), NOW), stated)
    assert not store._still_stated(freeze((replace(f, **change),), (), NOW), stated)


def test_a_withdrawn_publication_hides_the_unchanged_forecast_and_the_next_briefing_goes_without(world):  # fmt: skip
    _, first = publish(world, OLD, {JUN: 2.4})
    publish(world, NEW, {JUN: 2.4})
    world.build()
    assert UNCHANGED in world.latest().snapshot.by_id
    withdraw(world, first)
    assert world.latest() is None and api(world).json()["briefing"] is None
    assert api(world, "/1").status_code == 404
    assert world.build() == "stored" and UNCHANGED not in world.latest().snapshot.by_id


def test_a_withdrawn_figure_stays_hidden_when_its_document_is_read_again(world):
    """The second reading is of the same document and quarter, with another figure: it does not bring the first one back."""
    pages = [f"Annual CPI inflation is forecast to fall to {v}% in the {JUN}." for v in (2.4, 2.6)]
    v = seed_version(world.conn, (SECTIONS[0], *pages), key="ref_central", doc=NEW[0], published_on=NEW[1])  # fmt: skip
    wrong = store_hosted(world.conn, v, output=reading(v, {JUN: 2.4}, {JUN: 1}))
    world.build()
    assert titles(world) != [None]
    withdraw(world, wrong)
    store_hosted(world.conn, v, output=reading(v, {JUN: 2.6}, {JUN: 2}))
    assert world.stated() == {(CPI, v, "2027-06", "2.6")}
    assert world.latest() is None and titles(world) == [None]
    assert world.build() == "stored" and "2.6%" in str(world.latest().snapshot.facts)


def test_an_institution_whose_permission_ends_hides_an_unchanged_forecast(world):
    publish(world, OLD, {JUN: 2.4})
    publish(world, NEW, {JUN: 2.4})
    world.build()
    assert UNCHANGED in world.latest().snapshot.by_id
    world.registry = world.registry | {"ref_central": replace(world.registry["ref_central"], review_status=ReviewStatus.NEEDS_REVIEW)}  # fmt: skip
    assert world.latest() is None and titles(world) == [None]


def test_a_snapshot_keeps_its_provenance_and_identity_when_read_back(world):
    publish(world, OLD, {JUN: 2.4, SEP: 2.2})
    publish(world, NEW, {JUN: 2.4, SEP: 2.2})
    held, _ = builder.current_snapshot(world.conn, world.settings, world.registry, NOW)
    back = snapshot.from_json(snapshot.to_json(held))
    assert back.facts[-1].forecasts == held.facts[-1].forecasts != ()
    assert freeze(back.facts, back.gaps, NOW).sha256 == held.sha256


def test_the_identity_of_a_briefing_without_forecasts_is_what_it_was(world):
    """Pinned with the code of commit 51511d9, so an upgrade writes no second copy of an unchanged briefing."""
    held = freeze((fact(), fact("wages")), (Gap("a", "b"),), NOW)
    assert held.sha256 == "0ede5b37ec33470f9b34809f1a5bfbe6bae11f850a3444c0e038d99e67a3c57f"
    f = replace(fact(domain="forecasts", versions=(1,)), forecasts=((CPI, 1, "2027-06", "2.4"),))
    other = replace(f, forecasts=((CPI, 1, "2027-06", "2.5"),))
    assert freeze((f,), (), NOW).sha256 != freeze((other,), (), NOW).sha256


def test_a_briefing_stored_before_the_figures_were_kept_is_hidden_and_replaced_once(world):
    publish(world, OLD, {JUN: 2.4})
    publish(world, NEW, {JUN: 2.4})
    world.build()
    legacy = as_stored_before(world, sha="0" * 64)
    before = tuple(world.conn.execute("SELECT * FROM research_briefing WHERE id = ?", (legacy,)).fetchone())  # fmt: skip
    assert all(f.forecasts == () for f in snapshot.from_json(before[6]).facts)  # still readable
    assert store.load(world.conn, world.registry, world.stated(), legacy) is None
    assert (world.build(), world.build()) == ("stored", "unchanged")
    assert world.latest().id == legacy + 1 and api(world).json()["briefing"]["id"] == legacy + 1
    assert world.latest().content.changes.items == ()  # a corrected record is no news
    assert tuple(world.conn.execute("SELECT * FROM research_briefing WHERE id = ?", (legacy,)).fetchone()) == before  # fmt: skip


def test_a_briefing_without_forecasts_from_before_is_still_shown_and_not_written_again(world):
    world.build()
    legacy = as_stored_before(world)
    assert world.latest().id == legacy
    assert world.build() == "unchanged"
