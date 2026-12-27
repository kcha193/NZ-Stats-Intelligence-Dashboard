"""The sentences an AI reading may be: every word of it has to belong to a form this module can read (Phase 5A).

A list of allowed words was not enough. "Unemployment may be pulling household spending lower" uses only allowed words and claims a
cause, and no list of forbidden ones ends. So a reading is made only of units, "falling employment" or "employment may be falling",
joined by a closed list of words, with at most one step from what is observed to what it may suggest. Each topic names the exact facts
that can support it, every direction is compared with those facts, and a conclusion must rest on a fact named before it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from nzstats.research.briefing.facts import BriefFact
from nzstats.signals.indicators import BY_KEY

_UP = "higher|rising|increasing|stronger|firmer|growing|faster|tighter"
_DOWN = "lower|falling|declining|easing|weaker|softer|slower|slowing"
_FLAT = "steady|stable|unchanged"
_WAYS = {
    1: f"{_UP}|strengthening|firming|tightening|rise|increase|rose|rises|increased|strengthened",
    -1: f"{_DOWN}|slowing down|contracting|contracts|weakening|softening|fall|decline|fell|falls|declined|eased|eases|weakened|slowed|contracted",
    0: _FLAT,
}  # fmt: skip
_STATE = "|".join(("slowing down", _UP, _DOWN, _FLAT, "strengthening|firming|tightening|contracting|weakening|softening"))  # fmt: skip
_MOVED = "rose|rises|increased|strengthened|fell|falls|declined|eased|eases|weakened|slowed|contracted|contracts"  # fmt: skip


@dataclass(frozen=True)
class _Topic:
    words: str
    ids: dict[
        str, int
    ]  # the facts that can support it, and which way each moves when the topic gets stronger
    good: int = 0  # whether a rise is a stronger economy (1), a weaker one (-1) or neither: for "a mixed picture"


_WORK = {
    "unemployment": -1,
    "underutilisation": -1,
    "employment": 1,
    "wages": 1,
    "participation": 1,
}
_CARDS = {"cards_three_months": 1, "cards_monthly": 1}
_GDP = {"gdp_quarterly": 1}
_PRICES = {"cpi_annual": 1, "cpi_non_tradables": 1, "cpi_tradables": 1}
_TOPICS = (
    _Topic("(?:the )?unemployment rate|unemployment|joblessness", {"unemployment": 1}, -1),
    _Topic("(?:the )?underutilisation rate|underutilisation", {"underutilisation": 1}, -1),
    _Topic("spare capacity", {"unemployment": 1, "underutilisation": 1}, -1),
    _Topic("employment|(?:the )?number of people employed", {"employment": 1}, 1),
    _Topic("(?:labour force )?participation", {"participation": 1}),
    _Topic("wage growth|wage inflation", {"wages": 1}),
    _Topic("(?:labour|job) market", _WORK, 1),
    _Topic("(?:demand for (?:workers|labour)|labour demand)(?: in the (?:job|labour) market)?", _WORK, 1),
    _Topic("(?:annual )?(?:cpi )?inflation", {"cpi_annual": 1}),
    _Topic("(?:annual )?(?:non-tradables|domestic) inflation", {"cpi_non_tradables": 1}),
    _Topic("(?:annual )?tradables inflation", {"cpi_tradables": 1}),
    _Topic("(?:annual )?rent inflation", {"cpi_rents": 1}),
    _Topic("(?:annual )?food price inflation", {"cpi_food": 1}),
    _Topic("(?:annual )?electricity price inflation", {"cpi_electricity": 1}),
    _Topic("(?:annual )?petrol price inflation", {"cpi_petrol": 1}),
    _Topic("price pressures?", _PRICES),
    _Topic("domestic price pressures?", {"cpi_non_tradables": 1}),
    _Topic("gdp|output|economic activity|economy", _GDP, 1),
    _Topic("(?:core )?(?:retail )?(?:card )?spending", _CARDS, 1),
    _Topic("(?:household|consumer) demand", _CARDS, 1),
    _Topic("(?:net )?migration", {"net_migration": 1}),
    _Topic("demand for housing|housing demand", {"net_migration": 1}),
    _Topic("demand", _CARDS | _GDP, 1),  # after the longer names that begin with it
)  # fmt: skip
_HOUSING = _TOPICS[-2]
# "Weaker unemployment" can be read both ways, and only a labour market is "tight".
_UNCLEAR = re.compile("strong|firm|weak|soft|slow|fast")
_NAMED = "|".join(f"(?P<t{n}>{t.words})" for n, t in enumerate(_TOPICS))
_UNIT = re.compile(
    rf"(?:(?:(?:a|an|the) )?(?:(?P<adjective>{_UP}|{_DOWN}|{_FLAT}) |(?P<noun>rise|increase|fall|decline) in (?:the )?)(?:{_NAMED})(?![\w-]))"
)  # fmt: skip
_CLAUSE = re.compile(
    rf"(?:the )?(?:{_NAMED}) (?:(?:(?:may|might|could) be|is|are) (?P<state>{_STATE})|(?P<moved>{_MOVED}))(?![\w-])"
)  # fmt: skip
_JOIN = re.compile(
    r",? (?:and|while|but|although|even as) |,? (?:alongside|together with|with|as) "
)
_SAYS = r"(?:(?:both )?(?:may|might|could) (?:both )?(?:suggest|indicate|signal|point to)|(?:both )?(?:suggests?|indicates?|signals?|points? to))"  # fmt: skip
_LINK = re.compile(rf" {_SAYS} (?:that )?")
_WHICH = re.compile(rf",? which {_SAYS} (?:that )?")
_MIXED = re.compile(r"a mixed picture")


@dataclass(frozen=True)
class _Said:
    topic: _Topic
    sign: int
    clause: bool


def _unit(text: str, at: int) -> tuple[_Said, int] | None:
    found = [
        (m, clause) for p, clause in ((_UNIT, False), (_CLAUSE, True)) if (m := p.match(text, at))
    ]
    for m, clause in found:
        topic = next(t for n, t in enumerate(_TOPICS) if m[f"t{n}"] is not None)
        word = next(w for k, w in m.groupdict().items() if w is not None and not re.fullmatch(r"t\d+", k))  # fmt: skip
        if (
            topic.good < 0
            and _UNCLEAR.match(word)
            or word.startswith("tight")
            and "market" not in topic.words
        ):
            return None
        sign = next(s for s, words in _WAYS.items() if re.fullmatch(words, word))
        return _Said(topic, sign, clause), m.end()
    return None


def _units(text: str, at: int) -> tuple[list[_Said], int]:
    """As many joined units as there are from `at`, and where they end."""
    out: list[_Said] = []
    end = at
    while said := _unit(text, at):
        out.append(said[0])
        end = said[1]
        join = _JOIN.match(text, end)
        if join is None:
            break
        at = join.end()
    return out, end


def read(text: str) -> tuple[list[_Said], list[_Said], bool] | None:
    """What is observed, what it may suggest, and whether that is "a mixed picture". None when any part is not one of the forms."""
    text = text.strip().removesuffix(".").lower()
    seen, at = _units(text, 0)
    if not seen:
        return None
    clauses = any(s.clause for s in seen)
    if at == len(text):
        return (seen, [], False) if clauses else None
    link = (_WHICH if clauses else _LINK).match(text, at)
    if link is None:
        return None
    if _MIXED.fullmatch(text, link.end()):
        return seen, [], True
    then, end = _units(text, link.end())
    return (seen, then, False) if then and end == len(text) else None


def _fits(said: _Said, cited: Sequence[BriefFact]) -> bool:
    for f in cited:
        if f.id not in said.topic.ids:
            continue
        way = {"up": 1, "down": -1, None: 0}[f.direction] * said.topic.ids[f.id]
        # A growth rate without a direction is one that is lower but still positive, or the reverse: not a steady one.
        # Nor is a figure that has nothing before it to compare with.
        unknown = BY_KEY[f.id].move != "change" or f.signal.get("change", 0) is None
        if way != said.sign or (way == 0 and unknown):
            return False
    return True


def codes(text: str, cited: Sequence[BriefFact]) -> set[str]:
    parsed = read(text)
    if parsed is None:
        return {"unknown_form"}
    seen, then, mixed = parsed
    out, held = set(), {f.id: f for f in cited}
    if any(not s.topic.ids.keys() & held.keys() for s in (*seen, *then)):
        out.add("indicator_not_in_facts")
    if not all(_fits(s, cited) for s in (*seen, *then)):
        out.add("reading_contradicts_fact")
    named = {i for s in seen for i in s.topic.ids if i in held}
    if any(not s.topic.ids.keys() & named for s in then):
        out.add("conclusion_not_supported")
    people = held.get("net_migration")
    if people and float(people.signal.get("value", 1)) <= 0 and any(s.topic is _HOUSING for s in (*seen, *then)):  # fmt: skip
        out.add("conclusion_not_supported")  # fewer leaving is not more people to house
    if mixed and not {1, -1} <= {s.topic.good * s.sign for s in seen}:
        out.add("reading_contradicts_fact")
    return out
