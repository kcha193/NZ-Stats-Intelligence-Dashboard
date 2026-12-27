"""Scoring without look-ahead, benchmarks a forecaster could have used, and honest small samples. SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from nzstats.research.intelligence.benchmarks import rule_values, simple_rule_record
from nzstats.research.intelligence.measures import quarter_at, quarter_index
from nzstats.research.intelligence.outcomes import Outcomes
from nzstats.research.intelligence.panel import Panel
from nzstats.research.intelligence.scoring import accuracy, ranking, score, segment

from .support import OCR_QUARTERS, QUARTERS, middle_of, release_day, row, store_rate, store_release

NOW = datetime(2026, 12, 27, tzinfo=UTC)
GDP, CPI, JOBS, OCR = "gdp:quarterly", "cpi_inflation:annual", "unemployment:quarterly", "ocr:quarterly_average"  # fmt: skip
TARGETS = [q for q in QUARTERS if "2023-03" <= q <= "2026-09"]


def panel(*rows):
    return Panel(tuple(rows), ())


def value(q: str) -> float:
    """A repeatable, invented history that moves every quarter."""
    return round(4.0 + ((quarter_index(q) * 7) % 11) / 10, 1)


@pytest.fixture()
def jobs(conn):
    """Every quarter's unemployment released 40 days after it ended; the first figure is later revised by 0.1."""
    for q in TARGETS:
        points = {p: round(value(p) + 0.1, 1) for p in QUARTERS if p < q} | {q: value(q)}
        store_release(conn, JOBS, q, release_day(q, 40), points)
    return conn


def test_an_error_is_forecast_minus_actual_on_both_vintages(jobs):
    s = score(
        panel(row(measure=JOBS, target="2026-06", published_on=middle_of("2026-06", 1), value=5.0)),
        Outcomes(jobs, NOW),
    )
    (x,) = s.scored
    assert x.error("first") == Decimal("5.0") - Decimal(str(value("2026-06")))
    assert x.error("latest") == x.error("first") - Decimal("0.1")  # revised up afterwards


def test_a_forecast_published_on_or_after_the_release_is_not_scored(jobs):
    out = release_day("2026-06", 40)
    rows = [row(f"bank_{k}", JOBS, day, "2026-06") for k, day in
            (("early", date(out.year, out.month, out.day - 1)), ("same", out), ("late", date(2026, 8, 30)))]  # fmt: skip
    s = score(panel(*rows), Outcomes(jobs, NOW))
    assert [x.row.institution for x in s.scored] == ["bank_early"]
    assert {(r.institution, code) for r, code in s.excluded} == {
        ("bank_same", "published_after_outcome"),
        ("bank_late", "published_after_outcome"),
    }


def test_without_the_release_day_a_forecast_must_precede_the_end_of_the_quarter(conn):
    store_release(
        conn, JOBS, "2026-09", date(2026, 11, 4), {q: value(q) for q in QUARTERS if q <= "2026-09"}
    )
    rows = [
        row("bank_a", JOBS, date(2026, 6, 30), "2026-06"),
        row("bank_b", JOBS, date(2026, 7, 1), "2026-06"),
    ]
    s = score(panel(*rows), Outcomes(conn, NOW))
    assert [x.row.institution for x in s.scored] == ["bank_a"]
    assert [code for _, code in s.excluded] == ["may_postdate_outcome"]


def test_an_unpublished_quarter_is_pending_and_history_only_rows_are_scored(jobs):
    rows = [
        row("bank_a", JOBS, date(2026, 12, 9), "2027-03"),
        row("bank_b", JOBS, date(2026, 5, 15), "2026-06", in_history=False),
    ]
    s = score(panel(*rows), Outcomes(jobs, NOW))
    assert (len(s.scored), [r.target for r in s.pending]) == (0, ["2027-03"])
    assert [code for _, code in s.excluded] == ["not_in_history"]


def test_benchmarks_see_only_what_was_published_before_the_forecast(jobs):
    """Changing every figure released from the forecast day on must not move a benchmark."""
    day = middle_of("2026-06", 1)
    known = Outcomes(jobs, NOW).known_before(JOBS, day)
    before = rule_values(JOBS, known)
    assert known.through == "2025-12" and before["no_change"] == Decimal(str(value("2025-12")))
    jobs.execute(
        "UPDATE observation SET value = 99 WHERE vintage_id IN (SELECT v.id FROM vintage v JOIN release r"
        " ON r.id = v.release_id WHERE r.published_at >= ?)", (day.isoformat(),),
    )  # fmt: skip
    assert rule_values(JOBS, Outcomes(jobs, NOW).known_before(JOBS, day)) == before


def test_each_measure_has_the_rules_that_suit_it(conn):
    store_rate(conn, OCR_QUARTERS)
    points = {q: value(q) for q in QUARTERS if q <= "2026-06"}
    store_release(conn, GDP, "2026-06", date(2026, 9, 17), points)
    o = Outcomes(conn, NOW)
    assert set(rule_values(OCR, o.known_before(OCR, date(2026, 12, 9)))) == {"no_change"}
    gdp = rule_values(GDP, o.known_before(GDP, date(2026, 12, 9)))
    last = [Decimal(str(points[q])) for q in sorted(points)[-40:]]
    assert gdp["ten_year_mean"] == sum(last) / 40


def forecasts(name, miss, targets=TARGETS, back=1):
    return [row(name, JOBS, middle_of(q, back), q, round(value(q) + miss(i), 1)) for i, q in enumerate(targets)]  # fmt: skip


def test_accuracy_reports_its_sample_and_matches_a_hand_calculation(jobs):
    rows = forecasts("bank_a", lambda i: 0.2 if i % 2 else -0.1)
    (cell,) = accuracy(score(panel(*rows), Outcomes(jobs, NOW)), "first")
    errors = [0.2 if i % 2 else -0.1 for i in range(len(TARGETS))]
    assert (cell.institution, cell.measure, cell.bucket, cell.n) == ("bank_a", JOBS, "h1", 15)
    assert (cell.first_target, cell.last_target) == (TARGETS[0], TARGETS[-1])
    assert cell.summary.bias == pytest.approx(sum(errors) / 15)
    assert cell.summary.mae == pytest.approx(sum(abs(e) for e in errors) / 15)
    assert cell.mae_interval is None and cell.reason is None  # 15 targets: a metric, no interval
    ratio = cell.relative["no_change"]
    matched = [q for q in TARGETS if quarter_at(quarter_index(q) - 2) >= "2023-03"]
    assert ratio.n >= len(matched) and ratio.dm is None


def test_below_eight_targets_the_errors_are_listed_and_no_metric_is_given(jobs):
    (cell,) = accuracy(
        score(panel(*forecasts("bank_a", lambda i: 0.2, TARGETS[-7:])), Outcomes(jobs, NOW)),
        "first",
    )
    assert cell.n == 7 and cell.summary is None and cell.relative == {} and cell.direction is None
    assert cell.reason == "Needs 8 scored quarters; 7 so far."
    assert len(cell.errors) == 7


def test_horizons_are_never_pooled_and_a_target_counts_once(jobs):
    near, far = forecasts("bank_a", lambda i: 0.1), forecasts("bank_a", lambda i: 0.9, back=4)
    again = [row("bank_a", JOBS, date(r.published_on.year, r.published_on.month, 28), r.target, r.value + 1) for r in near]  # fmt: skip
    cells = {c.bucket: c for c in accuracy(score(panel(*near, *far, *again), Outcomes(jobs, NOW)), "first")}  # fmt: skip
    assert set(cells) == {"h1", "h4"}
    assert cells["h1"].n == 15 and cells["h1"].summary.mae == pytest.approx(
        1.1
    )  # the last word that quarter
    assert cells["h4"].summary.mae == pytest.approx(0.9)


def test_a_ranking_needs_two_institutions_on_the_same_eight_targets(jobs):
    a, b = forecasts("bank_a", lambda i: 0.1), forecasts("bank_b", lambda i: 0.4)
    o = Outcomes(jobs, NOW)
    ranked = ranking(score(panel(*a, *b), o), JOBS, "h1", "first")
    assert [(r.institution, r.n) for r in ranked.places] == [("bank_a", 15), ("bank_b", 15)]
    assert ranking(score(panel(*a), o), JOBS, "h1", "first").places == ()
    few = ranking(score(panel(*a, *b[-7:]), o), JOBS, "h1", "first")
    assert (
        few.places == ()
        and few.reason == "No ranking: the institutions share 7 scored quarters and 8 are needed."
    )


def test_segments_use_what_was_known_at_the_time(jobs):
    index = {q: 1000.0 for q in QUARTERS if q <= "2023-12"} | {
        q: 1050.0 for q in QUARTERS if "2023-12" < q <= "2026-09"
    }
    for q in TARGETS:
        store_release(jobs, CPI, q, release_day(q, 20), {p: v for p, v in index.items() if p <= q})
    s = score(panel(*forecasts("bank_a", lambda i: 0.1)), Outcomes(jobs, NOW))
    regimes = {x.row.target: segment(x, "inflation") for x in s.scored}
    assert regimes["2023-12"] == "below"  # prices were flat when it was made
    assert regimes["2024-09"] == "above"  # 5% inflation was published on 20 April and 20 July 2024
    assert segment(s.scored[0], "period") == "2022 onwards"


def test_the_simple_rules_have_a_record_on_the_whole_history():
    points = {q: Decimal(str(value(q))) for q in QUARTERS if q <= "2026-09"}
    records = {(r.steps, r.rule): r for r in simple_rule_record(JOBS, points)}
    one = records[(1, "no_change")]
    qs = sorted(points)
    errors = [abs(float(points[a] - points[b])) for a, b in zip(qs, qs[1:], strict=False)][-one.n :]
    assert one.summary.mae == pytest.approx(sum(errors) / len(errors))
    assert one.last_target == "2026-09" and one.mae_interval is not None
    assert all(r.n <= 80 for r in records.values())
    assert simple_rule_record(JOBS, {}) == ()


def test_the_cash_rate_has_a_record_on_its_shorter_history():
    points = {q: Decimal("2.5") + (quarter_index(q) % 3) for q in OCR_QUARTERS}
    (one, *_) = simple_rule_record(OCR, points)
    assert (one.rule, one.steps, one.n) == ("no_change", 1, len(OCR_QUARTERS) - 1)
