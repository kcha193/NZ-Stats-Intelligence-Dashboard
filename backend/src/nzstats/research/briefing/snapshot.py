"""The frozen input of a briefing (Phase 5A): its facts, what is missing, and an identity that depends only on both.

The hash leaves out the moment it was made and the internal numbers of stored copies, so opening the dashboard on another
day, or storing the same figures again, gives the same snapshot. Any changed figure, date, source or document gives another.
The forecasts behind a fact count only where there are any, so a snapshot without them keeps the identity it had before
they were kept, and one with them never shares the identity of a snapshot that could not name them.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any

from nzstats.clock import AKL, to_utc_iso
from nzstats.research.briefing.facts import BriefFact, Source, collect_facts, published_day
from nzstats.research.briefing.nowcasts import NOTHING_PASSED, ONLY_THE_RULE, why_none
from nzstats.research.intelligence.facts import Figure, day_words
from nzstats.research.intelligence.service import Analysis

ENGINE_VERSION = "snapshot-1"
DECISIONS_APART = timedelta(
    days=120
)  # longer than any pause between two decisions, the summer one included
_NOT_IDENTITY = ("vintage_id", "revised_vintage_id", "snapshot_id")
ALWAYS_MISSING = (
    ("housing_market", "House prices, sales and building consents are not held."),
    ("banking", "Mortgage rates, deposit rates, lending, deposits and arrears are not held."),
    ("policy_dates", "Dates of the Reserve Bank's next decisions are not held."),
)


@dataclass(frozen=True)
class Gap:
    key: str
    text: str


@dataclass(frozen=True)
class Snapshot:
    sha256: str
    as_of: str
    facts: tuple[BriefFact, ...]
    gaps: tuple[Gap, ...]

    @property
    def by_id(self) -> Mapping[str, BriefFact]:
        return {f.id: f for f in self.facts}

    @property
    def versions(self) -> tuple[int, ...]:
        return tuple(sorted({v for f in self.facts for v in f.versions}))


def _identity(facts: tuple[BriefFact, ...], gaps: tuple[Gap, ...]) -> str:
    body = []
    for f in facts:
        d = asdict(f)
        d["source"].pop("reference")
        d["signal"] = {k: v for k, v in d["signal"].items() if k not in _NOT_IDENTITY}
        if not d["forecasts"]:
            del d["forecasts"]
        body.append(d)
    return hashlib.sha256(
        json.dumps([ENGINE_VERSION, body, [asdict(g) for g in gaps]], sort_keys=True).encode()
    ).hexdigest()


def _gaps(facts: tuple[BriefFact, ...], analysis: Analysis | None, day: date) -> tuple[Gap, ...]:
    held = {f.domain for f in facts}
    out = []
    for domain, name in (("growth", "GDP"), ("inflation", "Consumer price"), ("labour", "Labour market"),
                         ("consumption", "Card spending"), ("population", "Migration"), ("policy", "Cash rate")):  # fmt: skip
        if domain not in held:
            out.append(Gap(domain, f"{name} figures are not held."))
    decision = next((published_day(f) for f in facts if f.id == "ocr_decision"), None)
    if decision is not None and day - decision > DECISIONS_APART:
        out.append(Gap("policy_age", f"The last cash rate decision held is from {day_words(decision)}. The Reserve Bank decides more"
                       " often than that, so a later one is probably missing."))  # fmt: skip
    if "forecasts" not in held:
        out.append(Gap("forecasts", "No institution's forecast is held that may be shown."))
    if analysis is None or not any(c.state == "consensus" for c in analysis.consensus):
        out.append(Gap("consensus", "Fewer than three banks have a current, comparable forecast, so no consensus is stated."))  # fmt: skip
    return (*out, *(Gap(k, t) for k, t in ALWAYS_MISSING))


def freeze(facts: tuple[BriefFact, ...], gaps: tuple[Gap, ...], as_of: datetime) -> Snapshot:
    return Snapshot(_identity(facts, gaps), to_utc_iso(as_of), facts, gaps)


def build_snapshot(
    conn: sqlite3.Connection, as_of: datetime, analysis: Analysis | None
) -> Snapshot:
    """What was known at `as_of`. `analysis` must have been made for the same moment."""
    facts = collect_facts(conn, as_of, analysis)
    gaps = _gaps(facts, analysis, as_of.astimezone(AKL).date())
    if (reason := why_none(conn, as_of)) is not None:
        rule = any(f.id.startswith("prospective.rule.") for f in facts)
        gaps = (
            *gaps,
            Gap("nowcasts", ONLY_THE_RULE if rule and reason == NOTHING_PASSED else reason),
        )
    return freeze(facts, gaps, as_of)


def to_json(s: Snapshot) -> str:
    return json.dumps(asdict(s), sort_keys=True)


def _fact(d: dict[str, Any]) -> BriefFact:
    lists = ("shown", "dates", "versions", "acquisitions")
    return BriefFact(**(d | {k: tuple(d[k]) for k in lists} | {
        "figures": tuple(Figure(**x) for x in d["figures"]), "source": Source(**d["source"]),
        "forecasts": tuple((m, v, q, x) for m, v, q, x in d.get("forecasts", ()))}))  # fmt: skip


def from_json(text: str) -> Snapshot:
    d = json.loads(text)
    return Snapshot(d["sha256"], d["as_of"], tuple(_fact(f) for f in d["facts"]), tuple(Gap(**g) for g in d["gaps"]))  # fmt: skip
