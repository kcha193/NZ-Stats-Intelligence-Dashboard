"""Which forecasts may share an axis with an official result (Phase 4AU, PR #73 review). SYNTHETIC figures."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nzstats.research.bank_forecast import canonical_label, derive_adjustment
from nzstats.research.bank_outlook import MEASURE_VIEWS, bank_outlook

from .bank_support import nf, view_of

NOW = datetime(2026, 12, 27, tzinfo=UTC)
CHANGES = [m for m in MEASURE_VIEWS if m.indicator in ("gdp", "cpi_inflation")]


def stated(m, unit, value, **kw):
    """The measure as a stored figure states it, in the given unit."""
    adjustment = derive_adjustment(m.label, "")
    return nf(indicator=m.indicator, indicator_label=canonical_label(m.label, adjustment), horizon="June 2027 quarter",
              unit=unit, value=value, adjustment=adjustment, **kw)  # fmt: skip


@pytest.mark.parametrize("m", CHANGES, ids=lambda m: m.key)
@pytest.mark.parametrize("unit", ["basis_points", "percentage_points"])
@pytest.mark.parametrize("kind", ["bank", "central_bank"])
def test_a_figure_in_another_unit_is_never_shown_as_a_percentage(conn, m, unit, kind):
    def paths(*figures):
        view = view_of(*figures) if kind == "bank" else view_of(markers=figures)
        return {o.key: [p.points[0].value for p in o.paths] for o in bank_outlook(conn, {}, view, NOW).measures}  # fmt: skip

    percent = stated(m, "percent", 2.1, kind=kind)
    other = stated(m, unit, 210, kind=kind, summary_id=2, published_on="2026-08-14")
    assert paths(percent) == {m.key: [2.1]}
    assert paths(other) == {}
    assert paths(percent, other) == {
        m.key: [2.1]
    }  # nor does the newer figure displace the percentage
