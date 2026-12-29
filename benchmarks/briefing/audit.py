"""A second opinion on a stored briefing's numbers: plain SQL and arithmetic, sharing no code with the calculation.

It reads the newest briefing in a COPY of the data directory and checks every number in every sentence shown: facts,
leads, sections, the banking topics, the title and the list of changes. For an official figure and the cash rate it also checks that no
expected figure is missing, the words that give a direction, and any claim of a highest or lowest. Official figures are recalculated from `observation`; the cash rate comes from
`ocr_decision`; a forecast must be a stored figure, or the difference of two. Prints ids, counts and True or False, never a figure.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from decimal import ROUND_HALF_UP, Decimal

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
# id: (series, how it is calculated, months to the figure compared with, decimals)
OFFICIAL = {
    "gdp_quarterly": ("gdp.production.cv.sa", 3, 3, 1), "gdp_expenditure": ("gdp.expenditure.cv.sa", 3, 3, 1),
    "gdp_per_person": ("gdp.per_capita.production.cv.sa", 3, 3, 1), "gdp_annual_average": ("gdp.production.cv.nsa.pct_annual_avg", 0, 3, 1),
    "cpi_annual": ("cpi.index.nsa.all_groups", 12, 3, 1), "cpi_median": ("cpi.underlying.median", 0, 3, 1),
    "unemployment": ("hlfs.rate.unemployment.sa", 0, 3, 1), "underutilisation": ("hlfs.rate.underutilisation.sa", 0, 3, 1),
    "participation": ("hlfs.rate.participation.sa", 0, 3, 1), "employment": ("hlfs.level.employed.sa", 3, 3, 1),
    "wages": ("lci.all_wages.pct_yoy", 0, 3, 1), "cards_three_months": ("ect.m.sa.core.value", "3on3", 1, 1),
    "cards_monthly": ("ect.m.sa.core.value", 1, 1, 1), "net_migration": ("mig.ry.net", 0, 12, 0),
}  # fmt: skip
_PRICES = {"non_tradables": "non_tradables", "tradables": "tradables", "food": "food", "electricity": "electricity", "petrol": "petrol",
           "rents": "actual_rentals", "new_housing": "purchase_of_housing", "rates": "local_authority_rates"}  # fmt: skip
OFFICIAL |= {f"cpi_{k}": (f"cpi.index.nsa.{group}", 12, 3, 1) for k, group in _PRICES.items()}
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def back(period: str, months: int) -> str:
    n = int(period[:4]) * 12 + int(period[5:7]) - 1 - months
    return f"{n // 12}-{n % 12 + 1:02d}"


def numbers(text: str) -> list[str]:
    """Every number that is not part of a date. '25 basis points' stays."""
    text = re.sub(rf"\b(?:\d{{1,2}} )?(?:{'|'.join(MONTHS)}) \d{{4}}\b", " ", text)
    return [n.replace(",", "") for n in NUMBER.findall(text)]


def quarters(text: str) -> list[str]:
    return [f"{y}-{MONTHS.index(m) + 1:02d}" for m, y in re.findall(rf"\b({'|'.join(MONTHS)}) (\d{{4}})\b", text)]


def rounded(value: Decimal, places: int) -> str:
    return str(abs(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


def calculated(points: dict[str, Decimal], how: int | str, period: str) -> Decimal | None:
    try:
        if how == "3on3":
            now, before = (sum(points[back(period, i)] for i in span) for span in (range(3), range(3, 6)))
            return (now / before - 1) * 100
        return points[period] if how == 0 else (points[period] / points[back(period, int(how))] - 1) * 100
    except KeyError:
        return None


def vintages(conn: sqlite3.Connection, series: str, as_of: str) -> list[dict[str, Decimal]]:
    """Newest release first; for each release its newest copy."""
    out, seen = [], set()
    for v in conn.execute(
        "SELECT v.id, v.release_id FROM vintage v JOIN series s ON s.id = v.series_id JOIN release r ON r.id = v.release_id"
        " WHERE s.key = ? AND r.published_at <= ? ORDER BY r.published_at DESC, v.activation DESC, v.id DESC", (series, as_of)):  # fmt: skip
        if v["release_id"] not in seen:
            seen.add(v["release_id"])
            out.append({r["period"]: Decimal(repr(r["value"])) for r in conn.execute("SELECT period, value FROM observation WHERE vintage_id = ?", (v["id"],))})
    return out


def directions(key: str, text: str, values: list[Decimal]) -> bool:
    """The words that say which way each figure went, against the rounded figures themselves."""
    now, *earlier = values
    if key == "net_migration":
        kind = lambda v: "gain" if v >= 0 else "loss"  # noqa: E731
        if f"was a {kind(now)} of" not in text:
            return False
        if not earlier:
            return True
        was = earlier[0]
        if kind(now) != kind(was):
            return f"after a {kind(was)} of" in text
        bigger, smaller = ("up from", "down from") if now >= 0 else ("a larger loss than", "a smaller loss than")
        return ("unchanged from" if now == was else bigger if abs(now) > abs(was) else smaller) in text
    if OFFICIAL[key][1] == 0 and key != "gdp_quarterly":  # a rate: its own level, compared with the one before
        return not earlier or ("unchanged from" if now == earlier[0] else "up from" if now > earlier[0] else "down from") in text
    if key.startswith("cpi_") or key == "gdp_annual_average":
        return not earlier or ("unchanged from" if now == earlier[0] else "up from" if now > earlier[0] else "down from") in text
    words = re.findall(r"rose|a rise of|rising|fell|a fall of|falling|did not change|no change", text)
    sign = [1 if w in ("rose", "a rise of", "rising") else 0 if "change" in w else -1 for w in words]
    return sign == [(v > 0) - (v < 0) for v in values]


def official(conn: sqlite3.Connection, key: str, text: str, as_of: str) -> bool:
    series, how, gap, places = OFFICIAL[key]
    held = vintages(conn, series, as_of)
    period = max(held[0])
    before = back(period, gap)
    values = [calculated(held[0], how, period), calculated(held[0], how, before)]
    if "before revision" in text.lower():
        values.append(next(v for h in held[1:] if (v := calculated(h, how, before)) is not None and v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP) != values[1].quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)))
    level = Decimal(1).scaleb(-places)
    exact = [v.quantize(level, ROUND_HALF_UP) for v in values if v is not None]
    growth = OFFICIAL[key][1] != 0 and not key.startswith("cpi_")
    ok = numbers(text) == [str(abs(v)) for v in exact if v or not growth] and quarters(text)[0] == period and directions(key, text, exact)
    if record := re.search(r"the (highest|lowest) in the figures held, which begin in the", text):
        path = [v.quantize(level, ROUND_HALF_UP) for p in held[0] if p != period and (v := calculated(held[0], how, p)) is not None]
        ok = ok and all(v < exact[0] if record[1] == "highest" else v > exact[0] for v in path) and quarters(text)[-1] == min(p for p in held[0] if calculated(held[0], how, p) is not None)
    if since := re.search(rf"the (highest|lowest) since the ((?:{'|'.join(MONTHS)}) \d{{4}})", text):
        path = {p: v for p in sorted(held[0]) if (v := calculated(held[0], how, p)) is not None}
        # The newest earlier period at least as extreme, at the precision printed.
        sign = 1 if since[1] == "highest" else -1
        now = sign * path[period].quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
        match = [p for p, v in path.items() if p < period and sign * v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP) >= now]
        ok = ok and max(match) == quarters(since[2])[0]
    return ok


def stored(conn: sqlite3.Connection, versions: list[int]) -> set[Decimal]:
    marks = ",".join("?" * len(versions))
    found = {Decimal(r[0]) for r in conn.execute(
        f"SELECT f.value FROM research_table_forecast f JOIN research_table_extraction e ON e.id = f.extraction_id WHERE f.value IS NOT NULL AND e.version_id IN ({marks})"
        f" UNION SELECT p.value FROM research_vintage_point p JOIN research_vintage_track t ON t.id = p.track_id JOIN research_vintage_read r ON r.id = t.read_id"
        f" WHERE r.version_id IN ({marks})", versions * 2)}  # fmt: skip
    for (body,) in conn.execute(f"SELECT output_json FROM research_summary WHERE output_json IS NOT NULL AND version_id IN ({marks})", versions):
        found |= {Decimal(repr(f["value"])) for f in json.loads(body).get("forecasts", []) if f.get("value") is not None}
    return found


def results(conn: sqlite3.Connection, as_of: str) -> set[Decimal]:
    """Every value a headline series was ever published at, rounded to a tenth: what a forecast is compared with."""
    out = {Decimal(r[0]) for r in conn.execute("SELECT rate FROM ocr_decision")}
    for series, how in (("cpi.index.nsa.all_groups", 12), ("gdp.production.cv.sa", 3), ("hlfs.rate.unemployment.sa", 0)):
        for h in vintages(conn, series, as_of):
            out |= {v.quantize(Decimal("0.1"), ROUND_HALF_UP) for p in list(h)[-12:] if (v := calculated(h, how, p)) is not None}
    days = conn.execute("SELECT announced_on, rate FROM ocr_decision WHERE snapshot_id = (SELECT snapshot_id FROM ocr_check)").fetchall()
    return out | {Decimal(r["rate"]) for r in days}


def forecast(conn: sqlite3.Connection, fact: dict, as_of: str) -> bool:
    held = stored(conn, fact["versions"])
    shown = {v.quantize(Decimal(1).scaleb(-n), ROUND_HALF_UP) for v in held for n in (1, 2)}
    known = {abs(x) for x in shown | results(conn, as_of)}
    said = [Decimal(n) for n in numbers(fact["text"])]
    # A number that is no stored figure has to be the difference of two others in the same sentence (within rounding of each).
    odd = [x for x in said if x not in known and not any(abs(abs(a - b) - x) <= Decimal("0.1") or abs(a + b - x) <= Decimal("0.1") for a in said for b in said if a is not b)]
    return not odd


def top_group(conn: sqlite3.Connection, text: str, as_of: str) -> bool:
    release = conn.execute("SELECT id FROM release WHERE series_slug = 'consumers-price-index' AND published_at <= ? ORDER BY published_at DESC LIMIT 1", (as_of,)).fetchone()[0]
    rows = conn.execute("SELECT s.name, o.value, MAX(v.activation) FROM vintage v JOIN series s ON s.id = v.series_id JOIN observation o ON o.vintage_id = v.id"
                        " WHERE v.release_id = ? AND s.key LIKE 'cpi.contrib.a.%' AND o.period = ? GROUP BY s.key ORDER BY o.value DESC", (release, quarters(text)[0])).fetchall()  # fmt: skip
    return text.startswith(rows[0]["name"].split(",")[0]) and numbers(text) == [rounded(Decimal(repr(rows[0]["value"])), 2)]


def cash_rate(conn: sqlite3.Connection, key: str, text: str, as_of: str) -> bool:
    rows = conn.execute("SELECT announced_on, rate FROM ocr_decision WHERE snapshot_id = (SELECT snapshot_id FROM ocr_check)"
                        " AND announced_on <= ? ORDER BY announced_on", (as_of[:10],)).fetchall()  # fmt: skip
    last, before = Decimal(rows[-1]["rate"]), Decimal(rows[-2]["rate"])
    said = [Decimal(n) for n in numbers(text)]
    word = lambda a, b, down, same, up: up if a > b else down if a < b else same  # noqa: E731
    if key == "ocr_decision":
        return said == ([abs(last - before) * 100] if last != before else []) + [last] and f" {word(last, before, 'lowered', 'left', 'raised')} " in text
    # "A year earlier" is a year before the day the sentence was written; 29 February has 28 February.
    year = f"{int(as_of[:4]) - 1}{as_of[4:10]}".replace("-02-29", "-02-28")
    was = Decimal([r["rate"] for r in rows if r["announced_on"] <= year][-1])
    return said == [last, was] and word(last, was, "down from", "the same as", "up from") in text


# Phase 5C. Shares of the basket in percent, copied from the official tables: when the basket was last fixed, and beside the index now.
BASKET = {"food": (18.45, 18.45), "alcohol_tobacco": (5.31, 5.31), "rents_stock": (11.21, 10.73), "electricity": (2.66, 2.66), "gas": (0.35, 0.35),
          "petrol": (3.50, 3.50), "diesel": (0.44, 0.41), "domestic_air": (0.51, 0.51), "international_air": (1.90, 1.90), "accommodation": (2.68, 2.68)}  # fmt: skip


def monthly_prices(conn: sqlite3.Connection, key: str, text: str, as_of: str) -> bool:
    cost = {"now": 0.0, "month": 0.0, "year": 0.0}
    effect, own, share = {}, {}, 0.0
    for group, (weight, beside) in BASKET.items():
        path = {p: float(v) for p, v in vintages(conn, f"spi.index.nsa.{group}", as_of)[0].items()}
        now = quarters(text)[0]
        if max(path) != now:
            return False
        units = weight / (path["2024-10"] + path["2024-11"] + path["2024-12"])
        priced = [units * path[m] for m in (now, back(now, 1), back(now, 12))]
        cost = dict(zip(cost, (a + b for a, b in zip(cost.values(), priced, strict=True)), strict=True))
        effect[group], own[group] = priced[0] - priced[1], 100 * (priced[0] / priced[1] - 1)
        printed_share = vintages(conn, f"spi.weight.{group}", as_of)
        share += float(next(iter(printed_share[0].values()))) if printed_share else beside
    if key == "prices_largest":
        top = max(effect, key=lambda g: abs(effect[g]))
        words = {"rents_stock": "Rents", "international_air": "international flights", "domestic_air": "domestic flights", "alcohol_tobacco": "alcohol and tobacco"}
        return numbers(text) == [rounded(Decimal(own[top]), 1)] and words.get(top, top) in text and (" rose " if own[top] > 0 else " fell ") in text
    month, year = (100 * (cost["now"] / cost[k] - 1) for k in ("month", "year"))
    want = [rounded(Decimal(x), 1) for x in (month, year, share)]
    return numbers(text) == want and (" rose " if month > 0 else " fell ") in text and (" higher than" if year > 0 else " lower than") in text


def own_forecast(conn: sqlite3.Connection, key: str, text: str) -> bool:
    """The newest stored forecast of that quarter by that model, with its own range."""
    if key == "prospective.record":
        out = conn.execute("SELECT COUNT(*) FROM research_prospective_forecast f JOIN release r ON r.reference_period = f.quarter AND r.published_at > f.created_at"
                           " WHERE f.shown = 1 AND f.counts = 1 AND r.id IN (SELECT release_id FROM vintage) AND r.series_slug = CASE f.target"
                           " WHEN 'cpi' THEN 'consumers-price-index' WHEN 'gdp' THEN 'gross-domestic-product' ELSE 'labour-market-statistics' END").fetchone()[0]  # fmt: skip
        return not numbers(text) if not out else bool(numbers(text))
    _, kind, quarter = key.split(".")
    r = conn.execute("SELECT value, annual, family, quantiles FROM research_prospective_forecast WHERE target = 'cpi' AND quarter = ? AND "
                     + ("shown = 1" if kind == "rule" else "model = 'components'") + " ORDER BY id DESC LIMIT 1", (quarter,)).fetchone()  # fmt: skip
    want = [r["value"], *([r["annual"]] if kind == "rule" else [])]
    if "80% range" in text:
        q = json.loads(r["quantiles"])[r["family"]]
        want += [80, q["0.1"], q["0.9"]]
    said = numbers(text)
    return [Decimal(n) for n in said] == [Decimal(rounded(Decimal(repr(w)), 1)) for w in want] and ("not an official figure" in text)


def main(data: str) -> int:
    conn = sqlite3.connect(f"file:{data}/nzstats.db?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    b = conn.execute("SELECT * FROM research_briefing ORDER BY id DESC LIMIT 1").fetchone()
    snap, content = json.loads(b["snapshot"]), json.loads(b["content"])
    facts = {f["id"]: f for f in snap["facts"]}
    wrong, unchecked, checked = [], [], 0
    for key, f in facts.items():
        if key in OFFICIAL:
            ok = official(conn, key, f["text"], b["as_of"])
        elif key == "cpi_top_group":
            ok = top_group(conn, f["text"], b["as_of"])
        elif key.startswith("ocr_"):
            ok = cash_rate(conn, key, f["text"], b["as_of"])
        elif key.startswith("prices_"):
            ok = monthly_prices(conn, key, f["text"], b["as_of"])
        elif key.startswith("prospective."):
            ok = own_forecast(conn, key, f["text"])
        elif f["versions"]:
            ok = forecast(conn, f, b["as_of"])
        else:
            unchecked.append(key)
            continue
        checked += 1
        if not ok:
            wrong.append(key)
    # Everything else shown may only repeat numbers from the facts it cites.
    sentences = [(s["text"], s["fact_ids"]) for part in (*content["sections"], *content["banking"]) for s in part["statements"]]
    sentences += [(f"{x['headline']} {x['text']}", [x["fact_id"]]) for x in content["leads"]]
    loose = 0
    for text, ids in sentences:
        allowed = {n for i in ids for n in numbers(facts[i]["text"])}
        loose += any(n not in allowed for n in numbers(text))
    # The title is the headlines of the first two leads, and a change repeats a fact it names.
    title_ok = not numbers(content["title"]) or content["title"] == "; ".join(x["headline"] for x in content["leads"][:2])
    changes = content["changes"]
    loose_changes = sum(any(n not in numbers(facts[c["fact_id"]]["text"]) for n in numbers(c["text"])) for c in changes["items"] if c["fact_id"] in facts)
    figures = sum(len(numbers(t)) for t, _ in sentences)
    print(json.dumps({"briefing": b["id"], "facts": len(facts), "recalculated": checked, "wrong": wrong, "not_recalculated": unchecked,
                      "sentences": len(sentences), "numbers_in_sentences": figures, "sentences_with_an_uncited_number": loose,
                      "changes": len(changes["items"]), "changes_with_an_uncited_number": loose_changes, "title_repeats_the_leads": title_ok}, indent=1))  # fmt: skip
    return 1 if wrong or unchecked or loose or loose_changes or not title_ok else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
