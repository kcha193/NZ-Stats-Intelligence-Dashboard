"""SYNTHETIC official releases for the signal and briefing tests. No figure here is real."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta

from nzstats.clock import to_utc_iso
from nzstats.signals.indicators import BY_KEY
from nzstats.stats.periods import add_months


def months_back(last: str, n: int, step: int) -> list[str]:
    return [add_months(last, -step * k) for k in range(n)][::-1]


def store(conn: sqlite3.Connection, indicator: str, points: Mapping[str, float], published: datetime, *,
          captured: datetime | None = None, name: str | None = None) -> int:  # fmt: skip
    """One release (named by its last period) holding `points` of the indicator's source series; returns the vintage id."""
    spec = BY_KEY[indicator]
    return store_series(
        conn, spec.slug, spec.series, points, published, captured=captured, name=name
    )


def store_series(conn: sqlite3.Connection, slug: str, series: str, points: Mapping[str, float], published: datetime, *,
                 captured: datetime | None = None, name: str | None = None, label: str | None = None) -> int:  # fmt: skip
    key = f"{slug}:{name or max(points)}"
    captured = captured or published + timedelta(hours=1)
    conn.execute(
        "INSERT OR IGNORE INTO release(release_key, series_slug, title, reference_period, published_at, status, first_seen_at,"
        " updated_at) VALUES (?,?,?,?,?,'published','t','t')",
        (key, slug, f"SYNTHETIC {key}", max(points), to_utc_iso(published)),
    )  # fmt: skip
    conn.execute(
        "INSERT OR IGNORE INTO series(key, name, unit, frequency, seasonal_adjustment, definition, definition_id, category,"
        " source_url) VALUES (?,?,'x','x','x','x','x','x','https://example.org/x.csv')",
        (series, label or series),
    )  # fmt: skip
    vintage = conn.execute(
        "INSERT INTO vintage(release_id, series_id, captured_at, source_kind, layout_version, bundle_sha256)"
        " SELECT r.id, s.id, ?, 'release_files', 'x', ? FROM release r, series s WHERE r.release_key=? AND s.key=?",
        (to_utc_iso(captured), f"{key}{to_utc_iso(captured)}", key, series),
    ).lastrowid  # fmt: skip
    conn.executemany("INSERT INTO observation(vintage_id, period, value, status) VALUES (?,?,?,'final')",
                     [(vintage, p, v) for p, v in points.items()])  # fmt: skip
    return int(vintage)
