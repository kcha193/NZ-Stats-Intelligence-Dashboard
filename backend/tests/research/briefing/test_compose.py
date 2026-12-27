"""What leads, what changed and what each sentence may say (SYNTHETIC)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from nzstats.research.briefing.banking import retail_topics
from nzstats.research.briefing.check import check_text, reconcile
from nzstats.research.briefing.compose import choose_leads, compose, from_json, to_json
from nzstats.research.briefing.facts import collect_facts
from nzstats.research.briefing.snapshot import build_snapshot, freeze
from nzstats.research.briefing.snapshot import from_json as load_snapshot
from nzstats.research.briefing.snapshot import to_json as dump_snapshot
from tests.research.intelligence.support import OCR_QUARTERS, store_rate
from tests.signals.support import store

from .support import DEC, NOV, NOW, fact, seed

AS_OF = "2026-12-27T00:00:00Z"


@pytest.fixture()
def held(conn):
    seed(conn)
    return build_snapshot(conn, NOW, None)


def said(content, key):
    return [s.text for x in content.sections if x.key == key for s in x.statements]


def test_the_sentences_state_what_the_series_hold(held):
    c = compose(held, None)
    assert c.rejected == {}
    assert said(c, "inflation") == [
        "Annual CPI inflation was 3.7% in the September 2026 quarter, down from 4.1% in the June 2026 quarter.",
        "Annual CPI inflation in the September 2026 quarter was above the Reserve Bank's target range of one to three percent.",
    ]
    labour = said(c, "labour")
    assert "Unemployment rose while employment fell, so the labour market weakened on both counts." in labour  # fmt: skip
    assert labour[-1] == "Wage rates rose more slowly than consumer prices over the same year."
    assert "policy" not in {s.key for s in c.sections}  # nothing held, so nothing said


def test_every_fact_is_confirmed_by_a_second_reading_of_the_database(conn, held):
    assert held.facts and all(reconcile(conn, f) for f in held.facts)
    wrong = held.by_id["unemployment"]
    assert not reconcile(conn, replace(wrong, signal={**wrong.signal, "value": "5.8"}))
    assert not reconcile(conn, replace(wrong, signal={**wrong.signal, "previous": "5.1"}))


def test_a_held_rate_is_not_a_change(conn):
    store_rate(conn, OCR_QUARTERS)
    assert not [f for f in collect_facts(conn, NOW, None) if f.domain == "policy"]  # one decision has nothing before it  # fmt: skip


def test_at_most_five_leads_one_for_each_domain_and_never_filler():
    facts = [fact(f"f{i}", domain=d, notable=True, rank=i) for i, d in enumerate("abcdefg")]
    assert [f.id for f in choose_leads(facts, AS_OF)] == ["f6", "f5", "f4", "f3", "f2"]
    quiet = [fact("old", published_at="2026-01-03T21:45:00Z"), fact("minor", domain="x", relevance=2)]  # fmt: skip
    assert choose_leads(quiet, AS_OF) == []


def test_a_wild_component_never_leads():
    component = fact("petrol", domain="inflation", relevance=3, notable=True, rank=100)
    headline = fact("cpi", domain="inflation", notable=True, rank=71)
    assert [f.id for f in choose_leads([component, headline], AS_OF)] == ["cpi"]


def test_supporting_figures_only_fill_up_to_three():
    heads = [fact("a", domain="a"), fact("b", domain="b")]
    support = [fact(f"s{i}", domain=f"s{i}", relevance=2, notable=True, rank=i) for i in range(4)]
    assert [f.id for f in choose_leads(heads + support, AS_OF)] == ["a", "b", "s3"]


def test_new_figures_and_revisions_are_told_apart_and_the_rest_counted(conn, held):
    store(conn, "gdp_quarterly", {"2026-06": 0.5, "2026-09": 0.4}, DEC, captured=NOW - timedelta(hours=1))  # fmt: skip
    store(conn, "unemployment", {"2026-09": 5.7, "2026-12": 5.8}, NOV + timedelta(days=30))
    later = build_snapshot(conn, NOW, None)
    changes = compose(later, held).changes
    assert {i.fact_id: i.kind for i in changes.items} == {"gdp_quarterly": "revised", "unemployment": "new"}  # fmt: skip
    assert changes.unchanged == len(later.facts) - 2 and changes.since == held.as_of


def test_new_wording_is_not_a_change_in_the_economy(held):
    """A template update alone must never read as a revision by Stats NZ."""
    reworded = freeze(tuple(replace(f, text=f"SYNTHETIC wording. {f.text}") for f in held.facts), held.gaps, NOW)  # fmt: skip
    changes = compose(reworded, held).changes
    assert changes.items == () and changes.unchanged == len(held.facts)


def test_a_revision_the_headline_hides_is_told_in_full(held):
    jobs = held.by_id["unemployment"]
    text = "The unemployment rate was 5.7% in the September 2026 quarter, up from 5.4% in the June 2026 quarter."
    moved = replace(
        jobs, text=text, figures=(jobs.figures[0], replace(jobs.figures[1], value="5.4"))
    )
    later = freeze(tuple(moved if f.id == jobs.id else f for f in held.facts), held.gaps, NOW)
    assert [(i.kind, i.text) for i in compose(later, held).changes.items] == [("revised", text)]


def test_the_same_facts_have_the_same_identity_on_another_day(conn, held):
    later = build_snapshot(conn, NOW + timedelta(days=1), None)
    assert later.sha256 == held.sha256 and later.as_of != held.as_of
    assert load_snapshot(dump_snapshot(held)) == held
    c = compose(held, None)
    assert from_json(to_json(c)) == c


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("Unemployment was 5.7% in the September 2026 quarter.", ()),
        ("Unemployment was 5.8%.", ("number_not_in_facts",)),
        ("Unemployment was 15.7%.", ("number_not_in_facts",)),
        ("Unemployment was 5.75%.", ("number_not_in_facts",)),
        ("Unemployment was 5.7% in the March 2026 quarter.", ("number_not_in_facts",)),
        ("  ", ("empty",)),
    ],
)
def test_a_number_or_date_no_fact_states_is_refused(text, codes):
    assert check_text(text, [fact()]) == codes
    assert check_text("Words only.", []) == ("no_fact",)


def test_a_sentence_that_fails_is_left_out_and_counted(held):
    broken = tuple(replace(f, text=f.text + " Then 9.9%.") if f.id == "wages" else f for f in held.facts)  # fmt: skip
    c = compose(freeze(broken, held.gaps, NOW), None)
    assert c.rejected == {"number_not_in_facts": 2}  # in its own section and under banking
    assert not [t for t in said(c, "labour") if "9.9" in t]


def test_gaps_are_stated_and_never_filled(held):
    text = " ".join(g.text for g in held.gaps)
    for missing in ("Cash rate", "Card spending", "Migration", "no consensus is stated", "House prices", "Mortgage rates"):  # fmt: skip
        assert missing in text


def test_banking_statements_are_labelled_and_only_facts_hold_figures(held):
    topics = {t.key: t for t in retail_topics(held.by_id)}
    assert "home_lending" not in topics  # no cash rate, migration or building cost is held
    levels = [s.level for s in topics["credit"].statements]
    assert levels == ["fact", "fact", "fact", "mechanism", "implication", "speculative"]
    for s in (s for t in topics.values() for s in t.statements):
        assert s.fact_ids and all(i in held.by_id for i in s.fact_ids)
        assert (s.level == "mechanism") == bool(s.references)
        if s.level != "fact":
            assert not any(ch.isdigit() for ch in s.text)
        if s.level in ("implication", "speculative"):
            assert "could" in s.text


def test_falling_unemployment_and_fast_wages_change_what_banking_says(conn):
    seed(conn, unemployment=4.8, wages=4.5)
    text = " ".join(s.text for t in retail_topics(build_snapshot(conn, NOW, None).by_id) for s in t.statements)  # fmt: skip
    assert "pressure on borrowers could ease" in text
    assert "more slowly than prices" not in text and "miss repayments" not in text


def test_an_empty_database_gives_an_empty_briefing(conn):
    c = compose(build_snapshot(conn, NOW, None), None)
    assert (c.leads, c.sections, c.banking) == ((), (), ()) and c.title


@pytest.mark.parametrize(
    ("first", "said"),
    [(0.1, "a rise of 0.1%"), (-0.3, "a fall of 0.3%"), (0.0, "no change")],
)
def test_a_revision_of_a_growth_rate_says_its_direction(conn, first, said):
    """ "Falling 0.1% ... 0.1% before revision" would read as no revision at all."""
    store(conn, "gdp_quarterly", {"2026-06": first}, DEC - timedelta(days=90))
    store(conn, "gdp_quarterly", {"2026-06": -0.1, "2026-09": 0.3}, DEC)
    text = next(f.text for f in collect_facts(conn, NOW, None) if f.id == "gdp_quarterly")
    assert text.endswith(f"after falling 0.1% in the June 2026 quarter. Before revision, the June 2026 quarter showed {said}.")  # fmt: skip
    assert check_text(text, [f for f in collect_facts(conn, NOW, None) if f.id == "gdp_quarterly"]) == ()  # fmt: skip
