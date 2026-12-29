"""Monthly prices and this project's stored forecasts in a briefing (Phase 5C). Numbers come from stored rows and plain arithmetic.

No language model is given one: monthly prices are a part of the CPI and would be read as the whole, and a forecast is not a result.
A forecast is stated as what it is: the simple rule this project relies on, or an experiment. How forecasts made in advance have done
is stated from the archive, and until one has a result the briefing says that nothing is shown yet.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from nzstats.clock import from_utc_iso
from nzstats.research.briefing.words import month_words
from nzstats.research.econometrics.data import load
from nzstats.research.econometrics.models import BENCHMARKS
from nzstats.research.inflation import design, monthly
from nzstats.research.inflation import prices as price_store
from nzstats.research.intelligence.facts import Figure, printed, quarter_words
from nzstats.research.prospective import archive
from nzstats.research.prospective.track import bounds, track

if TYPE_CHECKING:
    from nzstats.research.briefing.facts import BriefFact

LEVEL = 0.8
EXPERIMENT = "components"  # the one model for which the design states a hypothesis (H1)
NO_RESULT = "No forecast this project relied on has been tested against a result yet, so nothing shows that they work."  # fmt: skip
_PAGE = "/econometrics?view=inflation"


def _verb(value: Decimal) -> str:
    return "rose" if value > 0 else "fell"


def _whose(slug: str) -> str:
    name = design.BY_SLUG[slug].name
    return name if slug == "rents_stock" else f"Prices for {name.lower()}"


def together_words(month: str, change: str, annual: str, share: str) -> tuple[str, str]:
    """(headline, text) from printed numbers."""
    now, year = Decimal(change), Decimal(annual)
    moved = "did not change" if now == 0 else f"{_verb(now)} {abs(now)}%"
    since = "the same as" if year == 0 else f"{abs(year)}% {'higher' if year > 0 else 'lower'} than"
    return (
        f"Monthly prices {moved}",
        f"The ten price groups that Stats NZ publishes every month {moved} together in {month_words(month)} and were {since} a year earlier."
        f" They make up {share}% of the basket, so this is not the CPI.",
    )  # fmt: skip


def largest_words(slug: str, month: str, change: str) -> tuple[str, str]:
    now = Decimal(change)
    said = f"{_whose(slug)} {_verb(now)} {abs(now)}%"
    return said, f"{said} in {month_words(month)}. No other group moved the ten together by more."


def _price_facts(conn: sqlite3.Connection, as_of: datetime) -> list[BriefFact]:
    from nzstats.research.briefing.facts import (  # here: facts reads this module
        BriefFact,
        Source,
        _way,
    )

    data = price_store.load(conn, as_of)
    held = monthly.summary(data)
    # A reweighted basket or a missing group has no sum, and then nothing says how much a group matters.
    if held is None or held.together_monthly is None or held.together_annual is None:
        return []
    copies = {slug: c[-1].vintage_id for slug, c in data.copies.items()}
    source = Source("Stats NZ", "Selected price indexes", held.published_at, _PAGE,
                    "vintages " + ", ".join(str(v) for v in sorted(copies.values())))  # fmt: skip
    change, annual, share = (printed(x, 1) for x in (held.together_monthly, held.together_annual, held.share))  # fmt: skip
    headline, text = together_words(held.month, change, annual, share)
    out = [BriefFact(
        "prices_month", "prices", "monthly_prices", "observed", headline, text, tuple(Figure(x, "percent") for x in (change, annual, share)),
        tuple(f"{x.lstrip('-')}%" for x in (change, annual, share)), (held.month,), _way(Decimal(change)), 3, False, 0.0, None, source,
        signal={"kind": "prices", "copies": copies},
    )]  # fmt: skip
    moved = max((g for g in held.groups if g.points is not None), key=lambda g: abs(g.points or 0), default=None)  # fmt: skip
    if moved is not None and moved.monthly is not None and Decimal(value := printed(moved.monthly, 1)):  # fmt: skip
        headline, text = largest_words(moved.slug, held.month, value)
        out.append(BriefFact(
            "prices_largest", "prices", "monthly_prices", "observed", headline, text, (Figure(value, "percent"),), (f"{value.lstrip('-')}%",),
            (held.month,), _way(Decimal(value)), 3, False, 0.0, None, source, signal={"kind": "prices", "copies": copies, "slug": moved.slug},
        ))  # fmt: skip
    return out


def _range(r: archive.Stored) -> tuple[str, str] | None:
    """The stored 80% range, printed; None where the forecast has none."""
    q = r.quantiles.get(r.family or "", {})
    low, high = bounds(LEVEL)
    if LEVEL not in r.levels or low not in q or high not in q:
        return None
    return printed(q[low], 1), printed(q[high], 1)


def _forecast_words(r: archive.Stored) -> tuple[str, str, tuple[Figure, ...]]:
    value, quarter = printed(r.value, 1), quarter_words(r.quarter)
    figures = [Figure(value, "percent")]
    if r.shown:
        headline = f"This project's forecast of the change in consumer prices: {value}%"
        text = f"This project's own forecast puts the change in consumer prices at {value}% in the {quarter}"
        if r.annual is not None:
            annual = printed(r.annual, 1)
            figures.append(Figure(annual, "percent"))
            text += f", which would make annual inflation {annual}%"
    else:
        headline = f"What monthly prices suggest: {value}%"
        text = f"An experiment that adds up monthly prices puts the change in consumer prices at {value}% in the {quarter}"
    if (ends := _range(r)) is not None:
        figures += [Figure(x, "percent") for x in ends]
        text += f". Its 80% range is {ends[0]}% to {ends[1]}%"
    text += ". It is not an official figure." if r.shown else ". It is not this project's forecast and not an official figure."  # fmt: skip
    return headline, text, tuple(figures)


def _record_words(inside: int, ranged: int, results: int) -> str:
    """A forecast without a stated range has a result all the same."""
    if not results:
        return NO_RESULT
    start = f"Of {results} {'result' if results == 1 else 'results'} for the forecasts this project relied on, "
    if not ranged:
        return start + "none had an 80% range given in advance."
    if ranged == results:
        return start + f"{inside} fell inside the 80% range given in advance."
    return (
        start + f"{ranged} had an 80% range given in advance, and {inside} of those fell inside it."
    )


def _stored_facts(conn: sqlite3.Connection, as_of: datetime) -> list[BriefFact]:
    """The consumer price forecasts made from the figures held now, and how earlier ones did."""
    from nzstats.research.briefing.facts import BriefFact, Source

    if conn.execute("SELECT 1 FROM research_prospective_forecast LIMIT 1").fetchone() is None:
        return []
    data = load(conn, as_of)
    out = []
    state = archive.find(conn, archive.fingerprint(data, price_store.load(conn, as_of)))
    for r in archive.rows(conn, state_id=state) if state is not None else ():
        benchmark = r.model in BENCHMARKS["cpi"]
        if r.target != "cpi" or not r.counts or from_utc_iso(r.created_at) > as_of or not (r.shown and benchmark or r.model == EXPERIMENT):  # fmt: skip
            continue
        headline, text, figures = _forecast_words(r)
        out.append(BriefFact(
            f"prospective.{'rule' if r.shown else r.model}.{r.quarter}", "nowcasts", "cpi", "forecast", headline, text, figures,
            tuple(dict.fromkeys([f"{x.value}%" for x in figures] + ["80%"])), (r.quarter,), None, 3, False, 0.0, None,
            Source("This project", "Forecasts stored in advance", r.created_at, _PAGE, f"forecast {r.id}"), signal={"kind": "stored_forecast"},
        ))  # fmt: skip
    judged = [
        (j.row, j.outcome, j.inside(LEVEL))
        for record in track(conn, data).records
        for j in record.judged
        if j.row.shown
    ]
    held = [i for *_, i in judged if i is not None]
    counts = [len(judged), *([len(held)] if 0 < len(held) < len(judged) else []), *([sum(held)] if held else [])] if judged else []  # fmt: skip
    newest = max((o.published_at for _, o, _ in judged), default=None)
    first = conn.execute("SELECT MIN(created_at) FROM research_prospective_forecast").fetchone()[0]
    out.append(BriefFact(
        "prospective.record", "nowcasts", "track_record", "comparison", "How the forecasts made in advance have done", _record_words(sum(held), len(held), len(judged)),
        tuple(Figure(str(n), "count") for n in counts), (*dict.fromkeys(map(str, counts)), "80%") if counts else (), (),
        None, 3, False, 0.0, None, Source("This project", "Forecasts stored in advance", newest or first, "/econometrics?view=track", "forecast archive"),
        signal={"kind": "record", "judged": [[r.id, o.first] for r, o, _ in judged]},
    ))  # fmt: skip
    return out


def inflation_facts(conn: sqlite3.Connection, as_of: datetime) -> list[BriefFact]:
    return _price_facts(conn, as_of) + _stored_facts(conn, as_of)


# --- the automatic check ---------------------------------------------------------------------------------------------


def _levels(conn: sqlite3.Connection, vintage: int) -> dict[str, Decimal]:
    return {r[0]: Decimal(str(r[1])) for r in conn.execute("SELECT period, value FROM observation WHERE vintage_id = ? AND value IS NOT NULL", (vintage,))}  # fmt: skip


def _back(month: str, by: int) -> str:
    n = int(month[:4]) * 12 + int(month[5:]) - 1 - by
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def _prices_confirmed(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """Worked out again from the stored copies: each group's fixed quantity, priced in three months."""
    copies: Mapping[str, int] = f.signal["copies"]
    (month,), base = f.dates, design.BASES[-1]
    if set(copies) != set(design.BY_SLUG):
        return False
    now, before, year = Decimal(0), Decimal(0), Decimal(0)
    moves: dict[str, tuple[Decimal, Decimal]] = {}  # (effect on the sum, own change)
    for slug, vintage in copies.items():
        held, weight = _levels(conn, vintage), design.BY_SLUG[slug].weights[-1]
        needed = [month, _back(month, 1), _back(month, 12), *(_back(base, k) for k in range(3))]
        if weight is None or any(m not in held for m in needed) or max(held) != month:
            return False
        quantity = Decimal(str(weight)) / sum(held[_back(base, k)] for k in range(3))
        a, b, c = (quantity * held[m] for m in needed[:3])
        now, before, year = now + a, before + b, year + c
        moves[slug] = a - b, 100 * (a / b - 1)
    if f.id == "prices_largest":
        slug = max(moves, key=lambda s: abs(moves[s][0]))
        value = printed(moves[slug][1], 1)
        return (f.headline, f.text) == largest_words(slug, month, value) and [x.value for x in f.figures] == [value]  # fmt: skip
    values = [printed(100 * (now / x - 1), 1) for x in (before, year)]
    printed_now = {c.slug: Decimal(str(c.printed)) for c in design.COMPONENTS}
    for key, value, _ in conn.execute(
        "SELECT s.key, o.value, MAX(v.id) FROM vintage v JOIN series s ON s.id = v.series_id JOIN release r ON r.id = v.release_id JOIN observation o ON o.vintage_id = v.id"
        " WHERE s.key LIKE ? AND r.published_at <= ? GROUP BY s.key",
        (design.SHARE_PREFIX + "%", f.source.published_at),
    ):  # fmt: skip
        printed_now[key.removeprefix(design.SHARE_PREFIX)] = Decimal(str(value))
    values.append(printed(sum(printed_now[slug] for slug in copies), 1))
    return (f.headline, f.text) == together_words(month, *values) and [x.value for x in f.figures] == values  # fmt: skip


def _record_confirmed(conn: sqlite3.Connection, f: BriefFact) -> bool:
    low, high = (str(x) for x in bounds(LEVEL))
    hits = ranged = 0
    for row_id, first in f.signal["judged"]:
        r = conn.execute(
            "SELECT json_extract(quantiles, '$.' || family) AS q, shown, detail FROM research_prospective_forecast WHERE id = ?",
            (row_id,),
        ).fetchone()
        if r is None or not r["shown"]:
            return False
        ends = dict(re.findall(r'"([\d.]+)":(-?[\d.eE+-]+)', r["q"] or ""))
        if LEVEL not in json.loads(r["detail"])["levels"] or low not in ends or high not in ends:
            continue
        ranged += 1
        hits += float(ends[low]) <= first <= float(ends[high])
    return f.text == _record_words(hits, ranged, len(f.signal["judged"]))


def confirmed(conn: sqlite3.Connection, f: BriefFact) -> bool:
    """A price is worked out again; a forecast must say exactly what its stored row says; the record is counted again."""
    if f.signal["kind"] == "prices":
        return _prices_confirmed(conn, f)
    if f.signal["kind"] == "record":
        return _record_confirmed(conn, f)
    found = re.fullmatch(r"forecast (\d+)", f.source.reference)
    held = conn.execute("SELECT state_id FROM research_prospective_forecast WHERE id = ?", (int(found[1]),)).fetchone() if found else None  # fmt: skip
    row = next((r for r in archive.rows(conn, state_id=held[0]) if r.id == int(found[1])), None) if held and found else None  # fmt: skip
    return row is not None and row.counts and row.target == "cpi" and (row.shown or row.model == EXPERIMENT) \
        and (f.headline, f.text, f.figures, f.dates) == (*_forecast_words(row), (row.quarter,))  # fmt: skip
