"""The captured Selected price indexes release (November 2026), its CSV cut to the series this program reads."""

from __future__ import annotations

from datetime import UTC, datetime

from nzstats.domain import ReleaseRef, ReleaseStatus
from nzstats.sources.calendar import make_release_key, parse_title
from nzstats.sources.release_page import ReleasePage, parse_release_page, pick_downloads
from nzstats.store import repo
from tests.conftest import fixture_bytes, fixture_text
from tests.support import BASE

NOW = datetime(2026, 12, 29, tzinfo=UTC)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def page() -> ReleasePage:
    return parse_release_page(fixture_text("spi_2026-11_page.html"), BASE)


def files() -> dict[str, bytes]:
    return {
        "spi_csv": fixture_bytes("spi_2026-11.csv"),
        "spi_workbook": fixture_bytes("spi_2026-11_workbook.xlsx"),
    }


def edited(old: str, new: str, count: int = 1) -> dict[str, bytes]:
    """The files with `old` replaced in the CSV; fails if the text is not there."""
    source = files()
    text = source["spi_csv"].decode()
    assert old in text, f"{old!r} not found"
    return {**source, "spi_csv": text.replace(old, new, count).encode()}


def without(ref: str, period: str | None = None) -> dict[str, bytes]:
    """The files without one series, or without one month of it."""
    source = files()
    start = f'"{ref}",' + (f'"{period}",' if period else "")
    lines = source["spi_csv"].decode().splitlines(keepends=True)
    kept = [line for line in lines if not line.startswith(start)]
    assert len(kept) < len(lines)
    return {**source, "spi_csv": "".join(kept).encode()}


def seed_spi(rt, site, *, published_at: datetime | None = None):
    """Register the release and serve its real page and files from the fake site."""
    pg = page()
    parts = parse_title(pg.title)
    url = f"{BASE}/information-releases/selected-price-indexes-november-2026/"
    ref = ReleaseRef(
        make_release_key(pg.title), parts.series_slug, pg.title, parts.period_label, parts.reference_period,
        published_at or pg.published_at, ReleaseStatus.PUBLISHED, page_url=url,
    )  # fmt: skip
    site.routes[url] = (200, fixture_bytes("spi_2026-11_page.html"), "text/html")
    urls = pick_downloads(pg.download_urls, ("spi_csv", "spi_workbook"))
    site.routes[urls["spi_csv"]] = (200, files()["spi_csv"], "text/csv")
    site.routes[urls["spi_workbook"]] = (200, files()["spi_workbook"], XLSX)
    return repo.upsert_release(rt.conn, ref, NOW), ref.release_key, urls
