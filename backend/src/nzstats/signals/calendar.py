"""What Stats NZ publishes next, and what it has published that is not held yet (Phase 5A). Read-only, from the stored calendar.

A date is `scheduled` as Stats NZ's calendar states it, or `moved` when the calendar has put the release back. No date is
estimated here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from nzstats.catalog import category_for
from nzstats.clock import to_utc_iso
from nzstats.signals.indicators import FOLLOWED_SLUGS

HORIZON_DAYS = 45


@dataclass(frozen=True)
class CalendarEntry:
    slug: str
    title: str
    published_at: str
    state: Literal["scheduled", "moved"]
    followed: bool  # its figures feed the briefing


def upcoming(conn: sqlite3.Connection, as_of: datetime, days: int = HORIZON_DAYS) -> tuple[CalendarEntry, ...]:  # fmt: skip
    """The next release of every followed series, however far off, and other releases of note within `days`."""
    rows = conn.execute(
        "SELECT series_slug, title, published_at, status FROM release WHERE published_at > ? AND status IN ('scheduled', 'delayed')"
        " ORDER BY published_at, id",
        (to_utc_iso(as_of),),
    ).fetchall()  # fmt: skip
    limit, seen, out = to_utc_iso(as_of + timedelta(days=days)), set(), []
    for r in rows:
        followed = r["series_slug"] in FOLLOWED_SLUGS
        of_note = category_for(r["series_slug"]).importance in ("high", "medium") and r["published_at"] <= limit  # fmt: skip
        if r["series_slug"] in seen or not (followed or of_note):
            continue
        seen.add(r["series_slug"])
        out.append(CalendarEntry(r["series_slug"], r["title"], r["published_at"], "moved" if r["status"] == "delayed" else "scheduled", followed))  # fmt: skip
    return tuple(out)


def not_yet_held(conn: sqlite3.Connection, as_of: datetime) -> tuple[str, ...]:
    """Titles of followed releases already published, newer than the newest one held, and not stored."""
    marks = ",".join("?" * len(FOLLOWED_SLUGS))
    return tuple(
        r["title"] for r in conn.execute(
            f"SELECT r.title FROM release r WHERE r.series_slug IN ({marks}) AND r.published_at <= ?"
            " AND NOT EXISTS (SELECT 1 FROM vintage v WHERE v.release_id = r.id) AND r.published_at >"
            " (SELECT MAX(n.published_at) FROM release n JOIN vintage v ON v.release_id = n.id WHERE n.series_slug = r.series_slug)"
            " ORDER BY r.published_at",
            (*FOLLOWED_SLUGS, to_utc_iso(as_of)),
        )
    )  # fmt: skip
