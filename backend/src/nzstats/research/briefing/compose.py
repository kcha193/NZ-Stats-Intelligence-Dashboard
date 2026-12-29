"""The briefing in fixed sentences (Phase 5A). Pure: a snapshot, and the one before it, in; checked content out.

What leads is decided by a published rule, in this order: a notable headline indicator released in the last 200 days; a
headline indicator released in the last 100; a notable supporting figure or forecast change, only to reach three. One entry for each domain, five at most.
Inside a class the more unusual movement comes first, then the more recent. There is no composite score.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Any, Literal

from nzstats.clock import AKL, from_utc_iso
from nzstats.research.briefing.banking import (
    BankingTopic,
    Reference,
    Statement,
    _slower_than_prices,
    retail_topics,
)
from nzstats.research.briefing.check import check_text
from nzstats.research.briefing.facts import TARGET_HIGH, TARGET_LOW, BriefFact, published_day
from nzstats.research.briefing.snapshot import Snapshot
from nzstats.research.briefing.words import first_up, join
from nzstats.research.intelligence.facts import quarter_words
from nzstats.research.intelligence.panel import quarter_index

TEMPLATE_VERSION = "briefing-3"
MAX_LEADS, MIN_LEADS = 5, 3
_RECENT = timedelta(days=100)  # one quarterly release cycle, with slack
_NOTABLE_FOR = timedelta(days=200)  # two: after that even a large movement is history
_DERIVED = frozenset(
    {"ocr_year"}
)  # it moves with the calendar, so it is never news and never a revision
WHY = {
    "growth": "GDP is the broadest measure of what the economy produces, and of the income it creates.",
    "inflation": "Inflation decides what incomes can buy, and it is what the Reserve Bank is asked to control.",
    "labour": "Jobs are most households' main income, so they shape spending and the ability to repay debt.",
    "consumption": "Household spending is the largest part of demand, and card data show it within weeks.",
    "population": "Migration changes the number of workers, customers and people who need housing.",
    "policy": "The cash rate feeds into mortgage, business and deposit rates.",
    "forecasts": "A changed forecast shows how an institution's view of the economy has moved.",
}
_TITLES = (("growth", "Economic growth"), ("inflation", "Inflation"), ("labour", "Labour market"),
           ("consumption", "Household spending"), ("population", "Population and housing"),
           ("policy", "Monetary policy"), ("nowcasts", "Nowcasts"), ("forecasts", "Forecast developments"))  # fmt: skip


@dataclass(frozen=True)
class Lead:
    headline: str
    text: str
    why: str
    fact_id: str


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    statements: tuple[Statement, ...]


@dataclass(frozen=True)
class ChangeItem:
    kind: Literal["new", "revised"]
    fact_id: str
    text: str


@dataclass(frozen=True)
class Changes:
    since: str | None  # when the briefing before was made; None for the first one
    items: tuple[ChangeItem, ...]
    unchanged: int


@dataclass(frozen=True)
class Content:
    title: str
    leads: tuple[Lead, ...]
    changes: Changes
    sections: tuple[Section, ...]
    banking: tuple[BankingTopic, ...]
    rejected: Mapping[str, int]  # fixed code -> sentences left out by the automatic check


def choose_leads(facts: Iterable[BriefFact], as_of: str) -> list[BriefFact]:
    today = from_utc_iso(as_of).astimezone(AKL).date()

    def order(f: BriefFact) -> tuple:
        return -f.rank, -published_day(f).toordinal(), f.id

    held = [f for f in facts if today - published_day(f) <= _NOTABLE_FOR]
    first = sorted((f for f in held if f.relevance == 1 and f.notable), key=order)
    second = sorted((f for f in held if f.relevance == 1 and not f.notable and today - published_day(f) <= _RECENT), key=order)  # fmt: skip
    third = sorted((f for f in held if f.relevance == 2 and f.notable), key=order)
    out: list[BriefFact] = []
    for group, limit in ((first, MAX_LEADS), (second, MAX_LEADS), (third, MIN_LEADS)):
        for f in group:
            if len(out) < limit and f.domain not in {o.domain for o in out}:
                out.append(f)
    return out


def _periods(*facts: BriefFact) -> set[str]:
    return {f.signal["period"] for f in facts}


def _agreement(facts: Mapping[str, BriefFact]) -> Statement | None:
    names = {"gdp_quarterly": "GDP", "gdp_expenditure": "the expenditure measure of GDP", "gdp_per_person": "GDP per person",
             "cards_three_months": "core retail card spending"}  # fmt: skip
    held = {k: float(facts[k].signal["value"]) for k in names if k in facts}
    up, down, flat = ([names[k] for k, v in held.items() if test(v)] for test in (lambda v: v > 0, lambda v: v < 0, lambda v: v == 0))  # fmt: skip
    if len(held) < 2 or not (up or down):
        return None
    if len(up) == len(held) or len(down) == len(held):
        verb = "rose" if up else "fell"
        text = f"The growth indicators agree: {join(up or down)} all {verb}." if len(held) > 2 else f"{first_up(join(up or down))} both {verb}."  # fmt: skip
    else:
        parts = [
            f"{join(names)} {verb}"
            for names, verb in ((up, "rose"), (down, "fell"), (flat, "did not change"))
            if names
        ]
        text = f"The growth indicators do not tell one story: {parts[0]}, while {join(parts[1:])}."
    if len(_periods(*(facts[k] for k in held))) > 1:
        text += " They cover different periods."
    return Statement(text, "analysis", tuple(held))


def _pace(f: BriefFact | None) -> Statement | None:
    """Said only when clearly more than half of the earlier quarters were weaker, or stronger. Equal ones are neither."""
    held = f.signal.get("standing") if f else None
    if f is None or held is None or max(held["below"], held["above"]) <= 60:
        return None
    among = (
        "most quarters of the past twenty years"
        if held["whole_window"]
        else "most of the earlier quarters held"
    )
    return Statement(f"Growth in the {quarter_words(f.signal['period'])} was {'stronger' if held['below'] > 60 else 'weaker'} than in {among}.", "analysis", (f.id,))  # fmt: skip


def _target(f: BriefFact | None) -> Statement | None:
    if f is None:
        return None
    value = float(f.signal["value"])
    where = "above" if value > TARGET_HIGH else "below" if value < TARGET_LOW else "inside"
    return Statement(f"Annual CPI inflation in the {quarter_words(f.signal['period'])} was {where} the Reserve Bank's target range of one to three percent.", "analysis", (f.id,))  # fmt: skip


def _breadth(facts: Mapping[str, BriefFact]) -> Statement | None:
    if not {"cpi_tradables", "cpi_non_tradables"} <= facts.keys() or len(_periods(facts["cpi_tradables"], facts["cpi_non_tradables"])) > 1:  # fmt: skip
        return None
    t, n = (
        float(facts["cpi_tradables"].signal["value"]),
        float(facts["cpi_non_tradables"].signal["value"]),
    )
    if t == n:
        return None
    faster, slower = ("face foreign competition", "do not") if t > n else ("do not face foreign competition", "do")  # fmt: skip
    return Statement(f"Prices of goods and services that {faster} are rising faster than prices of those that {slower}.",
                     "analysis", ("cpi_tradables", "cpi_non_tradables")) if min(t, n) > 0 else None  # fmt: skip


def _jobs_story(facts: Mapping[str, BriefFact]) -> Statement | None:
    ids = ("unemployment", "employment")
    if not set(ids) <= facts.keys() or len(_periods(*(facts[i] for i in ids))) > 1:
        return None
    rate, jobs = facts["unemployment"].direction, float(facts["employment"].signal["value"])
    if rate == "up" and jobs < 0:
        return Statement("Unemployment rose while employment fell, so the labour market weakened on both counts.", "analysis", ids)  # fmt: skip
    if rate == "down" and jobs > 0:
        return Statement("Unemployment fell while employment rose, so the labour market strengthened on both counts.", "analysis", ids)  # fmt: skip
    if rate and jobs:
        return Statement("Unemployment and employment give a mixed picture this quarter.", "analysis", ids)  # fmt: skip
    if not jobs and facts["unemployment"].signal["change"] is not None and not rate:
        return Statement("The unemployment rate and the number of people employed were both unchanged.", "analysis", ids)  # fmt: skip
    return None  # one moved and the other did not: each says so in its own sentence


def _real_pay(facts: Mapping[str, BriefFact]) -> Statement | None:
    if not {"wages", "cpi_annual"} <= facts.keys() or facts["wages"].signal["period"] != facts["cpi_annual"].signal["period"]:  # fmt: skip
        return None
    if min(float(facts[k].signal["value"]) for k in ("wages", "cpi_annual")) <= 0:
        return None  # one of them did not rise
    slower = _slower_than_prices(facts)
    if not slower and facts["wages"].signal["value"] == facts["cpi_annual"].signal["value"]:
        return None
    return Statement(f"Wage rates rose more {'slowly' if slower else 'quickly'} than consumer prices over the same year.", "analysis", ("wages", "cpi_annual"))  # fmt: skip


def _tension(facts: Mapping[str, BriefFact]) -> Statement | None:
    if not {"unemployment", "cpi_annual", "ocr_decision"} <= facts.keys():
        return None
    held = _periods(facts["unemployment"], facts["cpi_annual"])
    if quarter_index(max(held)) - quarter_index(min(held)) > 1:
        return (
            None  # the two are published weeks apart, so one can be a quarter newer, but not more
        )
    high = float(facts["cpi_annual"].signal["value"]) > TARGET_HIGH
    low = float(facts["cpi_annual"].signal["value"]) < TARGET_LOW
    worse = facts["unemployment"].direction == "up"
    if high and worse:
        return Statement("Inflation above the target range argues for higher rates and rising unemployment argues for lower ones, so the two pull"
                         " in opposite directions.", "analysis", ("cpi_annual", "unemployment"))  # fmt: skip
    if low and worse:
        return Statement("Inflation below the target range and rising unemployment both argue for lower rates.", "analysis", ("cpi_annual", "unemployment"))  # fmt: skip
    return None


def _sections(facts: Mapping[str, BriefFact]) -> list[Section]:
    def said(*ids: str) -> list[Statement]:
        return [Statement(facts[i].text, "fact", (i,)) for i in ids if i in facts]

    def matching(test: Callable[[BriefFact], bool]) -> list[Statement]:
        return said(*(f.id for f in facts.values() if test(f)))

    def about(subject: str) -> list[Statement]:
        return matching(lambda f: f.id.startswith("surprise.") and f.subject == subject)

    components = matching(lambda f: f.domain == "inflation" and f.relevance == 3 and f.notable and f.id not in ("cpi_rents", "cpi_new_housing"))  # fmt: skip
    policy = [*said("ocr_decision", "ocr_year"), _tension(facts), *matching(lambda f: f.id.startswith("projection.ocr"))]  # fmt: skip
    if any(f.id.startswith("projection.ocr") for f in facts.values()):
        ids = tuple(i for i in facts if i.startswith("projection.ocr"))
        policy.append(Statement("A projection is what an institution expects if its assumptions hold. It is not a commitment to any decision.", "analysis", ids))  # fmt: skip
    forecasts = [
        *matching(lambda f: f.id.startswith("revision.")), *matching(lambda f: f.id.startswith("surprise.")),
        *matching(lambda f: f.id.startswith("disagreement.")),
        *matching(lambda f: f.id.startswith("projection.") and f.subject != "ocr"),
    ]  # fmt: skip
    body: dict[str, list[Statement | None]] = {
        "growth": [*said("gdp_quarterly"), _pace(facts.get("gdp_quarterly")), *said("gdp_per_person", "gdp_annual_average"), _agreement(facts)],
        "inflation": [*said("cpi_annual"), _target(facts.get("cpi_annual")), *about("cpi_inflation"), *said("cpi_top_group", "cpi_non_tradables", "cpi_tradables"),
                      _breadth(facts), *said("cpi_median"), *components, *said("prices_month", "prices_largest")],
        "labour": [*said("unemployment", "employment"), _jobs_story(facts), *about("unemployment"), *said("participation", "underutilisation", "wages"), _real_pay(facts)],
        "consumption": said("cards_three_months", "cards_monthly"),  # type: ignore[dict-item]
        "population": said("net_migration", "cpi_rents", "cpi_new_housing"),  # type: ignore[dict-item]
        "policy": policy, "nowcasts": matching(lambda f: f.domain == "nowcasts"), "forecasts": forecasts,  # type: ignore[dict-item]
    }  # fmt: skip
    return [Section(k, t, kept) for k, t in _TITLES if (kept := tuple(s for s in body[k] if s is not None))]  # fmt: skip


def _changes(now: Snapshot, before: Snapshot | None) -> Changes:
    if before is None:
        return Changes(None, (), 0)
    old, items = before.by_id, []
    compared = [f for f in now.facts if f.id not in _DERIVED]
    for f in compared:
        was = old.get(f.id)
        # Figures are compared, not sentences: new wording is no news.
        if was is not None and (was.figures, was.dates, was.direction) == (f.figures, f.dates, f.direction):  # fmt: skip
            continue
        # The same period with another figure is a revision; anything else is a newer publication.
        same = (
            was is not None
            and f.dates[:1] == was.dates[:1]
            and f.source.published_at == was.source.published_at
        )
        hidden = same and was is not None and was.headline == f.headline
        items.append(
            ChangeItem("revised" if same else "new", f.id, f.text if hidden else f.headline)
        )
    return Changes(before.as_of, tuple(items), len(compared) - len(items))


def compose(now: Snapshot, before: Snapshot | None) -> Content:
    """Every sentence that passes `check_text`. One that fails is left out and counted, never repaired."""
    facts, rejected = now.by_id, Counter()

    def passes(text: str, ids: Iterable[str]) -> bool:
        codes = check_text(text, [facts[i] for i in ids if i in facts])
        rejected.update(codes)
        return not codes

    leads = tuple(
        Lead(f.headline, f.text, WHY[f.domain], f.id) for f in choose_leads(now.facts, now.as_of)
        if passes(f"{f.headline} {f.text}", (f.id,))
    )  # fmt: skip
    sections = []
    for s in _sections(facts):
        kept = tuple(x for x in s.statements if passes(x.text, x.fact_ids))
        if kept:
            sections.append(Section(s.key, s.title, kept))
    banking = tuple(BankingTopic(t.key, t.title, tuple(x for x in t.statements if passes(x.text, x.fact_ids))) for t in retail_topics(facts))  # fmt: skip
    title = "; ".join(x.headline for x in leads[:2]) or (
        "No recent figure stands out" if now.facts else "No official figures are held yet"
    )
    return Content(title, leads, _changes(now, before), tuple(sections), banking, dict(rejected))


def to_json(c: Content) -> str:
    return json.dumps(asdict(c), sort_keys=True)


def _statement(d: dict[str, Any]) -> Statement:
    return Statement(d["text"], d["level"], tuple(d["fact_ids"]), tuple(Reference(**r) for r in d["references"]))  # fmt: skip


def from_json(text: str) -> Content:
    d = json.loads(text)
    return Content(
        d["title"], tuple(Lead(**x) for x in d["leads"]),
        Changes(d["changes"]["since"], tuple(ChangeItem(**x) for x in d["changes"]["items"]), d["changes"]["unchanged"]),
        tuple(Section(s["key"], s["title"], tuple(map(_statement, s["statements"]))) for s in d["sections"]),
        tuple(BankingTopic(t["key"], t["title"], tuple(map(_statement, t["statements"]))) for t in d["banking"]), d["rejected"],
    )  # fmt: skip
