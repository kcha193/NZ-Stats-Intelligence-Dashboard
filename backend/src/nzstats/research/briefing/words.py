"""Small fixed wording shared by the briefing's facts and sections."""

from __future__ import annotations

from decimal import Decimal

from nzstats.research.intelligence.facts import _MONTHS


def month_words(period: str) -> str:
    return f"{_MONTHS[int(period[5:]) - 1]} {period[:4]}"


def join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def first_up(text: str) -> str:
    return text[0].upper() + text[1:]


def people(value: Decimal) -> str:
    return f"{abs(int(value)):,}"
