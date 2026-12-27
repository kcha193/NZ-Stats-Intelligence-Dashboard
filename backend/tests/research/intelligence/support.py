"""SYNTHETIC official releases, cash rate and forecasts for the Phase 4AV tests. No figure here is real."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from nzstats.clock import AKL, to_utc_iso
from nzstats.research.intelligence.measures import OCR, SPECS, quarter_at, quarter_index
from nzstats.research.intelligence.panel import PanelRow, horizon

QUARTERS = [quarter_at(i) for i in range(quarter_index("2010-03"), quarter_index("2027-12") + 1)]
OCR_QUARTERS = {q: Decimal("2.50") for q in QUARTERS if "2018-03" <= q <= "2026-09"}


def store_release(
    conn: sqlite3.Connection,
    measure: str,
    quarter: str,
    released_on: date,
    points: Mapping[str, float],
    *,
    captured_on: date | None = None,
) -> None:
    """One official release of the series behind `measure`, captured on its release day unless told otherwise."""
    official = SPECS[measure].official
    assert official is not None
    published = datetime.combine(released_on, time(10, 45), tzinfo=AKL)
    captured = datetime.combine(captured_on or released_on, time(14, 0), tzinfo=AKL)
    key = f"{SPECS[measure].indicator}:{quarter}"
    conn.execute(
        "INSERT OR IGNORE INTO release(release_key, series_slug, title, reference_period, published_at, status,"
        " first_seen_at, updated_at) VALUES (?,?,?,?,?,'published','t','t')",
        (key, SPECS[measure].indicator, f"SYNTHETIC {key}", quarter, to_utc_iso(published)),
    )  # fmt: skip
    conn.execute(
        "INSERT OR IGNORE INTO series(key, name, unit, frequency, seasonal_adjustment, definition, definition_id,"
        " category, source_url) VALUES (?,?,'percent','quarterly','x','x','x','x','https://example.org/x.csv')",
        (official.series, official.series),
    )
    vintage = conn.execute(
        "INSERT INTO vintage(release_id, series_id, captured_at, source_kind, layout_version, bundle_sha256)"
        " SELECT r.id, s.id, ?, 'release_files', 'x', ? FROM release r, series s WHERE r.release_key=? AND s.key=?",
        (to_utc_iso(captured), f"{key}{captured}{sorted(points.items())}", key, official.series),
    ).lastrowid  # fmt: skip
    conn.executemany(
        "INSERT INTO observation(vintage_id, period, value, status) VALUES (?,?,?,'final')",
        [(vintage, q, v) for q, v in points.items()],
    )


def store_rate(conn: sqlite3.Connection, quarters: Mapping[str, Decimal]) -> None:
    from nzstats.ocr.source import OcrSnapshot, QuarterAverage, SnapshotDecision
    from nzstats.ocr.store import store_snapshot
    from nzstats.store.db import transaction

    artifact = conn.execute("SELECT id FROM raw_artifact LIMIT 1").fetchone()
    if artifact is None:
        columns = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(raw_artifact)") if r["name"] != "id"}  # fmt: skip
        names = ", ".join(columns)
        values = [1 if "INT" in t else "synthetic" for t in columns.values()]
        conn.execute(f"INSERT INTO raw_artifact({names}) VALUES ({', '.join('?' * len(values))})", values)  # fmt: skip
        artifact = conn.execute("SELECT id FROM raw_artifact LIMIT 1").fetchone()
    snapshot = OcrSnapshot(
        decisions=(SnapshotDecision(date(2018, 1, 1), date(2018, 1, 2), Decimal("2.50"), None, None),),
        quarters=tuple(QuarterAverage(q, v, 60) for q, v in sorted(quarters.items())),
        rates_through=date(2026, 12, 24), rates_published_on=date(2026, 12, 24),
    )  # fmt: skip
    with transaction(conn):
        store_snapshot(conn, snapshot, datetime(2026, 12, 27, tzinfo=AKL), artifacts=(artifact[0], artifact[0]))  # fmt: skip


def row(
    institution: str = "bank_a",
    measure: str = "gdp:quarterly",
    published_on: date = date(2026, 9, 2),
    target: str = "2026-12",
    value: float | str = "0.5",
    **kw,
) -> PanelRow:
    data = {
        "institution": institution, "institution_name": f"Example {institution}",
        "kind": "central_bank" if institution.startswith("ref") else "bank", "measure": measure,
        "published_on": published_on, "target": target, "horizon": horizon(published_on, target),
        "value": Decimal(str(value)), "basis": "own_document", "version_id": 1, "source_cell": None,
        "current": True, "in_history": True,
    }  # fmt: skip
    return PanelRow(**(data | kw))


def middle_of(quarter: str, back: int = 0) -> date:
    """A day inside the quarter `back` quarters before `quarter`: a forecast of that horizon."""
    q = quarter_at(quarter_index(quarter) - back)
    return date(int(q[:4]), int(q[5:]) - 1, 15)


def release_day(quarter: str, lag: int = 80) -> date:
    year, month = int(quarter[:4]), int(quarter[5:])
    end = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return end + timedelta(days=lag)


assert OCR in SPECS
