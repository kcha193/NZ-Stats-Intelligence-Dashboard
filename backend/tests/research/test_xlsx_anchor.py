"""Phase 4AT: identifying a workbook's headline columns by their history (`xlsx_anchor`).

Fictional workbooks and an invented "official" history. A column is accepted only when its historical cells reproduce
one official series exactly, no other column does, and its words and structure agree. Each other test changes one thing
and expects a refusal, never a figure.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from nzstats.research.xlsx_anchor import (
    ANCHORED_INTERPRETER_VERSION,
    MEASURES,
    MIN_QUARTERS,
    WINDOW_QUARTERS,
    OfficialVintage,
    interpret_by_history,
)
from nzstats.research.xlsx_cells import read_cells

from .test_xlsx_anz import AS_AT, LEGEND, PUBLISHER, TITLE, data_sheet
from .xlsx_support import C, Sheet, build

SHA = "c" * 64
RUN_ON = date(2026, 11, 21)
HISTORY, TAIL = 50, 6
DATES = [
    date(2014 + (m - 1) // 12, (m - 1) % 12 + 1, 1) for m in range(6, 6 + 3 * (HISTORY + TAIL), 3)
]
QUARTERS = [f"{d:%Y-%m}" for d in DATES]
GDP_Q, GDP_A, GDP_AVG = ("gdp:quarterly", "gdp:annual", "gdp:annual_average")
CPI_Q, CPI_A, UNEMP = ("cpi_inflation:quarterly", "cpi_inflation:annual", "unemployment:quarterly")


def path(seed: int, n: int = HISTORY) -> list[float]:
    """A deterministic invented series with one decimal: different for every seed."""
    out, x = [], seed * 7919 + 13
    for _ in range(n):
        x = (x * 1103515245 + 12345) % 2**31
        out.append(round((x >> 16) % 60 / 10 - 1.5, 1))
    return out


HIST = {key: path(i + 1) for i, key in enumerate((GDP_Q, GDP_A, GDP_AVG, CPI_Q, CPI_A, UNEMP))}
HIST["gdp_expenditure:quarterly"] = path(20)


def vintage(key: str, values=None, *, release="r-new") -> OfficialVintage:
    values = HIST[key] if values is None else values
    return OfficialVintage(
        key, release, {q: Decimal(str(v)) for q, v in zip(QUARTERS, values, strict=False)}
    )


OFFICIAL = tuple(vintage(k) for k in HIST if k in MEASURES)
FORECAST = [1.1, 1.2, 1.3, 1.4, 1.5, 1.6]


def column(history, *, forecast=FORECAST, bold_from=HISTORY, fmt="0.0") -> dict[int, C]:
    return {i: C(v, bold=i >= bold_from, fmt=fmt) for i, v in enumerate([*history, *forecast])}


def growth_blocks(title="Real GDP (production)", history=None):
    h = history or HIST
    return [(title, [("% q/q", column(h[GDP_Q])), ("Annual % change", column(h[GDP_A]))])]


def price_blocks():
    return [
        ("CPI inflation", [("% q/q", column(HIST[CPI_Q])), ("Annual % change", column(HIST[CPI_A]))]),
        ("Unemployment rate", [("sa", column(HIST[UNEMP]))]),
    ]  # fmt: skip


def workbook(growth=None, prices=None, *, extra=(), names=("Growth", "Prices"), notes=(LEGEND, AS_AT),
             states=(None, None)):  # fmt: skip
    return [
        Sheet("Cover"),
        data_sheet(names[0], growth or growth_blocks(), dates=DATES, notes=notes, state=states[0]),
        data_sheet(names[1], prices or price_blocks(), dates=DATES, notes=notes, state=states[1]),
        *extra,
    ]


def read(sheets, *, official=OFFICIAL, publisher=PUBLISHER, run_on=RUN_ON, title=TITLE):
    wb = read_cells(build(sheets, drawing_paragraphs=(("Fictional Bank",),)), isolate=False)
    return interpret_by_history(
        wb, official=official, publisher_names=publisher, document_title=title, workbook_sha256=SHA, run_on=run_on
    )  # fmt: skip


def test_the_interpreter_version_and_thresholds_are_pinned():
    assert ANCHORED_INTERPRETER_VERSION == "xlsx-anz-6-anchored"
    assert (MIN_QUARTERS, WINDOW_QUARTERS) == (24, 40)


def test_columns_that_reproduce_official_history_give_their_forecasts():
    result = read(workbook())
    assert result.decisions == {
        GDP_Q: "accepted", GDP_A: "accepted", GDP_AVG: "no_history_match",
        CPI_Q: "accepted", CPI_A: "accepted", "cpi_inflation:annual_average": "official_history_missing",
        UNEMP: "accepted",
    }  # fmt: skip
    assert len(result.forecasts) == 5 * TAIL
    assert {f.value for f in result.forecasts} == {Decimal(str(v)) for v in FORECAST}
    assert {f.unit for f in result.forecasts} == {"percent"}
    assert {f.author_role for f in result.forecasts} == {"author"}


def test_the_match_proves_the_unit_the_header_does_not_state():
    unemployment = [f for f in read(workbook()).forecasts if f.indicator == "unemployment"]
    assert len(unemployment) == TAIL
    anchor = unemployment[0].evidence["history_anchor"]
    assert anchor["measure"] == UNEMP and anchor["series"] == MEASURES[UNEMP].series
    assert (anchor["matched"], anchor["compared"], anchor["release"]) == (40, 40, "r-new")
    assert (anchor["first"], anchor["last"]) == (QUARTERS[HISTORY - 40], QUARTERS[HISTORY - 1])


def test_the_sheets_own_as_at_date_is_kept_as_the_vintage():
    assert {f.evidence["as_at"] for f in read(workbook()).forecasts} == {"2026-11-05"}


@pytest.mark.parametrize(
    "note", ["Data as at 5/11/2026", "Data as at 5 November 2027", "Data as at 5 November 2025"]
)
def test_an_ambiguous_future_or_old_as_at_date_is_not_used(note):
    result = read(workbook(notes=(LEGEND, note)))
    assert result.forecasts and {f.evidence["as_at"] for f in result.forecasts} == {None}


def one_wrong(values):
    out = list(values)
    out[-5] = round(out[-5] + 0.1, 1)
    return out


def test_one_differing_quarter_refuses_the_column():
    result = read(workbook(growth_blocks(history={**HIST, GDP_Q: one_wrong(HIST[GDP_Q])})))
    assert result.decisions[GDP_Q] == "no_history_match" and result.decisions[GDP_A] == "accepted"


def test_a_history_shifted_by_one_quarter_is_refused():
    shifted = {**HIST, GDP_Q: [0.3, *HIST[GDP_Q][:-1]]}
    assert read(workbook(growth_blocks(history=shifted))).decisions[GDP_Q] == "no_history_match"


def test_a_history_in_another_unit_is_refused():
    fractions = {**HIST, GDP_Q: [v / 100 for v in HIST[GDP_Q]]}
    assert read(workbook(growth_blocks(history=fractions))).decisions[GDP_Q] == "no_history_match"


def test_a_short_history_is_refused():
    n = MIN_QUARTERS - 1
    short = {**HIST, GDP_Q: [None] * (HISTORY - n) + HIST[GDP_Q][-n:]}
    cells = {i: c for i, c in column(short[GDP_Q]).items() if c.value is not None}
    growth = [("Real GDP (production)", [("% q/q", cells)])]
    assert read(workbook(growth)).decisions[GDP_Q] == "no_history_match"


def test_a_history_past_the_official_series_is_refused():
    official = tuple(
        vintage(k, HIST[k][:-1]) if k == GDP_Q else v for k, v in ((v.measure, v) for v in OFFICIAL)
    )
    assert read(workbook(), official=official).decisions[GDP_Q] == "no_history_match"


def test_an_earlier_stored_vintage_may_prove_a_history_since_revised():
    revised = vintage(GDP_Q, one_wrong(HIST[GDP_Q]), release="r-new")
    official = (revised, vintage(GDP_Q, release="r-old"), *OFFICIAL[1:])
    result = read(workbook(), official=official)
    assert result.decisions[GDP_Q] == "accepted"
    quarterly = [f for f in result.forecasts if f.evidence["history_anchor"]["measure"] == GDP_Q]
    assert {f.evidence["history_anchor"]["release"] for f in quarterly} == {"r-old"}


def test_two_columns_with_the_same_history_are_never_chosen_between():
    """A scenario printed beside the central path shares its history: neither may be picked."""
    growth = [
        ("Real GDP (production)", [("% q/q", column(HIST[GDP_Q]))]),
        ("Real GDP", [("% q/q", column(HIST[GDP_Q], forecast=[-3.0] * TAIL))]),
    ]
    result = read(workbook(growth))
    assert result.decisions[GDP_Q] == "ambiguous_history_match"
    assert not [f for f in result.forecasts if f.indicator == "gdp"]


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_a_second_sheet_with_the_same_history_refuses_both(state):
    twin = data_sheet(
        "Outlook", growth_blocks(), dates=DATES, notes=(), state=None if state == "visible" else state
    )  # fmt: skip
    result = read(workbook(extra=(twin,)))
    assert result.decisions[GDP_Q] == result.decisions[GDP_A] == "ambiguous_history_match"


@pytest.mark.parametrize("name", ["Severe", "Downside", "Growth (pessimistic)", "Previous growth", "High path"])  # fmt: skip
def test_a_sheet_named_as_a_variant_is_refused(name):
    result = read(workbook(names=(name, "Prices")))
    assert not [f for f in result.forecasts if f.indicator == "gdp"]
    assert result.decisions[GDP_Q] in ("variant_sheet", "scenario_context")


def test_an_editorial_sheet_name_does_not_refuse_an_anchored_column():
    assert read(workbook(names=("Paua and kowhai", "Prices"))).decisions[GDP_Q] == "accepted"


@pytest.mark.parametrize(
    ("title", "code"),
    [
        ("Real GDP pessimistic", "label_not_plain_headline"),
        ("Real GDP (expenditure)", "label_not_plain_headline"),
        ("CPI inflation", "label_contradicts_history"),
        ("Nominal GDP", "label_not_plain_headline"),
    ],
)
def test_words_that_do_not_agree_with_the_history_refuse_the_column(title, code):
    result = read(workbook(growth_blocks(title)))
    assert result.decisions[GDP_Q] == code
    assert not [f for f in result.forecasts if f.page == 2]


def test_a_header_stating_another_basis_is_refused():
    growth = [("Real GDP (production)", [("Annual % change", column(HIST[GDP_Q]))])]
    assert read(workbook(growth)).decisions[GDP_Q] == "label_contradicts_history"


def test_the_expenditure_measure_is_recognised_and_never_emitted():
    growth = [
        ("Real GDP (production)", [("% q/q", column(HIST[GDP_Q]))]),
        ("Real GDP (expenditure)", [("% q/q", column(HIST["gdp_expenditure:quarterly"]))]),
    ]
    result = read(workbook(growth))
    assert result.decisions[GDP_Q] == "accepted"
    assert {f.col for f in result.forecasts if f.indicator == "gdp"} == {2}


@pytest.mark.parametrize("title", ["", "Forecast tables", "Fictional Bank tables"])
def test_a_plain_legend_needs_a_title_that_says_whose_forecasts_they_are(title):
    sheets = workbook(notes=("Figures in bold are forecasts", AS_AT))
    assert read(sheets, title=title).decisions[GDP_Q] == "attribution_not_stated"
    assert read(sheets, title=TITLE).decisions[GDP_Q] == "accepted"


def test_a_legend_naming_another_forecaster_is_refused_whatever_the_title_says():
    result = read(workbook(notes=("Figures in bold are RBNZ forecasts", AS_AT)))
    assert result.forecasts == ()
    assert result.decisions[GDP_Q] == "attribution_contradicted"


def test_a_split_forecast_block_is_refused():
    cells = column(HIST[GDP_Q])
    cells[HISTORY + 2] = C(1.3, bold=False, fmt="0.0")
    growth = [("Real GDP (production)", [("% q/q", cells)])]
    assert read(workbook(growth)).decisions[GDP_Q] == "forecast_boundary_unclear"


def test_a_formula_in_the_history_is_never_a_match():
    cells = column(HIST[GDP_Q])
    cells[HISTORY - 3] = C(HIST[GDP_Q][-3], kind="formula", fmt="0.0")
    growth = [("Real GDP (production)", [("% q/q", cells)])]
    assert read(workbook(growth)).decisions[GDP_Q] == "no_history_match"


def test_a_constant_history_proves_nothing():
    flat = [0.5] * HISTORY
    official = (vintage(GDP_Q, flat), *OFFICIAL[1:])
    result = read(workbook(growth_blocks(history={**HIST, GDP_Q: flat})), official=official)
    assert result.decisions[GDP_Q] == "no_history_match"


def test_stored_precision_beyond_the_official_decimal_is_rounded_before_comparing():
    fine = {**HIST, GDP_Q: [v + 0.04 for v in HIST[GDP_Q]]}
    assert read(workbook(growth_blocks(history=fine))).decisions[GDP_Q] == "accepted"


def test_a_column_no_official_series_proves_is_listed_not_emitted():
    prices = [*price_blocks(), ("Official cash rate", [("%", column(path(99)))])]
    result = read(workbook(prices=prices))
    assert "ocr" not in {f.indicator for f in result.forecasts}
    assert "not_history_anchored" in {r.code for r in result.rejections}


def test_no_official_history_gives_nothing():
    result = read(workbook(), official=())
    assert result.forecasts == () and set(result.decisions.values()) == {"official_history_missing"}


@pytest.mark.parametrize(
    "word", ["Published and data", "Finalised, data", "Forecasts completed, data"]
)
def test_a_date_note_may_say_how_the_date_came_about(word):
    result = read(workbook(notes=(LEGEND, f"{word} as at 5 November 2026")))
    assert result.decisions[GDP_Q] == "accepted"


@pytest.mark.parametrize("word", ["Wellington", "Excluding migration", "Preliminary"])
def test_a_date_note_with_any_other_word_still_refuses(word):
    result = read(workbook(notes=(LEGEND, f"{word} data as at 5 November 2026")))
    assert result.forecasts == () and result.decisions[GDP_Q] != "accepted"


def test_a_title_too_long_for_a_mapping_is_a_refusal_never_an_exception():
    """The import hook always runs this reader, so an odd workbook must not stop an import."""
    result = read(workbook(growth_blocks(title="Real GDP " + "growth " * 400)))
    assert result.forecasts == () and result.mapping_sha256 is None
    assert result.decisions[GDP_Q] == result.decisions[CPI_A] == "mapping_invalid"
    assert {r.code for r in result.rejections} == {"not_history_anchored"}


def test_a_sheet_that_contradicts_the_proven_identity_refuses_its_columns_only():
    """The official series is seasonally adjusted; a sheet named "Unadjusted" says the opposite of it."""
    result = read(workbook(names=("Unadjusted", "Prices")))
    assert result.decisions[GDP_Q] == result.decisions[GDP_A] == "contradictory_adjustment"
    assert result.decisions[CPI_A] == result.decisions[UNEMP] == "accepted"
    assert {f.indicator for f in result.forecasts} == {"cpi_inflation", "unemployment"}
