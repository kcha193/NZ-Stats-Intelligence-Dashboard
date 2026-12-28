"""What the economy could mean for retail banking (Phase 5A), in four labelled kinds of statement.

`fact`: a calculated fact, word for word. `mechanism`: how one thing tends to affect another, with a published source.
`implication`: conditional, true only if its condition holds. `speculative`: a possibility nothing held here can test.
Only facts carry figures. Nothing here knows, or claims to know, any bank's prices, customers, results or plans.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from nzstats.research.briefing.facts import BriefFact

Level = Literal["fact", "analysis", "mechanism", "implication", "speculative"]
NOTICE = (
    "Economic context only. It uses no bank's internal information, claims nothing about any bank's prices, customers or results, and"
    " recommends no action."
)  # fmt: skip


@dataclass(frozen=True)
class Reference:
    title: str
    url: str


@dataclass(frozen=True)
class Statement:
    text: str
    level: Level
    fact_ids: tuple[str, ...]
    references: tuple[Reference, ...] = ()


@dataclass(frozen=True)
class BankingTopic:
    key: str
    title: str
    statements: tuple[Statement, ...]


TRANSMISSION = Reference("Reserve Bank of Australia, The Transmission of Monetary Policy",
                         "https://www.rba.gov.au/education/resources/explainers/the-transmission-of-monetary-policy.html")  # fmt: skip
ARREARS = Reference("Reserve Bank of Australia, The Determinants of Mortgage Defaults in Australia (2020)",
                    "https://www.rba.gov.au/publications/rdp/2020/2020-03/full.html")  # fmt: skip
MIGRATION = Reference("New Zealand Treasury, Migration and Macroeconomic Performance in New Zealand (2014)",
                      "https://www.treasury.govt.nz/publications/wp/migration-and-macroeconomic-performance-new-zealand-theory-and-evidence-wp-14-10")  # fmt: skip
LOCAL_PRICES = Reference("Motu, Housing markets and migration (2019)", "https://motu-www.motu.org.nz/wpapers/19_14.pdf")  # fmt: skip


def _facts(facts: Mapping[str, BriefFact], *ids: str) -> list[Statement]:
    return [Statement(facts[i].text, "fact", (i,)) for i in ids if i in facts]


def _way(facts: Mapping[str, BriefFact], key: str) -> str | None:
    return facts[key].direction if key in facts else None


def _rate_way(facts: Mapping[str, BriefFact]) -> str | None:
    """Which way the cash rate has gone over a year, unless it last moved the other way: then neither "the rise" nor "the fall"
    describes it. Decisions that left the rate alone are passed over, as they contradict nothing."""
    year = _way(facts, "ocr_year")
    rates = [float(r) for _, r in facts["ocr_decision"].signal.get("decisions", ())] if "ocr_decision" in facts else []  # fmt: skip
    moves = [now - then for then, now in pairwise(rates) if now != then]
    last = ("up" if moves[-1] > 0 else "down") if moves else None
    return year if last in (None, year) else None


def _lending(facts: Mapping[str, BriefFact]) -> list[Statement]:
    out = _facts(facts, "ocr_decision", "ocr_year", "net_migration", "cpi_new_housing")
    rate = _rate_way(facts)
    cited = tuple(i for i in ("ocr_decision", "ocr_year") if i in facts)
    if cited:
        out.append(Statement("A change in the cash rate tends to reach mortgage and deposit rates. A loan on a fixed rate does not change until"
                             " its term ends.", "mechanism", cited, (TRANSMISSION,)))  # fmt: skip
    if rate == "up":
        out.append(Statement("If the rise reaches fixed mortgage rates, a household refixing a loan it fixed a year ago could pay more, and a new"
                             " borrower could qualify for less. A loan fixed when rates were higher could still refix lower.", "implication", cited))  # fmt: skip
    elif rate == "down":
        out.append(Statement("If the fall reaches fixed mortgage rates, a household refixing a loan could pay less, and a new borrower could"
                             " qualify for more.", "implication", cited))  # fmt: skip
    if "net_migration" in facts:
        gain = float(facts["net_migration"].signal["value"]) > 0
        out.append(Statement("A net gain of people adds to the demand for housing, and a net loss takes away from it. New Zealand studies link"
                             " migration more clearly to house prices than to rents, and disagree about how much.", "mechanism", ("net_migration",), (MIGRATION, LOCAL_PRICES)))  # fmt: skip
        if gain and _way(facts, "net_migration") == "up" and rate == "up":
            out.append(Statement("Stronger migration could support mortgage demand while higher borrowing costs restrain it. Which effect is larger"
                                 " cannot be judged from the figures held.", "speculative", ("net_migration", *cited)))  # fmt: skip
        elif _way(facts, "net_migration") == "down":
            out.append(Statement("Weaker migration could soften housing demand. No figure held here can test that.", "speculative", ("net_migration",)))  # fmt: skip
    return out


def _deposits(facts: Mapping[str, BriefFact]) -> list[Statement]:
    out = _facts(facts, "ocr_decision", "cpi_annual", "cards_three_months")
    rate = _rate_way(facts)
    cited = tuple(i for i in ("ocr_decision", "ocr_year") if i in facts)
    if cited:
        out.append(Statement("Deposit rates tend to follow the cash rate, and with them the interest households earn on savings.", "mechanism", cited, (TRANSMISSION,)))  # fmt: skip
    if rate == "up":
        out.append(Statement("If deposit rates follow the cash rate up, term deposits could become more attractive than money on call, and"
                             " competition for them could grow.", "implication", cited))  # fmt: skip
    elif rate == "down":
        out.append(Statement("If deposit rates follow the cash rate down, some savers could leave term deposits as they mature, and keeping that"
                             " funding could cost banks more margin.", "implication", cited))  # fmt: skip
    if {"wages", "cpi_annual"} <= facts.keys() and _slower_than_prices(facts):
        out.append(Statement("Households whose pay rises more slowly than prices could save less or draw on savings. If many do, household deposits"
                             " could grow more slowly and add to funding pressure.", "speculative", ("wages", "cpi_annual")))  # fmt: skip
    return out


def _slower_than_prices(facts: Mapping[str, BriefFact]) -> bool:
    wages, prices = facts["wages"].signal, facts["cpi_annual"].signal
    return wages["period"] == prices["period"] and 0 <= float(wages["value"]) < float(
        prices["value"]
    )


def _credit(facts: Mapping[str, BriefFact]) -> list[Statement]:
    out = _facts(facts, "unemployment", "underutilisation", "wages", "cpi_annual")
    if "unemployment" not in facts:
        return out
    out.append(Statement("Losing the ability to pay is the usual way into mortgage arrears, and arrears are more likely where unemployment is"
                         " higher. The evidence cited is Australian.", "mechanism", ("unemployment",), (ARREARS,)))  # fmt: skip
    way = _way(facts, "unemployment")
    if way == "up":
        out.append(Statement("If unemployment keeps rising, more borrowers could miss repayments, and credit losses could follow with a delay.",
                             "implication", ("unemployment",)))  # fmt: skip
    elif way == "down":
        out.append(Statement("If unemployment keeps falling, pressure on borrowers could ease.", "implication", ("unemployment",)))  # fmt: skip
    if {"wages", "cpi_annual"} <= facts.keys() and _slower_than_prices(facts):
        out.append(Statement("With prices rising faster than wage rates, budgets could tighten even for households in work. Pay also changes with"
                             " hours, promotions and job moves, which wage rates leave out.", "speculative", ("wages", "cpi_annual")))  # fmt: skip
    return out


def retail_topics(facts: Mapping[str, BriefFact]) -> tuple[BankingTopic, ...]:
    """The topics that have at least one fact behind them."""
    topics = (("home_lending", "Home lending", _lending(facts)), ("term_deposits", "Term deposits", _deposits(facts)),
              ("credit", "Credit environment", _credit(facts)))  # fmt: skip
    return tuple(BankingTopic(k, t, tuple(s)) for k, t, s in topics if any(x.level == "fact" for x in s))  # fmt: skip
