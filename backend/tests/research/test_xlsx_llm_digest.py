"""Phase 4AS: the structural digest a local model reads. Positions, titles, headers, notes and boundaries; no figure."""

from __future__ import annotations

import json

from nzstats.research.xlsx_cells import read_cells
from nzstats.research.xlsx_llm_digest import (
    DIGEST_VERSION,
    MAX_DRAWING_CHARS,
    MAX_TEXT_CELLS,
    MAX_TEXT_CHARS,
    workbook_digest,
)

from .test_xlsx_anz import AS_AT, LEGEND, data_sheet, series
from .xlsx_support import C, Sheet, build

ODD = [
    7.31,
    7.32,
    7.33,
    7.34,
    7.35,
    7.36,
    7.37,
    7.38,
]  # values that occur nowhere else in the fixture


def digest(sheets):
    return workbook_digest(
        read_cells(build(sheets, drawing_paragraphs=(("Fictional Bank",),)), isolate=False)
    )


def fixture():
    return [
        Sheet(
            "Cover", {(1, 1): C("Fictional Bank forecasts"), (3, 2): C("Prepared by economists")}
        ),
        data_sheet(
            "Growth", [("Real GDP", [("% q/q", series(ODD)), ("Annual % change", series(ODD))])]
        ),
        data_sheet("Spare", [("Old GDP", [("% q/q", series(ODD))])], state="hidden"),
    ]


def test_the_digest_never_holds_a_figure():
    text = json.dumps(digest(fixture()))
    for value in ODD:
        assert str(value) not in text


def test_columns_carry_their_block_title_and_header_with_cell_addresses():
    d = digest(fixture())
    assert d["digest_version"] == DIGEST_VERSION
    growth = d["sheets"][1]
    assert (growth["sheet"], growth["name"], growth["state"]) == (2, "Growth", "visible")
    assert growth["dates"] == {"first": "2025-03-01", "last": "2026-12-01", "count": 8}
    assert growth["columns"] == [
        {"block": 1, "column": "B", "title_cell": "B1", "title": "Real GDP", "header_cell": "B2",
         "header": "% q/q", "first_bold_date": "2026-06-01", "bold_contiguous": True, "values": 8},
        {"block": 1, "column": "C", "title_cell": "B1", "title": "Real GDP", "header_cell": "C2",
         "header": "Annual % change", "first_bold_date": "2026-06-01", "bold_contiguous": True, "values": 8},
    ]  # fmt: skip
    assert growth["notes"] == [{"cell": "A13", "text": LEGEND}, {"cell": "A14", "text": AS_AT}]


def test_other_text_and_drawings_are_listed_by_cell():
    d = digest(fixture())
    assert d["sheets"][0]["other_text"] == [
        {"cell": "A1", "text": "Fictional Bank forecasts"},
        {"cell": "B3", "text": "Prepared by economists"},
    ]
    assert d["sheets"][0]["columns"] == [] and d["drawing_texts"] == ["Fictional Bank"]


def test_a_hidden_sheet_is_named_but_not_read():
    hidden = digest(fixture())["sheets"][2]
    assert hidden == {"sheet": 3, "name": "Spare", "state": "hidden"}


def test_a_broken_boundary_is_reported_not_repaired():
    sheet = data_sheet("Growth", [("Real GDP", [("% q/q", series(ODD, bold_rows={2, 5, 6, 7}))])])
    (col,) = digest([sheet])["sheets"][0]["columns"]
    assert (col["first_bold_date"], col["bold_contiguous"]) == ("2025-09-01", False)


def test_a_sheet_without_quarterly_dates_has_no_columns_but_keeps_its_text():
    d = digest([Sheet("Notes", {(1, 1): C("Text only"), (2, 2): C(5.5)})])
    assert d["sheets"][0]["dates"] is None and d["sheets"][0]["columns"] == []
    assert d["sheets"][0]["other_text"] == [{"cell": "A1", "text": "Text only"}]
    assert "5.5" not in json.dumps(d)


def test_text_is_capped_and_the_cap_is_declared():
    cells = {(r, 1): C("x" * (MAX_TEXT_CHARS + 50)) for r in range(1, MAX_TEXT_CELLS + 20)}
    d = digest([Sheet("Long", cells)])
    texts = d["sheets"][0]["other_text"]
    assert len(texts) == MAX_TEXT_CELLS and d["truncated"] is True
    assert all(len(t["text"]) == MAX_TEXT_CHARS for t in texts)


def test_a_long_cover_paragraph_is_read_whole():
    """The real workbook's cover holds paragraphs of up to about 1,700 characters: cutting them refused every run."""
    wb = read_cells(
        build([Sheet("Cover")], drawing_paragraphs=(("y" * 1_702,),) * 45), isolate=False
    )
    d = workbook_digest(wb)
    assert d["truncated"] is False and {len(t) for t in d["drawing_texts"]} == {1_702}


def test_an_oversized_cover_paragraph_is_cut_and_declared():
    wb = read_cells(
        build([Sheet("Cover")], drawing_paragraphs=(("y" * (MAX_DRAWING_CHARS + 1),),)),
        isolate=False,
    )
    d = workbook_digest(wb)
    assert d["truncated"] is True and len(d["drawing_texts"][0]) == MAX_DRAWING_CHARS


def test_a_column_without_a_header_offers_no_header_cell_to_cite():
    """Phase 4AU: a real model cited the empty cell the digest pointed at, so every unemployment column was refused."""
    from .llm_golden import CASES, workbook

    clean = next(c for c in CASES if c.name == "clean")
    columns = [
        c for s in workbook_digest(workbook(clean.sheets()))["sheets"] for c in s.get("columns", ())
    ]
    bare = [c for c in columns if not c["header"]]
    assert bare and all(c["header_cell"] is None for c in bare)
    assert all(c["header_cell"] for c in columns if c["header"])
