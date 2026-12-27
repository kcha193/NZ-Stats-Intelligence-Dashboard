"""Actual minus the last forecast made before the release, and what the past says about its size. SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from nzstats.research.intelligence.outcomes import Outcomes
from nzstats.research.intelligence.surprises import surprise_index, surprises

from .support import QUARTERS, middle_of, release_day, row, store_release

NOW = datetime(2026, 12, 27, tzinfo=UTC)
GDP, JOBS, CPI = "gdp:quarterly", "unemployment:quarterly", "cpi_inflation:annual"
TARGETS = [q for q in QUARTERS if "2022-03" <= q <= "2026-09"]


@pytest.fixture()
def world(conn):
    for q in TARGETS:
        for measure in (GDP, JOBS):
            store_release(conn, measure, q, release_day(q), {p: 1.0 for p in QUARTERS if p <= q})
    return conn


def test_the_last_forecast_before_the_release_is_used(world):
    out = release_day("2026-06")
    rows = [row("ref_x", GDP, middle_of("2026-06", 2), "2026-06", "0.2"), row("ref_x", GDP, out - timedelta(days=1), "2026-06", "0.7"),
            row("ref_x", GDP, out, "2026-06", "1.0")]  # fmt: skip
    (s,) = surprises(rows, Outcomes(world, NOW))
    assert (s.forecast.value, s.actual.value, s.surprise) == (
        Decimal("0.7"),
        Decimal("1.0"),
        Decimal("0.3"),
    )
    assert (s.direction, s.released_on) == ("above", out)


def test_a_result_equal_to_the_forecast_has_no_direction(world):
    (s,) = surprises(
        [row("ref_x", GDP, middle_of("2026-06"), "2026-06", "1.0")], Outcomes(world, NOW)
    )
    assert (s.surprise, s.direction) == (0, "in_line")


def steady(measure=GDP, name="ref_x", sizes=lambda i: 0.1 * (1 + i % 3) * (-1) ** i):
    return [
        row(name, measure, middle_of(q), q, round(1.0 - sizes(i), 1)) for i, q in enumerate(TARGETS)
    ]


def test_rank_and_scale_use_only_earlier_surprises(world):
    found = surprises(steady(), Outcomes(world, NOW))
    assert [s.percentile is None for s in found] == [i < 8 for i in range(len(found))]
    assert [s.standardised is None for s in found] == [i < 12 for i in range(len(found))]
    s, before = found[12], found[:12]
    sizes = [abs(float(b.surprise)) for b in before]
    assert s.percentile == pytest.approx(100 * sum(x < abs(float(s.surprise)) for x in sizes) / 12)
    rms = (sum(x * x for x in sizes) / 12) ** 0.5
    assert s.standardised == pytest.approx(float(s.surprise) / rms)
    # A later surprise cannot change what was said about an earlier one.
    assert surprises(steady()[:13], Outcomes(world, NOW))[12] == s


def test_three_banks_also_give_a_surprise_against_their_median(world):
    day = middle_of("2026-06")
    rows = [
        row(b, GDP, day, "2026-06", v)
        for b, v in (("bank_a", "0.4"), ("bank_b", "0.6"), ("bank_c", "0.9"))
    ]
    by = {s.institution: s for s in surprises(rows, Outcomes(world, NOW))}
    assert by["consensus"].surprise == Decimal("0.4") and by["consensus"].contributors == 3
    assert "consensus" not in {s.institution for s in surprises(rows[:2], Outcomes(world, NOW))}
    old = [row(b, GDP, date(2025, 9, 2), "2026-06") for b in ("bank_a", "bank_b", "bank_c")]
    assert "consensus" not in {
        s.institution for s in surprises(old, Outcomes(world, NOW))
    }  # 180 days


def test_the_index_adds_growth_and_subtracts_unemployment(world):
    found = surprises(
        [*steady(), *steady(JOBS, sizes=lambda i: 0.2 * (-1) ** (i + 1))], Outcomes(world, NOW)
    )
    index = surprise_index(found, "ref_x")
    last = {s.measure: s for s in found if s.target == TARGETS[-1]}
    assert index.value == pytest.approx((last[GDP].standardised - last[JOBS].standardised) / 2)
    assert index.parts == (GDP, JOBS) and index.reason is None


def test_the_index_is_withheld_with_its_reason(world):
    index = surprise_index(surprises(steady(), Outcomes(world, NOW)), "ref_x")
    assert index.value is None
    assert (
        index.reason
        == "Needs growth and unemployment surprises with 12 earlier ones each; growth has 18 and unemployment 0."
    )
