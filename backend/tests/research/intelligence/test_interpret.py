"""The model's words are checked against the calculated facts, and failures are dropped with no one asked. SYNTHETIC."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from nzstats.research.contract import ProviderError
from nzstats.research.intelligence.facts import Fact, Figure, facts_sha256
from nzstats.research.intelligence.interpret import (
    Draft,
    check,
    current_insights,
    generate,
    permitted_facts,
)
from nzstats.research.local_model import FakeJsonModel
from nzstats.research.registry import load_registry
from tests.research.llm_support import seed_version
from tests.research.support import institution

NOW = datetime(2026, 12, 27, tzinfo=UTC)
SURPRISE = Fact(
    "s1", "surprise", "cpi_inflation", "cpi_inflation:annual", "ref_x", "Example Central Bank",
    "Annual CPI inflation was 3.7% in the September 2026 quarter, 0.2 points below the forecast of 3.9% that Example"
    " Central Bank published on 2 September 2026.",
    (Figure("3.7", "percent"), Figure("0.2", "points"), Figure("3.9", "percent")),
    ("2026-09", "2026-09-02"), "down", (1,),
)  # fmt: skip
REVISION = Fact(
    "r1", "revision", "gdp", "gdp:annual", "ref_x", "Example Central Bank",
    "Example Central Bank raised its forecast of GDP growth for the December 2027 quarter from 2.1% to 2.6% between"
    " 2 September 2026 and 9 December 2026.",
    (Figure("2.1", "percent"), Figure("2.6", "percent")), ("2027-12", "2026-09-02", "2026-12-09"), "up", (1,),
)  # fmt: skip
OFFICIAL = Fact(
    "o1", "outcome", "unemployment", "unemployment:quarterly", None, None,
    "The unemployment rate was 5.7% in the September 2026 quarter, up from 5.6% in the June 2026 quarter.",
    (Figure("5.7", "percent"), Figure("5.6", "percent")), ("2026-09", "2026-06"), "up", (),
)  # fmt: skip
FACTS = (SURPRISE, REVISION, OFFICIAL)
NAMES = ("Example Central Bank", "Example Bank A", "Stats NZ")


def codes(
    statement, interpretation="This may point to weaker price pressure than expected.", ids=("s1",)
):
    return check(Draft(fact_ids=list(ids), statement=statement, interpretation=interpretation), FACTS, NAMES)  # fmt: skip


GOOD = "Annual inflation came in at 3.7% in September 2026, 0.2 points below Example Central Bank's forecast."


def test_a_faithful_statement_with_a_hedged_reading_passes():
    assert codes(GOOD) == ()


@pytest.mark.parametrize(
    ("statement", "code"),
    [
        ("Annual inflation came in at 3.6% in September 2026.", "number_not_in_facts"),
        ("Inflation missed the forecast by two tenths.", "number_not_in_facts"),
        ("Inflation was half the forecast.", "number_not_in_facts"),
        ("Inflation came in 0.2% below the forecast.", "unit_mismatch"),
        ("Inflation was 3.7% in June 2026.", "date_not_in_facts"),
        ("Inflation was 3.7% in 2025.", "date_not_in_facts"),
        ("Unemployment came in at 3.7% in September 2026.", "indicator_not_in_facts"),
        ("Inflation came in above the forecast.", "direction_contradicted"),
        ("Inflation did not come in below the forecast.", "negated_direction"),
        ("Inflation came in below the forecast of Example Bank A.", "institution_not_in_facts"),
        ("Inflation came in below the forecast because petrol was cheap.", "unsupported_cause"),
        ("Inflation came in below the forecast, driven by rents.", "unsupported_cause"),
        ("Inflation came in at a record low for the forecast.", "unsupported_superlative"),
        ("Inflation was significantly below the forecast.", "unsupported_superlative"),
        ("Inflation is below the forecast and will fall again.", "unsupported_prediction"),
        ("Inflation came in below the forecast, so investors should buy bonds.", "advice"),
        ("See <b>this</b>: inflation was below the forecast.", "not_plain_text"),
        ("Inflation was below the forecast, see https://example.org", "not_plain_text"),
        ("", "empty"),
        ("Inflation was below the forecast. " * 20, "too_long"),
    ],
)
def test_each_kind_of_error_has_its_own_code(statement, code):
    assert code in codes(statement)


@pytest.mark.parametrize(
    ("interpretation", "code"),
    [
        ("Price pressure is weaker than expected.", "unhedged_interpretation"),
        ("Growth may slow.", "indicator_not_in_facts"),
        ("This may be 0.4 points.", "number_not_in_facts"),
        ("The Reserve Bank may cut the cash rate.", "indicator_not_in_facts"),
        ("This could be due to cheaper fuel.", "unsupported_cause"),
    ],
)
def test_the_reading_is_held_to_the_same_facts(interpretation, code):
    assert code in codes(GOOD, interpretation)


RATE = Fact(
    "c1", "revision", "ocr", "ocr:quarterly_average", "ref_x", "Example Central Bank",
    "Example Central Bank lowered its forecast of the average Official Cash Rate for the June 2027 quarter from 3.10% to"
    " 2.75% between 2 September 2026 and 9 December 2026.",
    (Figure("3.10", "percent"), Figure("2.75", "percent")), ("2027-06", "2026-09-02", "2026-12-09"), "down", (1,),
)  # fmt: skip
UP = "The unemployment rate rose to 5.7% in the September 2026 quarter."


def reading(statement, interpretation, *ids):
    return check(Draft(fact_ids=list(ids), statement=statement, interpretation=interpretation), (*FACTS, RATE), NAMES)  # fmt: skip


@pytest.mark.parametrize(
    ("statement", "interpretation", "ids"),
    [
        # The first is what the local model wrote on synthetic facts, in both spellings: higher unemployment is slack.
        (UP, "This increase may suggest a tightening in the labour market.", ("o1",)),
        (UP, "This increase may suggest a tightening in the labor market.", ("o1",)),
        (UP, "This may point to a stronger labour market.", ("o1",)),
        (GOOD, "This could suggest stronger price pressures than expected.", ("s1",)),
        ("The GDP growth forecast was raised to 2.6%.", "This may suggest weaker economic activity.", ("r1",)),
        ("The cash rate forecast was lowered to 2.75%.", "This may suggest tighter monetary policy.", ("c1",)),
    ],
)  # fmt: skip
def test_a_reading_may_not_contradict_the_fact_it_reads(statement, interpretation, ids):
    assert reading(statement, interpretation, *ids) == ("reading_contradicts_fact",)


@pytest.mark.parametrize(
    ("statement", "interpretation", "ids"),
    [
        (UP, "This may suggest a softer labour market.", ("o1",)),
        (UP, "This could point to higher unemployment than people expected.", ("o1",)),
        (
            "The GDP growth forecast was raised to 2.6%, while the cash rate forecast was lowered to 2.75%.",
            "These may suggest stronger economic activity alongside a lower interest rate path.",
            ("r1", "c1"),
        ),
    ],
)
def test_a_reading_that_follows_from_its_facts_passes(statement, interpretation, ids):
    assert reading(statement, interpretation, *ids) == ()


def test_one_forecast_is_not_said_to_allow_another():
    s = "The GDP growth forecast was raised to 2.6%, while the cash rate forecast was lowered to 2.75%."
    r = "These could indicate stronger economic activity allowing for a lower interest rate path."
    assert reading(s, r, "r1", "c1") == ("unsupported_cause",)


def test_facts_about_simple_rules_are_not_offered_to_the_model():
    """The local model read them as statements about professional forecasts, which they are not."""
    rule = Fact("u1", "uncertainty", "gdp", "gdp:quarterly", None, None, "x", (), (), None, ())
    assert permitted_facts((OFFICIAL, rule), {}) == (OFFICIAL,)


def test_facts_must_be_cited_and_real():
    assert "no_fact" in codes(GOOD, ids=())
    assert "unknown_fact" in codes(GOOD, ids=("s1", "zz"))


def test_two_facts_cannot_swap_their_directions_or_numbers():
    both = ("s1", "r1")
    reading = "Together these may suggest a mixed picture."
    fine = "Inflation came in below the forecast, while the GDP growth forecast was raised to 2.6%."
    assert codes(fine, reading, both) == ()
    swapped = "Inflation came in above the forecast, while the GDP growth forecast was lowered."
    assert "direction_contradicted" in codes(swapped, reading, both)
    assert "number_not_in_facts" in codes("Inflation was 2.6%, while GDP growth was raised.", reading, both)  # fmt: skip


def reply(*insights):
    return json.dumps({"insights": list(insights)})


def insight(
    statement=GOOD,
    ids=("s1",),
    interpretation="This may point to weaker price pressure than expected.",
):
    return {"fact_ids": list(ids), "statement": statement, "interpretation": interpretation}


@pytest.fixture()
def held(conn):
    version = seed_version(conn)
    facts = tuple(
        Fact(**(f.__dict__ | {"versions": (version,) if f.versions else ()})) for f in FACTS
    )
    return conn, facts


OPEN = {"ref_x": institution("ref_x", name="Example Central Bank", kind="central_bank", llm_processing="local_only",
                             llm_processing_note="synthetic")}  # fmt: skip


def test_only_statements_that_pass_are_stored_and_nobody_is_asked(held):
    conn, facts = held
    model = FakeJsonModel(
        [
            reply(
                insight(),
                insight("Inflation was 9.9%."),
                insight("Inflation came in above the forecast."),
            )
        ]
    )
    result = generate(conn, model, facts, OPEN, NOW)
    assert (result.status, result.accepted) == ("stored", 1)
    assert result.rejected == {"number_not_in_facts": 1, "direction_contradicted": 1}
    (shown,) = current_insights(conn, facts, OPEN)
    assert (shown.statement, shown.fact_ids, shown.model) == (SURPRISE.text, ("s1",), "fake-json-1")


def test_text_disappears_when_a_fact_changes(held):
    conn, facts = held
    generate(conn, FakeJsonModel([reply(insight())]), facts, OPEN, NOW)
    changed = tuple(Fact(**(f.__dict__ | {"text": f.text.replace("3.9%", "4.0%")})) for f in facts)
    assert facts_sha256(changed) != facts_sha256(facts)
    assert current_insights(conn, changed, OPEN) == ()


def test_a_source_that_denies_models_is_withheld_before_any_call(held):
    conn, facts = held
    closed = {"ref_x": institution("ref_x", name="Example Central Bank", kind="central_bank")}
    assert [f.id for f in permitted_facts(facts, closed)] == ["o1"]
    model = FakeJsonModel([reply(insight())])
    result = generate(conn, model, facts, closed, NOW)
    assert "Example Central Bank" not in "".join(model.calls[0])
    assert result.accepted == 0 and result.rejected == {"unknown_fact": 1}
    only_closed = generate(conn, model, (facts[0],), closed, NOW)
    assert (only_closed.status, len(model.calls)) == ("no_permitted_facts", 1)


def test_withdrawing_the_permission_hides_the_text(held):
    conn, facts = held
    generate(conn, FakeJsonModel([reply(insight())]), facts, OPEN, NOW)
    closed = {"ref_x": institution("ref_x", name="Example Central Bank", kind="central_bank")}
    assert current_insights(conn, facts, closed) == ()


def test_a_hosted_model_is_refused(held):
    conn, facts = held
    model = FakeJsonModel([reply(insight())], hosted=True)
    assert generate(conn, model, facts, OPEN, NOW).status == "hosted_model_refused"
    assert model.calls == []


@pytest.mark.parametrize(
    "raw", ["not json", '{"insights": "x"}', '{"insights": [{"statement": 1}]}', "[]"]
)
def test_a_malformed_reply_leaves_no_text(held, raw):
    conn, facts = held
    result = generate(conn, FakeJsonModel([raw]), facts, OPEN, NOW)
    assert (result.status, result.rejected) == ("stored", {"malformed_output": 1})
    assert conn.execute("SELECT COUNT(*) FROM research_insight").fetchone()[0] == 0


def test_a_model_that_fails_stores_nothing(held):
    conn, facts = held
    result = generate(conn, FakeJsonModel([ProviderError("timeout", retryable=True)]), facts, OPEN, NOW)  # fmt: skip
    assert result.status == "model_failed" and result.error == "timeout"
    assert conn.execute("SELECT COUNT(*) FROM research_insight_run").fetchone()[0] == 0


def test_the_day_formats_a_model_may_use_are_recognised():
    s = "On 2 September 2026 Example Central Bank expected 3.9%, and inflation came in below that."
    assert codes(s) == ()
    assert "date_not_in_facts" in codes(s.replace("2 September", "3 September"))
    assert date(2026, 9, 2).isoformat() in SURPRISE.dates


@pytest.mark.parametrize(
    "wrong",
    [
        REVISION.text.replace("from 2.1% to 2.6%", "from 2.6% to 2.1%"),
        REVISION.text.replace(
            "2 September 2026 and 9 December 2026", "9 December 2026 and 2 September 2026"
        ),
    ],
)
def test_the_sentence_shown_is_the_calculated_one_never_the_models(held, wrong):
    """A restatement can pass the check with its figures or dates in each other's place, so it is not shown or stored."""
    conn, facts = held
    raw = reply(insight(wrong, ("r1",), "This may point to firmer growth."))
    generate(conn, FakeJsonModel([raw]), facts, OPEN, NOW)  # fmt: skip
    (shown,) = current_insights(conn, facts, OPEN)
    assert shown.statement == REVISION.text
    assert [r["statement"] for r in conn.execute("SELECT statement FROM research_insight")] == [
        REVISION.text
    ]


@pytest.mark.parametrize(
    ("interpretation", "code"),
    [
        ("Inflation of 3.9% may suggest weaker price pressure.", "number_in_reading"),
        (
            "The unemployment rate in the June 2026 quarter may suggest a softer labour market.",
            "date_not_in_facts",
        ),
    ],
)
def test_a_reading_holds_no_figure_and_names_only_the_quarter_it_is_about(interpretation, code):
    ids = ("s1",) if "Inflation" in interpretation else ("o1",)
    text = GOOD if ids == ("s1",) else OFFICIAL.text
    assert code in codes(text, interpretation, ids)
    assert (
        codes(
            OFFICIAL.text, "The September 2026 quarter may suggest a softer labour market.", ("o1",)
        )
        == ()
    )


@pytest.mark.parametrize(
    "interpretation",
    [
        "This may not suggest stronger growth.",
        "This might point to growth that isn't stronger.",
        "This might point to growth that isn\u2019t stronger.",
        "Stronger growth may be unlikely.",
        "This could suggest less strong growth.",
        "This may suggest growth fails to strengthen.",
        "This may suggest a lack of stronger growth.",
    ],
)
def test_a_reading_that_turns_its_direction_round_is_refused(interpretation):
    assert "negated_direction" in codes(REVISION.text, interpretation, ("r1",))
    assert codes(REVISION.text, "This may suggest stronger growth.", ("r1",)) == ()


def test_the_cash_rate_needs_the_reserve_banks_permission_though_it_is_an_outcome():
    """Its figures come from the Bank's own files, not from Stats NZ."""
    rate = Fact(
        **(OFFICIAL.__dict__ | {"id": "o9", "indicator": "ocr", "measure": "ocr:quarterly_average"})
    )
    assert permitted_facts((OFFICIAL, rate), {}) == (OFFICIAL,)
    assert permitted_facts((OFFICIAL, rate), load_registry()) == (OFFICIAL,)
    assert permitted_facts((OFFICIAL, rate), {"rbnz": OPEN["ref_x"]}) == (OFFICIAL, rate)
    # An error against the cash rate holds the Bank's figure too, whoever made the forecast.
    miss = Fact(
        **(
            rate.__dict__
            | {"id": "s9", "kind": "surprise", "institution": "ref_x", "acquisitions": ()}
        )
    )
    assert permitted_facts((miss,), OPEN | {"rbnz": load_registry()["rbnz"]}) == ()
    assert permitted_facts((miss,), OPEN | {"rbnz": OPEN["ref_x"]}) == (miss,)
