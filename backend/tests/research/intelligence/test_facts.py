"""The calculated sentences: right numbers, right direction, every document behind them. SYNTHETIC."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime

import pytest

from nzstats.research.intelligence.dispersion import consensus_at
from nzstats.research.intelligence.facts import build_facts
from nzstats.research.intelligence.interpret import Draft, check, permitted_facts
from nzstats.research.intelligence.outcomes import Outcomes
from nzstats.research.intelligence.panel import Panel
from nzstats.research.intelligence.revisions import revision_tables
from nzstats.research.intelligence.scoring import score
from nzstats.research.intelligence.service import Analysis
from nzstats.research.intelligence.surprises import surprises
from tests.research.support import institution

from .support import QUARTERS, release_day, row, store_release

NOW = datetime(2026, 12, 27, tzinfo=UTC)
JOBS = "unemployment:quarterly"
SEP, DEC = date(2026, 9, 2), date(2026, 12, 9)


@pytest.fixture()
def facts(conn):
    for q, value in (("2026-06", 5.6), ("2026-09", 5.7)):
        points = {p: 5.0 for p in QUARTERS if p < "2026-06"} | {"2026-06": 5.6, "2026-09": 5.7}
        store_release(conn, JOBS, q, release_day(q, 40), {p: v for p, v in points.items() if p <= q} | {q: value})  # fmt: skip

    def build(*rows):
        outcomes = Outcomes(conn, NOW)
        panel = Panel(rows, ())
        a = Analysis(
            NOW.date(), panel, outcomes, score(panel, outcomes), tuple(revision_tables(rows, outcomes.history)),
            tuple(surprises(rows, outcomes)), tuple(consensus_at([r for r in rows if r.target > "2026-09"], NOW.date())),
            {}, defaultdict(lambda: "manual"),
        )  # fmt: skip
        return {f.kind: f for f in build_facts(a)}

    return build


def test_a_surprise_and_a_revision_in_words(facts):
    cb = {"measure": JOBS, "version_id": 7}
    got = facts(
        row("ref_x", published_on=SEP, target="2026-09", value="5.5", **cb),
        row("ref_x", published_on=SEP, target="2027-06", value="5.0", **cb),
        row("ref_x", published_on=DEC, target="2027-06", value="5.4", **cb | {"version_id": 9}),
    )
    assert got["surprise"].text == (
        "The unemployment rate was 5.7% in the September 2026 quarter, 0.2 points above the forecast of 5.5% that the"
        " Example ref_x published on 2 September 2026."
    )
    assert got["revision"].text == (
        "The Example ref_x raised its forecast of the unemployment rate for the June 2027 quarter from 5.0% to 5.4%"
        " between 2 September 2026 and 9 December 2026, the largest change to that forecast."
    )
    assert (got["surprise"].direction, got["surprise"].versions) == ("up", (7,))
    assert (got["revision"].direction, got["revision"].versions) == ("up", (7, 9))


def test_banks_together_are_not_one_institution(facts):
    rows = [row(f"bank_{i}", JOBS, SEP, q, v, version_id=i)
            for q in ("2026-09", "2027-06") for i, v in enumerate(("5.2", "5.4", "5.9"), 1)]  # fmt: skip
    outcomes = facts(*rows)
    assert outcomes["disagreement"].text == (
        "3 banks' forecasts of the unemployment rate for the June 2027 quarter run from 5.2% to 5.9%, with a median of 5.40%."
    )
    assert outcomes["disagreement"].versions == (1, 2, 3)


def test_a_result_against_the_banks_median_reads_as_such(facts):
    rows = [row(f"bank_{i}", JOBS, SEP, "2026-09", v, version_id=i) for i, v in enumerate(("5.2", "5.4", "5.9"), 1)]  # fmt: skip
    # `consensus` sorts last, so it is the one kept for the kind.
    f = facts(*rows)["surprise"]
    assert f.text == (
        "The unemployment rate was 5.7% in the September 2026 quarter, 0.3 points above the median of 5.4% forecast by"
        " 3 banks."
    )
    assert (f.versions, f.institution) == ((1, 2, 3), "banks")
    # One bank's permission to use a model never covers a sentence that also rests on others.
    registry = {
        f"bank_{i}": institution(f"bank_{i}", llm_processing="local_only", llm_processing_note="x")
        for i in (1, 2, 3)
    }
    assert permitted_facts((f,), registry) == ()


def test_the_median_of_two_middle_banks_keeps_its_half_step(facts):
    rows = [
        row(f"bank_{i}", JOBS, SEP, "2026-09", v)
        for i, v in enumerate(("5.2", "5.4", "5.5", "5.9"))
    ]
    assert (
        "0.25 points above the median of 5.45% forecast by 4 banks" in facts(*rows)["surprise"].text
    )


def test_a_result_equal_to_the_forecast_is_in_line(facts):
    f = facts(row("ref_x", JOBS, SEP, "2026-09", "5.7"))["surprise"]
    assert f.text.endswith(
        "in line with the forecast of 5.7% that the Example ref_x published on 2 September 2026."
    )
    assert f.direction is None


def test_every_sentence_passes_the_check_the_model_is_held_to(facts):
    got = facts(
        row("ref_x", JOBS, SEP, "2026-09", "5.5"),
        row("ref_x", JOBS, SEP, "2027-06", "5.0"),
        row("ref_x", JOBS, DEC, "2027-06", "5.4"),
    )
    for f in got.values():
        said = Draft(fact_ids=[f.id], statement=f.text, interpretation="This may matter.")
        assert check(said, tuple(got.values()), ("Example bank_a",)) == (), f.text


@pytest.mark.parametrize("wrong", ["-5.7%", "\u22125.7%", "minus 5.7%", "negative 5.7%"])
def test_a_reversed_sign_is_refused(facts, wrong):
    f = facts(row("ref_x", JOBS, SEP, "2026-09", "5.5"))["surprise"]
    said = Draft(
        fact_ids=[f.id], statement=f.text.replace("5.7%", wrong), interpretation="This may matter."
    )
    assert "number_not_in_facts" in check(said, (f,), ())


def test_a_negative_level_keeps_its_sign(conn):
    gdp = "gdp:quarterly"
    store_release(
        conn,
        gdp,
        "2026-09",
        release_day("2026-09"),
        {q: 0.5 for q in QUARTERS if q < "2026-09"} | {"2026-09": -0.3},
    )
    outcomes = Outcomes(conn, NOW)
    a = Analysis(
        NOW.date(), Panel((), ()), outcomes, score(Panel((), ()), outcomes), (), (), (), {}, {}
    )
    (f,) = build_facts(a)
    assert "was -0.3% in the September 2026 quarter, down from 0.5%" in f.text
    assert (
        check(Draft(fact_ids=[f.id], statement=f.text, interpretation="This may matter."), (f,), ())
        == ()
    )
    lost = Draft(
        fact_ids=[f.id],
        statement=f.text.replace("-0.3%", "0.3%"),
        interpretation="This may matter.",
    )
    assert "number_not_in_facts" in check(lost, (f,), ())


def test_publications_about_different_quarters_are_not_called_unchanged(facts):
    """An earlier pair was revised; the newest two forecast different quarters, so nothing can be said about them."""
    aug, nov = date(2026, 8, 5), date(2026, 11, 4)
    got = facts(
        row("bank_a", JOBS, aug, "2027-03", "5.0"),
        row("bank_a", JOBS, SEP, "2027-03", "5.2"),
        row("bank_a", JOBS, nov, "2027-06", "5.1"),
    )
    assert "revision" not in got


def test_an_unchanged_forecast_is_still_reported(facts):
    got = facts(
        row("bank_a", JOBS, SEP, "2027-03", "5.0"), row("bank_a", JOBS, DEC, "2027-03", "5.0")
    )
    assert "left its forecasts of the unemployment rate unchanged" in got["revision"].text
