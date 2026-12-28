"""Nowcasts in the briefing: only from a model that passed every test, only for the figures held now. SYNTHETIC."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from nzstats.research.briefing import analyst
from nzstats.research.briefing.check import reconcile
from nzstats.research.briefing.compose import compose
from nzstats.research.briefing.facts import collect_facts
from nzstats.research.briefing.snapshot import build_snapshot
from nzstats.research.econometrics import store
from nzstats.research.econometrics.data import load
from nzstats.research.econometrics.nowcast import Nowcast

from .support import NOW, seed


@pytest.fixture()
def held(conn):
    seed(conn)
    return conn


def put(conn, status="candidate", *, target="gdp", value=0.5834, annual=None, half_width=1.04, now=NOW, fingerprint=None) -> None:  # fmt: skip
    """One stored nowcast on the figures held now."""
    print_ = fingerprint or load(conn, now).fingerprint
    run = store.save_run(
        conn, print_, {}, {"growth": None, "inflation": None, "factor": []}, {}, 1.0, now
    )
    detail = {"base": value, "contributions": {}, "usual_gap": True, "path": [], "steps": 1}
    store.save_nowcasts(conn, run, [Nowcast(target, "2026-12", "h2", "ens_mean", status, True, value, half_width, annual, detail)], now)  # fmt: skip


def facts(conn):
    return [f for f in collect_facts(conn, NOW, None) if f.domain == "nowcasts"]


@pytest.mark.parametrize("status", ["candidate", "proven"])
def test_a_model_that_passed_every_test_is_stated_with_its_error(held, status):
    put(held, status)
    (f,) = facts(held)
    assert "0.6%" in f.text and "December 2026 quarter" in f.text and "1.0 points" in f.text
    assert "not an official figure" in f.text and reconcile(held, f)


@pytest.mark.parametrize("status", ["benchmark", "experimental"])
def test_any_other_model_is_not_stated_and_the_gap_says_why(held, status):
    put(held, status)
    s = build_snapshot(held, NOW, None)
    assert not [f for f in s.facts if f.domain == "nowcasts"]
    assert any(g.key == "nowcasts" for g in s.gaps)


def test_without_any_run_nothing_is_said_about_nowcasts(held):
    assert not any(g.key == "nowcasts" for g in build_snapshot(held, NOW, None).gaps)


def test_a_nowcast_made_from_other_figures_is_not_stated(held):
    put(held, fingerprint="f" * 64)
    assert facts(held) == []


def test_no_interval_is_claimed_where_none_was_earned(held):
    put(held, half_width=None)
    (f,) = facts(held)
    assert "points" not in f.text and reconcile(held, f)


def test_prices_are_stated_for_the_quarter_and_the_year(held):
    put(held, target="cpi", value=0.917, annual=4.034)
    (f,) = facts(held)
    assert "0.9%" in f.text and "4.0%" in f.text and reconcile(held, f)


def test_a_changed_word_or_figure_does_not_reconcile(held):
    put(held)
    (f,) = facts(held)
    assert not reconcile(held, replace(f, text=f.text.replace("0.6%", "0.7%")))
    assert not reconcile(held, replace(f, source=replace(f.source, reference="nowcast 99")))


def test_it_has_its_own_section_and_never_leads(held):
    put(held)
    content = compose(build_snapshot(held, NOW, None), None)
    assert [s.title for s in content.sections if s.key == "nowcasts"] == ["Nowcasts"]
    assert not any(x.fact_id.startswith("nowcast") for x in content.leads)
    assert content.rejected == {}


def test_no_language_model_reads_a_nowcast(held):
    put(held, "proven")
    (f,) = facts(held)
    assert analyst.permitted([f], {}) == ()
    assert (
        analyst.permitted([replace(f, relevance=1)], {}) == ()
    )  # its domain is enough, whatever its rank
    json.dumps(f.signal)
