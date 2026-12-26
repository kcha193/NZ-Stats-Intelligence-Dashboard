"""Phase 4AS end to end: automatic storage of verified workbook figures, the internal view, revocation and the CLI.

Fictional workbooks and scripted local models only. The ANZ registry entry is used because the workbook path is
ANZ-only; every title, note and figure is invented.
"""

from __future__ import annotations

import json
import stat
from dataclasses import replace
from datetime import timedelta

import pytest

from nzstats.research.bank_analytics import HISTORY_UNVERIFIED
from nzstats.research.contract import ProviderError
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.local_model import FakeJsonModel
from nzstats.research.registry import LlmLocalWorkbook
from nzstats.research.table_ingest import auto_extract_version_tables, extract_version_tables
from nzstats.research.table_store import load_forecasts
from nzstats.research.table_view import CURRENT_INTERPRETERS, document_states
from nzstats.research.xlsx_llm import AUTONOMOUS_INTERPRETER_VERSION

from .conftest import NOW
from .test_table_ingest import artifacts  # noqa: F401  (fixture)
from .test_table_ingest import imported as pdf_imported
from .test_xlsx_llm import CPI_A, GDP_A, GDP_Q, UNEMP_Q, cite, proposal, verdict
from .test_xlsx_mapping_pipeline import ANZ_LEGEND, imported, manifest_for
from .test_xlsx_pipeline import (  # noqa: F401  (fixtures)
    LOCAL,
    _auto,
    _internal,
    env,
    no_network,
    stored_count,
)

FIGURES = 12  # GDP q/q and annual, CPI annual, unemployment: three bold quarters each


def anz_proposal(series_list=None, **kw):
    doc = json.loads(proposal(series_list, **kw))
    doc["attribution"]["evidence"] = [cite(2, "A13", ANZ_LEGEND)]
    return json.dumps(doc)


def models(series_list=None, *, verd=None, hosted=False):
    return (
        FakeJsonModel([anz_proposal(series_list)], model="local-identifier", hosted=hosted),
        FakeJsonModel([verd or verdict(series_list)], model="local-verifier", hosted=hosted),
    )


def auto(env, version, *, pair=None, **kw):  # noqa: F811
    identifier, verifier = pair or models()
    return auto_extract_version_tables(
        env.conn, version, env.artifacts, env.registry, NOW, identifier=identifier, verifier=verifier,
        run_dir=env.settings.data_dir / "research" / "llm-runs", isolate=False, **kw,
    )  # fmt: skip


def test_verified_figures_are_stored_with_no_confirmation(env):  # noqa: F811
    v, _ = imported(env)
    result = auto(env, v)
    assert (result.status, result.reason, result.forecasts) == ("stored", None, FIGURES)
    assert result.by_indicator == {"cpi_inflation": 3, "gdp": 6, "unemployment": 3}
    assert result.decisions == {"gdp:quarterly": "accepted", "gdp:annual": "accepted",
                                "cpi_inflation:annual": "accepted", "unemployment:quarterly": "accepted"}  # fmt: skip
    interpreter = env.conn.execute(
        "SELECT interpreter_version FROM research_table_extraction"
    ).fetchone()[0]
    assert interpreter == AUTONOMOUS_INTERPRETER_VERSION
    stored = load_forecasts(env.conn, v)
    assert len(stored) == FIGURES and {f.evidence["model_run"]["audit_sha256"] for f in stored} == {
        result.audit_sha256
    }
    assert {f.evidence["mapping_reviewer"] for f in stored} == {"model"}


def test_an_identical_second_run_is_unchanged(env):  # noqa: F811
    v, _ = imported(env)
    assert auto(env, v).status == "stored"
    assert auto(env, v).status == "unchanged" and stored_count(env) == 1


def test_the_same_decisions_on_a_later_day_are_unchanged(env):  # noqa: F811
    v, _ = imported(env)
    assert auto(env, v).status == "stored"
    later = auto_extract_version_tables(
        env.conn, v, env.artifacts, env.registry, NOW + timedelta(days=3), identifier=models()[0],
        verifier=models()[1], run_dir=env.settings.data_dir / "research" / "llm-runs", isolate=False,
    )  # fmt: skip
    assert later.status == "unchanged" and stored_count(env) == 1


def test_a_dry_run_writes_no_figures(env):  # noqa: F811
    v, _ = imported(env)
    result = auto(env, v, dry_run=True)
    assert (result.status, result.forecasts) == ("dry_run", FIGURES) and stored_count(env) == 0


def test_the_audit_file_is_private_and_named_by_its_hash(env):  # noqa: F811
    v, _ = imported(env)
    result = auto(env, v)
    run_dir = env.settings.data_dir / "research" / "llm-runs"
    (path,) = run_dir.iterdir()
    assert path.name == f"v{v}-{result.audit_sha256[:16]}.json"
    assert (
        stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(run_dir.stat().st_mode) == 0o700
    )
    audit = json.loads(path.read_text())
    assert audit["decisions"] == result.decisions and audit["workbook_sha256"]


def test_a_hosted_model_is_refused_before_any_request(env):  # noqa: F811
    v, _ = imported(env)
    pair = models(hosted=True)
    result = auto(env, v, pair=pair)
    assert (result.status, result.reason) == (
        "refused",
        "source permits local models only for its forecasts workbook",
    )
    assert pair[0].calls == [] and pair[1].calls == [] and stored_count(env) == 0


def test_without_the_workbook_approval_no_model_is_called(env):  # noqa: F811
    v, _ = imported(env)
    env.registry = {
        **env.registry,
        "anz": replace(env.registry["anz"], llm_local_workbook=LlmLocalWorkbook.DENIED),
    }
    pair = models()
    result = auto(env, v, pair=pair)
    assert (result.status, result.reason) == ("refused", "llm processing denied for this source")
    assert pair[0].calls == []


def test_a_pdf_is_never_given_to_a_model(conn, artifacts):  # noqa: F811
    registry, v = pdf_imported(conn, artifacts)
    pair = models()
    result = auto_extract_version_tables(
        conn, v, artifacts, registry, NOW, identifier=pair[0], verifier=pair[1],
        run_dir=artifacts.root.parent / "llm-runs", isolate=False,
    )  # fmt: skip
    assert result.status == "refused" and pair[0].calls == [] and pair[1].calls == []


def test_a_model_failure_stores_nothing_and_keeps_the_earlier_extraction(env):  # noqa: F811
    v, body = imported(env)
    raw = manifest_for(body)
    code = extract_version_tables(env.conn, v, env.artifacts, env.registry, NOW, isolate=False, dry_run=True,
                                  mapping=raw).candidate_hash8  # fmt: skip
    assert extract_version_tables(env.conn, v, env.artifacts, env.registry, NOW, isolate=False, mapping=raw,
                                  confirm=code).status == "stored"  # fmt: skip
    broken = (FakeJsonModel([ProviderError("timeout", retryable=True)]), FakeJsonModel([]))
    result = auto(env, v, pair=broken)
    assert (result.status, result.reason) == ("refused", "model_unavailable")
    assert stored_count(env) == 1
    assert (
        env.conn.execute("SELECT interpreter_version FROM research_table_extraction").fetchone()[0]
        == "xlsx-anz-4"
    )


def test_a_run_that_accepts_nothing_never_replaces_stored_figures(env):  # noqa: F811
    # Phase 4AT review: last-known-good figures survive a run whose models found nothing they could support.
    v, _ = imported(env)
    assert auto(env, v).status == "stored"
    nothing = {
        (s["indicator"], s["basis"]): {"verdict": "insufficient_evidence"}
        for s in (GDP_Q, GDP_A, CPI_A, UNEMP_Q)
    }
    result = auto(env, v, pair=models(verd=verdict(overrides=nothing)))
    assert (result.status, result.reason, result.forecasts) == (
        "refused",
        "no figure accepted; the earlier extraction stays current",
        0,
    )
    assert stored_count(env) == 1 and len(load_forecasts(env.conn, v)) == FIGURES


def test_a_stricter_gate_that_accepts_nothing_replaces_figures_an_older_gate_accepted(
    env,  # noqa: F811
    monkeypatch,
):
    # Last-known-good guards against a weak model, never against a stricter gate: an older gate's figures must go.
    import nzstats.research.xlsx_llm as gate

    v, _ = imported(env)
    with monkeypatch.context() as m:
        m.setattr(gate, "GATE_VERSION", "anz-gate-0")
        assert auto(env, v).status == "stored"
    nothing = {
        (s["indicator"], s["basis"]): {"verdict": "insufficient_evidence"}
        for s in (GDP_Q, GDP_A, CPI_A, UNEMP_Q)
    }
    result = auto(env, v, pair=models(verd=verdict(overrides=nothing)))
    assert (result.status, result.forecasts) == ("stored", 0) and load_forecasts(env.conn, v) == []


def test_a_run_that_accepts_nothing_is_stored_when_nothing_was_stored_before(env):  # noqa: F811
    v, _ = imported(env)
    nothing = {
        (s["indicator"], s["basis"]): {"verdict": "insufficient_evidence"}
        for s in (GDP_Q, GDP_A, CPI_A, UNEMP_Q)
    }
    result = auto(env, v, pair=models(verd=verdict(overrides=nothing)))
    assert (result.status, result.forecasts) == ("stored", 0) and stored_count(env) == 1


def test_unsupported_series_are_rejected_with_reasons_not_queued(env):  # noqa: F811
    v, _ = imported(env)
    over = {("gdp", "quarterly"): {"verdict": "insufficient_evidence"}}
    result = auto(env, v, pair=models(verd=verdict(overrides=over)))
    assert (
        result.status == "stored"
        and result.decisions["gdp:quarterly"] == "verifier_insufficient_evidence"
    )
    assert result.by_indicator == {"cpi_inflation": 3, "gdp": 3, "unemployment": 3}


def test_the_autonomous_interpreter_is_current_and_its_history_is_unverified():
    assert AUTONOMOUS_INTERPRETER_VERSION in CURRENT_INTERPRETERS
    assert AUTONOMOUS_INTERPRETER_VERSION in HISTORY_UNVERIFIED


def _forecasts(env):  # noqa: F811
    return _internal(env).get("/api/internal/bank-intelligence/forecasts", headers=LOCAL).json()


def test_stored_figures_reach_the_internal_view_once_each(env):  # noqa: F811
    v, _ = imported(env)
    auto(env, v)
    _auto(env)
    out = _forecasts(env)
    keys = [(f["forecast"]["indicator"], f["forecast"]["horizon"]) for f in out["forecasts"]]
    assert len(keys) == FIGURES and len(set(keys)) == FIGURES  # no duplicated series
    assert {f["forecast"]["institution"]["key"] for f in out["forecasts"]} == {"anz"}
    assert {f["forecast"]["unit"] for f in out["forecasts"]} == {"percent"}


def test_revoking_the_workbook_approval_withdraws_the_figures_without_deleting_them(env):  # noqa: F811
    v, _ = imported(env)
    auto(env, v)
    _auto(env)
    env.registry = {
        **env.registry,
        "anz": replace(env.registry["anz"], llm_local_workbook=LlmLocalWorkbook.DENIED),
    }
    assert _forecasts(env)["forecasts"] == []
    assert (
        len(load_forecasts(env.conn, v)) == FIGURES
    )  # immutable rows kept; restoring the approval restores the view


def test_revoking_the_workbook_approval_also_withdraws_the_reports_reading_state(env):  # noqa: F811
    v, _ = imported(env)
    auto(env, v)
    _auto(env)

    def state():
        allowlist = DraftAllowlist.model_validate_json(
            (env.settings.data_dir / "internal-drafts.json").read_text()
        )
        docs = document_states(env.conn, env.registry, allowlist, set())
        return {d.version_id: d.state for d in docs}[v]

    assert state() != "not_read"
    env.registry = {
        **env.registry,
        "anz": replace(env.registry["anz"], llm_local_workbook=LlmLocalWorkbook.DENIED),
    }
    assert state() == "not_read"


def test_rolling_back_to_the_owner_mapping_after_an_autonomous_run_is_refused(env):  # noqa: F811
    v, body = imported(env)
    raw = manifest_for(body)
    code = extract_version_tables(env.conn, v, env.artifacts, env.registry, NOW, isolate=False, dry_run=True,
                                  mapping=raw).candidate_hash8  # fmt: skip
    assert extract_version_tables(env.conn, v, env.artifacts, env.registry, NOW, isolate=False, mapping=raw,
                                  confirm=code).status == "stored"  # fmt: skip
    assert auto(env, v).status == "stored"
    again = extract_version_tables(env.conn, v, env.artifacts, env.registry, NOW, isolate=False, mapping=raw,
                                   confirm=code)  # fmt: skip
    assert (again.status, again.reason) == (
        "refused",
        "an older identical extraction exists; restore a backup to return to it",
    )


@pytest.mark.parametrize("series_list", [[GDP_Q, GDP_A, CPI_A, UNEMP_Q]])
def test_the_result_carries_no_workbook_text(env, series_list):  # noqa: F811
    v, _ = imported(env)
    result = auto(env, v, pair=models(series_list))
    text = repr(result)
    for word in (
        "Growth Tracker",
        "Real GDP",
        "CPI inflation",
        ANZ_LEGEND,
        "Unemployment rate in percent",
    ):
        assert word not in text


# --- CLI ----------------------------------------------------------------------------------------------------------

from nzstats.cli import main  # noqa: E402

from .test_xlsx_mapping_pipeline import WORKBOOK_TEXT, _cli_import  # noqa: E402

LLM_ENV = {
    "NZSTATS_TABLE_LLM_BASE_URL": "http://127.0.0.1:1234/v1",
    "NZSTATS_TABLE_LLM_MODEL": "local-identifier",
}


def _seam(monkeypatch, pair):
    import nzstats.research.cli as research_cli

    monkeypatch.setattr(research_cli, "_local_models", lambda settings: pair)


def test_tables_auto_stores_and_prints_only_counts_codes_and_hashes(
    env,  # noqa: F811
    tmp_path,
    monkeypatch,
    capsys,
):
    v = _cli_import(env, tmp_path, monkeypatch)
    for k, value in LLM_ENV.items():
        monkeypatch.setenv(k, value)
    _seam(monkeypatch, models())
    capsys.readouterr()
    assert main(["research", "tables", "auto", str(v)]) == 0
    out = capsys.readouterr().out
    assert f"version {v}: stored, 12 figures" in out
    assert "gdp:quarterly accepted" in out and "xlsx-anz-5-llm" in out and "local-verifier" in out
    assert not any(text in out for text in WORKBOOK_TEXT)


def test_tables_auto_without_a_configured_model_refuses(env, tmp_path, monkeypatch, capsys):  # noqa: F811
    v = _cli_import(env, tmp_path, monkeypatch)
    for k in LLM_ENV:
        monkeypatch.delenv(k, raising=False)
    capsys.readouterr()
    assert main(["research", "tables", "auto", str(v)]) == 2
    assert "autonomous extraction not configured" in capsys.readouterr().out


def test_tables_auto_refuses_a_non_loopback_endpoint(env, tmp_path, monkeypatch, capsys):  # noqa: F811
    v = _cli_import(env, tmp_path, monkeypatch)
    monkeypatch.setenv("NZSTATS_TABLE_LLM_BASE_URL", "http://localhost:1234/v1")
    monkeypatch.setenv("NZSTATS_TABLE_LLM_MODEL", "local-identifier")
    capsys.readouterr()
    assert main(["research", "tables", "auto", str(v)]) == 2
    assert "endpoint_not_loopback" in capsys.readouterr().out


def test_importing_the_workbook_runs_the_autonomous_pipeline_with_no_prompt(
    env,  # noqa: F811
    tmp_path,
    monkeypatch,
    capsys,
):
    for k, value in LLM_ENV.items():
        monkeypatch.setenv(k, value)
    _seam(monkeypatch, models())
    capsys.readouterr()
    _cli_import(env, tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert "stored, 12 figures" in out and not any(text in out for text in WORKBOOK_TEXT)


def test_importing_without_a_model_says_so_and_stores_no_figures(
    env,  # noqa: F811
    tmp_path,
    monkeypatch,
    capsys,
):
    for k in LLM_ENV:
        monkeypatch.delenv(k, raising=False)
    capsys.readouterr()
    _cli_import(env, tmp_path, monkeypatch)
    assert "autonomous extraction not configured" in capsys.readouterr().out
    assert stored_count(env) == 0


# --- Phase 4AU: the runtime is checked before the workbook is read ---------------------------------------------------


def _probe(monkeypatch, status):
    import nzstats.research.local_model as local_model

    monkeypatch.setattr(local_model, "probe_runtime", lambda settings: status)
    for k, value in LLM_ENV.items():
        monkeypatch.setenv(k, value)


@pytest.mark.parametrize("state", ["unavailable", "model_missing", "context_too_small"])
def test_a_runtime_that_is_not_ready_refuses_without_an_audit_file(
    env,  # noqa: F811
    tmp_path,
    monkeypatch,
    capsys,
    state,
):
    from nzstats.research.local_model import RuntimeStatus

    v = _cli_import(env, tmp_path, monkeypatch)
    _probe(monkeypatch, RuntimeStatus(state))
    capsys.readouterr()
    assert main(["research", "tables", "auto", str(v)]) == 2
    assert f"local runtime not ready ({state})" in capsys.readouterr().out
    assert stored_count(env) == 0


def test_tables_runtime_reports_the_state_and_context(env, monkeypatch, capsys):  # noqa: F811
    from nzstats.research.local_model import RuntimeStatus

    _probe(monkeypatch, RuntimeStatus("ready", 40960))
    assert main(["research", "tables", "runtime"]) == 0
    out = capsys.readouterr().out
    assert "ready" in out and "40960" in out and "local-identifier" in out
    _probe(monkeypatch, RuntimeStatus("unavailable"))
    assert main(["research", "tables", "runtime"]) == 1


def test_tables_runtime_without_configuration_says_how(env, monkeypatch, capsys):  # noqa: F811
    for k in LLM_ENV:
        monkeypatch.delenv(k, raising=False)
    assert main(["research", "tables", "runtime"]) == 2
    assert "NZSTATS_TABLE_LLM_BASE_URL" in capsys.readouterr().out
