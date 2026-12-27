"""From a held Statement file to the outlook view, on the real December 2026 excerpt (Phase 4AU). No network."""

from __future__ import annotations

import io
import json
import threading
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime

import httpx
import pytest

from nzstats.ocr.collect import import_ocr
from nzstats.research import rbnz_ingest, store
from nzstats.research.bank_outlook import INDICATORS
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.drafts_api import internal_drafts_router
from nzstats.research.manual_import import import_document
from nzstats.research.on_open import reserve_bank_source
from nzstats.research.private_api import CLIENT_HEADER
from nzstats.research.rbnz_ingest import (
    collect_statement,
    extract_statement,
    read_pending_statement,
    statement_file_url,
)
from nzstats.research.registry import ContentPolicy, load_registry
from nzstats.research.table_store import load_forecasts
from nzstats.research.table_view import reference_forecasts
from nzstats.sources.artifacts import ArtifactStore
from nzstats.sources.fetcher import Fetcher
from tests.conftest import FIXTURES
from tests.ocr.rbnz_support import DECISIONS, RATES, XLSX

from .rbnz_support import FILE, official
from .support import institution

NOW = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
PAGE = (FIXTURES / "rbnz" / "mps_2026-12_page_excerpt.html").read_text(encoding="utf-8")
URL = (
    "https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/publications/monetary-policy-statements/2026/"
    "dec-0912/mpsdec26-data.xlsx"
)
LOCAL = {"host": "127.0.0.1:8000", CLIENT_HEADER: "dashboard"}
AUTO = {
    "auto_display": {"enabled": True, "enabled_by": "T", "enabled_on": "2026-12-27", "note": "n"}
}


def reserve_bank(*, automated: bool):
    return institution(
        "rbnz", name="Reserve Bank of New Zealand", kind="central_bank", allowed_hosts=["www.rbnz.govt.nz"],
        landing_urls=["https://www.rbnz.govt.nz/"], discovery=[], manual_import="approved",
        manual_import_approved_by="T", manual_import_approved_on="2026-12-27", manual_import_note="synthetic",
        **({} if automated else {"review_status": "needs_review", "approved_by": None, "approved_on": None,
                                 "approval_note": None}),
    )  # fmt: skip


@pytest.fixture()
def held(make, tmp_path, monkeypatch):
    """The official figures of the day, the policy rate, and the Statement file saved by hand."""
    build, conn = make
    monkeypatch.setattr(rbnz_ingest, "official_history", lambda c, as_of: official())
    monkeypatch.setattr(
        "nzstats.research.bank_outlook.official_history", lambda c, as_of: official()
    )
    (tmp_path / "data" / "internal-drafts.json").write_text(json.dumps(AUTO))
    artifacts = ArtifactStore(tmp_path / "data" / "raw")
    reg = {
        "rbnz": reserve_bank(automated=False),
        "bank_x": institution("bank_x", name="Example Bank X"),
    }

    def save(published_on=date(2026, 12, 9), url=URL, body=None):
        return import_document(
            conn, reg["rbnz"], body=body or FILE.read_bytes(), file_format="xlsx", url=url, importer="T", note="saved",
            now=NOW, artifacts=artifacts, title="Monetary Policy Statement data", published_on=published_on,
        ).version_id  # fmt: skip

    def outlook():
        app = build(routers=[internal_drafts_router(enabled=True, registry=lambda: reg)])
        return app.get("/api/internal/bank-intelligence/outlook", headers=LOCAL).json()

    return conn, artifacts, reg, save, outlook


def test_a_saved_statement_reaches_the_outlook_beside_the_official_figures(held):
    conn, artifacts, reg, save, outlook = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    result = extract_statement(conn, save(), artifacts, reg, NOW)
    assert (result.status, result.forecasts, set(result.decisions.values())) == (
        "stored",
        80,
        {"accepted"},
    )
    body = outlook()
    measures = {m["key"]: m for m in body["measures"]}
    assert set(measures) == {"cpi_inflation:annual", "cpi_inflation:quarterly", "gdp:quarterly", "gdp:annual",
                             "unemployment:quarterly", "ocr:quarterly_average"}  # fmt: skip
    ocr = measures["ocr:quarterly_average"]
    (path,) = ocr["paths"]
    assert (path["key"], path["kind"], path["published_on"]) == (
        "rbnz",
        "central_bank",
        "2026-12-09",
    )
    assert path["points"][0] == {"period": "2026-12", "value": 2.81}
    assert (
        ocr["actuals"][-1]["period"] == "2026-09"
        and ocr["actual_source"] == "Reserve Bank of New Zealand"
    )
    cpi = measures["cpi_inflation:annual"]
    assert cpi["paths"][0]["points"][0] == {"period": "2026-12", "value": 4.3}
    assert cpi["actuals"][-1]["period"] == "2026-09" and len(cpi["actuals"]) == 12
    cover = {(c["institution_key"], c["indicator"]): c for c in body["coverage"]}
    assert all(cover[("rbnz", i)]["state"] == "current" for i in INDICATORS)
    assert cover[("bank_x", "gdp")]["state"] == "none"


def test_the_central_bank_is_never_counted_as_a_bank(held, make):
    conn, artifacts, reg, save, _ = held
    extract_statement(conn, save(), artifacts, reg, NOW)
    app = make[0](routers=[internal_drafts_router(enabled=True, registry=lambda: reg)])
    base = "/api/internal/bank-intelligence"
    assert app.get(f"{base}/consensus", headers=LOCAL).json()["consensus"]["groups"] == []
    assert app.get(f"{base}/forecasts", headers=LOCAL).json()["forecasts"] == []


def test_reading_it_twice_stores_it_once(held):
    conn, artifacts, reg, save, _ = held
    vid = save()
    assert extract_statement(conn, vid, artifacts, reg, NOW).status == "stored"
    assert extract_statement(conn, vid, artifacts, reg, NOW).status == "unchanged"
    assert extract_statement(conn, vid, artifacts, reg, NOW, dry_run=True).status == "dry_run"
    assert conn.execute("SELECT COUNT(*) FROM research_table_extraction").fetchone()[0] == 1


def reworded(text: bytes = b"onditional", to: bytes = b"ontingent") -> bytes:
    """The same workbook with one word of a note changed: another document, not a second copy of this one."""
    out = io.BytesIO()
    with zipfile.ZipFile(FILE) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            new.writestr(name, old.read(name).replace(text, to))
    return out.getvalue()


def test_an_older_statement_never_fills_a_measure_the_newest_leaves_out(held):
    """The newest document alone is what the institution expects now."""
    conn, artifacts, reg, save, outlook = held
    extract_statement(
        conn, save(), artifacts, reg, NOW
    )  # no policy rate held yet, so its projection is refused
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    older = save(
        published_on=date(2026, 12, 2), url=URL.replace("dec-0912", "dec-0212"), body=reworded()
    )
    assert (
        extract_statement(conn, older, artifacts, reg, NOW).decisions["ocr:quarterly_average"]
        == "accepted"
    )
    measures = outlook()["measures"]
    assert "ocr:quarterly_average" not in {m["key"] for m in measures}
    assert {m["paths"][0]["published_on"] for m in measures} == {"2026-12-09"}


# PR #73 review: the newest held Statement is chosen before asking whether it could be read.

OLDER = {"published_on": date(2026, 12, 2), "url": URL.replace("dec-0912", "dec-0212")}
UNRELATED = "https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/other.xlsx"
ON = DraftAllowlist.model_validate(AUTO)


@pytest.fixture()
def superseded(held):
    """An older Statement, read and stored in full, and the policy rate that proves its last measure."""
    conn, artifacts, reg, save, outlook = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    older = save(**OLDER, body=reworded())
    assert extract_statement(conn, older, artifacts, reg, NOW).forecasts == 80
    return conn, artifacts, reg, save, outlook, older


def shown(conn, reg) -> set[int]:
    """The documents whose figures the selection returns."""
    return {f.document_version_id for f in reference_forecasts(conn, reg, ON)}


def nothing_is_current(body) -> bool:
    states = {c["state"] for c in body["coverage"] if c["institution_key"] == "rbnz"}
    return body["measures"] == [] and states == {"none"}


def test_a_newer_statement_not_yet_read_hides_the_older_one(superseded):
    conn, _, reg, save, outlook, older = superseded
    assert shown(conn, reg) == {older} and not nothing_is_current(outlook())
    save()
    assert shown(conn, reg) == set()
    assert nothing_is_current(outlook())
    assert len(load_forecasts(conn, older)) == 80  # superseded, not erased


def test_a_newer_statement_refused_in_full_hides_the_older_one(superseded):
    conn, artifacts, reg, save, outlook, older = superseded
    newer = save(body=reworded(b"December 2026", b"December 2025"))
    result = extract_statement(conn, newer, artifacts, reg, NOW)
    assert (result.status, result.reason) == ("refused", "no projection could be proven")
    assert set(result.decisions.values()) == {"publication_mismatch"}
    assert shown(conn, reg) == set() and nothing_is_current(outlook())
    assert len(load_forecasts(conn, older)) == 80


def test_a_newer_statement_waits_for_its_official_history_then_is_shown(superseded, monkeypatch):
    conn, artifacts, reg, save, outlook, older = superseded
    newer = save()
    with monkeypatch.context() as m:
        m.setattr(rbnz_ingest, "official_history", lambda c, as_of: ())
        m.setattr(rbnz_ingest, "current_ocr", lambda c: None)
        result = read_pending_statement(conn, artifacts, reg, NOW)
        assert result is not None and result.status == "refused"
        assert set(result.decisions.values()) == {"official_history_missing"}
        assert shown(conn, reg) == set() and nothing_is_current(outlook())
    result = read_pending_statement(conn, artifacts, reg, NOW)
    assert result is not None and (result.status, result.forecasts) == ("stored", 80)
    assert shown(conn, reg) == {newer}
    body = outlook()
    assert {m["paths"][0]["published_on"] for m in body["measures"]} == {"2026-12-09"}
    states = {c["state"] for c in body["coverage"] if c["institution_key"] == "rbnz"}
    assert states == {"current"}
    assert len(load_forecasts(conn, older)) == 80


def test_a_newer_statement_read_in_part_shows_its_own_figures_and_no_others(
    superseded, monkeypatch
):
    conn, artifacts, reg, save, outlook, _ = superseded
    newer = save()
    without_gdp = tuple(v for v in official() if not v.measure.startswith("gdp:"))
    monkeypatch.setattr(rbnz_ingest, "official_history", lambda c, as_of: without_gdp)
    result = extract_statement(conn, newer, artifacts, reg, NOW)
    assert result.status == "stored" and 0 < result.forecasts < 80
    assert shown(conn, reg) == {newer}
    body = outlook()
    assert {m["indicator"] for m in body["measures"]} == {"cpi_inflation", "unemployment", "ocr"}
    cover = {c["indicator"]: c["state"] for c in body["coverage"] if c["institution_key"] == "rbnz"}
    assert cover == {"gdp": "none", "cpi_inflation": "current", "unemployment": "current",
                     "ocr": "current"}  # fmt: skip


def test_figures_from_another_interpreter_are_not_shown_and_not_replaced(superseded, monkeypatch):
    conn, artifacts, reg, save, outlook, _ = superseded
    newer = save()
    with monkeypatch.context() as m:
        m.setattr(rbnz_ingest, "RBNZ_INTERPRETER_VERSION", "xlsx-rbnz-0")
        assert extract_statement(conn, newer, artifacts, reg, NOW).status == "stored"
    assert shown(conn, reg) == set() and nothing_is_current(outlook())
    assert extract_statement(conn, newer, artifacts, reg, NOW).status == "stored"
    assert shown(conn, reg) == {newer}


def test_an_unrelated_newer_workbook_neither_hides_nor_blocks_the_statement(held):
    conn, artifacts, reg, save, outlook = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    statement = save()
    save(published_on=date(2026, 12, 20), url=UNRELATED, body=reworded())
    result = read_pending_statement(conn, artifacts, reg, NOW)
    assert result is not None and (result.status, result.forecasts) == ("stored", 80)
    assert shown(conn, reg) == {statement}
    assert {m["paths"][0]["published_on"] for m in outlook()["measures"]} == {"2026-12-09"}
    assert read_pending_statement(conn, artifacts, reg, NOW) is None


def test_an_unrelated_workbook_of_the_same_day_does_not_stop_the_collector(held):
    conn, artifacts, reg, save, _ = held
    reg["rbnz"] = reserve_bank(automated=True)
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    save(url=UNRELATED, body=reworded())
    site = Site()
    fetcher = Fetcher(
        httpx.Client(transport=httpx.MockTransport(site)), min_interval=0, max_retries=0
    )
    assert collect_statement(conn, fetcher, artifacts, reg, NOW) == (2, None)
    assert collect_statement(conn, fetcher, artifacts, reg, NOW) == (0, None)


def purge(conn, vid):
    pid = conn.execute(
        "INSERT INTO research_purge(institution_id, reason, scope, purged_by, note, versions, sections, summaries,"
        " claims, withdrawn, artifacts, purged_at) SELECT id, 'other', '{}', 'T', 'synthetic', 1, 0, 0, 0, 0, 0,"
        " '2026-12-27T00:00:00Z' FROM research_institution WHERE key = 'rbnz'"
    ).lastrowid  # fmt: skip
    conn.execute(
        "UPDATE research_document_version SET purged_at = '2026-12-27T00:00:00Z', purge_id = ? WHERE id = ?",
        (pid, vid),
    )


def supersede(conn, vid):
    conn.execute(
        "UPDATE research_document_version SET superseded_at = '2026-12-27T00:00:00Z' WHERE id = ?",
        (vid,),
    )


def duplicate(conn, vid):
    first, copy = (
        conn.execute(
            "SELECT publication_id FROM research_document_version WHERE id = ?", (v,)
        ).fetchone()[0]
        for v in (vid - 1, vid)
    )
    store.mark_duplicate(conn, copy, first, vid - 1)


def from_the_crawler(conn, vid):  # no longer a route the registry approves
    conn.execute(
        "UPDATE research_document_version SET acquisition = 'crawler' WHERE id = ?", (vid,)
    )


def off_the_allowed_host(conn, vid):
    conn.execute(
        "UPDATE research_publication SET canonical_url = replace(canonical_url, 'www.', 'evil.')"
        " WHERE current_version_id = ?", (vid,),
    )  # fmt: skip


@pytest.mark.parametrize(
    "withdraw", [purge, supersede, duplicate, from_the_crawler, off_the_allowed_host]
)
def test_a_newer_statement_that_may_not_be_shown_does_not_count(superseded, withdraw):
    """Display and reading agree on which document is the newest."""
    conn, artifacts, reg, save, outlook, older = superseded
    newer = save()
    assert shown(conn, reg) == set()
    withdraw(conn, newer)
    assert shown(conn, reg) == {older}
    assert {m["paths"][0]["published_on"] for m in outlook()["measures"]} == {"2026-12-02"}
    assert read_pending_statement(conn, artifacts, reg, NOW) is None  # the older one is read


def test_a_source_whose_text_may_not_be_held_shows_nothing(superseded):
    conn, artifacts, reg, save, _, _ = superseded
    save()
    reg["rbnz"] = replace(reg["rbnz"], content_policy=ContentPolicy.METADATA_ONLY)
    assert shown(conn, reg) == set()
    assert read_pending_statement(conn, artifacts, reg, NOW) is None


def test_of_two_statements_of_one_day_the_later_version_counts(superseded):
    conn, artifacts, reg, save, _, older = superseded
    twin = save(published_on=OLDER["published_on"], url=URL.replace("dec-0912", "dec-0212b"))
    assert twin > older
    assert shown(conn, reg) == set()
    result = read_pending_statement(conn, artifacts, reg, NOW)
    assert result is not None and result.status == "stored"
    assert shown(conn, reg) == {twin}


def test_nothing_is_shown_while_the_automatic_view_is_off(superseded, tmp_path):
    conn, _, reg, _, outlook, older = superseded
    assert shown(conn, reg) == {older}
    assert reference_forecasts(conn, reg, DraftAllowlist()) == []
    (tmp_path / "data" / "internal-drafts.json").write_text("{}")
    assert nothing_is_current(outlook())


def test_only_the_statement_file_is_read_by_this_reader(held):
    conn, artifacts, reg, save, _ = held
    other = save(
        url="https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/other.xlsx"
    )
    assert (
        extract_statement(conn, other, artifacts, reg, NOW).reason
        == "not a Monetary Policy Statement data file"
    )
    assert extract_statement(conn, 999, artifacts, reg, NOW).reason == "unknown version"


class Site:
    """The three Reserve Bank addresses the collector may ask for."""

    def __init__(self, **bodies) -> None:
        self.bodies = {
            "decisions": DECISIONS,
            "rates": RATES,
            "page": PAGE,
            "file": FILE.read_bytes(),
            **bodies,
        }
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        name = ("rates" if path.endswith("hb2-daily-close.xlsx") else "file" if path.endswith(".xlsx")
                else "page" if "/monetary-policy-statement/" in path else "decisions")  # fmt: skip
        body = self.bodies[name]
        if isinstance(body, int):
            return httpx.Response(body)
        kind = XLSX if name in ("rates", "file") else "text/html; charset=utf-8"
        return httpx.Response(200, content=body, headers={"content-type": kind})


def opened(tmp_path, reg, site):
    from nzstats.config import load_settings

    settings = load_settings({"NZSTATS_DATA_DIR": str(tmp_path / "data")})
    client = httpx.Client(transport=httpx.MockTransport(site))
    return reserve_bank_source(
        settings,
        registry=lambda: reg,
        fetcher=lambda: Fetcher(client, min_interval=0, max_retries=0),
    )


def test_without_the_approval_opening_the_dashboard_asks_the_bank_for_nothing(held, tmp_path):
    conn, artifacts, reg, save, outlook = held
    site = Site()
    save()
    assert opened(tmp_path, reg, site)(conn, NOW, threading.Event()) == (0, [])
    assert site.paths == []
    assert outlook()["measures"]  # the copy already held was still read, with no request


def test_the_real_registry_does_not_approve_automated_access():
    inst = load_registry()["rbnz"]
    assert not inst.automated_access_allowed and inst.manual_import_allowed


def test_with_the_approval_opening_it_fetches_reads_and_shows(held, tmp_path):
    conn, _, reg, _, outlook = held
    reg["rbnz"] = reserve_bank(automated=True)
    site = Site()
    run = opened(tmp_path, reg, site)
    assert run(conn, NOW, threading.Event()) == (4, [])
    assert {m["key"] for m in outlook()["measures"]} >= {"ocr:quarterly_average", "gdp:quarterly"}
    assert run(conn, NOW, threading.Event()) == (1, [])  # nothing new: the decisions page alone
    vid = conn.execute("SELECT MAX(version_id) FROM research_table_extraction").fetchone()[0]
    assert len(load_forecasts(conn, vid)) == 80
    assert conn.execute("SELECT COUNT(*) FROM research_table_extraction").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("bodies", "key", "error"),
    [
        ({"page": 403}, "reserve-bank-statement", "blocked"),
        ({"page": PAGE.replace("2026-12-09", "2026-09-02")}, "reserve-bank-statement", "layout_changed"),
        ({"page": PAGE.replace(".xlsx", ".pdf")}, "reserve-bank-statement", "layout_changed"),
        ({"file": b"<html>not a workbook</html>"}, "reserve-bank-statement", "layout_changed"),
        ({"decisions": "<html></html>"}, "reserve-bank-ocr", "layout_changed"),
    ],
)  # fmt: skip
def test_a_failure_keeps_what_is_held_and_is_named(held, tmp_path, bodies, key, error):
    conn, artifacts, reg, _, _ = held
    reg["rbnz"] = reserve_bank(automated=True)
    _, failures = opened(tmp_path, reg, Site(**bodies))(conn, NOW, threading.Event())
    assert [(f["key"], f["error_class"]) for f in failures] == [(key, error)]
    assert conn.execute("SELECT COUNT(*) FROM research_document_version").fetchone()[0] == 0


def test_a_statement_that_waited_for_official_figures_is_read_again(held, tmp_path):
    conn, artifacts, reg, save, outlook = held
    save()
    run = opened(tmp_path, reg, Site())
    run(conn, NOW, threading.Event())
    assert "ocr:quarterly_average" not in {m["key"] for m in outlook()["measures"]}
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    run(conn, NOW, threading.Event())
    assert "ocr:quarterly_average" in {m["key"] for m in outlook()["measures"]}


def test_the_file_link_must_be_the_banks_own():
    page_url = "https://www.rbnz.govt.nz/monetary-policy/monetary-policy-statement/2026/x"
    assert statement_file_url(PAGE, page_url, date(2026, 12, 9)) == URL
    evil = PAGE.replace('href="/-/media', 'href="https://evil.example/-/media')
    with pytest.raises(ValueError):
        statement_file_url(evil, page_url, date(2026, 12, 9))
