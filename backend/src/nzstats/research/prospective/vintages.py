"""How much of the past can be seen as it stood (Phase 5C, design section 11). Read-only.

A copy is *captured* when it was made within a week of its release: it is what anyone could read then. An older release fetched later
is *published* evidence: its own file, but copied afterwards. Anything before the first stored release exists only as it was revised.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from nzstats.clock import from_utc_iso
from nzstats.research.econometrics import design as econ
from nzstats.research.inflation import design

PROMPT = timedelta(days=7)
SERIES = (
    ("gross-domestic-product", econ.GDP),
    ("consumers-price-index", econ.CPI),
    ("labour-market-statistics", econ.UNEMPLOYMENT),
    ("electronic-card-transactions", econ.CARDS),
    ("selected-price-indexes", design.PREFIX + "food"),
)


def audit(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for slug, key in SERIES:
        rows = conn.execute(
            "SELECT r.reference_period AS period, r.published_at AS published, MIN(v.captured_at) AS captured, COUNT(*) AS copies"
            " FROM vintage v JOIN release r ON r.id = v.release_id JOIN series s ON s.id = v.series_id"
            " WHERE s.key = ? GROUP BY r.id ORDER BY r.published_at",
            (key,),
        ).fetchall()
        prompt = [
            r for r in rows if from_utc_iso(r["captured"]) - from_utc_iso(r["published"]) <= PROMPT
        ]
        out.append({
            "slug": slug, "releases": len(rows), "captured": len(prompt), "published": len(rows) - len(prompt),
            "corrected": sum(r["copies"] > 1 for r in rows),
            "first": rows[0]["period"] if rows else None, "last": rows[-1]["period"] if rows else None,
            "captured_from": prompt[0]["period"] if prompt else None,
        })  # fmt: skip
    return out
