"""SYNTHETIC official figures, cash rate and institutions for the briefing tests. No figure here is real."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from nzstats.ocr.source import OcrSnapshot, QuarterAverage, SnapshotDecision
from nzstats.ocr.store import store_snapshot
from nzstats.research.briefing.facts import BriefFact, Source
from nzstats.research.intelligence.facts import Figure
from nzstats.store.db import transaction
from tests.research.intelligence.support import OCR_QUARTERS, store_rate
from tests.signals.support import months_back, store

NOW = datetime(2026, 12, 27, tzinfo=UTC)
OCT, NOV, DEC = (datetime(2026, m, d, 21, 45, tzinfo=UTC) for m, d in ((10, 21), (11, 3), (12, 16)))


def seed(conn: sqlite3.Connection, *, unemployment: float = 5.7, wages: float = 2.1) -> None:
    """Forty calm quarters, then: prices up 3.7% in a year, unemployment up, employment down, GDP up."""
    quarters = months_back("2026-06", 41, 3)
    index = {q: 1000.0 for q in quarters}
    store(conn, "cpi_annual", index | {"2026-06": 1041.0, "2026-09": 1037.0}, OCT)
    calm = {q: 5.0 + 0.1 * (i % 2) for i, q in enumerate(quarters)}
    store(conn, "unemployment", calm | {"2026-06": 5.0, "2026-09": unemployment}, NOV)
    store(conn, "employment", {q: 2900.0 + i for i, q in enumerate(quarters)} | {"2026-09": 2900.0}, NOV)  # fmt: skip
    store(conn, "wages", {q: 2.0 for q in quarters} | {"2026-09": wages}, NOV)
    store(conn, "gdp_quarterly", {q: 0.5 + 0.1 * (i % 3) for i, q in enumerate(quarters)} | {"2026-09": 0.3}, DEC)  # fmt: skip


def store_decisions(conn: sqlite3.Connection, held: Sequence[tuple[date, str]]) -> None:
    """The cash rate as decided on each day, oldest first, as the only decisions held."""
    if conn.execute("SELECT 1 FROM raw_artifact").fetchone() is None:
        store_rate(conn, OCR_QUARTERS)  # it makes the artifact a snapshot must point to
    artifact = conn.execute("SELECT id FROM raw_artifact LIMIT 1").fetchone()[0]
    decisions, before = [], None
    for day, rate in held:
        change = int((Decimal(rate) - before) * 100) if before is not None else None
        decisions.append(
            SnapshotDecision(day, day + timedelta(days=1), Decimal(rate), change, None)
        )
        before = Decimal(rate)
    snapshot = OcrSnapshot(
        tuple(decisions), tuple(QuarterAverage(q, v, 60) for q, v in sorted(OCR_QUARTERS.items())), NOW.date(), NOW.date()
    )  # fmt: skip
    with transaction(conn):
        store_snapshot(conn, snapshot, NOW, artifacts=(artifact, artifact))


def fact(key: str = "unemployment", text: str = "The unemployment rate was 5.7% in the September 2026 quarter, up from 5.6% in the June 2026 quarter.",
         shown: tuple[str, ...] = ("5.7%", "5.6%"), direction: str | None = "up", *, subject: str | None = None,
         domain: str = "labour", institution: str | None = None, relevance: int = 1, notable: bool = False, rank: float = 0.0,
         published_at: str = "2026-11-03T21:45:00Z", versions: tuple[int, ...] = (), **signal) -> BriefFact:  # fmt: skip
    return BriefFact(
        key, domain, subject or key, "observed", f"{key} headline", text, tuple(Figure(s.rstrip("%"), "percent") for s in shown),
        shown, ("2026-09", "2026-06"), direction, relevance, notable, rank, institution,  # type: ignore[arg-type]
        Source("Stats NZ", "SYNTHETIC release", published_at, "/labour-market", "vintage 1"), versions,
        ("manual",) if versions else (), signal,
    )  # fmt: skip


def d(value: float | str) -> Decimal:
    return Decimal(str(value))
