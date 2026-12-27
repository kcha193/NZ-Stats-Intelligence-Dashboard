"""The previous Statement's projections, printed beside the new ones in the real December 2026 file (Phase 4AV)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest

from nzstats.ocr.collect import import_ocr
from nzstats.research import rbnz_ingest
from nzstats.research.manual_import import import_document
from nzstats.research.purge import apply_purge, plan_purge
from nzstats.research.rbnz_ingest import extract_statement, read_pending_statement
from nzstats.research.rbnz_tracks import GDP_AVERAGE_SA, load_tracks, read_tracks
from nzstats.research.xlsx_anchor import OfficialVintage
from nzstats.research.xlsx_cells import read_cells
from nzstats.sources.artifacts import ArtifactStore
from tests.conftest import FIXTURES
from tests.ocr.rbnz_support import DECISIONS, RATES

from .rbnz_support import ocr_quarters, official, run
from .test_rbnz_ingest import URL, reserve_bank

FILE = FIXTURES / "rbnz" / "mps_2026-12_tracks_excerpt.xlsx"
NOW = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
DEC, SEP = date(2026, 12, 9), date(2026, 9, 2)
BOOK = read_cells(FILE.read_bytes())
MEASURES = {"gdp:annual_average_sa", "cpi_inflation:annual", "unemployment:quarterly", "ocr:quarterly_average"}  # fmt: skip


def averages(index: int) -> OfficialVintage:
    """Annual average growth from the real adjusted levels, worked out here and not with the reader's own function."""
    v = json.loads((FIXTURES / "rbnz" / "stats_nz_gdp_sa_levels.json").read_text())[index]
    qs, x = sorted(v["points"]), v["points"]
    out = {}
    for i in range(7, len(qs)):
        growth = sum(x[q] for q in qs[i - 3 : i + 1]) / sum(x[q] for q in qs[i - 7 : i - 3]) - 1
        out[qs[i]] = Decimal(repr(100 * growth)).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return OfficialVintage(GDP_AVERAGE_SA, v["release"], out)


def now_() -> tuple[OfficialVintage, ...]:
    return (*official(), averages(1))


def then() -> tuple[OfficialVintage, ...]:
    raw = json.loads((FIXTURES / "rbnz" / "stats_nz_history_as_of_2026-09-02.json").read_text())
    stored = (
        OfficialVintage(m, v["release"], {q: Decimal(x) for q, x in v["points"].items()})
        for m, v in raw.items()
    )
    return (*stored, averages(0))


def by_day(_conn, as_of):
    return now_() if as_of >= "2026-12-09" else then()


def own() -> dict[str, dict[str, Decimal]]:
    out: dict[str, dict[str, Decimal]] = {}
    for f in run(BOOK).forecasts:
        key = f"{f.indicator}:{f.evidence['history_anchor']['measure'].partition(':')[2]}"
        year, month = f.period_text.split()[1], f.period_text.split()[0]
        number = {"March": "03", "June": "06", "September": "09", "December": "12"}[month]
        out.setdefault(key, {})[f"{year}-{number}"] = f.value
    return out


def read(wb=BOOK, **kw):
    args = {"published_on": DEC, "previous_on": SEP, "own": own(), "official_now": now_(), "official_then": then(),
            "ocr_quarters": ocr_quarters()}  # fmt: skip
    return read_tracks(wb, **(args | kw))


def cell(sheet: str, quarter: str, col: int) -> Decimal:
    """The figure the file prints, found by its date label: an independent route to the expected value."""
    s = next(x for x in BOOK.sheets if x.name == sheet)
    row = next(r for (r, c), v in s.cells.items() if c == 3 and v.text == f"01/{quarter[5:]}/{quarter[:4]}")  # fmt: skip
    return Decimal(s.cells[(row, col)].text)


def edited(sheet: str, change) -> object:
    sheets = []
    for s in BOOK.sheets:
        cells = dict(s.cells)
        if s.name == sheet:
            change(cells)
        sheets.append(replace(s, cells=cells))
    return replace(BOOK, sheets=tuple(sheets))


def text(at, value):
    def change(cells):
        cells[at] = replace(cells[at], text=value)

    return change


def track(result, measure, role="previous"):
    return next((t for t in result.tracks if (t.measure, t.role) == (measure, role)), None)


def test_the_september_projections_are_read_with_their_own_date():
    result = read()
    assert set(result.decisions.values()) == {"accepted"}
    assert {t.measure for t in result.tracks if t.role == "previous"} == MEASURES
    assert {t.published_on for t in result.tracks if t.role == "previous"} == {SEP}
    assert {(t.measure, t.published_on) for t in result.tracks if t.role == "own"} == {("gdp:annual_average_sa", DEC)}  # fmt: skip


def test_values_equal_the_cells_of_the_september_column():
    result = read()
    for measure, sheet, quarters in (
        ("cpi_inflation:annual", "5.1", ("2026-09", "2026-12", "2027-09")),
        ("unemployment:quarterly", "2.7", ("2026-09", "2028-12")),
        ("ocr:quarterly_average", "2.13", ("2026-09", "2026-12", "2029-09")),
        ("gdp:annual_average_sa", "2.5", ("2026-06", "2026-09", "2028-03")),
    ):
        points = track(result, measure).points
        for q in quarters:
            printed = cell(sheet, q, 5)
            assert points[q] == printed.quantize(points[q]), (measure, q)
    assert track(result, "cpi_inflation:annual").points["2026-09"] == Decimal("3.9")


def test_a_projection_starts_after_the_last_quarter_published_on_its_own_day():
    result = read()
    assert {t.measure: min(t.points) for t in result.tracks if t.role == "previous"} == {
        "gdp:annual_average_sa": "2026-06",  # Stats NZ published the June quarter on 17 September
        "cpi_inflation:annual": "2026-09",
        "unemployment:quarterly": "2026-09",
        "ocr:quarterly_average": "2026-09",
    }
    assert min(track(result, "gdp:annual_average_sa", "own").points) == "2026-09"
    assert {max(t.points) for t in result.tracks if t.role == "previous"} == {"2029-09"}


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (text((1, 1), "Figure 5.1 Something else"), "figure_missing"),
        (text((2, 1), "(quarterly)"), "figure_missing"),
        (text((5, 5), "CPI headline Aug MPS"), "header_mismatch"),
        (text((5, 4), "CPI headline Sep MPS"), "header_mismatch"),
    ],
)
def test_words_that_do_not_name_the_two_statements_are_refused(change, code):
    result = read(edited("5.1", change))
    assert result.decisions["cpi_inflation:annual/previous"] == code
    assert track(result, "cpi_inflation:annual") is None
    assert track(result, "unemployment:quarterly") is not None  # each measure stands alone


def rows(sheet):
    s = next(x for x in BOOK.sheets if x.name == sheet)
    return {f"{v.text[6:]}-{v.text[3:5]}": r for (r, c), v in s.cells.items() if c == 3 and r > 6}


def test_two_figures_of_one_measure_that_disagree_are_refused():
    result = read(edited("5.3", text((rows("5.3")["2027-06"], 5), "9.9")))
    assert result.decisions["unemployment:quarterly/previous"] == "figures_disagree"


def test_a_current_column_that_is_not_the_projections_sheet_is_refused():
    result = read(edited("5.1", text((rows("5.1")["2027-06"], 4), "9.9")))
    assert result.decisions["cpi_inflation:annual/previous"] == "current_column_unproven"
    assert read(own={}).decisions["cpi_inflation:annual/previous"] == "current_column_unproven"


def test_a_past_that_differs_by_one_step_is_refused():
    result = read(edited("5.1", text((rows("5.1")["2024-06"], 5), "3.4")))
    assert result.decisions["cpi_inflation:annual/previous"] == "no_history_match"


def test_the_vintage_of_the_day_is_required():
    stale = tuple(replace(v, points={q: x for q, x in v.points.items() if q <= "2025-12"}) for v in then())  # fmt: skip
    assert read(official_then=stale).decisions["cpi_inflation:annual/previous"] == "official_history_stale"  # fmt: skip
    assert read(official_then=()).decisions["cpi_inflation:annual/previous"] == "official_history_missing"  # fmt: skip
    assert set(read(previous_on=None).decisions.values()) == {"previous_statement_unknown", "accepted"}  # fmt: skip


def test_a_missing_quarter_inside_the_projection_is_refused():
    at = (rows("5.1")["2027-06"], 5)
    result = read(edited("5.1", lambda cells: cells.pop(at)))
    assert result.decisions["cpi_inflation:annual/previous"] == "gap_in_projection"


@pytest.fixture()
def held(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(rbnz_ingest, "official_history", by_day)
    monkeypatch.setattr(rbnz_ingest, "average_history", lambda c, as_of: ())  # in `by_day` already
    artifacts = ArtifactStore(tmp_path / "raw")
    reg = {"rbnz": reserve_bank(automated=False)}
    vid = import_document(
        conn, reg["rbnz"], body=FILE.read_bytes(), file_format="xlsx", url=URL, importer="T", note="saved", now=NOW,
        artifacts=artifacts, title="Monetary Policy Statement data", published_on=DEC,
    ).version_id  # fmt: skip
    return conn, artifacts, reg, vid


def test_reading_the_statement_stores_both_vintages_once(held):
    conn, artifacts, reg, vid = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    result = extract_statement(conn, vid, artifacts, reg, NOW)
    assert (result.status, set(result.tracks.values())) == ("stored", {"accepted"})
    stored = load_tracks(conn, vid)
    assert {(t.measure, t.role) for t in stored} == {(m, "previous") for m in MEASURES} | {("gdp:annual_average_sa", "own")}  # fmt: skip
    previous = next(t for t in stored if t.measure == "cpi_inflation:annual")
    assert previous.published_on == SEP and previous.points["2026-09"] == Decimal("3.9")
    assert previous.cells["2026-09"].startswith("5.1!E")
    assert extract_statement(conn, vid, artifacts, reg, NOW).status == "unchanged"
    assert conn.execute("SELECT COUNT(*) FROM research_vintage_read").fetchone()[0] == 1


def test_a_dry_run_stores_no_vintage(held):
    conn, artifacts, reg, vid = held
    assert extract_statement(conn, vid, artifacts, reg, NOW, dry_run=True).tracks
    assert load_tracks(conn, vid) == ()


def test_a_statement_read_before_this_reader_existed_is_read_again_on_opening(held):
    conn, artifacts, reg, vid = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    extract_statement(conn, vid, artifacts, reg, NOW)
    for table in ("point", "track", "read"):  # as an upgraded database starts
        conn.execute(f"DROP TRIGGER research_vintage_{table}_no_delete")
        conn.execute(f"DELETE FROM research_vintage_{table}")
    assert read_pending_statement(conn, artifacts, reg, NOW) is not None
    assert len(load_tracks(conn, vid)) == 5
    assert read_pending_statement(conn, artifacts, reg, NOW) is None


def test_the_policy_rate_arriving_later_completes_the_vintages(held):
    conn, artifacts, reg, vid = held
    extract_statement(conn, vid, artifacts, reg, NOW)
    assert {t.role for t in load_tracks(conn, vid)} == {"own"}  # no Statement dates are known yet
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    read_pending_statement(conn, artifacts, reg, NOW)
    assert len(load_tracks(conn, vid)) == 5


def test_vintages_are_immutable_and_go_with_a_purged_document(held):
    conn, artifacts, reg, vid = held
    import_ocr(conn, DECISIONS.encode(), RATES, artifacts, NOW)
    extract_statement(conn, vid, artifacts, reg, NOW)
    with pytest.raises(Exception, match="immutable"):
        conn.execute("UPDATE research_vintage_point SET value = '1'")
    with pytest.raises(Exception, match="immutable"):
        conn.execute("DELETE FROM research_vintage_point")
    plan = plan_purge(conn, "rbnz", version_ids=(vid,))
    apply_purge(conn, plan, artifacts, reason="other", purged_by="T", note="synthetic", now=NOW)
    assert load_tracks(conn, vid) == ()
    assert conn.execute("SELECT COUNT(*) FROM research_vintage_point").fetchone()[0] == 0
    assert (
        conn.execute("SELECT COUNT(*) FROM research_vintage_read").fetchone()[0] == 1
    )  # content-free tombstone


def test_the_stats_nz_headline_average_is_another_measure():
    """Stats NZ's own annual average uses unadjusted levels: it does not reproduce the Bank's column."""
    from dataclasses import replace as r

    headline = tuple(r(v, measure=GDP_AVERAGE_SA) for v in then() if v.measure == "gdp:annual_average")  # fmt: skip
    assert read(official_then=headline).decisions[f"{GDP_AVERAGE_SA}/previous"] == "no_history_match"  # fmt: skip


def test_the_average_is_computed_from_the_stored_levels(conn):
    from nzstats.research.outcomes import compute

    raw = json.loads((FIXTURES / "rbnz" / "stats_nz_gdp_sa_levels.json").read_text())[1]["points"]
    for quarter, value in averages(1).points.items():
        found = compute("annual_average_change", raw, quarter)
        assert Decimal(repr(found)).quantize(Decimal("0.1"), ROUND_HALF_UP) + 0 == value
