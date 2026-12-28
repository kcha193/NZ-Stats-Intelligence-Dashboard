"""What a forecaster could know, and when. SYNTHETIC figures except the calendar test, which reads the design only."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from nzstats.research.econometrics import design
from nzstats.research.econometrics.data import Copy, Dataset, load
from nzstats.stats.periods import add_months
from tests.research.econometrics.support import NOW, dataset, day, economy, seed
from tests.research.intelligence.support import store_rate
from tests.signals.support import store_series

CARDS = "ect.m.sa.total.value"


def test_a_period_is_known_only_after_its_release_delay():
    data = dataset()
    release = design.period_end("2020-05") + timedelta(days=design.LAGS["electronic-card-transactions"])  # fmt: skip
    assert data.known(release - timedelta(days=1)).last[CARDS] == "2020-04"
    assert data.known(release).last[CARDS] == "2020-05"


def test_nothing_known_at_any_origin_was_released_after_it():
    data = dataset()
    for target in design.TARGETS:
        for horizon in design.HORIZONS[target]:
            for quarter in ("2011-03", "2020-06", "2026-09"):
                origin = design.origin_day(target, quarter, horizon)
                info = data.known(origin)
                for key, last in info.last.items():
                    assert max(info.values(key)) == last
                    assert design.available_on(key, last) <= origin
                assert design.available_on(design.TARGETS[target], quarter) > origin


def test_later_figures_cannot_change_what_was_known():
    points = economy()
    origin = design.origin_day("gdp", "2019-06", "h2")
    before = dataset(points).known(origin)
    poisoned = {k: {p: (v if design.available_on(k, p) <= origin else 1e9) for p, v in s.items()} for k, s in points.items()}  # fmt: skip
    after = dataset(poisoned).known(origin)
    assert {k: after.values(k) for k in after.last} == {k: before.values(k) for k in before.last}


@pytest.mark.parametrize(
    ("target", "horizon", "expected"),
    [
        ("gdp", "h0", "2020-04-01"),
        ("gdp", "h1", "2020-05-26"),
        ("gdp", "h2", "2020-06-26"),
        ("gdp", "h3", "2020-07-26"),
        ("gdp", "h4", "2020-09-16"),
        ("cpi", "h3", "2020-07-26"),
        ("unemployment", "h1", "2020-05-26"),
    ],
)
def test_origin_days(target, horizon, expected):
    assert design.origin_day(target, "2020-06", horizon) == day(expected)


def test_cards_for_each_month_of_the_quarter_arrive_at_their_origin():
    data = dataset()
    for n, horizon in enumerate(("h0", "h1", "h2", "h3", "h4")):
        info = data.known(design.origin_day("gdp", "2020-06", horizon))
        in_quarter = sum(p in info.values(CARDS) for p in ("2020-04", "2020-05", "2020-06"))
        assert in_quarter == min(n, 3)


def _copy(n: int, published: str, captured: str, points: dict[str, float]) -> Copy:
    return Copy(n, f"r{n}", published, captured, points)


def test_a_held_vintage_is_used_as_it_stood_and_marked_when_it_was_captured_late():
    first = _copy(1, "2026-06-17T22:45:00Z", "2026-06-18T00:00:00Z", {"2026-03": 0.8})
    later = _copy(2, "2026-09-16T22:45:00Z", "2026-10-29T00:00:00Z", {"2026-03": 0.9, "2026-06": 0.2})  # fmt: skip
    data = Dataset({design.GDP: (first, later)})
    then = data.held(date(2026, 8, 1))
    assert then.info.values(design.GDP) == {"2026-03": 0.8} and then.authentic
    after = data.held(date(2026, 10, 1))
    assert after.info.values(design.GDP) == {"2026-03": 0.9, "2026-06": 0.2} and not after.authentic


def test_a_series_with_no_copy_that_old_falls_back_to_cut_newer_figures_and_is_not_authentic():
    only = _copy(1, "2026-09-16T22:45:00Z", "2026-09-17T00:00:00Z", {"2025-12": 0.5, "2026-03": 0.9, "2026-06": 0.2})  # fmt: skip
    then = Dataset({design.GDP: (only,)}).held(date(2026, 7, 1))
    assert then.info.values(design.GDP) == {"2025-12": 0.5, "2026-03": 0.9} and not then.authentic


def test_a_corrected_copy_replaces_the_first_one_from_the_day_it_was_captured():
    first = _copy(1, "2026-09-16T22:45:00Z", "2026-09-17T00:00:00Z", {"2026-06": 0.2})
    fixed = replace(first, vintage_id=2, captured_at="2026-09-20T00:00:00Z", points={"2026-06": 0.3})  # fmt: skip
    data = Dataset({design.GDP: (first, fixed)})
    assert data.held(date(2026, 9, 18)).info.values(design.GDP) == {"2026-06": 0.2}
    assert data.held(date(2026, 9, 21)).info.values(design.GDP) == {"2026-06": 0.3}


def test_load_reads_stored_releases_and_the_cash_rate(conn):
    points = economy()
    seed(conn, points)
    store_rate(conn, {})
    data = load(conn, NOW)
    assert data.held(NOW.date()).info.last[CARDS] == "2026-11"
    assert data.known(date(2020, 1, 1)).values(design.GDP)["2019-06"] == points[design.GDP]["2019-06"]  # fmt: skip
    assert data.known(date(2020, 1, 1)).values(design.CASH_RATE)["2019-12"] == pytest.approx(2.5)


def test_load_leaves_out_a_release_that_is_not_out_yet(conn):
    seed(conn)
    future = datetime(2027, 1, 14, tzinfo=UTC)
    store_series(conn, "electronic-card-transactions", CARDS, {"2026-12": 1.0}, future)
    assert load(conn, NOW).held(NOW.date()).info.last[CARDS] == "2026-11"


def test_the_fingerprint_follows_the_figures_and_not_the_clock(conn):
    points = economy()
    seed(conn, points)
    first = load(conn, NOW).fingerprint
    assert load(conn, NOW + timedelta(days=2)).fingerprint == first
    changed = dict(points[design.GDP]) | {"2026-09": 9.9}
    store_series(conn, "gross-domestic-product", design.GDP, changed, NOW - timedelta(hours=2), name="x")  # fmt: skip
    assert load(conn, NOW).fingerprint != first


def test_an_empty_database_gives_an_empty_dataset(conn):
    data = load(conn, NOW)
    assert data.held(NOW.date()).info.last == {}


def test_every_series_has_a_release_and_a_delay():
    keys = {k for keys in design.SLUGS.values() for k in keys}
    assert set(design.TARGETS.values()) <= keys
    assert set(design.SLUGS) <= set(design.LAGS)
    assert add_months(design.FIRST_TARGET, 0) == "2011-03" and design.HOLDOUT_FROM == "2022-03"


def test_a_past_day_sees_no_later_cash_rate_quarter(conn):
    store_rate(conn, {})
    held = load(conn, NOW).held(date(2020, 5, 1)).info
    assert held.last[design.CASH_RATE] == "2020-03"
