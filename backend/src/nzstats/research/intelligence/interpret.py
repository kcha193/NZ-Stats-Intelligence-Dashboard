"""AI interpretation of the calculated facts, checked word by word (Phase 4AV).

The model gets sentences from `facts` and returns, for each point, the facts it used, a restatement and a reading. It
calculates nothing. The sentence shown is always the calculated one: a restatement can hold the right figures in each other's
place, so it only serves to drop a point the model misread. Every point is then checked without a model: each number, date, indicator, institution and direction
must be in the facts it cites, in the same clause as its indicator; causes, predictions, advice and superlatives are
refused; and the reading must be hedged, hold no figure, name no quarter but the one its fact is about, and not contradict
that fact. A point that fails is dropped and counted under a fixed code. Nobody is asked, and
nothing is corrected or retried into passing. The check is conservative: some true sentences are refused too.

A model runs only from `nzstats research insights`, never when a page opens, and only on a loopback address. A source whose
registry entry denies models contributes nothing: its facts are removed before the prompt is written. Stored text is
shown only while the facts it was written from are unchanged, and it is checked again each time.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from nzstats.clock import to_utc_iso
from nzstats.research.contract import ProviderError
from nzstats.research.intelligence.facts import Fact, facts_sha256
from nzstats.research.local_model import JsonModel
from nzstats.research.registry import Institution
from nzstats.store.db import transaction

PROMPT_VERSION = "insight-v2"
CHECKER_VERSION = "insight-check-5"
MAX_FACTS = 16
MAX_INSIGHTS = 5
_MAX_CHARS = 320

SYSTEM = """You help a reader understand New Zealand economic forecasts. You are given numbered facts that were already \
calculated. Write at most five insights as JSON.

Rules:
- statement: one sentence that restates one or two of the facts. Copy numbers, units, dates and names exactly. Add no number.
- interpretation: one short sentence on what the fact may mean for the outlook. Use may, might, could or suggests. No numbers.
- fact_ids: the ids of the facts you used.
- Mention only indicators, institutions and dates that are in the facts you cite.
- Higher unemployment means a weaker labour market; lower unemployment means a tighter one.
- Use British spelling.
- Never give a cause, a prediction, advice, or words such as record, sharp or significant.
- Never calculate, compare sizes yourself, or explain why something happened.
- Prefer facts about surprises, revisions and disagreement. If nothing is worth saying, return an empty list."""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["insights"],
    "properties": {"insights": {"type": "array", "maxItems": MAX_INSIGHTS, "items": {
        "type": "object", "additionalProperties": False, "required": ["fact_ids", "statement", "interpretation"],
        "properties": {"fact_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2},
                       "statement": {"type": "string"}, "interpretation": {"type": "string"}},
    }}},
}  # fmt: skip


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    fact_ids: list[str]
    statement: str
    interpretation: str


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    insights: list[Draft]


_INDICATORS = {
    "cpi_inflation": r"inflation|cpi|consumer prices?|consumers price index|price pressures?|prices",
    "gdp": r"gdp|growth|economic activity|output|(?:the|an?) (?:\w+ )?economy",
    "unemployment": r"unemployment|jobless\w*|labou?r market|employment|jobs",
    "ocr": r"ocr|cash rate|interest rates?|policy rate|monetary policy",
}
_UP = r"above|higher|up|rose|risen|rises?|rising|rais\w+|increas\w+|stronger|exceed\w*|faster|upward|upwards|lifted|gain\w*|accelerat\w+"
_DOWN = r"below|lower|lowered|lowers|lowering|down|fell|fallen|falls?|falling|cut|cuts|decreas\w+|declin\w+|weaker|slower|slowed|downward|downwards|reduc\w+|drop\w*|eased|undershot"
_NEGATION = r"not|never|no longer|without|neither|nor|\w+n['’]t"
# Words that turn a reading's direction round. Refused whole: working out their reach would be guessing.
_TURNS = rf"{_NEGATION}|cannot|no|less|least|hardly|barely|scarcely|unlikely|lack\w*|fail\w*|absence|far from|rather than|instead of"
_CAUSE = r"because|due to|caused?|causes|causing|driven|drove|drives|led to|leads? to|as a result|result(?:ed|ing) (?:in|from)|thanks to|owing to|on the back of|reflect\w*|explain\w*|attribut\w*|stem\w* from|allow\w*|enabl\w*|prompt\w*"
_FUTURE = r"will|won't|going to|certain(?:ly)?|guarantee\w*|definitely|inevitabl\w+|must|is set to|are set to"
_ADVICE = r"buy|sell|invest\w*|should|recommend\w*|traders?|markets?|bonds?|shares?|mortgage\w*|borrowers?|savers?"
_SUPERLATIVE = r"records?|highest|lowest|unprecedented|sharp\w*|significant\w*|dramatic\w*|huge|massive|biggest|worst|best|first time|historic\w*|substantial\w*"
_QUANTITY = (
    r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|twenty|hundred|double[ds]?|doubling|twice|half|"
    r"halved|tripled?|third|quarters? of a|tenths?|fifth"
)
# What a reading may be about, and the words that give it a direction. A strong labour market is LOW unemployment.
_SUBJECTS = {
    ("cpi_inflation", 1): _INDICATORS["cpi_inflation"], ("gdp", 1): _INDICATORS["gdp"], ("ocr", 1): _INDICATORS["ocr"],
    ("unemployment", 1): r"unemployment|jobless\w*", ("unemployment", -1): r"labou?r market|employment|jobs",
}  # fmt: skip
_READS_UP = r"strong\w*|firm\w*|higher|tight\w*|robust|resilient|persist\w*|stubborn\w*|sticky|elevated|faster|optimis\w*|restrictive|improv\w*|pick(?:s|ing|ed)? up|rising|increas\w+"
_READS_DOWN = r"weak\w*|soft\w*|lower|loos\w*|slack\w*|cool\w*|eas(?:e|es|ed|ing|ier)|slow\w*|subdued|moderat\w*|pessimis\w*|accommodative|deteriorat\w*|falling|declin\w+|decreas\w+"
_HEDGE = r"may|might|could|suggests?|consistent with|appears?|one reading"
_MONTH = r"January|February|March|April|May|June|July|August|September|October|November|December"
_MONTH_NUMBER = {m: i for i, m in enumerate(_MONTH.split("|"), 1)}
_DAY = re.compile(rf"\b(\d{{1,2}}) ({_MONTH}) (\d{{4}})\b")
_MONTH_YEAR = re.compile(rf"\b({_MONTH}) (\d{{4}})\b")
_MONTH_ONLY = re.compile(
    rf"\b({_MONTH.replace('|May', '')})\b"
)  # a bare "may" is almost always the verb
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_NUMBER = re.compile(r"(?<![\w.])([-−]|(?:minus|negative)\s+)?\+?(\d+(?:\.\d+)?)\s*(%|per ?cent\b|percent\b|points?\b|percentage points?\b)?", re.IGNORECASE)  # fmt: skip
_CLAUSE = re.compile(r"[;:]|(?<!\d)[.,](?!\d)|(?<=\d)[.,](?=\s|$)|\b(?:while|but|whereas|although|though)\b", re.IGNORECASE)  # fmt: skip


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"\b(?:{pattern})(?!\w)", text, re.IGNORECASE) is not None


def _named(text: str) -> set[str]:
    return {k for k, p in _INDICATORS.items() if _has(p, text)}


def _directions(text: str) -> set[str]:
    return {way for way, p in (("up", _UP), ("down", _DOWN)) if _has(p, text)}


def _dates(text: str, facts: Sequence[Fact]) -> tuple[bool, str]:
    """(every date is in the facts, the text without its dates)"""
    known = {d for f in facts for d in f.dates}
    months = {d[:7] for d in known}
    ok = True
    for m in _DAY.finditer(text):
        ok = ok and f"{m[3]}-{_MONTH_NUMBER[m[2]]:02d}-{int(m[1]):02d}" in known
    text = _DAY.sub(" ", text)
    for m in _MONTH_YEAR.finditer(text):
        ok = ok and f"{m[2]}-{_MONTH_NUMBER[m[1]]:02d}" in months
    text = _MONTH_YEAR.sub(" ", text)
    for m in _MONTH_ONLY.finditer(text):
        ok = ok and any(int(d[5:7]) == _MONTH_NUMBER[m[1]] for d in months)
    for m in _YEAR.finditer(text):
        ok = ok and any(d.startswith(m[0]) for d in months)
    return ok, _YEAR.sub(" ", text)


def _numbers(text: str, facts: Sequence[Fact]) -> set[str]:
    codes = set()
    for m in _NUMBER.finditer(text):
        value = -float(m[2]) if m[1] else float(m[2])
        same = {fig.unit for f in facts for fig in f.figures if float(fig.value) == value}
        stated = (m[3] or "").lower()
        if not same:
            codes.add("number_not_in_facts")
        elif stated and ("points" if "point" in stated else "percent") not in same:
            codes.add("unit_mismatch")
    if _has(_QUANTITY, text):
        codes.add("number_not_in_facts")
    return codes


def _reading_agrees(text: str, cited: Sequence[Fact]) -> bool:
    """Every directional word in a reading fits the fact about the indicator it stands closest to."""
    named = [(m.start(), m.end(), key) for key, p in _SUBJECTS.items()
             for m in re.finditer(rf"\b(?:{p})(?!\w)", text, re.IGNORECASE)]  # fmt: skip
    if not named:
        return True
    for sign, pattern in ((1, _READS_UP), (-1, _READS_DOWN)):
        for m in re.finditer(rf"\b(?:{pattern})(?!\w)", text, re.IGNORECASE):
            if re.match(r"(?:increas|decreas|declin)\w+", m[0], re.IGNORECASE) and re.search(r"\b(?:this|these|the)\s+$", text[: m.start()], re.IGNORECASE):  # fmt: skip
                continue  # "this increase" names the move itself
            start, end = m.span()
            _, _, (indicator, polarity) = min(named, key=lambda n: max(n[0] - end, start - n[1]))
            wanted = "up" if sign * polarity > 0 else "down"
            if {f.direction for f in cited if f.indicator == indicator} - {wanted}:
                return False
    return True


def check(draft: Draft, facts: Sequence[Fact], names: Sequence[str]) -> tuple[str, ...]:
    """Fixed codes for everything the facts do not support; empty when the point may be shown.

    `names`: every institution the text could mention, so one that is not in the cited facts is noticed."""
    by_id = {f.id: f for f in facts}
    if not draft.fact_ids:
        return ("no_fact",)
    if any(i not in by_id for i in draft.fact_ids):
        return ("unknown_fact",)  # nothing to hold the rest against
    cited = [by_id[i] for i in draft.fact_ids]
    said = _part(draft.statement, cited, names, reading=False)
    return tuple(sorted(said | _part(draft.interpretation, cited, names, reading=True)))


def _part(text: str, cited: Sequence[Fact], names: Sequence[str], *, reading: bool) -> set[str]:
    """What is wrong with the restatement, or with the reading."""
    if not text.strip():
        return {"empty"}
    codes: set[str] = set()
    if len(text) > _MAX_CHARS:
        codes.add("too_long")
    if re.search(r"[<>{}\[\]`|\\]|https?:|www\.", text) or not text.isprintable():
        codes.add("not_plain_text")
    for pattern, code in ((_CAUSE, "unsupported_cause"), (_FUTURE, "unsupported_prediction"), (_ADVICE, "advice"),
                          (_SUPERLATIVE, "unsupported_superlative")):  # fmt: skip
        if _has(pattern, re.sub(r"\blabou?r market\b", " ", text, flags=re.IGNORECASE)):
            codes.add(code)
    for name in names:
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) and not any(
            name.lower() in f.text.lower() for f in cited
        ):
            codes.add("institution_not_in_facts")
    if not _named(text) <= {f.indicator for f in cited}:
        codes.add("indicator_not_in_facts")
    # A fact names other days too; a reading could put one in the place of the quarter it is about.
    ok, rest = _dates(text, [replace(f, dates=f.dates[:1]) for f in cited] if reading else cited)  # fmt: skip
    if not ok:
        codes.add("date_not_in_facts")
    codes |= _clauses(rest, cited, strict=not reading)
    if reading and _NUMBER.search(rest):
        codes.add("number_in_reading")
    if reading and not _has(_HEDGE, text):
        codes.add("unhedged_interpretation")
    if reading and not _reading_agrees(text, cited):
        codes.add("reading_contradicts_fact")
    if reading and _has(_TURNS, text):
        codes.add("negated_direction")
    return codes


def _calculated(fact_ids: Sequence[str], facts: Sequence[Fact]) -> str:
    """The sentence shown above a reading: the facts it cites, word for word."""
    by_id = {f.id: f.text for f in facts}
    return " ".join(by_id[i] for i in dict.fromkeys(fact_ids))


def _clauses(text: str, cited: Sequence[Fact], *, strict: bool) -> set[str]:
    """Numbers and, in a statement, directions, each held to the facts about the indicator its clause is about."""
    codes: set[str] = set()
    about = list(cited)
    for clause in _CLAUSE.split(text):
        named = _named(clause)
        if named:  # a clause that names no indicator goes on about the one before
            about = [f for f in cited if f.indicator in named]
        codes |= _numbers(clause, about)
        if not strict:
            continue
        said = _directions(clause)
        if not said:
            continue
        if _has(_NEGATION, clause):
            codes.add("negated_direction")
        if not said <= {f.direction for f in about}:
            codes.add("direction_contradicted")
    return codes


@dataclass(frozen=True)
class InsightRun:
    status: Literal[
        "stored", "unchanged", "no_permitted_facts", "hosted_model_refused", "model_failed"
    ]
    accepted: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    facts: int = 0
    withheld: int = 0  # facts whose source does not permit a model
    error: str | None = None


@dataclass(frozen=True)
class ShownInsight:
    statement: str
    interpretation: str
    fact_ids: tuple[str, ...]
    model: str
    created_at: str


def permitted_facts(facts: Sequence[Fact], registry: Mapping[str, Institution]) -> tuple[Fact, ...]:
    """The facts a loopback model may read. A joint fact about banks is refused: every bank would have to permit it."""

    def allows(key: str, routes: Sequence[str | None]) -> bool:
        inst = registry.get(key)
        return inst is not None and all(inst.llm_refusal(hosted=False, acquisition=r) is None for r in routes)  # fmt: skip

    def allowed(f: Fact) -> bool:
        if f.kind == "uncertainty":
            return False  # about simple rules; the local model took them for statements about forecasters
        # Outcomes are Stats NZ's, except the cash rate: whoever forecast it, the rate itself is the Reserve Bank's.
        if f.indicator == "ocr" and not allows("rbnz", (None,)):
            return False
        return f.institution is None or allows(f.institution, f.acquisitions or (None,))

    return tuple(f for f in facts if allowed(f))[:MAX_FACTS]


def _names(registry: Mapping[str, Institution]) -> tuple[str, ...]:
    return (*(i.name for i in registry.values()), *(k.upper() for k in registry), "Reserve Bank", "Treasury", "Stats NZ")  # fmt: skip


def prompt(facts: Sequence[Fact]) -> str:
    return "Facts:\n" + "\n".join(f"[{f.id}] {f.text}" for f in facts)


def generate(
    conn: sqlite3.Connection,
    model: JsonModel,
    facts: Sequence[Fact],
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    again: bool = False,
) -> InsightRun:
    """One call. Stores the points that pass and the count of each refusal; never the refused text."""
    if model.hosted:
        return InsightRun("hosted_model_refused")
    usable = permitted_facts(facts, registry)
    withheld = len(facts) - len(usable)
    if not usable:
        return InsightRun("no_permitted_facts", withheld=withheld)
    sha = facts_sha256(usable)
    if not again and _latest_run(conn, sha) is not None:
        return InsightRun("unchanged", facts=len(usable), withheld=withheld)
    try:
        raw = model.complete(SYSTEM, prompt(usable), SCHEMA)
    except ProviderError as exc:
        return InsightRun(
            "model_failed", facts=len(usable), withheld=withheld, error=exc.error_class
        )
    rejected: Counter[str] = Counter()
    kept: list[Draft] = []
    try:
        drafts = _Reply.model_validate(json.loads(raw)).insights[:MAX_INSIGHTS]
    except (ValueError, ValidationError):
        drafts = []
        rejected["malformed_output"] = 1
    names = _names(registry)
    used: set[frozenset[str]] = set()
    for d in drafts:
        codes = check(d, usable, names)
        if not codes and frozenset(d.fact_ids) in used:
            codes = ("repeated",)
        if codes:
            rejected.update(codes)
            continue
        used.add(frozenset(d.fact_ids))
        kept.append(d)
    with transaction(conn):
        run = conn.execute(
            "INSERT INTO research_insight_run(facts_sha256, model, prompt_version, checker_version, created_at, accepted,"
            " rejected) VALUES (?,?,?,?,?,?,?)",
            (sha, model.model, PROMPT_VERSION, CHECKER_VERSION, to_utc_iso(now), len(kept), json.dumps(rejected, sort_keys=True)),
        ).lastrowid  # fmt: skip
        conn.executemany(
            "INSERT INTO research_insight_source(run_id, version_id) VALUES (?,?)",
            [(run, v) for v in sorted({v for f in usable for v in f.versions})],
        )
        conn.executemany(
            "INSERT INTO research_insight(run_id, ordinal, statement, interpretation, fact_ids) VALUES (?,?,?,?,?)",
            [(run, i, _calculated(d.fact_ids, usable), d.interpretation.strip(), json.dumps(d.fact_ids)) for i, d in enumerate(kept)],
        )  # fmt: skip
    return InsightRun("stored", len(kept), dict(rejected), len(usable), withheld)


def _latest_run(conn: sqlite3.Connection, sha: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM research_insight_run WHERE facts_sha256=? AND prompt_version=? AND checker_version=?"
        " ORDER BY accepted > 0 DESC, id DESC LIMIT 1",
        (sha, PROMPT_VERSION, CHECKER_VERSION),
    ).fetchone()


def run_state(conn: sqlite3.Connection, sha: str) -> bool:
    """Whether a model has already answered about exactly these facts."""
    return _latest_run(conn, sha) is not None


def current_insights(
    conn: sqlite3.Connection, facts: Sequence[Fact], registry: Mapping[str, Institution]
) -> tuple[ShownInsight, ...]:
    """The stored points written from exactly the facts of today, checked again. Read-only."""
    usable = permitted_facts(facts, registry)
    run = _latest_run(conn, facts_sha256(usable)) if usable else None
    if run is None:
        return ()
    names, out = _names(registry), []
    for r in conn.execute("SELECT * FROM research_insight WHERE run_id=? ORDER BY ordinal", (run["id"],)):  # fmt: skip
        ids = tuple(json.loads(r["fact_ids"]))
        cited = [f for f in usable if f.id in ids]
        if len(cited) == len(set(ids)) and not _part(r["interpretation"], cited, names, reading=True):  # fmt: skip
            out.append(ShownInsight(_calculated(ids, usable), r["interpretation"], ids, run["model"], run["created_at"]))  # fmt: skip
    return tuple(out)
