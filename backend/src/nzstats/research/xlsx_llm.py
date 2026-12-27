"""Autonomous series identification for a bank's forecasts workbook (Phase 4AS, interpreter `xlsx-anz-5-llm`).

A local model stands where the owner's Phase 4AQ answers stood, and nowhere else. The identifier reads a structural
digest (`xlsx_llm_digest`: words and positions, no figures) and proposes one column for each canonical indicator and
basis. A separate verifier call judges each proposal and makes its own independent choice. Deterministic code then
decides, in this order, with one fixed code per refused series:

1. the proposal is self-consistent: one column per (indicator, basis), one entry per column, one block per indicator
   (`mapping_duplicate`);
2. the position exists (`selection_position_invalid`), and every quote is the exact text of its cell
   (`citation_position_invalid`, `citation_mismatch`), including the column's own title and header
   (`evidence_incomplete`);
3. the verifier fully supports it: verdict `supported`, every check `pass`, the same independent choice and no
   competing series (`verifier_*`, `model_disagreement`, `competing_series`); and no other forecast column prints
   the same block title and unit header (`competing_series`, decided from the cells whatever the models say);
4. the words the workbook prints agree: no component, core or sector measure (`not_headline`), GDP is not nominal
   (`gdp_not_real`), every label word is a plain headline or unit word (`label_not_plain_headline`), GDP prints its
   real basis (`gdp_real_unstated`), a sheet is editorial only when its name is a topic label, a unit is stated (`unit_unstated`, `unit_evidence_not_allowed`), the model's forecast start is
   the column's bold boundary (`boundary_mismatch`), and the forecasts are the publisher's (`attribution_*`).

When the two models disagree on a series, or a response does not parse, both are asked once more, and never again. A
series still in dispute is quarantined with its code. The second round settles only the disputed series: one accepted
in the first round but not chosen again at the same position, or first named in the second, is `unstable_selection`,
and one refused for any other reason stays refused.

Only the series that pass become a mapping (reviewer `model`). The unchanged `xlsx-anz-4` rules then read every
figure from its cell, and only listed columns may emit (`not_model_verified` otherwise). A model failure or a
second invalid response refuses the whole run, and nothing is emitted. A confidence number is never a verdict. The model
never writes anything: the caller stores what this returns.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from nzstats.research.contract import ProviderError
from nzstats.research.local_model import JsonModel
from nzstats.research.table_forecast import TableForecast
from nzstats.research.table_grid import Rejection
from nzstats.research.xlsx_anz import (
    _norm,
    _text_at,
    interpret_anz_workbook,
    mapping_from_positions,
)
from nzstats.research.xlsx_cells import WorkbookCells
from nzstats.research.xlsx_llm_digest import DIGEST_VERSION, workbook_digest
from nzstats.research.xlsx_llm_schema import (
    IDENTIFIER_PROMPT_VERSION,
    VERIFIER_PROMPT_VERSION,
    Citation,
    ModelOutputInvalid,
    Proposal,
    Selection,
    Verdicts,
    identifier_prompt,
    parse_proposal,
    parse_verdict,
    proposal_schema,
    verdict_schema,
    verifier_prompt,
)
from nzstats.research.xlsx_mapping import MappingRefused, column_number, parse_mapping

AUTONOMOUS_INTERPRETER_VERSION = "xlsx-anz-5-llm"
# 3: twins, plain headline words, printed real basis, editorial sheet names. 4: one retry, and a stable selection.
GATE_VERSION = "anz-gate-5"
_COMPONENT = re.compile(
    r"\b(?:core|trimmed|weighted\s+median|sectors?|sectoral|tradables?|non-?tradables?|excl(?:uding|udes?)?|"
    r"production|expenditure|per\s+capita|components?|contributions?|nominal\s+gdp\s+deflator)\b",
    re.IGNORECASE,
)
_NOMINAL = re.compile(r"\bnominal\b|\bcurrent\s+prices?\b", re.IGNORECASE)
_REAL = re.compile(r"\breal\b|\bconstant\s+prices?\b|\b(?:chain[- ])?volumes?\b", re.IGNORECASE)
# A model's pick is a plain headline only when every word of its block title and unit header is one of these: an
# indicator's own name, or a basis or unit word. "Trading partner GDP", "Potential GDP" or "Real GDP (pessimistic)"
# name GDP too, but are not NZ's headline series; precision first, so an unlisted word refuses the pick.
_HEADLINE_WORDS = frozenset(
    "real gdp gross domestic product cpi consumer consumers price prices index inflation unemployment rate official "
    "cash ocr nz new zealand headline total constant chain volume annual annually quarterly quarter average avg aa "
    "change chg growth q y qoq yoy aapc apc qpc pc percent per cent pct sa s seasonally adjusted year ended over on "
    "the of in a previous same period %".split()
)
# Words a data sheet's name may hold for a model to call it editorial (a topic label, not a scenario or a variant).
_TOPIC_WORDS = _HEADLINE_WORDS | frozenset(
    "growth prices labour labor market markets economy economic forecasts forecast outlook summary key indicators "
    "data interest rates activity tracker macro macroeconomic monetary policy employment table tables main and".split()
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+|%|\d+", text.casefold()))


def _twin_key(title: str, header: str) -> tuple[str, str]:
    """Case, spacing and punctuation do not make two labels different series."""
    return (
        re.sub(r"[^a-z0-9%]", "", title.casefold()),
        re.sub(r"[^a-z0-9%]", "", header.casefold()),
    )


_MONTHS = {m: i for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"), start=1)}  # fmt: skip
_MONTH = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|" \
         r"jun|jul|aug|sep|sept|oct|nov|dec)"  # fmt: skip
_DAY_MONTH_YEAR = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH}\.?,?\s+(\d{{4}})\b", re.IGNORECASE
)
_MONTH_DAY_YEAR = re.compile(
    rf"\b{_MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE
)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


@dataclass(frozen=True)
class AutonomousResult:
    forecasts: tuple[TableForecast, ...]
    rejections: tuple[Rejection, ...]
    decisions: dict[
        str, str
    ]  # "indicator:basis" (or "indicator") -> "accepted" or a fixed code; content-free
    publication: str  # verified | publication_date_unverified | not_stated
    refusal: str | None  # one fixed code when the whole run is refused
    mapping_sha256: str | None
    audit: dict[str, Any]  # holds workbook text: the owner's private audit file only, never printed
    audit_sha256: str


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _key(s: Selection) -> str:
    return f"{s.indicator}:{s.basis}" if s.status == "selected" else s.indicator


def _month(name: str) -> int:
    name = name.lower().rstrip(".")
    return next(n for full, n in _MONTHS.items() if full.startswith(name[:3]))


def dates_in(text: str) -> set[date]:
    """Every unambiguous calendar date the text prints (day-month-year, month-day-year, ISO); never a numeric d/m."""
    found: set[date] = set()
    for pattern, order in ((_DAY_MONTH_YEAR, "dmy"), (_MONTH_DAY_YEAR, "mdy"), (_ISO, "iso")):
        for m in pattern.finditer(text):
            try:
                if order == "dmy":
                    found.add(date(int(m[3]), _month(m[2]), int(m[1])))
                elif order == "mdy":
                    found.add(date(int(m[3]), _month(m[1]), int(m[2])))
                else:
                    found.add(date(int(m[1]), int(m[2]), int(m[3])))
            except ValueError:
                continue
    return found


class _Gate:
    def __init__(self, wb: WorkbookCells, digest: dict[str, Any]) -> None:
        self.wb = wb
        self.columns = {
            (sheet["sheet"], col["column"]): col
            for sheet in digest["sheets"]
            for col in sheet.get("columns", ())
            if col["block"] is not None
        }
        # Columns with a forecast tail, by their printed words: two with the same block title and unit header are
        # equally plausible series, whatever the models say (Phase 4AT, `competing_series`).
        self.labels = Counter(
            _twin_key(col["title"] or "", col["header"])
            for col in self.columns.values()
            if col["first_bold_date"] is not None
        )

    def citation(self, c: Citation) -> str | None:
        text = _text_at(self.wb, c.sheet, c.cell)
        if text is None:
            return "citation_position_invalid"
        return None if _norm(text) == _norm(c.quote) else "citation_mismatch"

    def check(self, s: Selection, proposal: Proposal, verdicts: Verdicts) -> str | None:
        col = self.columns.get((s.sheet, s.column))  # type: ignore[arg-type]
        if col is None or col["block"] != s.block:
            return "selection_position_invalid"
        for c in (*s.evidence, *([s.unit_evidence] if s.unit_evidence else [])):
            if code := self.citation(c):
                return code
        cited = {(c.sheet, c.cell) for c in s.evidence}
        needed = {(s.sheet, col["title_cell"])} | (
            {(s.sheet, col["header_cell"])} if col["header"] else set()
        )
        if not needed <= cited:
            return "evidence_incomplete"
        if code := _verifier_code(s, verdicts):
            return code
        if self.labels[_twin_key(col["title"] or "", col["header"])] > 1:
            return "competing_series"
        label = f"{col['title']} {col['header']}"
        if s.measure != "headline" or (
            s.indicator in ("gdp", "cpi_inflation") and _COMPONENT.search(label)
        ):
            return "not_headline"
        if s.indicator == "gdp" and (s.price_basis != "real" or _NOMINAL.search(label)):
            return "gdp_not_real"
        if not _words(label) <= _HEADLINE_WORDS:
            return "label_not_plain_headline"
        if s.indicator == "gdp" and not _REAL.search(label):
            return "gdp_real_unstated"  # a model's word "real" is not evidence; the label must print it
        if s.unit != "percent":
            return "unit_unstated"
        if s.unit_evidence is not None and s.indicator not in ("unemployment", "ocr"):
            return "unit_evidence_not_allowed"
        if s.unit_evidence is not None and s.unit_evidence.sheet != s.sheet:
            return "unit_evidence_not_allowed"
        if s.forecast_start != col["first_bold_date"] or not col["bold_contiguous"]:
            return "boundary_mismatch"
        if proposal.attribution != "publisher":
            return "attribution_not_publisher"
        for c in proposal.attribution_evidence:
            if code := self.citation(c):
                return code
        return None


def _verifier_code(s: Selection, verdicts: Verdicts) -> str | None:
    v = verdicts.verdicts.get((s.indicator, s.basis))
    if v is None or v.verdict == "insufficient_evidence":
        return "verifier_insufficient_evidence"
    if v.verdict == "contradicted":
        return "verifier_contradicted"
    if any(value != "pass" for value in v.checks.values()):
        return "verifier_check_failed"
    if v.independent_choice != (s.sheet, s.block, s.column):
        return "model_disagreement"
    if v.competing:
        return "competing_series"
    return None


def _duplicates(selected: Sequence[Selection]) -> set[str]:
    """Keys of every selection that clashes with another: a shared column, or one indicator from two blocks."""
    clash: set[str] = set()
    columns = Counter((s.sheet, s.column) for s in selected)
    blocks: dict[str, set[tuple[int | None, int | None]]] = {}
    for s in selected:
        blocks.setdefault(s.indicator, set()).add((s.sheet, s.block))
    for s in selected:
        if columns[(s.sheet, s.column)] > 1 or len(blocks[s.indicator]) > 1:
            clash.add(_key(s))
    return clash


def _publication(
    wb: WorkbookCells, proposal: Proposal, verdicts: Verdicts
) -> tuple[str, tuple[str, int, str] | None]:
    pub = proposal.publication
    if pub.status != "stated" or pub.evidence is None or pub.date is None:
        return "not_stated", None
    text = _text_at(wb, pub.evidence.sheet, pub.evidence.cell)
    if (
        verdicts.publication != "supported"
        or text is None
        or _norm(text) != _norm(pub.evidence.quote)
        or dates_in(text) != {date.fromisoformat(pub.date)}
    ):
        return "publication_date_unverified", None
    return "verified", (pub.date, pub.evidence.sheet, pub.evidence.cell)


def _call(
    model: JsonModel, prompt: tuple[str, str], schema: dict[str, Any]
) -> tuple[str | None, str | None]:
    """(response text, None) or (None, fixed whole-run code)."""
    try:
        return model.complete(*prompt, schema), None
    except ProviderError as exc:
        codes = {
            "output_truncated": "model_output_truncated",
            "input_too_large": "model_input_too_large",
        }
        return None, codes.get(exc.error_class, "model_unavailable")


def _finish(
    audit: dict[str, Any], *, refusal: str | None = None, forecasts=(), rejections=(), decisions=None,
    publication: str = "not_stated", mapping_sha256: str | None = None,
) -> AutonomousResult:  # fmt: skip
    audit = {**audit, "refusal": refusal, "decisions": dict(decisions or {}), "publication": publication,
             "mapping_sha256": mapping_sha256}  # fmt: skip
    audit_sha = _sha(json.dumps(audit, sort_keys=True, ensure_ascii=False, default=str))
    return AutonomousResult(
        tuple(forecasts), tuple(rejections), dict(decisions or {}), publication, refusal, mapping_sha256, audit,
        audit_sha,
    )  # fmt: skip


@dataclass(frozen=True)
class _Round:
    """One identifier call, one verifier call and the gate's decisions on them."""

    identifier: dict[str, Any]
    verifier: dict[str, Any]
    refusal: str | None = None
    proposal: Proposal | None = None
    verdicts: Verdicts | None = None
    decisions: dict[str, str] = field(default_factory=dict)
    accepted: tuple[Selection, ...] = ()


_RETRIED_REFUSALS = frozenset({"model_output_invalid"})


def _round(
    identifier: JsonModel,
    verifier: JsonModel,
    digest: dict[str, Any],
    gate: _Gate,
    *,
    publisher: str,
    disputed: Sequence[str] = (),
    again: bool = False,
) -> _Round:
    def said(text: str | None) -> dict[str, Any]:
        return {"response": text, "response_sha256": None if text is None else _sha(text)}

    prompt = identifier_prompt(digest, publisher=publisher, disputed=disputed, again=again)
    first, code = _call(identifier, prompt, proposal_schema(digest))
    if first is None:
        return _Round(said(first), said(None), code)
    try:
        proposal = parse_proposal(first)
    except ModelOutputInvalid as exc:
        return _Round(said(first), said(None), exc.code)
    second, code = _call(
        verifier,
        verifier_prompt(digest, proposal.raw, publisher=publisher),
        verdict_schema(proposal),
    )
    if second is None:
        return _Round(said(first), said(second), code)
    try:
        verdicts = parse_verdict(second)
    except ModelOutputInvalid as exc:
        return _Round(said(first), said(second), exc.code)
    decisions: dict[str, str] = {}
    clash = _duplicates([s for s in proposal.series if s.status == "selected"])
    accepted: list[Selection] = []
    for s in proposal.series:
        if s.status != "selected":
            decisions[_key(s)] = f"model_{s.status}"
        elif _key(s) in clash:
            decisions[_key(s)] = "mapping_duplicate"
        elif code := gate.check(s, proposal, verdicts):
            decisions[_key(s)] = code
        else:
            accepted.append(s)
    return _Round(said(first), said(second), None, proposal, verdicts, decisions, tuple(accepted))


def _stable(first: _Round, second: _Round) -> _Round:
    """The second round, limited to what it was asked to settle.

    It decides only the series that were in dispute. One accepted in the first round must be chosen again at the same
    position, one refused for any other reason keeps that refusal, and one first named here is not accepted. A first
    round that never produced decisions (an invalid response) limits nothing.
    """
    if first.refusal is not None:
        return second

    def at(s: Selection) -> tuple[int | None, int | None, str | None]:
        return s.sheet, s.block, s.column

    before = {_key(s): at(s) for s in first.accepted}
    now = {_key(s): at(s) for s in second.accepted}
    refused = {k: "unstable_selection" for k, position in before.items() if now.get(k) != position}
    for s in second.accepted:
        code = first.decisions.get(_key(s)) or first.decisions.get(s.indicator)
        if _key(s) not in before and code != "model_disagreement":
            refused[_key(s)] = code or "unstable_selection"
    return replace(
        second,
        decisions={**second.decisions, **dict(sorted(refused.items()))},
        accepted=tuple(s for s in second.accepted if _key(s) not in refused),
    )


def interpret_autonomously(
    wb: WorkbookCells,
    *,
    publisher_names: Sequence[str],
    document_title: str,
    workbook_sha256: str,
    identifier: JsonModel,
    verifier: JsonModel,
    run_on: date,
) -> AutonomousResult:
    digest = workbook_digest(wb)
    audit: dict[str, Any] = {
        "interpreter": AUTONOMOUS_INTERPRETER_VERSION, "gate": GATE_VERSION, "digest_version": DIGEST_VERSION,
        "workbook_sha256": workbook_sha256, "run_on": run_on.isoformat(), "digest": digest,
        "identifier": {"model": identifier.model, "prompt": IDENTIFIER_PROMPT_VERSION},
        "verifier": {"model": verifier.model, "prompt": VERIFIER_PROMPT_VERSION},
    }  # fmt: skip
    if digest["truncated"]:
        return _finish(audit, refusal="digest_truncated")
    gate = _Gate(wb, digest)
    publisher = publisher_names[0]
    result = _round(identifier, verifier, digest, gate, publisher=publisher)
    rounds = [result]
    disputed = sorted(k for k, code in result.decisions.items() if code == "model_disagreement")
    if result.refusal in _RETRIED_REFUSALS or disputed:
        again = _round(
            identifier, verifier, digest, gate, publisher=publisher, disputed=disputed, again=True
        )
        rounds.append(again)
        if again.refusal is None:
            result = _stable(result, again)
        # A second round that failed adds nothing: the first round's decisions, disputes included, stand.
    audit["rounds"] = len(rounds)
    audit["identifier"].update(rounds[-1].identifier)
    audit["verifier"].update(rounds[-1].verifier)
    if len(rounds) > 1:
        audit["first_round"] = {"identifier": rounds[0].identifier, "verifier": rounds[0].verifier,
                                "refusal": rounds[0].refusal, "decisions": rounds[0].decisions}  # fmt: skip
    if result.refusal or result.proposal is None or result.verdicts is None:
        return _finish(audit, refusal=result.refusal or "model_unavailable")
    proposal, verdicts = result.proposal, result.verdicts
    decisions, accepted = dict(result.decisions), list(result.accepted)
    publication, published = _publication(wb, proposal, verdicts)

    mapping = None
    if accepted:
        names = {sheet["sheet"]: sheet["name"] for sheet in digest["sheets"]}
        context = sorted({
            (s.sheet, "editorial" if proposal.sheets.get(s.sheet) == "editorial"
             and verdicts.sheets.get(s.sheet) == "supported" and _words(names.get(s.sheet, "")) <= _TOPIC_WORDS
             else "substantive")
            for s in accepted
        })  # fmt: skip
        try:
            raw = mapping_from_positions(
                wb, workbook_sha256=workbook_sha256, decided_on=run_on.isoformat(),
                series=[(s.indicator, s.sheet, s.block, s.column, s.basis) for s in accepted],  # type: ignore[misc]
                unit_evidence=None, sheet_context=context, published=published, reviewer="model",
                unit_evidence_for={s.indicator: (s.unit_evidence.sheet, s.unit_evidence.cell)
                                   for s in accepted if s.unit_evidence is not None},
            )  # fmt: skip
            mapping = parse_mapping(raw)
        except MappingRefused as exc:
            return _finish(audit, refusal=exc.code, decisions=decisions, publication=publication)
        audit["mapping"] = json.loads(raw)
    forecasts, rejections = interpret_anz_workbook(
        wb, publisher_names=publisher_names, document_title=document_title, workbook_sha256=workbook_sha256,
        mapping=mapping,
    )  # fmt: skip

    by_column = {(s.sheet, column_number(s.column)): s for s in accepted}  # type: ignore[arg-type]
    out_rejections = list(rejections)
    kept: list[TableForecast] = []
    unverified: set[tuple[int, int | None, int]] = set()
    contradicted: set[tuple[int, int]] = set()
    for f in forecasts:
        s = by_column.get((f.page, f.col))
        if s is None or "mapping_entry" not in f.evidence:
            unverified.add((f.page, f.table, f.col))
        elif f.author_role != "author":
            contradicted.add((f.page, f.col))
        else:
            kept.append(f)
    out_rejections += [
        Rejection("not_model_verified", p, t, None, c) for p, t, c in sorted(unverified)
    ]
    out_rejections += [Rejection("attribution_contradicted", p, by_column[(p, c)].block, None, c)
                       for p, c in sorted(contradicted)]  # fmt: skip
    kept = [f for f in kept if (f.page, f.col) not in contradicted]
    emitted = {(f.page, f.col) for f in kept}
    for (page, col), s in by_column.items():
        if (page, col) in contradicted:
            decisions[_key(s)] = "attribution_contradicted"
        elif (page, col) in emitted:
            decisions[_key(s)] = "accepted"
        else:
            decisions[_key(s)] = next(
                (r.code for r in rejections if r.page == page and r.col == col), "no_forecast_cells"
            )

    result = _finish(
        audit, forecasts=(), rejections=out_rejections, decisions=decisions, publication=publication,
        mapping_sha256=None if mapping is None else mapping.sha256,
    )  # fmt: skip
    model_run = {
        "identifier_model": identifier.model, "verifier_model": verifier.model,
        "identifier_prompt": IDENTIFIER_PROMPT_VERSION, "verifier_prompt": VERIFIER_PROMPT_VERSION,
        "digest": DIGEST_VERSION, "gate": GATE_VERSION, "identifier_sha256": audit["identifier"]["response_sha256"],
        "verifier_sha256": audit["verifier"]["response_sha256"], "verdict": "supported",
        "audit_sha256": result.audit_sha256,
    }  # fmt: skip
    if published is not None:
        model_run["publication"] = {
            "date": published[0],
            "sheet": published[1],
            "cell": published[2],
        }
    stamped = tuple(replace(f, evidence={**f.evidence, "model_run": model_run}) for f in kept)
    return replace(result, forecasts=stamped)
