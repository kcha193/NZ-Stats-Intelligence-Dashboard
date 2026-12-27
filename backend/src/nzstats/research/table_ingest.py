"""Read the figures out of a stored PDF version (Phase 4AF) or ANZ's forecasts workbook (Phase 4AP). Local and
offline: it never fetches and calls no model.

It needs only what holding and showing the document already needs (the route the version came in by is still
permitted, and the content policy allows full text), because it adds no processing destination: the bytes are the
copy already stored, parsed on this machine. A source that may not be held, or shown, yields nothing. Every refusal is
fixed wording. Re-running on the same document and interpreter is a no-op.

A workbook's figures are stored only with the owner's reconciliation: a dry run gives the candidates and an 8-character
code over exactly those candidates; the owner checks every one against the original workbook (in their own terminal)
and stores them with that code. A different code, or none, stores nothing.

The owner's canonical series mapping (Phase 4AR) is passed as the file's exact bytes. Any mapping failure refuses the
whole run with a fixed code; with a valid one, the extraction is stored as `xlsx-anz-4` under a digest of the cells and
the mapping, so a changed mapping is always a new extraction with its own confirmation code.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from nzstats.clock import AKL, from_utc_iso
from nzstats.domain import IngestError
from nzstats.research.banks import ADAPTERS, BankAdapter
from nzstats.research.extract import ExtractionLimits
from nzstats.research.local_model import JsonModel
from nzstats.research.registry import FORECASTS_WORKBOOK, ContentPolicy, Institution
from nzstats.research.table_forecast import TableForecast, interpret
from nzstats.research.table_grid import find_tables
from nzstats.research.table_store import (
    ExtractionSuperseded,
    latest_interpreter,
    load_forecasts,
    store_extraction,
)
from nzstats.research.table_words import extract_words, words_sha256
from nzstats.research.xlsx_anchor import (
    ANCHORED_INTERPRETER_VERSION,
    interpret_by_history,
    official_history,
)
from nzstats.research.xlsx_anz import INTERPRETER_VERSION as XLSX_INTERPRETER
from nzstats.research.xlsx_anz import MAPPED_INTERPRETER_VERSION as XLSX_MAPPED_INTERPRETER
from nzstats.research.xlsx_anz import interpret_anz_workbook, mapping_from_positions
from nzstats.research.xlsx_cells import cells_sha256, read_cells
from nzstats.research.xlsx_llm import (
    AUTONOMOUS_INTERPRETER_VERSION,
    GATE_VERSION,
    interpret_autonomously,
)
from nzstats.research.xlsx_llm_schema import IDENTIFIER_PROMPT_VERSION, VERIFIER_PROMPT_VERSION
from nzstats.research.xlsx_mapping import MappingRefused, parse_mapping
from nzstats.research.xlsx_review import review_lines
from nzstats.sources.artifacts import ArtifactStore, valid_rel

log = logging.getLogger(__name__)

_VERSION = (
    "SELECT v.id, v.title, p.canonical_url, v.format, v.fetched_at, v.purged_at, v.acquisition, i.key, a.path, a.sha256 AS raw_sha256"
    " FROM research_document_version v JOIN research_publication p ON p.id = v.publication_id"
    " JOIN research_institution i ON i.id = p.institution_id"
    " LEFT JOIN raw_artifact a ON a.id = v.raw_artifact_id WHERE v.id = ?"
)


@dataclass(frozen=True)
class TableIngestResult:
    status: Literal["stored", "unchanged", "dry_run", "refused"]
    reason: str | None = None
    forecasts: int = 0
    rejections: int = 0
    # How many rejections of each fixed code, sorted by code: content-free, so a dry run can say why tables gave nothing.
    rejection_codes: tuple[tuple[str, int], ...] = ()
    # Workbooks only: the reconciliation code over the candidates, and (dry run) the candidates for the owner's terminal.
    candidate_hash8: str | None = None
    candidates: tuple[TableForecast, ...] = ()
    mapping_sha256: str | None = None  # the owner's mapping applied (Phase 4AR), if any


_SUPERSEDED = "an older identical extraction exists; restore a backup to return to it"


def _refused(reason: str) -> TableIngestResult:
    return TableIngestResult("refused", reason)


# The source and series whose workbook layout the one workbook interpreter was built for.
_WORKBOOK_SOURCE, _WORKBOOK_SERIES = "anz", "forecasts_workbook"


def candidate_hash8(
    forecasts: tuple[TableForecast, ...] | list[TableForecast], *, mapping_sha256: str | None = None
) -> str:
    """8 hex characters over every candidate's cell, identity, printed text and value: what the owner reconciles.

    With the owner's mapping (Phase 4AR), the code also covers the interpreter `xlsx-anz-4` and the mapping's hash,
    so a changed mapping always needs a new reconciliation. Without one, the code is unchanged from `xlsx-anz-3`.
    """
    canonical = [
        [f.page, f.table, f.row, f.col, f.indicator, f.label, f.period_text, f.horizon, f.kind, f.unit, f.raw_text,
         None if f.value is None else str(f.value), f.missing, f.author_role, f.evidence.get("workbook_sha256")]
        for f in forecasts
    ]  # fmt: skip
    payload = (
        [XLSX_INTERPRETER, canonical]
        if mapping_sha256 is None
        else [XLSX_MAPPED_INTERPRETER, mapping_sha256, canonical]
    )
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()[:8]


def version_refusal(
    row: sqlite3.Row | None, registry: Mapping[str, Institution]
) -> tuple[str | None, Institution | None]:
    """(why this version's table figures may not be read or shown, the institution); (None, inst) when they may."""
    if row is None:
        return "unknown version", None
    if row["purged_at"]:
        return "purged", None
    inst = registry.get(row["key"])
    if inst is None:
        return "unknown institution", None
    if not inst.holds(row["acquisition"]):
        return "source not permitted", inst
    if inst.content_policy is not ContentPolicy.FULL_TEXT:
        return "content policy does not allow full text", inst
    return None, inst


def _checked_version(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    adapters: Mapping[str, BankAdapter],
) -> tuple[str | None, sqlite3.Row | None, Institution | None, bytes | None]:
    """(refusal, row, institution, verified raw bytes): every check before a stored document's tables are read."""
    row = conn.execute(_VERSION, (version_id,)).fetchone()
    reason, inst = version_refusal(row, registry)
    if reason or inst is None:
        return reason or "unknown institution", None, None, None
    if row["format"] not in ("pdf", "xlsx"):
        return "not a pdf or workbook", None, None, None
    if row["format"] == "xlsx":
        adapter = adapters.get(inst.key) if inst.key == _WORKBOOK_SOURCE else None
        series = adapter.series_of(row["canonical_url"], "") if adapter else None
        if adapter is None:
            return "no workbook interpreter for this source", None, None, None
        if series is None or series.key != _WORKBOOK_SERIES:
            return "not the ANZ forecasts workbook", None, None, None
    if not row["path"] or not valid_rel(row["path"]) or not artifacts.exists(row["path"]):
        return "raw copy unavailable", None, None, None
    body = (artifacts.root / row["path"]).read_bytes()
    if hashlib.sha256(body).hexdigest() != row["raw_sha256"]:
        return "raw copy does not match the stored version", None, None, None
    return None, row, inst, body


def review_version_workbook(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    *,
    isolate: bool | None = None,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> tuple[str | None, list[str]]:
    """(refusal, lines) of the owner's series review (`xlsx_review`). The lines hold workbook text: terminal only."""
    reason, row, inst, body = _checked_version(conn, version_id, artifacts, registry, adapters)
    if reason or row is None or inst is None or body is None:
        return reason or "unknown institution", []
    if row["format"] != "xlsx":
        return "not a workbook", []
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning("workbook review refused for version %s: %s", version_id, exc.error_class.value)
        return f"workbook could not be read ({exc})", []
    names = (inst.name, inst.key, inst.name.removesuffix(" New Zealand"))
    return None, review_lines(
        wb,
        publisher_names=names,
        document_title=_document_title(row),
        workbook_sha256=row["raw_sha256"],
    )


def map_version_workbook(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    *,
    decided_on: str,
    series: list[tuple[str, int, int, str, str]],
    unit_evidence: tuple[int, str] | None,
    sheet_context: list[tuple[int, str]],
    published: tuple[str, int, str] | None,
    isolate: bool | None = None,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> tuple[str | None, bytes]:
    """(refusal, mapping file bytes) built from the owner's positions (`xlsx_anz.mapping_from_positions`).

    The same version, permission and raw-hash checks as extraction. The bytes hold workbook text: they are written to
    the owner's file and never printed."""
    reason, row, _inst, body = _checked_version(conn, version_id, artifacts, registry, adapters)
    if reason or row is None or body is None:
        return reason or "unknown institution", b""
    if row["format"] != "xlsx":
        return "not a workbook", b""
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning(
            "workbook mapping refused for version %s: %s", version_id, exc.error_class.value
        )
        return f"workbook could not be read ({exc})", b""
    try:
        raw = mapping_from_positions(
            wb, workbook_sha256=row["raw_sha256"], decided_on=decided_on, series=series,
            unit_evidence=unit_evidence, sheet_context=sheet_context, published=published,
        )  # fmt: skip
    except MappingRefused as exc:
        return exc.code, b""
    return None, raw


def extract_version_tables(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    dry_run: bool = False,
    isolate: bool | None = None,
    confirm: str | None = None,
    mapping: bytes | None = None,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> TableIngestResult:
    reason, row, inst, body = _checked_version(conn, version_id, artifacts, registry, adapters)
    if reason or row is None or inst is None or body is None:
        return _refused(reason or "unknown institution")
    if row["format"] == "xlsx":
        return _extract_workbook(conn, version_id, row, inst, body, now, dry_run=dry_run, isolate=isolate,
                                 confirm=confirm, mapping=mapping)  # fmt: skip
    if mapping is not None:
        return _refused("a mapping applies only to the ANZ forecasts workbook")
    try:
        words = extract_words(body, ExtractionLimits(), isolate=isolate)
    except IngestError as exc:
        log.warning(
            "table extraction refused for version %s: %s", version_id, exc.error_class.value
        )
        return _refused(f"pdf could not be read ({exc})")
    tables, grid_rejections = find_tables(words)
    names = (inst.name, inst.key, inst.name.removesuffix(" New Zealand"))
    forecasts, rejections = interpret(
        tables, publisher_names=names, document_title=_document_title(row)
    )
    rejections = (*grid_rejections, *rejections)
    codes = tuple(sorted(Counter(r.code for r in rejections).items()))
    if dry_run:
        return TableIngestResult("dry_run", None, len(forecasts), len(rejections), codes)
    try:
        stored = store_extraction(
            conn, version_id, now, forecasts, rejections, words_sha256=words_sha256(words)
        )
    except ExtractionSuperseded:
        return _refused(_SUPERSEDED)
    except sqlite3.IntegrityError:
        # The only refusal the schema makes here is a purge that landed while the (slow) parse ran.
        log.warning("table figures for version %s were refused by the store", version_id)
        return _refused("purged")
    status = "stored" if stored is not None else "unchanged"
    return TableIngestResult(status, None, len(forecasts), len(rejections), codes)


def _document_title(row: sqlite3.Row) -> str:
    # Ingestion uses the URL basename when neither metadata nor the owner names a document. That generated fallback
    # is not a statement about its scope.
    fallback = (
        urlsplit(row["canonical_url"]).path.rstrip("/").rsplit("/", 1)[-1] or row["canonical_url"]
    )
    return row["title"] if row["title"] != fallback else ""


def _extract_workbook(
    conn: sqlite3.Connection,
    version_id: int,
    row: sqlite3.Row,
    inst: Institution,
    body: bytes,
    now: datetime,
    *,
    dry_run: bool,
    isolate: bool | None,
    confirm: str | None,
    mapping: bytes | None,
) -> TableIngestResult:
    try:
        reviewed = None if mapping is None else parse_mapping(mapping)
    except MappingRefused as exc:
        return _refused(exc.code)
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning(
            "workbook extraction refused for version %s: %s", version_id, exc.error_class.value
        )
        return _refused(f"workbook could not be read ({exc})")
    names = (inst.name, inst.key, inst.name.removesuffix(" New Zealand"))
    try:
        forecasts, rejections = interpret_anz_workbook(
            wb,
            publisher_names=names,
            document_title=_document_title(row),
            workbook_sha256=row["raw_sha256"],
            mapping=reviewed,
        )
    except MappingRefused as exc:
        return _refused(exc.code)
    mapping_sha256 = None if reviewed is None else reviewed.sha256
    codes = tuple(sorted(Counter(r.code for r in rejections).items()))
    code = candidate_hash8(forecasts, mapping_sha256=mapping_sha256)
    if dry_run:
        return TableIngestResult(
            "dry_run", None, len(forecasts), len(rejections), codes, code, forecasts, mapping_sha256
        )
    if confirm is None:
        return _refused(
            "owner reconciliation required: run --dry-run --list in your own terminal, then --confirm"
        )
    if confirm != code:
        return _refused("confirmation does not match the current candidates")
    digest = cells_sha256(wb)
    if mapping_sha256 is not None:  # the input is the cells and the reviewed mapping together
        digest = hashlib.sha256(f"{digest}:{mapping_sha256}".encode()).hexdigest()
    try:
        stored = store_extraction(
            conn, version_id, now, forecasts, rejections, words_sha256=digest,
            interpreter_version=XLSX_INTERPRETER if reviewed is None else XLSX_MAPPED_INTERPRETER,
        )  # fmt: skip
    except ExtractionSuperseded:
        return _refused(_SUPERSEDED)
    except sqlite3.IntegrityError:
        log.warning("workbook figures for version %s were refused by the store", version_id)
        return _refused("purged")
    status = "stored" if stored is not None else "unchanged"
    return TableIngestResult(
        status, None, len(forecasts), len(rejections), codes, code, (), mapping_sha256
    )


# ---- Phase 4AS: autonomous extraction (interpreter `xlsx-anz-5-llm`) ----------------------------------------------


@dataclass(frozen=True)
class AutoIngestResult:
    """Content-free outcome of an autonomous run: counts, fixed codes, model ids and hashes. Never workbook text."""

    status: Literal["stored", "unchanged", "dry_run", "refused"]
    reason: str | None = None
    forecasts: int = 0
    rejections: int = 0
    rejection_codes: tuple[tuple[str, int], ...] = ()
    by_indicator: dict[str, int] = field(default_factory=dict)
    decisions: dict[str, str] = field(default_factory=dict)
    tracks: dict[str, str] = field(
        default_factory=dict
    )  # earlier vintages a Statement restates (Phase 4AV)
    publication: str | None = None
    mapping_sha256: str | None = None
    audit_sha256: str | None = None
    identifier_model: str | None = None
    verifier_model: str | None = None


_PROVEN_STAYS = "figures proven against official history stay current"
_OWNER_STAYS = "the owner's confirmed figures stay current"
_NOTHING_PROVEN = "no column's history matches an official series"
_NOTHING_ACCEPTED = "no figure accepted; the earlier extraction stays current"


def _last_known_good(stored: list) -> bool:
    gates = {(f.evidence.get("model_run") or {}).get("gate") for f in stored}
    return bool(stored) and gates <= {
        None,
        GATE_VERSION,
    }  # None: the owner's mapping, no model involved


def _write_audit(run_dir: Path, version_id: int, audit: dict, audit_sha256: str) -> None:
    """The run's private record (it holds workbook text): mode 0600 in a 0700 directory, never overwritten."""
    run_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(run_dir, 0o700)
    path = run_dir / f"v{version_id}-{audit_sha256[:16]}.json"
    body = json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True, default=str).encode()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return  # the same audit hash: the identical record is already there
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)


def auto_extract_version_tables(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    identifier: JsonModel,
    verifier: JsonModel,
    run_dir: Path,
    dry_run: bool = False,
    isolate: bool | None = None,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> AutoIngestResult:
    """Identify, verify and store a forecasts workbook's figures with no owner step (`xlsx_llm`).

    Every check that guards extraction applies first, then the document-scoped model permission: a hosted model, a
    PDF or a version without the workbook approval is refused before any model is called. Figures are stored only
    when the deterministic gate accepted them; a model or gate failure stores nothing and leaves the latest
    extraction as it was. The model never writes: this function does, inside the store's own transaction.
    """
    models = {"identifier_model": identifier.model, "verifier_model": verifier.model}
    if latest_interpreter(conn, version_id) == ANCHORED_INTERPRETER_VERSION:
        return AutoIngestResult("refused", _PROVEN_STAYS, **models)
    reason, row, inst, body = _checked_version(conn, version_id, artifacts, registry, adapters)
    if reason or row is None or inst is None or body is None:
        return AutoIngestResult("refused", reason or "unknown institution", **models)
    if row["format"] != "xlsx":
        return AutoIngestResult(
            "refused", "autonomous extraction reads only the forecasts workbook", **models
        )
    refusal = inst.llm_refusal(
        hosted=identifier.hosted or verifier.hosted,
        acquisition=row["acquisition"],
        document=FORECASTS_WORKBOOK,
    )
    if refusal:
        return AutoIngestResult("refused", refusal, **models)
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning(
            "autonomous extraction refused for version %s: %s", version_id, exc.error_class.value
        )
        return AutoIngestResult("refused", f"workbook could not be read ({exc})", **models)
    names = (inst.name, inst.key, inst.name.removesuffix(" New Zealand"))
    result = interpret_autonomously(
        wb, publisher_names=names, document_title=_document_title(row), workbook_sha256=row["raw_sha256"],
        identifier=identifier, verifier=verifier, run_on=now.date(),
    )  # fmt: skip
    _write_audit(run_dir, version_id, result.audit, result.audit_sha256)
    summary = {
        "forecasts": len(result.forecasts), "rejections": len(result.rejections),
        "rejection_codes": tuple(sorted(Counter(r.code for r in result.rejections).items())),
        "by_indicator": dict(sorted(Counter(f.indicator for f in result.forecasts).items())),
        "decisions": result.decisions, "publication": result.publication, "mapping_sha256": result.mapping_sha256,
        "audit_sha256": result.audit_sha256, **models,
    }  # fmt: skip
    if result.refusal:
        return AutoIngestResult("refused", result.refusal, **summary)
    if dry_run:
        return AutoIngestResult("dry_run", None, **summary)
    if not result.forecasts and _last_known_good(load_forecasts(conn, version_id)):
        # A run that accepted nothing (a weaker model, a broken server) never hides figures the same gate, or the
        # owner's reviewed mapping, accepted. A newer, stricter gate's empty run does replace an older gate's figures.
        return AutoIngestResult("refused", _NOTHING_ACCEPTED, **summary)
    # The input is the cells, the accepted mapping (without its run date), and the models, prompts and gate that
    # produced it. Response wording and the day are not part of it, so a rerun reaching the same decisions is
    # `unchanged`.
    mapping = {k: v for k, v in result.audit.get("mapping", {}).items() if k != "decided_on"}
    identity = ":".join((
        cells_sha256(wb), hashlib.sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest() if mapping
        else "none", identifier.model, verifier.model, IDENTIFIER_PROMPT_VERSION, VERIFIER_PROMPT_VERSION, GATE_VERSION,
    ))  # fmt: skip
    try:
        stored = store_extraction(
            conn, version_id, now, result.forecasts, result.rejections,
            words_sha256=hashlib.sha256(identity.encode()).hexdigest(),
            interpreter_version=AUTONOMOUS_INTERPRETER_VERSION,
        )  # fmt: skip
    except ExtractionSuperseded:
        return AutoIngestResult("refused", _SUPERSEDED, **summary)
    except sqlite3.IntegrityError:
        log.warning("autonomous figures for version %s were refused by the store", version_id)
        return AutoIngestResult("refused", "purged", **summary)
    return AutoIngestResult("stored" if stored is not None else "unchanged", None, **summary)


# ---- Phase 4AT: columns proven by their own history (interpreter `xlsx-anz-6-anchored`) -----------------------------


def anchor_extract_version_tables(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    dry_run: bool = False,
    isolate: bool | None = None,
    adapters: Mapping[str, BankAdapter] = ADAPTERS,
) -> AutoIngestResult:
    """Store the forecasts of every workbook column whose history reproduces an official series (`xlsx_anchor`).

    No model, no owner step and no request: the workbook is read under the same local, deterministic permission as
    `extract_version_tables`, and compared with the Stats NZ vintages stored when the document was imported. A run that
    proves nothing stores nothing, and figures the owner confirmed are never replaced.
    """
    reason, row, inst, body = _checked_version(conn, version_id, artifacts, registry, adapters)
    if reason or row is None or inst is None or body is None:
        return AutoIngestResult("refused", reason or "unknown institution")
    if row["format"] != "xlsx":
        return AutoIngestResult("refused", "history matching reads only the forecasts workbook")
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning(
            "history matching refused for version %s: %s", version_id, exc.error_class.value
        )
        return AutoIngestResult("refused", f"workbook could not be read ({exc})")
    result = interpret_by_history(
        wb, official=official_history(conn, row["fetched_at"]), document_title=_document_title(row),
        publisher_names=(inst.name, inst.key, inst.name.removesuffix(" New Zealand")),
        workbook_sha256=row["raw_sha256"], run_on=from_utc_iso(row["fetched_at"]).astimezone(AKL).date(),
    )  # fmt: skip
    summary = {
        "forecasts": len(result.forecasts), "rejections": len(result.rejections),
        "rejection_codes": tuple(sorted(Counter(r.code for r in result.rejections).items())),
        "by_indicator": dict(sorted(Counter(f.indicator for f in result.forecasts).items())),
        "decisions": result.decisions, "mapping_sha256": result.mapping_sha256,
    }  # fmt: skip
    if not result.forecasts:
        return AutoIngestResult("refused", _NOTHING_PROVEN, **summary)
    if latest_interpreter(conn, version_id) in (XLSX_INTERPRETER, XLSX_MAPPED_INTERPRETER):
        return AutoIngestResult("refused", _OWNER_STAYS, **summary)
    if dry_run:
        return AutoIngestResult("dry_run", None, **summary)
    # The input is the cells and what each column was proven to be. Which stored release proved it is evidence, not
    # input: a rerun after an unrelated vintage arrives is `unchanged`.
    proven = sorted(
        {(f.page, f.col, f.evidence["history_anchor"]["measure"]) for f in result.forecasts}
    )
    identity = json.dumps([ANCHORED_INTERPRETER_VERSION, cells_sha256(wb), proven])
    try:
        stored = store_extraction(
            conn, version_id, now, result.forecasts, result.rejections,
            words_sha256=hashlib.sha256(identity.encode()).hexdigest(),
            interpreter_version=ANCHORED_INTERPRETER_VERSION,
        )  # fmt: skip
    except ExtractionSuperseded:
        return AutoIngestResult("refused", _SUPERSEDED, **summary)
    except sqlite3.IntegrityError:
        log.warning("proven figures for version %s were refused by the store", version_id)
        return AutoIngestResult("refused", "purged", **summary)
    return AutoIngestResult("stored" if stored is not None else "unchanged", None, **summary)
