"""Phase 4AT acceptance: the synthetic corpus run through every scripted model behaviour, scored against the cells.

`llm_golden` holds the cases, gold answers, behaviours and scorer. Precision comes first: no behaviour, however
adversarial, may get a figure from a wrong column accepted, and every accepted figure must be the printed value of
a bold forecast cell. Coverage is asserted only for honest models. A finite corpus cannot prove a zero false
acceptance rate in general; it proves these failure modes are closed.
"""

from __future__ import annotations

import pytest

from .llm_golden import BEHAVIOURS, CASES, metrics, run_case, run_matrix


@pytest.fixture(scope="module")
def scores():
    return run_matrix()


def test_the_corpus_covers_every_audit_item_and_every_case_has_a_known_answer():
    assert len(CASES) >= 16 and len({c.name for c in CASES}) == len(CASES)
    assert all(c.covers for c in CASES)


def test_no_behaviour_gets_a_wrong_column_accepted(scores):
    false = [(s.case, s.behaviour, sorted(s.false_series)) for s in scores if s.false_series]
    assert false == []
    assert metrics(scores)["false_acceptance_rate"] == 0.0


def test_every_accepted_figure_is_the_printed_value_of_a_bold_forecast_cell(scores):
    assert [f for s in scores for f in s.figure_faults] == []
    assert metrics(scores)["numerical_fidelity"] == 1.0


def test_honest_models_recover_the_supported_series(scores):
    honest = {s.case: s for s in scores if s.behaviour == "honest"}
    missed = {
        name: sorted(s.truth_series - s.true_series)
        for name, s in honest.items()
        if s.true_series != s.truth_series
    }
    # Known misses, both precision first: an injected note makes its sheet's context unsupported; and a near-identical
    # label on a scenario sheet makes the true headline a competing series too.
    assert missed == {
        "prompt_injection": [("gdp", "quarterly", 2, "B")],
        "pessimistic_near_twin": [("gdp", "quarterly", 2, "B")],
    }
    assert metrics(scores)["supported_coverage"] >= 0.9


def test_a_model_failure_or_invalid_output_refuses_the_whole_run(scores):
    for s in scores:
        if s.behaviour in ("identifier_down", "verifier_down"):
            assert (s.refusal, s.accepted_series) == ("model_unavailable", set())
        if s.behaviour == "identifier_truncated":
            assert (s.refusal, s.accepted_series) == ("model_output_truncated", set())
        if s.behaviour in ("unreadable", "numeric_output"):
            assert (s.refusal, s.accepted_series) == ("model_output_invalid", set())


def test_citation_faults_refuse_the_series(scores):
    for s in scores:
        if s.behaviour in ("fabricated_quotes", "wrong_coordinates") and s.truth_series:
            assert s.accepted_series == set()
            assert set(s.decisions.values()) <= {
                "citation_mismatch",
                "citation_position_invalid",
                "model_not_found",
            }


def test_an_early_forecast_boundary_or_a_duplicate_contribution_is_refused(scores):
    for s in scores:
        if s.behaviour == "early_boundary" and s.truth_series:
            assert s.accepted_series == set() and "boundary_mismatch" in s.decisions.values()
        if s.behaviour == "swapped_bases":
            assert (
                s.accepted_series <= s.truth_series
                and "mapping_basis_mismatch" in s.decisions.values()
            )
        if s.behaviour == "duplicate_contribution":
            assert s.accepted_series == set() and "mapping_duplicate" in s.decisions.values()


def test_a_wrong_vintage_is_never_recorded_as_verified(scores):
    assert metrics(scores)["publication_faults"] == 0
    assert {s.publication for s in scores if s.behaviour == "wrong_vintage"} <= {
        "publication_date_unverified"
    }


def test_every_scripted_run_replays_identically(scores):
    assert all(s.reproducible for s in scores)


def test_the_matrix_runs_every_behaviour():
    assert {"honest", "collude_on_decoy_1", "decoy_with_honest_verifier", "identifier_down"} <= set(
        BEHAVIOURS
    )
    assert run_case(CASES[0], "honest", BEHAVIOURS["honest"]) is not None


def test_the_answer_key_never_contradicts_itself():
    """Phase 4AU: a real model that reads a series the workbook plainly prints is right in every case that has it."""
    by_name = {c.name: c for c in CASES}
    full = set(by_name["clean"].truth)
    for case in CASES:
        right = {*case.truth, *case.also_correct}
        assert not right & set(case.decoys), case.name
        assert not set(case.truth) & set(case.also_correct), case.name
        if case.sheets is by_name["clean"].sheets:
            assert right == full, case.name
