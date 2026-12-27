"""Signals from stored releases, at any moment (SYNTHETIC)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from nzstats.signals import calendar
from nzstats.signals.engine import signals_at, signals_between, top_contribution
from nzstats.signals.indicators import BY_KEY
from nzstats.store.db import connect, migrate

from .support import months_back, store, store_series

JUNE, SEPT = datetime(2026, 8, 4, 22, 45, tzinfo=UTC), datetime(2026, 11, 3, 21, 45, tzinfo=UTC)
NOW = datetime(2026, 12, 27, tzinfo=UTC)
JOBS = {"2026-03": 5.3, "2026-06": 5.4}


@pytest.fixture()
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    migrate(c)
    return c


def one(conn, key, as_of=NOW):
    return next(iter(signals_at(conn, as_of, [BY_KEY[key]])), None)


def test_a_signal_carries_its_change_its_source_and_its_period(conn):
    vintage = store(conn, "unemployment", JOBS, JUNE)
    s = one(conn, "unemployment")
    assert (s.period, s.value, s.previous, s.change) == ("2026-06", Decimal("5.4"), Decimal("5.3"), Decimal("0.1"))  # fmt: skip
    assert (s.vintage_id, s.captured_late, s.size.label) == (vintage, False, "unranked")
    assert s.relative_change is None  # a percentage of a percentage misleads


def test_a_release_published_later_is_invisible(conn):
    store(conn, "unemployment", JOBS, JUNE)
    store(conn, "unemployment", JOBS | {"2026-09": 5.7}, SEPT)
    assert one(conn, "unemployment", SEPT - timedelta(seconds=1)).period == "2026-06"
    assert one(conn, "unemployment", SEPT).period == "2026-09"
    assert one(conn, "unemployment", JUNE - timedelta(days=1)) is None


def test_the_newest_release_wins_even_when_an_older_one_was_stored_last(conn):
    store(conn, "unemployment", JOBS | {"2026-09": 5.7}, SEPT)
    store(conn, "unemployment", JOBS, JUNE, captured=NOW - timedelta(days=1))
    assert one(conn, "unemployment").period == "2026-09"


def test_a_corrected_copy_is_used_only_from_when_it_was_captured(conn):
    store(conn, "unemployment", JOBS, JUNE)
    store(conn, "unemployment", JOBS | {"2026-06": 5.5}, JUNE, captured=JUNE + timedelta(days=10))
    assert one(conn, "unemployment", JUNE + timedelta(days=5)).value == Decimal("5.4")
    assert one(conn, "unemployment").value == Decimal("5.5")


def test_a_copy_captured_only_later_is_used_and_says_so(conn):
    store(conn, "unemployment", JOBS, JUNE, captured=NOW)
    assert one(conn, "unemployment", JUNE + timedelta(days=5)).captured_late


def test_a_revised_previous_figure_is_reported(conn):
    store(conn, "gdp_quarterly", {"2026-06": 0.2}, JUNE)
    store(conn, "gdp_quarterly", {"2026-06": 0.0, "2026-09": 0.3}, SEPT)
    s = one(conn, "gdp_quarterly")
    assert (s.previous, s.revised_from) == (Decimal("0.0"), Decimal("0.2"))


def test_people_have_a_relative_change_unless_the_base_is_not_positive(conn):
    store(conn, "net_migration", {"2025-10": 10000, "2026-10": 22000}, SEPT)
    assert one(conn, "net_migration").relative_change == Decimal("120.0")
    store(conn, "net_migration", {"2025-11": -500, "2026-11": 22000}, SEPT + timedelta(days=30))
    assert one(conn, "net_migration").relative_change is None


def test_a_window_lists_each_release_as_it_stood_on_its_day(conn):
    store(conn, "gdp_quarterly", {"2026-06": 0.2}, JUNE)
    store(conn, "gdp_quarterly", {"2026-06": 0.0, "2026-09": 0.3}, SEPT)
    found = [(s.period, s.value) for s in signals_between(conn, JUNE - timedelta(days=1), NOW) if s.indicator == "gdp_quarterly"]  # fmt: skip
    assert found == [("2026-09", Decimal("0.3")), ("2026-06", Decimal("0.2"))]
    assert not signals_between(conn, SEPT, NOW)


def test_a_gap_in_the_series_gives_no_comparison(conn):
    store(conn, "unemployment", {"2026-03": 5.3, "2026-09": 5.7}, SEPT)
    s = one(conn, "unemployment")
    assert (s.previous, s.change, s.move, s.size.n) == (None, None, None, 0)


def test_the_top_contribution_needs_one_clear_leader_from_the_same_files(conn):
    points = dict(zip(months_back("2026-09", 5, 3), [1000, 1010, 1020, 1030, 1037], strict=True))
    store(conn, "cpi_annual", points, SEPT)
    cpi = one(conn, "cpi_annual")
    assert top_contribution(conn, cpi) is None
    slug = BY_KEY["cpi_annual"].slug
    store_series(
        conn,
        slug,
        "cpi.contrib.a.transport",
        {"2026-09": 1.41},
        SEPT,
        label="Transport, contribution",
    )
    store_series(conn, slug, "cpi.contrib.a.food", {"2026-09": 0.4}, SEPT)
    top = top_contribution(conn, cpi)
    assert (top.group, top.points, top.groups) == ("Transport", Decimal("1.41"), 2)
    store_series(conn, slug, "cpi.contrib.a.housing", {"2026-09": 1.41}, SEPT)
    assert top_contribution(conn, cpi) is None  # a tie has no largest


def test_the_calendar_lists_the_next_followed_release_and_what_is_missing(conn):
    store(conn, "unemployment", JOBS, JUNE)
    add = "INSERT INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at, updated_at) VALUES (?,?,?,'x',?,?,'t','t')"  # fmt: skip
    slug = BY_KEY["unemployment"].slug
    conn.execute(add, ("a", slug, "September labour", "2026-11-03T21:45:00Z", "published"))
    conn.execute(add, ("b", slug, "December labour", "2027-02-02T21:45:00Z", "scheduled"))
    conn.execute(add, ("c", slug, "March labour", "2027-05-04T21:45:00Z", "scheduled"))
    assert [(e.title, e.followed) for e in calendar.upcoming(conn, NOW)] == [("December labour", True)]  # fmt: skip
    assert calendar.not_yet_held(conn, NOW) == ("September labour",)


def published(conn, key, slug, title, at):
    conn.execute(
        "INSERT INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at, updated_at)"
        " VALUES (?,?,?,'x',?,'published','t','t')", (key, slug, title, at))  # fmt: skip


def test_a_series_with_nothing_stored_is_missing_its_newest_release(conn):
    """The first collection, or a series that has never been read. One title says it; its older releases add nothing."""
    store(conn, "unemployment", JOBS, JUNE)
    gdp, jobs = BY_KEY["gdp_quarterly"].slug, BY_KEY["unemployment"].slug
    published(conn, "a", gdp, "June GDP", "2026-09-16T22:45:00Z")
    published(conn, "b", gdp, "September GDP", "2026-12-16T21:45:00Z")
    published(
        conn, "c", gdp, "December GDP", "2027-03-17T21:45:00Z"
    )  # not out yet on the day asked about
    published(conn, "d", jobs, "March labour", "2026-05-05T22:45:00Z")  # older than what is held
    published(conn, "e", "not-followed", "Something else", "2026-12-16T21:45:00Z")
    assert calendar.not_yet_held(conn, NOW) == ("September GDP",)
    assert calendar.not_yet_held(conn, datetime(2026, 9, 1, tzinfo=UTC)) == ()


def test_a_series_that_ended_before_its_release_is_not_current(conn):
    """The CPI files may leave out an optional series, or stop it early. The figure for an old quarter is not news."""
    slug, series = BY_KEY["cpi_petrol"].slug, BY_KEY["cpi_petrol"].series
    store(conn, "cpi_annual", {"2025-09": 1000.0, "2026-09": 1030.0}, SEPT)
    store_series(conn, slug, series, {"2023-03": 1000.0, "2024-03": 1200.0}, SEPT, name="2026-09")
    assert one(conn, "cpi_annual") is not None and one(conn, "cpi_petrol") is None
    assert {s.indicator for s in signals_between(conn, JUNE, NOW)} == {"cpi_annual"}


def test_a_figure_a_correction_dropped_is_withdrawn(conn):
    slug, series = BY_KEY["cpi_petrol"].slug, BY_KEY["cpi_petrol"].series
    store_series(conn, slug, series, {"2025-09": 1000.0, "2026-09": 1200.0}, SEPT)
    store(conn, "cpi_annual", {"2025-09": 1000.0, "2026-09": 1030.0}, SEPT)
    assert one(conn, "cpi_petrol") is not None
    later = SEPT + timedelta(days=5)
    store(conn, "cpi_annual", {"2025-09": 1000.0, "2026-09": 1031.0}, SEPT, captured=later)
    assert one(conn, "cpi_petrol") is None
    assert one(conn, "cpi_petrol", later - timedelta(seconds=1)) is not None  # as it stood then


def test_of_two_releases_at_one_moment_the_newer_period_counts(conn):
    store(conn, "unemployment", JOBS | {"2026-09": 5.7}, SEPT)
    store(conn, "unemployment", JOBS, SEPT, captured=SEPT + timedelta(days=1))
    assert one(conn, "unemployment").period == "2026-09"


def test_a_release_whose_time_has_passed_without_confirmation_is_due_and_not_published(conn):
    store(conn, "unemployment", JOBS, JUNE)
    slug = BY_KEY["unemployment"].slug
    published(conn, "a", slug, "September labour", "2026-11-03T21:45:00Z")
    conn.execute("UPDATE release SET status = 'scheduled' WHERE release_key = 'a'")
    assert calendar.not_yet_held(conn, NOW) == () and calendar.due(conn, NOW) == ("September labour",)  # fmt: skip
    conn.execute(
        "UPDATE release SET status = 'unavailable' WHERE release_key = 'a'"
    )  # looked for and not there
    assert calendar.not_yet_held(conn, NOW) == () and calendar.due(conn, NOW) == ("September labour",)  # fmt: skip
    conn.execute("UPDATE release SET status = 'published' WHERE release_key = 'a'")
    assert calendar.not_yet_held(conn, NOW) == ("September labour",) and calendar.due(conn, NOW) == ()  # fmt: skip
