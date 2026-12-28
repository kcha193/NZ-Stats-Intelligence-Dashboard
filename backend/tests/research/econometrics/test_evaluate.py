"""Scores, corrections, status rules and intervals, by hand. SYNTHETIC records."""

from __future__ import annotations

import math

import numpy as np
import pytest

from nzstats.research.econometrics import design
from nzstats.research.econometrics import evaluate as ev
from nzstats.research.econometrics.backtest import Record
from nzstats.research.econometrics.models import BENCHMARKS, MODELS

QUARTERS = design.quarter_range("2011-03", "2026-09")


def records(
    errors: dict[str, float | dict[str, float]], *, horizon="h2", quarters=QUARTERS, wobble=0.01
) -> list[Record]:
    """Each model's error in every quarter (or by quarter), around a result that alternates between 1.0 and 0.4."""
    out = []
    for i, q in enumerate(quarters):
        actual = 1.0 if i % 2 else 0.4
        for m, e in errors.items():
            size = e.get(q, e["else"]) if isinstance(e, dict) else e
            size += wobble * math.sin(i * 1.7 + len(m))
            origin = design.origin_day("gdp", q, horizon).isoformat()
            out.append(Record("gdp", q, horizon, origin, m, actual + size, actual, 1))
    return out


def base(**extra) -> dict:
    return {"mean": 0.5, "last": 0.9, "mean4": 0.8, "ar": 0.7} | extra


def cell(errors, **kw) -> ev.Cell:
    return ev.evaluate(records(errors, **kw))["gdp", "h2"]


def test_scores_by_hand():
    s = ev.score([1.0, -1.0, 2.0, 0.0, 1.0, -1.0, 1.0, 1.0])
    assert (s.n, s.mae, s.bias, s.median_ae) == (8, 1.0, 0.5, 1.0)
    assert s.rmse == pytest.approx(math.sqrt(10 / 8))
    assert ev.score([1.0] * 7) is None


def test_holm_by_hand():
    assert ev.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx(
        {"a": 0.03, "c": 0.06, "b": 0.06}
    )
    assert ev.holm({"a": 0.9, "b": 0.8}) == {"a": 1.0, "b": 1.0}


def test_clark_west_by_hand():
    rng = np.random.default_rng(1)
    actual, small, large = rng.normal(size=40), np.zeros(40), rng.normal(size=40) * 0.3
    adjusted = (actual - small) ** 2 - ((actual - large) ** 2 - (small - large) ** 2)
    t = adjusted.mean() / math.sqrt(adjusted.var() / 40)
    p = 0.5 * math.erfc(t / math.sqrt(2))
    assert ev.clark_west(small - actual, large - actual, lags=0) == pytest.approx(p)


def test_out_of_sample_r2_is_negative_for_a_model_worse_than_the_mean():
    c = cell(base(bridge_cards=0.6))
    assert c.models["bridge_cards"].r2 == pytest.approx(1 - 0.36 / 0.25, abs=0.02)
    assert c.models["mean"].r2 == 0


def test_the_reference_is_the_best_benchmark_of_the_development_sample():
    late = {q: 0.0 for q in QUARTERS if q >= design.HOLDOUT_FROM}  # brilliant only in the holdout
    assert cell(base(last=late | {"else": 0.9})).reference == "mean"


def test_a_model_better_everywhere_is_a_candidate_and_is_shown():
    c = cell(base(bridge_cards=0.3))
    m = c.models["bridge_cards"]
    assert m.status == "candidate" and m.reasons == () and c.headline == "bridge_cards"
    assert m.development.n == 44 and m.holdout.n == 19
    assert m.ratio == pytest.approx(0.6, abs=0.02) and m.better


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (
            lambda q: q < design.HOLDOUT_FROM and not design.is_exceptional(q),
            "worse_without_exceptional",
        ),
        (lambda q: q >= design.HOLDOUT_FROM, "worse_holdout"),
    ],
)
def test_failing_one_sample_is_enough_to_stay_experimental(bad, reason):
    calm = {q: 0.55 for q in QUARTERS if bad(q)}
    c = cell(base(bridge_cards=calm | {"else": 0.0}))
    m = c.models["bridge_cards"]
    assert m.status == "experimental" and reason in m.reasons
    assert c.headline == c.reference == "mean"


def test_equal_accuracy_is_not_better():
    m = cell(base(bridge_cards=0.5), wobble=0.0).models["bridge_cards"]
    assert m.status == "experimental" and not m.better


def test_without_a_holdout_nothing_is_a_candidate():
    held = [q for q in QUARTERS if q < design.HOLDOUT_FROM]
    m = cell(base(bridge_cards=0.1), quarters=held).models["bridge_cards"]
    assert m.status == "experimental" and m.reasons == ("no_holdout",) and m.holdout is None


def test_a_model_that_failed_at_one_origin_is_out_and_does_not_shrink_the_sample():
    held = [
        r
        for r in records(base(bridge_cards=0.1))
        if (r.model, r.quarter) != ("bridge_cards", "2015-03")
    ]
    c = ev.evaluate(held)["gdp", "h2"]
    assert (
        c.models["bridge_cards"].reasons == ("incomplete",) and c.models["mean"].development.n == 44
    )


def test_the_diagnostic_model_is_never_promoted():
    m = cell(base(ridge_wide=0.0)).models["ridge_wide"]
    assert m.status == "experimental" and "diagnostic" in m.reasons


def test_a_weighted_ensemble_must_beat_the_plain_one_clearly():
    assert cell(base(ens_mean=0.300, ens_weighted=0.297), wobble=0).headline == "ens_mean"
    assert cell(base(ens_mean=0.300, ens_weighted=0.290), wobble=0).headline == "ens_weighted"


def stored(n: int, size: float) -> dict:
    """Errors of `n` stored nowcasts by quarter; the reference was 0.2 wrong each time."""
    quarters = design.quarter_range("2026-12", "2028-09")[:n]
    return {("gdp", "h2", m): dict.fromkeys(quarters, e) for m, e in (("bridge_cards", size), ("mean", 0.2))}  # fmt: skip


def test_stored_nowcasts_are_compared_on_the_same_quarters():
    held = stored(8, 0.1)
    held["gdp", "h2", "mean"].popitem()  # the reference has seven
    got = ev.evaluate(records(base(bridge_cards=0.3)), prospective=held)
    assert got["gdp", "h2"].models["bridge_cards"].status == "candidate"


def test_proven_needs_eight_stored_nowcasts_that_beat_the_reference():
    errors = records(base(bridge_cards=0.3))
    for n, status in ((7, "candidate"), (8, "proven")):
        got = ev.evaluate(errors, prospective=stored(n, 0.1))
        assert got["gdp", "h2"].models["bridge_cards"].status == status
    worse = ev.evaluate(errors, prospective=stored(8, 0.3))
    assert worse["gdp", "h2"].models["bridge_cards"].status == "candidate"


def test_direction_is_measured_from_the_last_known_figure():
    m = cell({"mean": 0.0, "last": 0.6, "mean4": 0.8, "ar": 0.7}, wobble=0).models["mean"]
    assert m.direction == (44, 44)


def test_an_interval_uses_earlier_errors_only_and_the_conformal_rank():
    seq = [
        (q, float(i + 1), design.origin_day("gdp", q, "h2")) for i, q in enumerate(QUARTERS[:25])
    ]
    widths = ev.interval_path("gdp", seq)
    assert [q for q, _ in widths][0] == QUARTERS[20]  # twenty results are out just before this one
    assert widths[0][1] == 17.0  # rank ceil(21 x 0.8) = 17 of the errors 1 to 20
    assert ev.half_width([float(i) for i in range(1, 20)]) is None


def test_an_interval_is_shown_only_where_its_coverage_was_right():
    assert ev.coverage_band(40) == (27, 37)
    good = ev.Coverage(40, 32, 1.0)
    assert good.shown and not ev.Coverage(40, 20, 1.0).shown and not ev.Coverage(19, 16, 1.0).shown


def test_a_split_with_few_quarters_has_a_count_and_no_average():
    c = cell(base(bridge_cards=0.3))
    calm, covid = c.splits["2011 to 2019"], c.splits["March 2020 to December 2021"]
    assert calm["n"] == 36 and calm["rmse"]["bridge_cards"] == pytest.approx(0.3, abs=0.02)
    assert covid["n"] == 8


def test_every_benchmark_named_in_the_design_exists():
    assert BENCHMARKS["gdp"] == ("mean", "last", "mean4", "ar")
    assert "ridge_wide" in MODELS["cpi"]
