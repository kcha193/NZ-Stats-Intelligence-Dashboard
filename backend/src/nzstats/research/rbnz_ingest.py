"""The Monetary Policy Statement data file as a stored document, and its projections as table figures (Phase 4AU).

Two routes hold the file, each under its own approval in the registry: a copy the owner saved (`research import rbnz`,
approved) and the collector below, which runs only while the registry approves automated access. Reading the figures is
local either way: no model, no request. The read is repeated when it could give more, because a Statement can arrive
before the dashboard holds the Stats NZ release or the policy rate that proves one of its columns.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime, time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from nzstats.clock import AKL, to_utc_iso
from nzstats.domain import IngestError
from nzstats.ocr.collect import WORKBOOK_TYPES, allowed_url
from nzstats.ocr.source import HOST, STATEMENT_PREFIX
from nzstats.ocr.store import current_ocr
from nzstats.research import store
from nzstats.research.dates import PublishedDate
from nzstats.research.discover import Candidate
from nzstats.research.ingest import store_document
from nzstats.research.manual_import import _extract_xlsx
from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION, interpret_projections
from nzstats.research.registry import Institution
from nzstats.research.table_ingest import _VERSION, AutoIngestResult, version_refusal
from nzstats.research.table_store import (
    ExtractionSuperseded,
    latest_interpreter,
    load_rejections,
    store_extraction,
)
from nzstats.research.xlsx_anchor import official_history
from nzstats.research.xlsx_cells import cells_sha256, read_cells
from nzstats.sources.artifacts import ArtifactStore, valid_rel
from nzstats.sources.fetcher import Fetcher
from nzstats.store.db import transaction

log = logging.getLogger(__name__)

KEY = "rbnz"
FILES_PREFIX = "/-/media/project/sites/rbnz/files/publications/monetary-policy-statements/"
# Refusals that end by themselves once the dashboard holds the figures the Bank had on the day.
_WAITING = frozenset({"official_history_missing", "official_history_stale"})


def is_statement_file(url: str) -> bool:
    parts = urlsplit(url)
    return parts.netloc == HOST and parts.path.startswith(FILES_PREFIX) and parts.path.endswith(".xlsx")  # fmt: skip


def extract_statement(
    conn: sqlite3.Connection,
    version_id: int,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    dry_run: bool = False,
    isolate: bool | None = None,
) -> AutoIngestResult:
    """Store the projections of one held Statement file that its own history proves. Counts and fixed codes only."""
    row = conn.execute(_VERSION, (version_id,)).fetchone()
    reason, inst = version_refusal(row, registry)
    if reason or inst is None:
        return AutoIngestResult("refused", reason or "unknown institution")
    if inst.key != KEY or row["format"] != "xlsx" or not is_statement_file(row["canonical_url"]):
        return AutoIngestResult("refused", "not a Monetary Policy Statement data file")
    published = conn.execute(
        "SELECT p.published_on FROM research_publication p JOIN research_document_version v"
        " ON v.publication_id = p.id WHERE v.id = ?", (version_id,),
    ).fetchone()[0]  # fmt: skip
    if not published:
        return AutoIngestResult("refused", "the Statement has no publication date")
    if not row["path"] or not valid_rel(row["path"]) or not artifacts.exists(row["path"]):
        return AutoIngestResult("refused", "raw copy unavailable")
    body = (artifacts.root / row["path"]).read_bytes()
    if hashlib.sha256(body).hexdigest() != row["raw_sha256"]:
        return AutoIngestResult("refused", "raw copy does not match the stored version")
    try:
        wb = read_cells(body, isolate=isolate)
    except IngestError as exc:
        log.warning("statement file %s could not be read: %s", version_id, exc.error_class.value)
        return AutoIngestResult("refused", f"workbook could not be read ({exc})")
    published_on = date.fromisoformat(published)
    as_of = to_utc_iso(datetime.combine(published_on, time(23, 59, 59), tzinfo=AKL))
    rate = current_ocr(conn)
    result = interpret_projections(
        wb, official=official_history(conn, as_of), published_on=published_on, workbook_sha256=row["raw_sha256"],
        ocr_quarters={q.quarter: q.average for q in rate.quarters} if rate else {},
    )  # fmt: skip
    summary = {
        "forecasts": len(result.forecasts), "rejections": len(result.rejections),
        "rejection_codes": tuple(sorted(Counter(r.code for r in result.rejections).items())),
        "by_indicator": dict(sorted(Counter(f.indicator for f in result.forecasts).items())),
        "decisions": result.decisions,
    }  # fmt: skip
    if not result.forecasts:
        return AutoIngestResult("refused", "no projection could be proven", **summary)
    if dry_run:
        return AutoIngestResult("dry_run", None, **summary)
    identity = json.dumps([RBNZ_INTERPRETER_VERSION, cells_sha256(wb), sorted(result.decisions.items())])  # fmt: skip
    try:
        stored = store_extraction(
            conn, version_id, now, result.forecasts, result.rejections,
            words_sha256=hashlib.sha256(identity.encode()).hexdigest(),
            interpreter_version=RBNZ_INTERPRETER_VERSION,
        )  # fmt: skip
    except ExtractionSuperseded:
        return AutoIngestResult("refused", "a fuller reading is already stored", **summary)
    except sqlite3.IntegrityError:
        log.warning("projections for version %s were refused by the store", version_id)
        return AutoIngestResult("refused", "purged", **summary)
    return AutoIngestResult("stored" if stored is not None else "unchanged", None, **summary)


def read_pending_statement(
    conn: sqlite3.Connection,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
) -> AutoIngestResult | None:
    """Read the newest held Statement if it was never read, or waited for official figures. No request."""
    row = conn.execute(
        "SELECT p.current_version_id AS vid FROM research_publication p JOIN research_institution i"
        " ON i.id = p.institution_id JOIN research_document_version v ON v.id = p.current_version_id"
        " WHERE i.key = ? AND v.format = 'xlsx' AND v.purged_at IS NULL AND p.published_on IS NOT NULL"
        " ORDER BY p.published_on DESC, p.id DESC LIMIT 1", (KEY,),
    ).fetchone()  # fmt: skip
    if row is None:
        return None
    vid = int(row["vid"])
    if latest_interpreter(conn, vid) == RBNZ_INTERPRETER_VERSION and not (
        {r.code for r in load_rejections(conn, vid)} & _WAITING
    ):
        return None
    return extract_statement(conn, vid, artifacts, registry, now)


class _Page(HTMLParser):
    """The Statement page's own date and its links to data files."""

    def __init__(self) -> None:
        super().__init__()
        self.dates: list[str] = []
        self.files: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "time" and a.get("datetime"):
            self.dates.append((a["datetime"] or "")[:10])
        if tag == "a" and (a.get("href") or "").lower().endswith(".xlsx"):
            self.files.append(a["href"] or "")


def statement_file_url(html: str, page_url: str, announced_on: date) -> str:
    """The one data file the page links, once the page states the expected date; ValueError otherwise."""
    page = _Page()
    page.feed(html)
    files = {urljoin(page_url, f) for f in page.files}
    files = {f for f in files if is_statement_file(f)}
    if announced_on.isoformat() not in page.dates or len(files) != 1:
        raise ValueError("statement page layout")
    return files.pop()


def collect_statement(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    artifacts: ArtifactStore,
    registry: Mapping[str, Institution],
    now: datetime,
    *,
    stop: threading.Event | None = None,
) -> tuple[int, str | None]:
    """(requests, fixed error code): fetch the newest Statement's data file unless it is already held.

    Runs only while the registry approves automated access to the Bank's site. At most two requests, and none when the
    newest Statement is held. The caller's fetcher carries the agent name and pace the Bank's terms ask for."""
    inst = registry.get(KEY)
    rate = current_ocr(conn)
    if inst is None or not inst.automated_access_allowed or rate is None:
        return 0, None
    newest = next((d for d in reversed(rate.decisions) if d.statement_url), None)
    if newest is None or newest.statement_url is None or _held(conn, newest.announced_on):
        return 0, None
    requests = 0
    try:
        requests += 1
        page = fetcher.get(newest.statement_url, expect=("text/html",), stop=stop,
                           url_check=lambda u: allowed_url(u, STATEMENT_PREFIX))  # fmt: skip
        url = statement_file_url(page.body.decode("utf-8", errors="replace"), newest.statement_url, newest.announced_on)  # fmt: skip
        requests += 1
        file = fetcher.get(url, expect=WORKBOOK_TYPES, stop=stop,
                           url_check=lambda u: allowed_url(u, FILES_PREFIX))  # fmt: skip
        extracted = _extract_xlsx(file.body)
        with transaction(conn):
            inst_id = store.upsert_institution(conn, key=inst.key, name=inst.name,
                                               review_status=inst.review_status.value,
                                               content_policy=inst.content_policy.value, now=now)  # fmt: skip
        title = f"Monetary Policy Statement, {newest.announced_on:%B %Y}: projections"
        store_document(
            conn, inst, inst_id, Candidate(url, title=title, series="monetary_policy_statement"),
            f"{KEY}:{url.split('://', 1)[1]}", file, extracted,
            PublishedDate(newest.announced_on, None, "day"), (), artifacts, now, acquisition="crawler",
        )  # fmt: skip
    except (
        ValueError
    ) as exc:  # a changed page, an address off the allowed paths, or a file that is no workbook
        log.warning("statement check refused: %s", type(exc).__name__)
        return requests, "layout_changed"
    except IngestError as exc:
        if stop is not None and stop.is_set():
            raise
        log.warning("statement check failed: %s", exc.error_class.value)
        return requests, exc.error_class.value
    return requests, None


def _held(conn: sqlite3.Connection, published_on: date) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM research_publication p JOIN research_institution i ON i.id = p.institution_id"
            " JOIN research_document_version v ON v.id = p.current_version_id"
            " WHERE i.key = ? AND p.published_on = ? AND v.format = 'xlsx' AND v.purged_at IS NULL",
            (KEY, published_on.isoformat()),
        ).fetchone()
        is not None
    )
