"""The point-in-time panel: who forecast what, for which quarter, and when they said it."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from nzstats.ocr.collect import import_ocr
from nzstats.research import rbnz_ingest
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.intelligence.panel import build_panel, horizon, horizon_bucket
from nzstats.research.manual_import import import_document
from nzstats.research.rbnz_ingest import extract_statement
from nzstats.sources.artifacts import ArtifactStore
from tests.ocr.rbnz_support import DECISIONS, RATES
from tests.research.bank_support import nf, view_of
from tests.research.test_rbnz_ingest import AUTO, URL, reserve_bank
from tests.research.test_rbnz_tracks import DEC, FILE, SEP, by_day

NOW = datetime(2026, 12, 27, tzinfo=UTC)
ON = DraftAllowlist.model_validate(AUTO)
OCR = "ocr:quarterly_average"


@pytest.fixture()
def held(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(rbnz_ingest, "official_history", by_day)
    monkeypatch.setattr(rbnz_ingest, "average_history", lambda c, as_of: ())
    artifacts = ArtifactStore(tmp_path / "raw")
    reg = {"rbnz": reserve_bank(automated=False)}
    vid = import_document(
        conn, reg["rbnz"], body=FILE.read_bytes(), file_format="xlsx", url=URL, importer="T", note="saved", now=NOW,
        artifacts=artifacts, title="Monetary Policy Statement data", published_on=DEC,
    ).version_id  # fmt: skip
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    extract_statement(conn, vid, artifacts, reg, NOW)
    return conn, reg, vid


@pytest.mark.parametrize(
    ("published", "target", "quarters", "bucket"),
    [
        (date(2026, 9, 2), "2026-06", -1, "backcast"),  # the quarter is over, its figure is not out
        (date(2026, 9, 2), "2026-09", 0, "nowcast"),  # published during the quarter it forecasts
        (date(2026, 9, 30), "2026-09", 0, "nowcast"),
        (date(2026, 10, 1), "2026-12", 0, "nowcast"),
        (date(2026, 12, 9), "2027-03", 1, "h1"),
        (date(2026, 12, 9), "2027-06", 2, "h2"),
        (date(2026, 12, 9), "2027-09", 3, "h3"),
        (date(2026, 12, 9), "2027-12", 4, "h4"),
        (date(2026, 12, 9), "2028-03", 5, "h5_8"),
        (date(2026, 12, 9), "2028-12", 8, "h5_8"),
        (date(2026, 12, 9), "2029-03", 9, "h9"),
    ],
)
def test_horizons_count_calendar_quarters_from_publication(published, target, quarters, bucket):
    assert horizon(published, target) == quarters
    assert horizon_bucket(quarters) == bucket


def test_both_vintages_are_in_the_panel_with_their_own_dates(held):
    conn, reg, vid = held
    panel = build_panel(conn, reg, view_of(), ON)
    by = {(r.measure, r.published_on, r.target): r for r in panel.rows}
    newer, older = by[(OCR, DEC, "2026-12")], by[(OCR, SEP, "2026-12")]
    assert (newer.basis, newer.horizon) == ("own_document", 0)
    assert (older.basis, older.horizon) == ("restated", 1)
    assert older.version_id == vid and older.source_cell.split("!")[0] in ("2.13", "5.6", "i.1")
    assert newer.institution == "rbnz" and newer.kind == "central_bank"
    assert panel.conflicts == ()
    assert len(by) == len(panel.rows)  # one forecast per institution, measure, day and quarter
    assert {r.current for r in panel.rows if r.published_on == DEC} == {True}
    assert {r.current for r in panel.rows if r.published_on == SEP} == {False}


def test_reading_again_adds_nothing(held):
    conn, reg, vid = held
    assert build_panel(conn, reg, view_of(), ON) == build_panel(conn, reg, view_of(), ON)


def test_nothing_is_shown_unless_the_owner_switched_the_automatic_view_on(held):
    conn, reg, _ = held
    assert build_panel(conn, reg, view_of(), DraftAllowlist()).rows == ()


def test_an_original_document_wins_over_a_restatement_and_a_difference_is_listed(held):
    conn, reg, vid = held
    # The September document's own figure, as if it were held too: a second reading of that day by its own table.
    from nzstats.research.intelligence import panel as p

    rows = list(build_panel(conn, reg, view_of(), ON).rows)
    restated = next(r for r in rows if (r.measure, r.published_on, r.target) == (OCR, SEP, "2026-12"))  # fmt: skip
    own = p.replace(restated, basis="own_document", version_id=99, value=restated.value + Decimal("0.05"))  # fmt: skip
    kept, conflicts = p.settle([*rows, own])
    assert [r for r in kept if (r.measure, r.published_on, r.target) == (OCR, SEP, "2026-12")] == [own]  # fmt: skip
    (conflict,) = conflicts
    assert (conflict.measure, conflict.target, conflict.kept_version, conflict.other_version) == (OCR, "2026-12", 99, vid)  # fmt: skip


def bank(label="CPI, annual % change", horizon="June 2027 quarter", key="bank_a", **kw):
    return nf(key, indicator_label=label, horizon=horizon, **kw)


def test_bank_forecasts_join_by_the_statistic_they_state(conn):
    view = view_of(
        bank(summary_id=1, value=2.1),
        bank(summary_id=2, value=2.4, published_on="2026-11-12"),
        bank(summary_id=3, key="bank_b", label="CPI, quarterly % change", value=0.5, adjustment="unadjusted"),
        bank(summary_id=4, key="bank_c", horizon="calendar year 2027"),  # not one quarter
        bank(summary_id=5, key="bank_d", label="Tradables inflation, annual % change"),  # another statistic
    )  # fmt: skip
    rows = build_panel(conn, {}, view, ON).rows
    assert {(r.institution, r.measure, r.target, str(r.value), r.published_on.isoformat()) for r in rows} == {
        ("bank_a", "cpi_inflation:annual", "2027-06", "2.1", "2026-08-13"),
        ("bank_a", "cpi_inflation:annual", "2027-06", "2.4", "2026-11-12"),
        ("bank_b", "cpi_inflation:quarterly", "2027-06", "0.5", "2026-08-13"),
    }  # fmt: skip
    current = {(r.institution, str(r.value)): r.current for r in rows}
    assert current[("bank_a", "2.1")] is False and current[("bank_a", "2.4")] is True


def test_a_bank_workbook_whose_layout_is_unproven_stays_out_of_history(conn):
    from nzstats.research.xlsx_anz import INTERPRETER_VERSION

    n = bank(summary_id=1)
    n = n.model_copy(update={"verifier_version": INTERPRETER_VERSION, "extraction_method": "table"})
    rows = build_panel(conn, {}, view_of(n), ON).rows
    assert [r.in_history for r in rows] == [False]
