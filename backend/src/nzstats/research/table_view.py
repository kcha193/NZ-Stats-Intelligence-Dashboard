"""Table-derived figures as bank forecasts (Phase 4AF): gated like the drafts, reconciled, evidence kept.

A stored table figure reaches the bank analytics only when everything the internal draft gate asks of an institution
and a document also holds here: the owner's automatic mode is on, the document is the current held copy of a bank
that is still permitted by the route it came in by, its content policy allows full text and its address is on an
allowed host. The figure must be a forecast (not an actual), have a number (a dash stays missing), and be the bank's
own (a "Source:" line naming someone else makes it a third party's).

Reconciliation against the bank's checked claims then decides, with fixed codes:
  * no counterpart                     -> used;
  * an exact match                     -> not added: the checked claim already states it, so it is one statement and is
                                          counted once (it is still reported as an exact match);
  * a different value                  -> used, so the analytics' own conflict rule leaves both out;
  * a rounding difference              -> the claim is kept and the table figure dropped (two precisions of one
                                          number would otherwise be a spurious conflict);
  * a unit, horizon or attribution difference, or no one-to-one match -> dropped; neither side is guessed.
Agreement of the two methods is never treated as proof of economic correctness.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from nzstats.research.api_models import EvidenceOut, ForecastOut, InstitutionOut
from nzstats.research.bank_forecast import (
    NormalizedForecast,
    adjustment_conflicts,
    canonical_label,
    derive_adjustment,
    derive_geography,
)
from nzstats.research.bank_view import ExcludedClaim
from nzstats.research.banks import ADAPTERS, BankAdapter, report_kind_of
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.public import allowed_document_url
from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION, is_statement_file
from nzstats.research.registry import FORECASTS_WORKBOOK, ContentPolicy, Institution
from nzstats.research.table_context import evidence_texts, stored_context_rejection
from nzstats.research.table_forecast import INTERPRETER_VERSION
from nzstats.research.table_reconcile import Reconciliation, reconcile
from nzstats.research.table_store import (
    StoredTableForecast,
    latest_interpreter,
    load_forecasts,
    load_rejections,
)
from nzstats.research.xlsx_anchor import ANCHORED_INTERPRETER_VERSION
from nzstats.research.xlsx_anz import INTERPRETER_VERSION as XLSX_INTERPRETER
from nzstats.research.xlsx_anz import MAPPED_INTERPRETER_VERSION as XLSX_MAPPED_INTERPRETER
from nzstats.research.xlsx_llm import AUTONOMOUS_INTERPRETER_VERSION

_VERSIONS = (
    "SELECT e.id AS extraction_id, e.interpreter_version, v.id AS version_id, v.title, v.acquisition, v.superseded_at, v.purged_at,"
    " p.canonical_url, p.published_on, p.current_version_id, p.duplicate_of_id, i.key AS institution"
    " FROM research_table_extraction e JOIN research_document_version v ON v.id = e.version_id"
    " JOIN research_publication p ON p.id = v.publication_id"
    " JOIN research_institution i ON i.id = p.institution_id"
    " WHERE e.id = (SELECT MAX(id) FROM research_table_extraction WHERE version_id = e.version_id)"
    " AND e.interpreter_version IN (?, ?, ?, ?, ?)"
    " ORDER BY v.id"
)
REFERENCE_KINDS = ("central_bank", "government")
_QUOTE_MAX = 300
# The current interpreter of each stored format: a PDF's tables (Phase 4AF) and ANZ's forecasts workbook (Phase 4AP),
# read without or with the owner's canonical series mapping (Phase 4AR).
# Phase 4AT adds the reader whose columns are proven by their own history; it uses no model and needs no such permission.
# Phase 4AS adds the autonomous, model-verified workbook interpreter; its figures need the workbook model permission.
CURRENT_INTERPRETERS = (
    INTERPRETER_VERSION, XLSX_INTERPRETER, XLSX_MAPPED_INTERPRETER, AUTONOMOUS_INTERPRETER_VERSION,
    ANCHORED_INTERPRETER_VERSION,
)  # fmt: skip
_UNRESOLVED = frozenset(
    {"units_mismatch", "horizon_mismatch", "attribution_mismatch", "ambiguous_or_unsupported"}
)


# Phase 4AH: every current, dated document, to tell whether its figures were read (see `document_states`) and which
# Statement is the newest (`newest_statements`). Extractions are left out on purpose: an unread document still counts.
_CURRENT_DOCUMENTS = (
    "SELECT v.id AS version_id, v.title, v.format, v.acquisition, v.superseded_at, v.purged_at,"
    " p.canonical_url, p.published_on, p.current_version_id, p.duplicate_of_id, i.key AS institution"
    " FROM research_publication p JOIN research_document_version v ON v.id = p.current_version_id"
    " JOIN research_institution i ON i.id = p.institution_id"
    " WHERE p.published_on IS NOT NULL ORDER BY v.id"
)
# A refused scenario cell is known not to be a central figure; every other refusal could be any measure.
_SCENARIO_CODES = frozenset({"scenario_table", "scenario_row", "scenario_column"})
DocumentStateName = Literal["read", "incomplete", "incomplete_scenario", "not_read"]


@dataclass(frozen=True)
class DocumentState:
    """Whether a bank's dated quarterly outlook report was read. Content-free: a key, ids, a date and a state."""

    institution_key: str
    version_id: int
    published_on: str
    state: DocumentStateName


def _shown(row: sqlite3.Row, inst: Institution | None, kinds: tuple[str, ...] = ("bank",)) -> bool:
    """The document-level conditions of the internal draft gate, for a document rather than a summary."""
    return (
        inst is not None
        and inst.kind in kinds
        and not row["purged_at"]
        and row["current_version_id"] == row["version_id"]
        and not row["superseded_at"]
        and row["duplicate_of_id"] is None
        and inst.content_policy is ContentPolicy.FULL_TEXT
        and inst.holds(row["acquisition"])
        and allowed_document_url(row["canonical_url"], inst)
    )


def _quote(f: StoredTableForecast) -> str:
    e = f.evidence
    text = f"{e.get('row_label', '')} | {' / '.join(e.get('header_texts', []))} | {e.get('cell_text', '')} | {' / '.join(e.get('unit_texts', []))} | {e.get('caption') or ''} | {e.get('document_title') or ''} | {' / '.join(e.get('notes', []))}"
    return text[:_QUOTE_MAX]


def _normalized(
    f: StoredTableForecast, row: sqlite3.Row, inst: Institution, adapters: Mapping[str, BankAdapter]
) -> NormalizedForecast:
    assert f.value is not None
    context = " ".join((f.evidence.get("document_title") or "", *evidence_texts(f.evidence)))
    adjustment = derive_adjustment(f.label, context)
    label = canonical_label(f.label, adjustment)
    # An undated workbook is dated by the one "as at" date its own sheet prints, and says so (Phase 4AT).
    as_at = f.evidence.get("as_at")
    dated_as_at = not row["published_on"] and isinstance(as_at, str)
    out = ForecastOut(
        summary_id=-f.extraction_id,  # negative: a table extraction, never a summary
        institution=InstitutionOut(key=inst.key, name=inst.name, kind=inst.kind),
        document_title=row["title"],
        published_on=as_at if dated_as_at else row["published_on"],
        indicator=f.indicator,
        indicator_label=label,
        horizon=f.horizon,
        value=float(f.value),
        unit=f.unit,
        direction="unclear",
        scenario=None,
        qualification=None,
        evidence=[EvidenceOut(section_ordinal=-1, page=f.page, quote=_quote(f))],
    )
    return NormalizedForecast(
        forecast=out,
        institution_key=inst.key,
        document_version_id=f.version_id,
        claim_path=f"tables[{f.extraction_id}:{f.ordinal}]",
        report_kind=report_kind_of(inst.key, row["canonical_url"], row["title"], adapters),
        forecast_author=inst.name,
        geography=derive_geography(f.indicator, f.label, f.horizon, f.unit),
        measure=f.label,
        adjustment=adjustment,
        adjustment_conflict=adjustment_conflicts(f.label, context),
        extraction_method="table",
        date_basis="as_at" if dated_as_at else "published",
        verifier_version=f.interpreter_version,
        raw_value=float(f.value),
    )


def table_forecasts(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    claims: list[NormalizedForecast],
    allowlist: DraftAllowlist,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> tuple[list[NormalizedForecast], list[ExcludedClaim], list[Reconciliation]]:
    """(usable figures, exclusions by fixed code, how each compares with the checked claims). Read-only."""
    if not allowlist.auto:  # the owner has not switched the automatic internal view on
        return [], [], []
    usable: list[NormalizedForecast] = []
    excluded: list[ExcludedClaim] = []
    recs: list[Reconciliation] = []
    for row in conn.execute(_VERSIONS, CURRENT_INTERPRETERS).fetchall():
        inst = registry.get(row["institution"])
        if not _shown(row, inst):
            continue
        assert inst is not None
        if row["interpreter_version"] == AUTONOMOUS_INTERPRETER_VERSION and inst.llm_refusal(
            hosted=False, acquisition=row["acquisition"], document=FORECASTS_WORKBOOK
        ):
            continue  # model-verified figures leave the view as soon as the workbook model permission is withdrawn
        stored = load_forecasts(conn, row["version_id"])
        mine = [c for c in claims if c.document_version_id == row["version_id"]]
        found = reconcile(stored, mine)
        recs.extend(found)
        cls_of = {tid: r.cls for r in found for tid in r.table_ids}
        by_id = {f.id: f for f in stored}
        conflicting_ids: set[int] = set()
        for r in found:
            figures = [by_id[tid] for tid in r.table_ids]
            if (
                r.note_code == "several_differing_readings"
                and len({f.value for f in figures}) > 1
                and len({f.unit for f in figures}) == 1
                and all(f.author_role == "author" for f in figures)
            ):
                conflicting_ids.update(r.table_ids)
        for f in stored:
            if f.kind != "forecast" or f.missing or f.value is None:
                continue
            path = f"tables[{f.extraction_id}:{f.ordinal}]"
            cls = cls_of.get(f.id, "no_counterpart")
            if cls == "exact_match":
                continue  # the checked claim already states it: one statement, counted once (see the module note)
            code = None
            if f.author_role == "third_party":
                code = "table_third_party"
            elif stored_context_rejection(f.label, f.evidence):
                code = "table_unresolved_reconciliation"
            elif cls == "rounding_difference":
                code = "reconciliation_rounding"
            elif cls in _UNRESOLVED and f.id not in conflicting_ids:
                code = "table_unresolved_reconciliation"
            if code is None:
                usable.append(_normalized(f, row, inst, adapters))
            else:
                excluded.append(ExcludedClaim(inst.key, -f.extraction_id, path, code, None))  # type: ignore[arg-type]
    return usable, excluded, recs


def held_statements(
    conn: sqlite3.Connection, registry: Mapping[str, Institution]
) -> list[tuple[sqlite3.Row, Institution]]:
    """Every held, dated Statement file of a reference institution that may be shown, in stored order."""
    out = []
    for row in conn.execute(_CURRENT_DOCUMENTS).fetchall():
        inst = registry.get(row["institution"])
        if inst is None or not _shown(row, inst, REFERENCE_KINDS):
            continue
        if row["format"] == "xlsx" and is_statement_file(row["canonical_url"]):
            out.append((row, inst))
    return out


def newest_statements(
    conn: sqlite3.Connection, registry: Mapping[str, Institution]
) -> dict[str, tuple[sqlite3.Row, Institution]]:
    """Each reference institution's newest held, dated Statement file that may be shown, by institution key.

    Chosen from the documents alone: whether its projections were read, refused or never tried plays no part. On one
    date the later stored version counts.
    """
    newest: dict[str, tuple[sqlite3.Row, Institution]] = {}
    for row, inst in held_statements(conn, registry):
        held = newest.get(inst.key)
        if held is None or row["published_on"] >= held[0]["published_on"]:
            newest[inst.key] = (row, inst)
    return newest


def reference_forecasts(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    allowlist: DraftAllowlist,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> list[NormalizedForecast]:
    """The projections of each reference institution's newest Statement (Phase 4AU): shown beside the banks, never one.

    Only the newest Statement counts, read or not. Nothing it leaves out, and nothing at all when it could not be read,
    is filled from an older one: that would show a forecast the institution has since replaced as if it still held it.
    """
    if not allowlist.auto:
        return []
    return [
        _normalized(f, row, inst, adapters)
        for row, inst in newest_statements(conn, registry).values()
        if latest_interpreter(conn, row["version_id"]) == RBNZ_INTERPRETER_VERSION
        for f in load_forecasts(conn, row["version_id"])
        if f.kind == "forecast"
        and not f.missing
        and f.value is not None
        and f.author_role == "author"
        and stored_context_rejection(f.label, f.evidence) is None
    ]


def _withdrawn(
    conn: sqlite3.Connection, version_id: int, row: sqlite3.Row, inst: Institution
) -> bool:
    """Whether the latest extraction is model-verified and the workbook model permission no longer allows it."""
    return latest_interpreter(conn, version_id) == AUTONOMOUS_INTERPRETER_VERSION and bool(
        inst.llm_refusal(hosted=False, acquisition=row["acquisition"], document=FORECASTS_WORKBOOK)
    )


def _table_state(
    conn: sqlite3.Connection, version_id: int, *, summary_read: bool
) -> DocumentStateName | Literal["stale"] | None:
    """What the latest table extraction says about a report: None when there is none (or it read nothing usable),
    `stale` when it was made by an older interpreter (its tables must be read again). An admitted summary preserves
    scenario refusals even when no own table figures survive; refusals alone do not count as a reading."""
    interpreter = latest_interpreter(conn, version_id)
    if interpreter is None:
        return None  # never extracted, or refused by the reader (which stores nothing)
    if interpreter not in CURRENT_INTERPRETERS:
        return "stale"
    codes = {r.code for r in load_rejections(conn, version_id)}
    own = [
        f
        for f in load_forecasts(conn, version_id)
        if f.kind == "forecast" and f.author_role == "author"
    ]
    if codes - _SCENARIO_CODES or any(f.missing for f in own):
        return "incomplete"  # a refused cell or a printed dash: which measure it was is not known, and not guessed
    if not own:
        return "incomplete_scenario" if codes and summary_read else None
    return "incomplete_scenario" if codes else "read"


def _identified(row: sqlite3.Row, inst: Institution | None) -> bool:
    """A bank's live, current, unique report, whether or not it may be shown."""
    return (
        inst is not None
        and inst.kind == "bank"
        and not row["purged_at"]
        and row["current_version_id"] == row["version_id"]
        and not row["superseded_at"]
        and row["duplicate_of_id"] is None
    )


def document_states(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    allowlist: DraftAllowlist,
    read_versions: set[int],
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> list[DocumentState]:
    """Each current, dated quarterly outlook report of a bank, and whether its figures were read. Read-only.

    `read_versions` are the versions with an admitted draft summary. A report is:
      * `incomplete` when its current table extraction refused a cell or printed an own forecast without a value (in
        either display mode: the refusal is a fact about the report);
      * `not_read` when it may not be shown (route, content policy or host), when its tables were read only by an
        older interpreter, or when nothing usable was read;
      * `incomplete_scenario` when only scenario cells were refused, `read` otherwise. Table figures count as read only
        in the owner's automatic mode, as for the figures themselves; without usable tables an admitted summary is the
        reading (Phase 4AE).
    Purged, superseded, duplicate and undated reports have no state.
    """
    out: list[DocumentState] = []
    for row in conn.execute(_CURRENT_DOCUMENTS).fetchall():
        inst = registry.get(row["institution"])
        if not _identified(row, inst):
            continue
        assert inst is not None
        if report_kind_of(inst.key, row["canonical_url"], row["title"], adapters) != "outlook":
            continue
        vid = int(row["version_id"])
        state: DocumentStateName
        if not _shown(
            row, inst
        ):  # checked first: an unshown report's tables are not read on every request
            out.append(DocumentState(inst.key, vid, row["published_on"], "not_read"))
            continue
        tables = _table_state(conn, vid, summary_read=vid in read_versions)
        if _withdrawn(conn, vid, row, inst):
            tables = "stale"  # model-verified tables whose workbook permission was withdrawn are not a reading
        if tables == "stale":
            state = "not_read"
        elif tables == "incomplete":
            state = "incomplete"
        elif tables is not None and allowlist.auto:
            state = tables
        elif vid in read_versions:
            state = "incomplete_scenario" if tables == "incomplete_scenario" else "read"
        else:
            state = "not_read"
        out.append(DocumentState(inst.key, vid, row["published_on"], state))
    return out
