from datetime import UTC, datetime, timedelta

import pytest

from nzstats.adapters.cpi.releases import kind
from nzstats.domain import ReleaseRef, ReleaseStatus
from nzstats.pipeline.refresh import missing_releases
from nzstats.scheduler.planner import poll_candidates, releases_needing_ingest
from nzstats.sources.calendar import make_release_key, parse_title
from nzstats.store import repo
from tests.spi_support import seed_spi

NOW = datetime(2027, 6, 1, tzinfo=UTC)


def calendar_entry(rt, title: str, published: datetime) -> str:
    parts = parse_title(title)
    ref = ReleaseRef(
        make_release_key(title), parts.series_slug, title, parts.period_label, parts.reference_period, published, ReleaseStatus.PUBLISHED,
    )  # fmt: skip
    repo.upsert_release(rt.conn, ref, published)
    return ref.release_key


@pytest.mark.parametrize(
    ("period", "expected"),
    [("2027-03", "quarterly"), ("2027-04", "transitional"), ("2027-05", "transitional"), ("2027-06", "quarterly"), ("2027-07", "monthly")],
)  # fmt: skip
def test_kinds_of_cpi_release(period, expected):
    assert kind(period) == expected


def test_a_monthly_cpi_report_is_never_fetched_as_a_quarterly_cpi(rt):
    published = NOW - timedelta(minutes=10)
    calendar_entry(rt, "Consumers price index: April 2027", published)
    assert missing_releases(rt.conn, rt.adapters, NOW, 7) == ([], [])
    assert releases_needing_ingest(rt.conn, rt.adapters, NOW, 7) == []
    assert poll_candidates(rt.conn, rt.adapters, NOW, [0, 5]) == []


@pytest.mark.parametrize("label", ["June 2027 quarter", "June 2027"])
def test_a_release_for_a_month_that_ends_a_quarter_is_always_tried(rt, label):
    key = calendar_entry(rt, f"Consumers price index: {label}", NOW - timedelta(minutes=10))
    assert missing_releases(rt.conn, rt.adapters, NOW, 7) == ([key], [])


def test_a_series_never_read_before_takes_its_newest_release_however_old(rt, site):
    """An upgrade adds a series: its newest release came out before the catch-up window."""
    _, key, _ = seed_spi(rt, site)
    row = repo.get_release(rt.conn, key)
    older = calendar_entry(rt, "Selected price indexes: October 2026", datetime(2026, 11, 16, tzinfo=UTC))  # fmt: skip
    assert row["published_at"] < "2027-05"
    assert missing_releases(rt.conn, rt.adapters, NOW, 7) == ([key], [])
    from nzstats.pipeline.ingest import ingest_release

    assert ingest_release(rt, key).outcome == "ingested"
    due, _ = missing_releases(rt.conn, rt.adapters, NOW, 7)
    assert older not in due and due == []


def test_the_newest_release_is_not_one_still_to_come(rt, site):
    _, key, _ = seed_spi(rt, site)
    calendar_entry(rt, "Selected price indexes: May 2027", NOW + timedelta(days=5))
    assert missing_releases(rt.conn, rt.adapters, NOW, 7) == ([key], [])
