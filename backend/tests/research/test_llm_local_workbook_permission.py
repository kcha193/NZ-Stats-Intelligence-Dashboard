"""Phase 4AS: the narrow local-model permission for a bank's manually imported forecasts workbook.

`llm_processing` stays `denied`, so PDFs, summaries and both display gates are unchanged. A separate, recorded
approval lets a loopback model read the forecasts workbook only, and only a copy the owner imported by hand.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from nzstats.research.registry import (
    FORECASTS_WORKBOOK,
    LlmLocalWorkbook,
    LlmProcessing,
    ManualImport,
    RegistryError,
    build_institution,
    load_registry,
)

BASE = {
    "name": "Fictional Bank",
    "kind": "bank",
    "allowed_hosts": ["www.fictional.example"],
    "review_status": "needs_review",
    "content_policy": "full_text",
    "terms_evidence": "direct",
    "manual_import": "approved",
    "manual_import_approved_by": "Owner",
    "manual_import_approved_on": "2026-11-15",
    "manual_import_note": "personal research",
}
APPROVAL = {
    "llm_local_workbook": "approved",
    "llm_local_workbook_approved_by": "Owner",
    "llm_local_workbook_approved_on": "2026-11-22",
    "llm_local_workbook_note": "local model, forecasts workbook only",
}


def bank(**kw):
    return build_institution("fictional", {**BASE, **APPROVAL, **kw})


def test_the_approval_lets_a_loopback_model_read_only_the_imported_workbook():
    inst = bank()
    assert inst.llm_local_workbook is LlmLocalWorkbook.APPROVED
    assert inst.llm_processing is LlmProcessing.DENIED
    assert inst.llm_refusal(hosted=False, acquisition="manual", document=FORECASTS_WORKBOOK) is None


def test_a_hosted_model_is_refused_for_the_workbook():
    assert (
        bank().llm_refusal(hosted=True, acquisition="manual", document=FORECASTS_WORKBOOK)
        == "source permits local models only for its forecasts workbook"
    )


@pytest.mark.parametrize(
    ("acquisition", "document"),
    [("crawl", FORECASTS_WORKBOOK), ("manual", None), (None, None), ("manual", "report")],
)
def test_every_other_document_or_route_is_still_refused(acquisition, document):
    assert bank().llm_refusal(hosted=False, acquisition=acquisition, document=document) == (
        "llm processing denied for this source"
    )


def test_display_levels_are_unchanged_by_the_workbook_approval():
    inst = bank()
    assert inst.display_level("manual").value == "none"
    assert inst.private_display_level("manual").value == "none"


def test_revoking_the_manual_import_withdraws_the_workbook_approval_too():
    revoked = replace(bank(), manual_import=ManualImport.DENIED)
    assert (
        revoked.llm_refusal(hosted=False, acquisition="manual", document=FORECASTS_WORKBOOK)
        is not None
    )


@pytest.mark.parametrize(
    "missing",
    ["llm_local_workbook_approved_by", "llm_local_workbook_approved_on", "llm_local_workbook_note"],
)
def test_the_approval_needs_a_recorded_decision(missing):
    with pytest.raises(RegistryError, match=missing):
        bank(**{missing: None})


def test_the_approval_needs_an_approved_manual_import():
    with pytest.raises(RegistryError, match="llm_local_workbook needs an approved manual import"):
        build_institution(
            "fictional",
            {**BASE, **APPROVAL, "manual_import": "denied", "manual_import_approved_by": None},
        )


def test_an_unknown_value_fails_closed():
    with pytest.raises(RegistryError, match="invalid llm_local_workbook"):
        bank(llm_local_workbook="maybe")


def test_the_default_is_denied():
    inst = build_institution("fictional", BASE)
    assert inst.llm_local_workbook is LlmLocalWorkbook.DENIED
    assert (
        inst.llm_refusal(hosted=False, acquisition="manual", document=FORECASTS_WORKBOOK)
        is not None
    )


def test_only_anz_holds_the_workbook_approval_in_the_shipped_registry():
    registry = load_registry()
    approved = {k for k, i in registry.items() if i.llm_local_workbook is LlmLocalWorkbook.APPROVED}
    assert approved == {"anz"}
    anz = registry["anz"]
    assert anz.llm_processing is LlmProcessing.DENIED
    assert anz.llm_local_workbook_approved_by == "Kevin Chang"
    assert anz.llm_local_workbook_approved_on == date(2026, 11, 22)
    assert "docs/phase-4as-autonomous-llm-extraction.md" in anz.llm_local_workbook_note
