"""The Reserve Bank's decisions page and rate table, read and reconciled (Phase 4AU). Real excerpts."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from nzstats.ocr.source import (
    OcrSourceError,
    parse_decisions_page,
    parse_rate_table,
    reconcile,
)

from .rbnz_support import DECISIONS, RATES, page, rates

D = Decimal
# 2026-03-30 is serial 46111, a Monday.
MON = 46111


def snapshot():
    return reconcile(parse_decisions_page(DECISIONS), parse_rate_table(RATES))


def test_every_published_decision_is_read_newest_first():
    found = parse_decisions_page(DECISIONS)
    assert len(found) == 215
    assert (found[0].announced_on, found[0].rate) == (date(2026, 12, 9), D("3.0"))
    assert found[0].statement_url.startswith(
        "https://www.rbnz.govt.nz/monetary-policy/monetary-policy-statement/"
    )
    assert found[1].statement_url is None  # 28 October 2026: a review, not a Statement
    assert (found[-1].announced_on, found[-1].rate) == (date(1999, 3, 17), D("4.5"))


def test_the_rate_table_is_read_by_its_series_id_and_never_the_rate_beside_it():
    table = parse_rate_table(RATES)
    assert table.published_on == date(2026, 12, 24)
    assert min(table.days) == date(2018, 1, 3) and max(table.days) == date(2026, 12, 23)
    assert len(table.days) == 2249 and table.days[date(2026, 12, 23)] == D("3")
    # The Overnight Deposit Rate, in the next column, differs from the OCR on these days.
    assert table.days[date(2026, 12, 10)] == D("3")


def test_each_change_takes_effect_the_day_after_it_is_announced():
    s = snapshot()
    changed = [d for d in s.decisions if d.change_bp and d.announced_on.year >= 2018]
    assert len(changed) == 27
    assert all((d.effective_on - d.announced_on).days == 1 for d in changed)
    newest = s.decisions[-1]
    assert (newest.rate, newest.change_bp, newest.effective_on) == (D("3.0"), 25, date(2026, 12, 10))  # fmt: skip
    # No effective date is invented where the rate table cannot show one.
    assert all(d.effective_on is None for d in s.decisions if not d.change_bp)
    assert all(d.effective_on is None for d in s.decisions if d.announced_on.year < 2018)


def test_quarter_averages_cover_complete_quarters_only():
    s = snapshot()
    quarters = {q.quarter: q for q in s.quarters}
    assert min(quarters) == "2018-03" and max(quarters) == "2026-09" and len(quarters) == 35
    assert quarters["2025-12"].days > 55
    # 2026 Q3: the rate rose on 9 July and on 3 September, so the average is none of the three rates.
    assert D("2.25") < quarters["2026-09"].average < D("2.75")


def test_a_decision_newer_than_the_rate_table_waits_for_its_effective_date():
    s = reconcile(
        parse_decisions_page(page(("1 April 2026", "2.50"), ("18 February 2026", "2.25"))),
        parse_rate_table(rates({MON: "2.25", MON + 1: "2.25", MON + 2: "2.25"})),
    )
    assert s.decisions[-1].change_bp == 25 and s.decisions[-1].effective_on is None
    assert s.rates_through == date(2026, 4, 1)


@pytest.mark.parametrize(
    ("rows", "days", "code"),
    [
        # the table never moves, though the change should long be in force
        ([("30 March 2026", "2.50"), ("18 February 2026", "2.25")],
         {MON: "2.25", MON + 14: "2.25"}, "change_not_in_rates"),
        # the table moves to another rate than the one announced
        ([("30 March 2026", "2.50"), ("18 February 2026", "2.25")],
         {MON: "2.25", MON + 1: "2.75"}, "rates_disagree"),
        # the table moves with no announcement
        ([("18 February 2026", "2.25")], {MON: "2.25", MON + 1: "2.50"}, "change_not_announced"),
        # the starting rate is not the one last announced
        ([("18 February 2026", "2.25")], {MON: "2.00", MON + 1: "2.00"}, "rates_disagree"),
        # the table starts before the first decision on the page
        ([("1 April 2026", "2.25")], {MON: "2.25", MON + 3: "2.25"}, "rates_disagree"),
    ],
)  # fmt: skip
def test_two_publications_that_disagree_are_refused(rows, days, code):
    with pytest.raises(OcrSourceError) as exc:
        reconcile(parse_decisions_page(page(*rows)), parse_rate_table(rates(days)))
    assert exc.value.code == code


@pytest.mark.parametrize(
    "html",
    [
        "<html><body><p>Just a moment...</p></body></html>",
        page(),
        page(("30 March 2026", "")),
        page(("30 March 2026", "2.255")),
        page(("30 March 2026", "250")),
        page(("Thirty March", "2.25")),
        page(("18 February 2026", "2.25"), ("30 March 2026", "2.50")),  # not newest first
        page(("30 March 2026", "2.25"), ("30 March 2026", "2.50")),  # one day, two decisions
        page(("30 March 2026", "2.25")).replace("<th>OCR</th>", "<th>Bank bill</th>"),
    ],
)
def test_a_changed_decisions_page_is_refused_not_half_read(html):
    with pytest.raises(OcrSourceError) as exc:
        parse_decisions_page(html)
    assert exc.value.code == "decisions_layout"


@pytest.mark.parametrize(
    "body",
    [
        rates({MON: "2.25"}, series="INM.DD1.N"),
        rates({MON: "2.25"}, unit="Index"),
        rates({MON: "225"}),
        rates({MON + 1: "2.25", MON: "2.25"}),
        b"<html>blocked</html>",
    ],
)
def test_a_changed_rate_table_is_refused_not_half_read(body):
    with pytest.raises(OcrSourceError) as exc:
        parse_rate_table(body)
    assert exc.value.code == "rates_layout"


def test_a_link_off_the_banks_own_statement_pages_is_ignored():
    html = page(("30 March 2026", "2.25")).replace(
        "<td></td>", '<td><a href="https://example.com/x">Statement</a></td>'
    )
    assert parse_decisions_page(html)[0].statement_url is None
