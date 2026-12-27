"""The Reserve Bank's published projections, read by identifier and proven by their own history (Phase 4AU)."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION
from nzstats.research.table_context import stored_context_rejection

from .rbnz_support import book, ocr_quarters, official, run

D = Decimal


@pytest.fixture(scope="module")
def result():
    return run()


def values(r, key):
    indicator, _, basis = key.partition(":")
    return {f.period_text: f.value for f in r.forecasts
            if f.indicator == indicator and f.evidence["history_anchor"]["measure"] == key}  # fmt: skip


def test_every_projection_is_accepted_from_its_first_unpublished_quarter(result):
    assert set(result.decisions.values()) == {"accepted"} and len(result.decisions) == 6
    counts = Counter(f.evidence["history_anchor"]["measure"] for f in result.forecasts)
    # GDP for September was published after the Statement, so for the Bank it was still a forecast.
    assert counts == {"gdp:quarterly": 14, "gdp:annual": 14, "cpi_inflation:quarterly": 13,
                      "cpi_inflation:annual": 13, "unemployment:quarterly": 13, "ocr:quarterly_average": 13}  # fmt: skip
    assert next(iter(values(result, "gdp:quarterly"))) == "September 2026 quarter"
    assert next(iter(values(result, "cpi_inflation:annual"))) == "December 2026 quarter"


def test_figures_are_the_published_ones_at_the_banks_own_rounding(result):
    assert values(result, "gdp:quarterly")["September 2026 quarter"] == D("0.6")
    assert values(result, "gdp:annual")["September 2026 quarter"] == D("2.3")
    assert values(result, "cpi_inflation:quarterly")["December 2026 quarter"] == D("1.2")
    assert values(result, "cpi_inflation:annual")["December 2026 quarter"] == D("4.3")
    assert values(result, "unemployment:quarterly")["December 2026 quarter"] == D("5.7")
    assert values(result, "ocr:quarterly_average")["December 2026 quarter"] == D("2.81")


def test_each_figure_carries_its_cell_identity_and_proof(result):
    for f in result.forecasts:
        assert (f.kind, f.unit, f.author_role, f.missing) == (
            "forecast",
            "percent",
            "author",
            False,
        )
        assert f.evidence["cell"] and f.evidence["stored_text"] and f.evidence["series_id"]
        assert f.evidence["history_anchor"]["quarters"] >= 24
        assert stored_context_rejection(f.label, f.evidence) is None
    assert RBNZ_INTERPRETER_VERSION == "xlsx-rbnz-1"


def test_no_other_series_in_the_sheet_is_ever_read(result):
    # Tradables, the employment rate and the GDP level sit in the same excerpt.
    assert {f.evidence["series_id"] for f in result.forecasts} == {
        "gdpqpc", "gdpapc", "pqpc", "papc", "urate", "ocr",
    }  # fmt: skip


def cell(cells, at, **kw):
    cells[at] = replace(cells[at], **kw)


@pytest.mark.parametrize(
    ("edit", "key", "code"),
    [
        (lambda c: cell(c, (7, 3), text="gdpx"), "gdp:quarterly", "series_missing"),
        (lambda c: cell(c, (6, 3), text="Annual % change"), "gdp:quarterly", "definition_changed"),
        (lambda c: cell(c, (3, 63), text="Underutilisation rate"), "unemployment:quarterly", "definition_changed"),
        (lambda c: cell(c, (5, 63), text="Not seasonally adjusted"), "unemployment:quarterly", "definition_changed"),
        (lambda c: cell(c, (6, 83), text="Basis points"), "ocr:quarterly_average", "definition_changed"),
        (lambda c: cell(c, (110, 73), text="9.9"), "cpi_inflation:annual", "no_history_match"),
        (lambda c: c.pop((120, 73)), "cpi_inflation:annual", "gap_in_projection"),
        (lambda c: cell(c, (120, 73), kind="text", text="n/a"), "cpi_inflation:annual", "gap_in_projection"),
        (lambda c: cell(c, (120, 73), text="430"), "cpi_inflation:annual", "implausible_value"),
        (lambda c: cell(c, (7, 74), text="papc"), "cpi_inflation:annual", "series_duplicated"),
    ],
)  # fmt: skip
def test_a_changed_series_is_refused_and_the_others_are_kept(edit, key, code):
    r = run(book(edit))
    assert r.decisions[key] == code and not values(r, key)
    assert [k for k, v in r.decisions.items() if v != "accepted"] == [key]


def test_shifted_dates_prove_nothing():
    def shift(cells):
        for row in range(8, 128):
            cell(cells, (row, 1), text=cells[(row + 1, 1)].text if row < 127 else "47573")

    assert not run(book(shift)).forecasts


def test_swapped_columns_are_caught_by_their_history():
    def swap(cells):
        for row in range(8, 128):
            cells[(row, 72)], cells[(row, 73)] = cells[(row, 73)], cells[(row, 72)]

    r = run(book(swap))
    assert r.decisions["cpi_inflation:annual"] == "no_history_match"
    assert r.decisions["cpi_inflation:quarterly"] == "no_history_match"


def test_official_figures_the_dashboard_has_not_fetched_never_become_forecasts():
    """The stored unemployment release is one behind the Bank's: its newest actual would look like a projection."""

    def older(vintages):
        return [
            replace(v, points={q: x for q, x in v.points.items() if q <= "2026-06"})
            if v.measure == "unemployment:quarterly" else v
            for v in vintages
        ]  # fmt: skip

    assert (
        run(history=official(edit=older)).decisions["unemployment:quarterly"]
        == "official_history_stale"
    )


def test_without_official_history_nothing_is_accepted():
    r = run(history=(), ocr={})
    assert set(r.decisions.values()) == {"official_history_missing"} and not r.forecasts


def test_the_policy_rate_needs_the_banks_own_actual_rate():
    q = ocr_quarters()
    assert run(ocr={**q, "2026-09": q["2026-09"] + 1}).decisions["ocr:quarterly_average"] == "no_history_match"  # fmt: skip
    short = {k: v for k, v in q.items() if k <= "2026-06"}
    assert run(ocr=short).decisions["ocr:quarterly_average"] == "official_history_stale"


def test_a_workbook_for_another_statement_is_refused():
    r = run(published_on=date(2026, 9, 2))
    assert set(r.decisions.values()) == {"publication_mismatch"} and not r.forecasts


def test_a_quarter_completed_after_the_statement_does_not_disprove_it():
    """Read again in January, the December quarter has an actual average: for the Statement it was a projection."""
    later = {**ocr_quarters(), "2026-12": D("2.79")}
    r = run(ocr=later)
    assert r.decisions["ocr:quarterly_average"] == "accepted"
    assert values(r, "ocr:quarterly_average")["December 2026 quarter"] == D("2.81")
