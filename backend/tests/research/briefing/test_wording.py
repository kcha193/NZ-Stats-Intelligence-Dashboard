"""What the fixed sentences say in every direction, and what the second read catches. Expected texts are worked out by hand. SYNTHETIC."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from nzstats.research.briefing import builder as b
from nzstats.research.briefing.banking import retail_topics
from nzstats.research.briefing.check import check_text, reconcile
from nzstats.research.briefing.compose import choose_leads, compose
from nzstats.research.briefing.facts import collect_facts, developments
from nzstats.research.briefing.snapshot import build_snapshot, freeze
from nzstats.research.intelligence.facts import Figure
from tests.research.test_bank_api import SECTIONS, draft, seed_version, store_hosted
from tests.signals.support import months_back, store, store_series

from .support import DEC, NOV, NOW, OCT, fact, seed, store_decisions
from .test_builder import World

MIG = NOW - timedelta(days=12)


def facts(conn, now=NOW):
    return {f.id: f for f in collect_facts(conn, now, None)}


def briefing(conn, now=NOW):
    return compose(build_snapshot(conn, now, None), None)


def said(content, key):
    return [s.text for x in content.sections if x.key == key for s in x.statements]


def banking(conn, now=NOW):
    return " ".join(s.text for t in retail_topics(facts(conn, now)) for s in t.statements if s.level != "fact")  # fmt: skip


# --- net migration ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "now", "text"),
    [
        (12000, 22000, "Net migration was a gain of 22,000 people in the year ended October 2026, up from 12,000 a year earlier."),
        (22000, 12000, "Net migration was a gain of 12,000 people in the year ended October 2026, down from 22,000 a year earlier."),
        (-3000, -5000, "Net migration was a loss of 5,000 people in the year ended October 2026, a larger loss than 3,000 a year earlier."),
        (-5000, -3000, "Net migration was a loss of 3,000 people in the year ended October 2026, a smaller loss than 5,000 a year earlier."),
        (-5000, -5000, "Net migration was a loss of 5,000 people in the year ended October 2026, unchanged from 5,000 a year earlier."),
        (3000, -5000, "Net migration was a loss of 5,000 people in the year ended October 2026, after a gain of 3,000 a year earlier."),
        (-3000, 5000, "Net migration was a gain of 5,000 people in the year ended October 2026, after a loss of 3,000 a year earlier."),
    ],
)  # fmt: skip
def test_migration_names_a_gain_or_a_loss_on_both_sides(conn, before, now, text):
    store(conn, "net_migration", {"2025-10": before, "2026-10": now}, MIG)
    f = facts(conn)["net_migration"]
    assert f.text == text and reconcile(conn, f) and check_text(f.text, [f]) == ()


def test_a_net_loss_is_never_said_to_add_to_demand(conn):
    store(conn, "net_migration", {"2025-10": -5000, "2026-10": -3000}, MIG)
    store_decisions(conn, [(date(2025, 11, 26), "2.25"), (date(2026, 7, 8), "2.50"), (date(2026, 11, 25), "2.75")])  # fmt: skip
    text = banking(conn)
    assert "Stronger migration" not in text and "Net migration adds" not in text
    assert "a net loss takes away from it" in text


# --- the cash rate ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rates", "wanted", "unwanted"),
    [
        (["2.00", "2.25", "2.50"], "If the rise reaches", "If the fall reaches"),
        (["3.00", "2.75", "2.50"], "If the fall reaches", "If the rise reaches"),
        (
            ["3.00", "2.25", "2.50"],
            "tends to reach",
            "If the",
        ),  # up last time, lower than a year ago
        (["2.00", "2.75", "2.50"], "tends to reach", "If the"),
        (
            ["2.50", "2.25", "2.50"],
            "tends to reach",
            "If the",
        ),  # raised, and the same as a year ago
        (["2.00", "2.50", "2.50"], "If the rise reaches", "If the fall reaches"),  # held since
    ],
)
def test_banking_never_contradicts_the_last_decision(conn, rates, wanted, unwanted):
    days = (date(2025, 11, 26), date(2026, 7, 8), date(2026, 11, 25))
    store_decisions(conn, list(zip(days, rates, strict=True)))
    text = banking(conn)
    assert wanted in text and unwanted not in text


def test_a_decision_late_in_a_month_is_found_a_year_later(conn):
    store_decisions(conn, [(date(2023, 10, 4), "5.25"), (date(2023, 11, 29), "5.50"), (date(2024, 11, 27), "4.25")])  # fmt: skip
    text = facts(conn, datetime(2024, 11, 30, 1, tzinfo=UTC))["ocr_year"].text
    assert text == "At 4.25%, the rate is down from 5.50% a year earlier."
    assert facts(
        conn, datetime(2024, 2, 29, 1, tzinfo=UTC)
    )  # a leap day has no same day a year before


def test_an_anniversary_is_not_a_revision(conn):
    store_decisions(conn, [(date(2025, 11, 1), "3.00"), (date(2025, 12, 10), "2.50"), (date(2026, 11, 25), "2.75")])  # fmt: skip
    before = build_snapshot(conn, datetime(2026, 12, 5, tzinfo=UTC), None)
    after = build_snapshot(conn, datetime(2026, 12, 20, tzinfo=UTC), None)
    assert before.by_id["ocr_year"].text != after.by_id["ocr_year"].text
    changes = compose(after, before).changes
    assert changes.items == () and changes.unchanged == 1


def test_an_old_change_does_not_lead_and_its_age_is_stated(conn):
    store_decisions(conn, [(date(2024, 5, 22), "5.50"), (date(2024, 8, 14), "5.25")])
    held = build_snapshot(conn, NOW, None)
    c = compose(held, None)
    assert c.leads == () and c.title == "No recent figure stands out"
    assert any("last cash rate decision held is from 14 August 2024" in g.text for g in held.gaps)
    store_decisions(conn, [(date(2024, 5, 22), "5.50"), (date(2024, 8, 14), "5.25"), (date(2026, 11, 25), "5.00")])  # fmt: skip
    held = build_snapshot(conn, NOW, None)
    assert [x.fact_id for x in compose(held, None).leads] == ["ocr_decision"]
    assert not any("last cash rate decision" in g.text for g in held.gaps)


# --- figures read together -------------------------------------------------------------------------------------------


def jobs(conn, rate, employed, *, rate_at="2026-09", employed_at="2026-09"):
    store(conn, "unemployment", dict(zip(months_back(rate_at, 2, 3), rate, strict=True)), NOV)
    store(conn, "employment", dict(zip(months_back(employed_at, 2, 3), employed, strict=True)), NOV)
    return [t for t in said(briefing(conn), "labour") if "nemployment and" in t or "on both" in t or "both unchanged" in t]  # fmt: skip


@pytest.mark.parametrize(
    ("rate", "employed", "text"),
    [
        ((5.0, 5.3), (1000, 990), ["Unemployment rose while employment fell, so the labour market weakened on both counts."]),
        ((5.3, 5.0), (1000, 1010), ["Unemployment fell while employment rose, so the labour market strengthened on both counts."]),
        ((5.0, 5.3), (1000, 1010), ["Unemployment and employment give a mixed picture this quarter."]),
        ((5.3, 5.0), (1000, 990), ["Unemployment and employment give a mixed picture this quarter."]),
        ((5.0, 5.0), (1000, 1000), ["The unemployment rate and the number of people employed were both unchanged."]),
        ((5.0, 5.0), (1000, 1010), []),
        ((5.0, 5.3), (1000, 1000), []),
    ],
)  # fmt: skip
def test_the_jobs_sentence_needs_two_movements_that_agree_or_conflict(conn, rate, employed, text):
    assert jobs(conn, rate, employed) == text


def test_figures_of_different_quarters_are_not_joined(conn):
    assert jobs(conn, (5.0, 5.3), (1000, 990), employed_at="2026-06") == []
    store(conn, "cpi_tradables", {"2025-09": 1000.0, "2026-09": 1010.0}, OCT)
    store_series(conn, "consumers-price-index", "cpi.index.nsa.non_tradables", {"2025-06": 1000.0, "2026-06": 1040.0},
                 OCT - timedelta(days=90))  # fmt: skip
    assert not [t for t in said(briefing(conn), "inflation") if "foreign competition" in t]


def growth(**values):
    period = {"cards_three_months": "2026-11"}
    held = [fact(k, "SYNTHETIC.", (), None, subject="gdp", domain="growth", value=str(v), period=period.get(k, "2026-09"), value_percentile=None)
            for k, v in values.items()]  # fmt: skip
    return [t for t in said(compose(freeze(tuple(held), (), NOW), None), "growth") if "SYNTHETIC" not in t]  # fmt: skip


def test_growth_indicators_agree_only_when_every_one_moved_the_same_way():
    assert growth(gdp_quarterly=0.3, gdp_per_person=0.1) == ["GDP and GDP per person both rose."]
    assert growth(gdp_quarterly=0.3, gdp_per_person=-0.1) == [
        "The growth indicators do not tell one story: GDP rose, while GDP per person fell."]  # fmt: skip
    assert growth(gdp_quarterly=0.3, gdp_per_person=0.0, gdp_expenditure=0.2) == [
        "The growth indicators do not tell one story: GDP and the expenditure measure of GDP rose, while GDP per person did not change."]  # fmt: skip
    assert growth(gdp_quarterly=0.3, cards_three_months=0.4) == [
        "GDP and core retail card spending both rose. They cover different periods."]  # fmt: skip


@pytest.mark.parametrize(
    ("weaker", "equal", "stronger", "text"),
    [
        (28, 23, 28, None),  # the counterexample of the audit: "stronger than most" was false
        (
            50,
            0,
            29,
            "Growth in the September 2026 quarter was stronger than in most quarters of the past twenty years.",
        ),
        (
            10,
            9,
            60,
            "Growth in the September 2026 quarter was weaker than in most quarters of the past twenty years.",
        ),
        (
            20,
            0,
            4,
            "Growth in the September 2026 quarter was stronger than in most of the earlier quarters held.",
        ),
    ],
)
def test_most_quarters_means_more_than_half_of_them(conn, weaker, equal, stronger, text):
    earlier = [0.1] * weaker + [0.5] * equal + [0.9] * stronger
    points = dict(zip(months_back("2026-06", len(earlier), 3), earlier, strict=True))
    store(conn, "gdp_quarterly", points | {"2026-09": 0.5}, DEC)
    found = [t for t in said(briefing(conn), "growth") if "than in most" in t]
    assert found == ([text] if text else [])


def test_a_sentence_after_a_revision_names_its_own_quarter(conn):
    """ "Before revision, the June quarter showed 1.3%. That was weaker than …" reads as a statement about June."""
    old = dict.fromkeys(months_back("2026-03", 30, 3), 0.9)
    store(conn, "gdp_quarterly", old | {"2026-06": 1.3}, DEC - timedelta(days=91))
    store(conn, "gdp_quarterly", old | {"2026-06": 1.2, "2026-09": 0.1}, DEC)
    index = dict.fromkeys(months_back("2025-12", 30, 3), 1000.0)
    store(conn, "cpi_annual", index | {"2026-06": 1034.0}, DEC - timedelta(days=91))
    store(conn, "cpi_annual", index | {"2026-06": 1036.0, "2026-09": 1024.0}, DEC)
    c = briefing(conn)
    for key, about in (("growth", "Growth"), ("inflation", "Annual CPI inflation")):
        first, second = said(c, key)[:2]
        assert "June 2026 quarter" in first and "revision" in first
        assert second.startswith(f"{about} in the September 2026 quarter ")
    assert c.rejected == {}


def test_a_figure_with_nothing_before_it_is_not_called_held(conn):
    store(conn, "unemployment", {"2026-03": 5.1, "2026-09": 5.3}, NOV)
    f = facts(conn)["unemployment"]
    assert (f.headline, f.text) == ("Unemployment rate was 5.3%", "The unemployment rate was 5.3% in the September 2026 quarter.")  # fmt: skip


def test_a_record_stands_out_and_is_dated_by_what_is_held(conn):
    """A level never reached before is at least as remarkable as one last reached six years ago."""
    steps = {p: round(3.0 + 0.1 * (i // 2), 1) for i, p in enumerate(months_back("2026-09", 41, 3))}
    store(conn, "unemployment", steps, NOV)
    f = facts(conn)["unemployment"]
    assert f.notable and f.text.endswith(" That is the highest in the figures held, which begin in the September 2016 quarter.")  # fmt: skip
    assert reconcile(conn, f) and check_text(f.text, [f]) == ()


# --- forecasts -------------------------------------------------------------------------------------------------------


def forecast(world, value, quarter, *, doc, on):
    v = seed_version(world.conn, (SECTIONS[0], f"Annual CPI inflation is forecast to fall to {value}% in the {quarter} quarter."),
                     key="ref_central", doc=f"research/outlook/{doc}", published_on=on)  # fmt: skip
    out = draft(v)
    out["forecasts"][1] |= {"value": value, "horizon": f"{quarter} quarter"}
    out["forecasts"][1]["evidence"][0]["quote"] = f"forecast to fall to {value}% in the {quarter} quarter"  # fmt: skip
    out["outlook"]["evidence"][1]["quote"] = f"Annual CPI inflation is forecast to fall to {value}%"
    store_hosted(world.conn, v, output=out)


@pytest.fixture()
def world(tmp_path):
    w = World(tmp_path)
    seed(w.conn)
    return w


def expected(world, kind):
    held, missing = b.current_snapshot(world.conn, world.settings, world.registry, NOW)
    assert missing == 0
    return [f for f in held.facts if f.signal.get("kind") == kind]


def test_two_documents_keep_their_own_dates(world):
    forecast(world, 2.0, "December 2026", doc="i3", on="2026-07-02")
    forecast(world, 2.4, "December 2027", doc="i4", on="2026-11-02")
    (f,) = expected(world, "projection")
    assert f.text == (
        "Forecasts Example Central Bank published on 2 July 2026 put annual CPI inflation at 2.0% for the December 2026 quarter, and"
        " those it published on 2 November 2026 put it at 2.4% for the December 2027 quarter.")  # fmt: skip
    assert f.direction is None and len(f.versions) == 2 and check_text(f.text, [f]) == ()


def test_a_small_change_of_forecast_is_printed_so_that_it_shows(world):
    forecast(world, 2.25, "June 2027", doc="i3", on="2026-07-02")
    forecast(world, 2.21, "June 2027", doc="i4", on="2026-11-02")
    (f,) = expected(world, "revision")
    assert "lowered its forecast" in f.text and "from 2.25% to 2.21%" in f.text


def test_a_half_is_rounded_one_way_everywhere(world):
    forecast(world, 2.25, "June 2027", doc="i3", on="2026-07-02")
    (f,) = expected(world, "projection")
    assert "at 2.3% for the June 2027 quarter" in f.text


# --- the second read -------------------------------------------------------------------------------------------------


@pytest.fixture()
def full(conn):
    seed(conn)
    store(conn, "gdp_quarterly", {"2026-06": 0.1}, DEC - timedelta(days=90))
    store(conn, "net_migration", {"2025-10": -3000, "2026-10": -5000}, MIG)
    store_series(conn, "consumers-price-index", "cpi.contrib.a.transport", {"2026-09": 1.41}, OCT, label="Transport, contribution")  # fmt: skip
    store_decisions(conn, [(date(2025, 11, 26), "2.25"), (date(2026, 11, 25), "2.50")])
    return conn


def altered(f, **change):
    text, headline = change.pop("text", None), change.pop("headline", None)
    if text:
        assert text[0] in f.text
        change["text"] = f.text.replace(*text)
    if headline:
        assert headline[0] in f.headline
        change["headline"] = f.headline.replace(*headline)
    return replace(f, **change)


@pytest.mark.parametrize(
    ("key", "change"),
    [
        ("unemployment", {"text": ("up from", "down from")}),
        ("unemployment", {"headline": ("rose to", "fell to")}),
        ("unemployment", {"text": ("5.7%", "7.7%")}),
        ("unemployment", {"figures": (Figure("5.0", "percent"), Figure("5.7", "percent"))}),
        ("unemployment", {"text": ("September 2026", "June 2026")}),
        ("gdp_quarterly", {"text": (" rose ", " fell ")}),
        ("gdp_quarterly", {"text": ("showed a rise of 0.1%", "showed a rise of 9.9%")}),
        ("gdp_quarterly", {"text": ("showed a rise of", "showed a fall of")}),
        ("net_migration", {"text": ("a larger loss", "a smaller loss")}),
        ("net_migration", {"text": ("was a loss", "was a gain")}),
        ("ocr_decision", {"text": ("raised", "lowered")}),
        ("ocr_decision", {"headline": ("raised", "held")}),
        ("ocr_year", {"text": ("up from", "down from")}),
    ],
)
def test_the_second_read_covers_what_is_printed(full, key, change):
    f = facts(full)[key]
    assert reconcile(full, f), f.text
    assert not reconcile(full, altered(f, **change))


def test_the_second_read_covers_the_revised_figure_and_the_extreme(full):
    f = facts(full)["gdp_quarterly"]
    assert f.signal["revised_from"] == "0.1" and reconcile(full, f)
    assert not reconcile(full, replace(f, signal={**f.signal, "revised_from": "9.9"}))
    high = facts(full)["unemployment"]
    assert high.signal["record"] == "highest"
    assert not reconcile(full, replace(high, signal={**high.signal, "record": "lowest"}))


def test_every_seeded_fact_passes_both_checks(full):
    held = facts(full)
    assert len(held) >= 8
    assert [f.id for f in held.values() if not reconcile(full, f) or check_text(f.text, [f])] == []


# --- the look back ---------------------------------------------------------------------------------------------------


def test_only_a_copy_stored_on_a_later_day_is_marked(conn):
    store(conn, "unemployment", {"2026-06": 5.0, "2026-09": 5.3}, NOV, captured=NOV + timedelta(minutes=5))  # fmt: skip
    store(conn, "wages", {"2026-06": 2.0, "2026-09": 2.1}, NOV, captured=NOV + timedelta(days=3))
    late = {f.id: f.signal["captured_late"] for f in developments(conn, NOV - timedelta(days=1), NOW)}  # fmt: skip
    assert late == {"unemployment": False, "wages": True}


def test_a_lead_is_recent():
    old = fact("a", domain="a", notable=True, rank=100, published_at="2026-04-01T21:45:00Z")
    new = fact("b", domain="b", notable=True, rank=71)
    assert [f.id for f in choose_leads([old, new], "2026-12-27T00:00:00Z")] == ["b"]


# --- found by the review after the first fixes ----------------------------------------------------------------------------


def test_a_corrected_result_is_told_apart_from_the_first_one(world):
    """A forecast is compared with the first figure. Once that was corrected, "was" would contradict the figure held now."""
    forecast(world, 3.8, "September 2026", doc="i3", on="2026-07-02")
    index = {p: 1000.0 for p in months_back("2026-06", 41, 3)}
    assert world.build() == "stored"
    f = world.latest().snapshot.by_id["surprise.cpi_inflation:annual.ref_central"]
    assert f.text.startswith("Annual CPI inflation was 3.7% in the September 2026 quarter, 0.1 points below the forecast of 3.8%")  # fmt: skip
    store(world.conn, "cpi_annual", index | {"2026-06": 1041.0, "2026-09": 1039.0}, OCT, captured=OCT + timedelta(days=5))  # fmt: skip
    assert world.build() == "stored"
    now = world.latest().snapshot.by_id
    f = now["surprise.cpi_inflation:annual.ref_central"]
    assert f.headline.startswith("Annual inflation first came in below the forecast of ")
    assert f.text.startswith("Annual CPI inflation was first published at 3.7% for the September 2026 quarter, 0.1 points below the forecast of 3.8%")  # fmt: skip
    assert f.text.endswith(" It has since been revised to 3.9%.")
    assert now["cpi_annual"].text.startswith("Annual CPI inflation was 3.9% in the September 2026 quarter")  # fmt: skip
    assert reconcile(world.conn, f) and check_text(f.text, [f]) == ()


@pytest.mark.parametrize(
    ("rates", "unwanted"),
    [(["2.50", "3.00", "3.50", "3.00", "3.00"], "If the rise"), (["3.50", "3.00", "2.50", "3.00", "3.00"], "If the fall")],
)  # fmt: skip
def test_a_decision_to_hold_does_not_hide_the_move_before_it(conn, rates, unwanted):
    days = (date(2025, 11, 26), date(2026, 2, 18), date(2026, 5, 27), date(2026, 8, 19), date(2026, 11, 25))  # fmt: skip
    store_decisions(conn, list(zip(days, rates, strict=True)))
    assert unwanted not in banking(conn)


def test_a_record_is_confirmed_where_the_period_before_is_missing(conn):
    held = {p: 4.0 for p in months_back("2026-03", 39, 3)}
    store(conn, "unemployment", held | {"2026-09": 5.5}, NOV)
    f = facts(conn)["unemployment"]
    assert "highest" in f.text and "June 2026" not in f.text
    assert reconcile(conn, f)


def test_a_release_without_a_stated_period_does_not_stop_the_briefing(world):
    world.conn.execute("UPDATE release SET reference_period = NULL")
    assert world.build() == "stored" and world.latest().snapshot.facts


@pytest.mark.parametrize(("first", "second"), [("2026-11-01", "2026-11-11"), ("2026-11-05", "2026-11-25"), ("2026-11-11", "2026-11-21")])  # fmt: skip
def test_a_day_inside_the_words_of_another_is_told_apart(world, first, second):
    """ "1 November 2026" is part of "11 November 2026"."""
    forecast(world, 2.0, "June 2027", doc="i3", on=first)
    forecast(world, 2.4, "June 2027", doc="i4", on=second)
    forecast(world, 2.6, "June 2028", doc="i5", on=first)
    assert world.build() == "stored"
    held = world.latest()
    assert {f.signal["kind"] for f in held.snapshot.facts if f.domain == "forecasts"} == {"revision", "projection"}  # fmt: skip
    assert held.unreconciled == 0 and held.content.rejected == {}


def test_the_second_read_refuses_a_figure_beside_the_day_of_another_document(world):
    forecast(world, 2.0, "December 2026", doc="i3", on="2026-11-01")
    forecast(world, 2.4, "December 2027", doc="i4", on="2026-11-11")
    (f,) = expected(world, "projection")
    assert reconcile(world.conn, f)
    swapped = f.text.replace("on 11 November", "on X").replace("on 1 November", "on 11 November").replace("on X", "on 1 November")  # fmt: skip
    assert swapped != f.text and not reconcile(world.conn, replace(f, text=swapped))
