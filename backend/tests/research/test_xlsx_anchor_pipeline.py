"""Phase 4AT end to end: a workbook whose history proves its columns is stored and shown with no model and no owner step.

The official history is an invented series stored as ordinary vintages; the workbook repeats it and adds an invented
forecast tail. The ANZ registry entry is used because the workbook path is ANZ-only; no ANZ text or value appears here.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from nzstats.cli import main
from nzstats.clock import from_utc_iso
from nzstats.research.bank_analytics import HISTORY_UNVERIFIED
from nzstats.research.registry import LlmLocalWorkbook
from nzstats.research.table_ingest import anchor_extract_version_tables, auto_extract_version_tables
from nzstats.research.table_store import load_forecasts
from nzstats.research.table_view import CURRENT_INTERPRETERS
from nzstats.research.xlsx_anchor import ANCHORED_INTERPRETER_VERSION, MEASURES, official_history
from nzstats.store.db import transaction
from nzstats.store.repo import create_vintage

from .conftest import NOW
from .test_xlsx_anchor import (
    AS_AT,
    CPI_A,
    FORECAST,
    GDP_A,
    GDP_Q,
    HIST,
    QUARTERS,
    UNEMP,
    column,
    workbook,
)
from .test_xlsx_llm_pipeline import models
from .test_xlsx_mapping_pipeline import ANZ_LEGEND
from .test_xlsx_pipeline import (  # noqa: F401  (fixtures)
    LOCAL,
    WORKBOOK_URL,
    _auto,
    _internal,
    do_import,
    env,
    no_network,
    stored_count,
)
from .xlsx_support import build

RELEASES = {
    "gross-domestic-product:june 2026 quarter": "2026-09-16T22:45:00Z",
    "labour-market-statistics:september 2026 quarter": "2026-10-20T21:45:00Z",
    "gross-domestic-product:september 2026 quarter": "2026-12-16T21:45:00Z",  # after the import
}
FIGURES = 3 * len(FORECAST)


def body(as_at: str = AS_AT, **kw) -> bytes:
    prices = [("Unemployment rate", [("sa", column(HIST[UNEMP]))])]
    return build(
        workbook(prices=prices, notes=(ANZ_LEGEND, as_at), **kw), drawing_paragraphs=(("Cover",),)
    )


def seed_official(conn, *, wrong: bool = False) -> None:
    rows = [
        (GDP_Q, "gross-domestic-product:june 2026 quarter", 0.0),
        (GDP_A, "gross-domestic-product:june 2026 quarter", 0.0),
        (UNEMP, "labour-market-statistics:september 2026 quarter", 0.0),
        (
            GDP_Q,
            "gross-domestic-product:september 2026 quarter",
            1.0,
        ),  # revised beyond recognition, later
    ]
    with transaction(conn):
        for key, published in RELEASES.items():
            conn.execute(
                "INSERT INTO release(release_key, series_slug, title, published_at, status, first_seen_at,"
                " updated_at) VALUES (?, ?, ?, ?, 'published', ?, ?)",
                (key, key.split(":")[0], key, published, published, published),
            )
        for n, (measure, release, shift) in enumerate(rows):
            series = MEASURES[measure].series
            conn.execute(
                "INSERT OR IGNORE INTO series(key, name, unit, frequency, seasonal_adjustment, definition,"
                " definition_id, category) VALUES (?, ?, 'percent', 'quarterly', 'none', '', ?, 'test')",
                (series, series, series),
            )
            ids = conn.execute(
                "SELECT r.id, s.id, r.published_at FROM release r, series s WHERE r.release_key=? AND s.key=?",
                (release, series),
            ).fetchone()
            vid = create_vintage(
                conn, ids[0], ids[1], from_utc_iso(ids[2]), "release_files", "v1", f"{n:064d}"
            )
            conn.executemany(
                "INSERT INTO observation(vintage_id, period, value, status) VALUES (?, ?, ?, 'final')",
                [
                    (vid, q, v + shift + (0.1 if wrong else 0))
                    for q, v in zip(QUARTERS, HIST[measure], strict=False)
                ],
            )


def anchor(env, version, **kw):  # noqa: F811
    return anchor_extract_version_tables(
        env.conn, version, env.artifacts, env.registry, NOW, isolate=False, **kw
    )


@pytest.fixture()
def ready(env):  # noqa: F811
    seed_official(env.conn)
    env.version = do_import(env, body()).version_id
    return env


def test_official_history_is_read_as_of_a_date(env):  # noqa: F811
    seed_official(env.conn)
    before = official_history(env.conn, "2026-10-25T00:00:00Z")
    after = official_history(env.conn, "2026-12-20T00:00:00Z")
    assert [v.release for v in before if v.measure == GDP_Q] == [
        "gross-domestic-product:june 2026 quarter"
    ]
    assert [v.release.split(":")[1] for v in after if v.measure == GDP_Q] == [
        "september 2026 quarter", "june 2026 quarter"]  # fmt: skip


def test_a_later_correction_of_a_release_never_hides_the_bundle_that_proves_a_column(ready):
    """A correction keeps the release's publication date, so both bundles are candidates for an older workbook."""
    with transaction(ready.conn):
        ids = ready.conn.execute(
            "SELECT release_id, series_id FROM vintage v JOIN series s ON s.id = v.series_id WHERE s.key = ?"
            " ORDER BY v.id",
            (MEASURES[GDP_Q].series,),
        ).fetchone()
        vid = create_vintage(ready.conn, ids[0], ids[1], NOW, "release_files", "v1", "f" * 64)
        ready.conn.executemany(
            "INSERT INTO observation(vintage_id, period, value, status) VALUES (?, ?, ?, 'final')",
            [(vid, q, v + 0.3) for q, v in zip(QUARTERS, HIST[GDP_Q], strict=False)],
        )
    result = anchor(ready, ready.version)
    assert result.status == "stored" and result.decisions[GDP_Q] == "accepted"


def test_proven_figures_are_stored_with_no_confirmation_and_no_model(ready):
    result = anchor(ready, ready.version)
    assert (result.status, result.reason, result.forecasts) == ("stored", None, FIGURES)
    assert result.by_indicator == {"gdp": 12, "unemployment": 6}
    assert result.decisions[GDP_Q] == result.decisions[UNEMP] == "accepted"
    assert result.decisions[CPI_A] == "official_history_missing"
    stored = load_forecasts(ready.conn, ready.version)
    assert {f.interpreter_version for f in stored} == {ANCHORED_INTERPRETER_VERSION}
    assert {f.evidence["mapping_reviewer"] for f in stored} == {"history"}


def test_a_dry_run_stores_nothing(ready):
    assert anchor(ready, ready.version, dry_run=True).status == "dry_run"
    assert stored_count(ready) == 0


def test_a_rerun_is_unchanged(ready):
    anchor(ready, ready.version)
    assert anchor(ready, ready.version).status == "unchanged" and stored_count(ready) == 1


def test_nothing_proven_stores_nothing_and_says_so(env):  # noqa: F811
    seed_official(env.conn, wrong=True)
    v = do_import(env, body()).version_id
    result = anchor(env, v)
    assert (result.status, result.reason) == (
        "refused",
        "no column's history matches an official series",
    )
    assert result.decisions[GDP_Q] == "no_history_match" and stored_count(env) == 0


def test_a_withdrawn_route_reads_nothing(ready):
    registry = {**ready.registry, "anz": replace(ready.registry["anz"], manual_import=None)}
    ready.registry = {k: v for k, v in registry.items() if k != "anz"}
    assert anchor(ready, ready.version).status == "refused" and stored_count(ready) == 0


def test_a_later_model_run_never_replaces_proven_figures(ready):
    anchor(ready, ready.version)
    identifier, verifier = models()
    result = auto_extract_version_tables(
        ready.conn, ready.version, ready.artifacts, ready.registry, NOW, identifier=identifier, verifier=verifier,
        run_dir=ready.tmp / "runs", isolate=False,
    )  # fmt: skip
    assert result.status == "refused" and "proven" in result.reason
    assert len(load_forecasts(ready.conn, ready.version)) == FIGURES


def test_the_interpreter_is_current_and_its_history_is_verified_by_construction():
    assert ANCHORED_INTERPRETER_VERSION in CURRENT_INTERPRETERS
    assert ANCHORED_INTERPRETER_VERSION not in HISTORY_UNVERIFIED


def _get(env, path):  # noqa: F811
    return _internal(env).get(f"/api/internal/bank-intelligence/{path}", headers=LOCAL).json()


def test_the_view_uses_the_identity_the_history_proved(ready):
    anchor(ready, ready.version)
    _auto(ready)
    got = _get(ready, "forecasts")["forecasts"]
    assert len(got) == FIGURES
    by = {
        (f["forecast"]["indicator"], f["forecast"]["indicator_label"]): f["adjustment"] for f in got
    }
    assert by == {
        ("gdp", "Real GDP, quarterly % change"): "seasonally_adjusted",
        ("gdp", "Real GDP, annual % change"): "seasonally_adjusted",
        ("unemployment", "Unemployment rate"): "seasonally_adjusted",
    }


def test_figures_do_not_depend_on_the_workbook_model_permission(ready):
    anchor(ready, ready.version)
    _auto(ready)
    ready.registry = {
        **ready.registry,
        "anz": replace(ready.registry["anz"], llm_local_workbook=LlmLocalWorkbook.DENIED),
    }
    assert len(_get(ready, "forecasts")["forecasts"]) == FIGURES


def test_an_undated_workbook_is_dated_by_its_own_as_at_note(env):  # noqa: F811
    seed_official(env.conn)
    v = do_import(env, body("Data as at 20 October 2026"), published_on=None).version_id
    assert anchor(env, v).status == "stored"
    _auto(env)
    figures = _get(env, "forecasts")["forecasts"]
    assert {(f["forecast"]["published_on"], f["date_basis"]) for f in figures} == {
        ("2026-10-20", "as_at")
    }
    groups = _get(env, "consensus")["consensus"]["groups"]
    assert groups and {g["n"] for g in groups} == {1}
    assert _get(env, "revisions")["excluded"] == []


def test_a_publication_date_wins_over_the_as_at_note(ready):
    anchor(ready, ready.version)
    _auto(ready)
    figures = _get(ready, "forecasts")["forecasts"]
    assert {(f["forecast"]["published_on"], f["date_basis"]) for f in figures} == {
        ("2026-11-05", "published")
    }


# --- CLI ----------------------------------------------------------------------------------------------------------


def _cli_import(env, tmp_path, monkeypatch):  # noqa: F811
    for k in ("NZSTATS_TABLE_LLM_BASE_URL", "NZSTATS_TABLE_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NZSTATS_DATA_DIR", str(env.settings.data_dir))
    path = tmp_path / "w.xlsx"
    path.write_bytes(body())
    return main([
        "research", "import", "anz", str(path), "--url", WORKBOOK_URL, "--note", "synthetic", "--importer", "Test",
        "--title", "ANZ Forecasts", "--published-on", "2026-11-05",
    ])  # fmt: skip


def test_an_import_stores_proven_figures_with_no_model_prompt_or_code(
    env,  # noqa: F811
    tmp_path,
    monkeypatch,
    capsys,
):
    seed_official(env.conn)
    assert _cli_import(env, tmp_path, monkeypatch) == 0
    out = capsys.readouterr().out
    assert f"stored, {FIGURES} figures" in out and ANCHORED_INTERPRETER_VERSION in out
    assert "not configured" not in out and stored_count(env) == 1
    assert not any(
        t in out for t in (ANZ_LEGEND, AS_AT, "Real GDP", "Growth", str(FORECAST[0]) + " ")
    )


def test_tables_auto_without_a_model_uses_the_history(env, tmp_path, monkeypatch, capsys):  # noqa: F811
    seed_official(env.conn)
    _cli_import(env, tmp_path, monkeypatch)
    capsys.readouterr()
    assert main(["research", "tables", "auto", "1"]) == 0
    assert "unchanged" in capsys.readouterr().out
