"""The briefing's response models (Phase 5A): an allowlist. A refused reading has a count and a code here, never its text."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from nzstats.clock import to_akl_iso
from nzstats.research.briefing.analyst import permitted
from nzstats.research.briefing.banking import NOTICE, Statement
from nzstats.research.briefing.facts import BriefFact, published_day
from nzstats.research.briefing.store import Stored

ReadingState = Literal[
    "shown", "none_passed", "running", "not_run", "not_configured", "unavailable", "failed", "nothing_permitted"
]  # fmt: skip


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BriefingSignalOut(BaseModel):
    """How a figure was measured and compared."""

    model_config = ConfigDict(extra="ignore")
    title: str
    note: str
    unit: Literal["percent", "people"]
    decimals: int
    step: int
    polarity: int
    period: str
    value: float
    previous_period: str | None
    previous: float | None
    revised_from: float | None
    change: float | None
    relative_change: float | None
    year_ago: float | None
    size: Literal["large", "moderate", "ordinary", "unranked"]
    size_percentile: float | None
    robust_z: float | None
    compared_with: int
    value_percentile: float | None
    run: int
    history: list[tuple[str, float]]
    captured_late: bool


class BriefingFactOut(_Out):
    id: str
    domain: str
    status: Literal["observed", "revised", "decision", "forecast", "comparison"]
    headline: str
    text: str
    direction: Literal["up", "down"] | None
    notable: bool
    source_name: str
    source_title: str
    published_on: str  # civil date in New Zealand
    path: str | None
    reference: str
    signal: BriefingSignalOut | None


class BriefingReferenceOut(_Out):
    title: str
    url: str


class BriefingStatementOut(_Out):
    text: str
    level: Literal["fact", "analysis", "mechanism", "implication", "speculative"]
    fact_ids: list[str]
    references: list[BriefingReferenceOut]


class BriefingSectionOut(_Out):
    key: str
    title: str
    statements: list[BriefingStatementOut]


class BriefingLeadOut(_Out):
    headline: str
    text: str
    why: str
    fact_id: str


class BriefingChangeOut(_Out):
    kind: Literal["new", "revised"]
    fact_id: str
    text: str


class BriefingReadingOut(_Out):
    text: str
    fact_ids: list[str]


class BriefingReadingsOut(_Out):
    state: ReadingState
    items: list[BriefingReadingOut]
    model: str | None = None
    verifier_model: str | None = None
    created_at: str | None = None
    seconds: float | None = None
    refused: dict[str, int] = {}


class EconomicBriefingOut(_Out):
    id: int
    as_of: str
    title: str
    snapshot_id: str
    template_version: str
    leads: list[BriefingLeadOut]
    changed_since: str | None
    changes: list[BriefingChangeOut]
    unchanged: int
    sections: list[BriefingSectionOut]
    banking: list[BriefingSectionOut]
    banking_notice: str
    facts: list[BriefingFactOut]
    gaps: list[str]
    left_out: int  # sentences and figures an automatic check kept out
    readings: BriefingReadingsOut


class BriefingUpcomingOut(_Out):
    title: str
    published_at: str
    state: Literal["scheduled", "moved"]
    followed: bool


class BriefingStatusOut(_Out):
    building: bool
    checked_at: str | None
    outcome: Literal["stored", "unchanged", "failed"] | None
    confirmed_at: str | None


class BriefingPageOut(_Out):
    briefing: EconomicBriefingOut | None
    status: BriefingStatusOut
    newer_hidden: bool  # a later briefing is stored that may no longer be shown, so this one is not the last word
    upcoming: list[BriefingUpcomingOut]
    missing: list[str]  # published by Stats NZ and not held yet
    due: list[str]  # its time has passed and the stored calendar has not seen it published


class BriefingEntryOut(_Out):
    id: int
    as_of: str
    title: str | None


class BriefingHistoryOut(_Out):
    items: list[BriefingEntryOut]


class BriefingDevelopmentsOut(_Out):
    start: str
    end: str
    held_from: str | None  # the first release held: nothing earlier can be listed
    items: list[BriefingFactOut]


def fact_out(f: BriefFact, published_on: str) -> BriefingFactOut:
    signal: Any = f.signal if "indicator" in f.signal else None
    return BriefingFactOut(
        id=f.id, domain=f.domain, status=f.status, headline=f.headline, text=f.text, direction=f.direction, notable=f.notable,
        source_name=f.source.name, source_title=f.source.title, published_on=published_on, path=f.source.path,
        reference=f.source.reference, signal=BriefingSignalOut.model_validate(signal) if signal else None,
    )  # fmt: skip


def statement_out(s: Statement) -> BriefingStatementOut:
    return BriefingStatementOut(text=s.text, level=s.level, fact_ids=list(s.fact_ids),
                                references=[BriefingReferenceOut(title=r.title, url=r.url) for r in s.references])  # fmt: skip


def check_shown(b: Stored) -> None:
    """Raises an error when no page can be made from what is stored."""
    briefing_out(b, BriefingReadingsOut(state="not_run", items=[])).model_dump_json()
    permitted(
        b.snapshot.facts, {}
    )  # the page asks it too, to say whether a model has anything to read


def briefing_out(b: Stored, readings: BriefingReadingsOut) -> EconomicBriefingOut:
    c, days = b.content, {f.id: published_day(f).isoformat() for f in b.snapshot.facts}
    return EconomicBriefingOut(
        id=b.id, as_of=to_akl_iso(b.as_of), title=c.title, snapshot_id=b.snapshot.sha256, template_version=b.template_version,
        leads=[BriefingLeadOut(headline=x.headline, text=x.text, why=x.why, fact_id=x.fact_id) for x in c.leads],
        changed_since=to_akl_iso(c.changes.since) if c.changes.since else None,
        changes=[BriefingChangeOut(kind=x.kind, fact_id=x.fact_id, text=x.text) for x in c.changes.items],
        unchanged=c.changes.unchanged,
        sections=[BriefingSectionOut(key=s.key, title=s.title, statements=[statement_out(x) for x in s.statements]) for s in c.sections],
        banking=[BriefingSectionOut(key=t.key, title=t.title, statements=[statement_out(x) for x in t.statements]) for t in c.banking],
        banking_notice=NOTICE, facts=[fact_out(f, days[f.id]) for f in b.snapshot.facts], gaps=[g.text for g in b.snapshot.gaps],
        left_out=b.unreconciled + sum(c.rejected.values()), readings=readings,
    )  # fmt: skip
