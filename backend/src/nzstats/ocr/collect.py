"""One bounded check of the Reserve Bank's OCR pages, run when the dashboard is opened (Phase 4AU).

The Bank's terms of use (updated 26 November 2026) permit automated access within conditions: at most 120 requests an
hour, and a User-Agent of the form `RBNZ-Automated-Agent/<organisation>/<application>`. Both are fixed here: requests are
at least 30 seconds apart across processes, and one check makes at most two. The normal check is one request (the
decisions page); the rate table is fetched only for a new decision, an effective date still awaited, or a new quarter.

A failure of any kind leaves the stored rate as it was and records a fixed error class.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from nzstats.clock import AKL
from nzstats.domain import ErrorClass, IngestError
from nzstats.ocr.source import (
    DECISIONS_URL,
    HOST,
    RATES_URL,
    OcrSourceError,
    PageDecision,
    _quarter_of,
    parse_decisions_page,
    parse_rate_table,
    reconcile,
)
from nzstats.ocr.store import (
    CurrentOcr,
    current_ocr,
    record_failure,
    record_unchanged,
    store_snapshot,
)
from nzstats.sources.artifacts import ArtifactStore
from nzstats.sources.fetcher import Fetcher, FetchResult, FilePacer, build_client
from nzstats.store.db import transaction
from nzstats.store.repo import record_artifact

log = logging.getLogger(__name__)

USER_AGENT = "RBNZ-Automated-Agent/SelfHosted/NZStatsDashboard"
MIN_INTERVAL_SECONDS = 30.0  # never more than 120 requests an hour
MAX_BYTES = 20 * 1024 * 1024
WORKBOOK_TYPES = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/octet-stream",
)
_LAYOUT = frozenset({"decisions_layout", "rates_layout"})


@dataclass(frozen=True)
class OcrCheck:
    outcome: Literal["stored", "unchanged", "failed"]
    requests: int
    error_class: str | None = None


def rbnz_fetcher(data_dir: Path) -> Fetcher:
    """The only client that may contact the Reserve Bank: its own agent name and its own cross-process pace."""
    return Fetcher(
        build_client(USER_AGENT),
        min_interval=MIN_INTERVAL_SECONDS,
        max_retries=1,
        pacer=FilePacer(data_dir / ".rbnz-request-pace", MIN_INTERVAL_SECONDS),
        max_bytes=MAX_BYTES,
    )


def allowed_url(url: str, *prefixes: str) -> None:
    """Raise ValueError unless `url` is a Reserve Bank page this project reads (robots.txt excludes none of them)."""
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc) != ("https", HOST) or not parts.path.startswith(prefixes):
        raise ValueError("not an allowed Reserve Bank address")


def _known(page: list[PageDecision], current: CurrentOcr) -> bool:
    return [(d.announced_on, d.rate, d.statement_url) for d in reversed(page)] == [
        (d.announced_on, d.rate, d.statement_url) for d in current.decisions
    ]


def _rates_needed(page: list[PageDecision], current: CurrentOcr | None, now: datetime) -> bool:
    if current is None or current.pending is not None or not _known(page, current):
        return True
    return _quarter_of(now.astimezone(AKL).date()) > _quarter_of(current.rates_through)


def import_ocr(
    conn: sqlite3.Connection,
    decisions: bytes,
    rates: bytes,
    artifacts: ArtifactStore,
    now: datetime,
) -> bool:
    """Store copies of the same two files saved in a browser: the same checks, no request. True when something is new.

    Raises `OcrSourceError` with nothing stored when the files are not what they should be or disagree."""
    snapshot = reconcile(
        parse_decisions_page(decisions.decode("utf-8", errors="replace")), parse_rate_table(rates)
    )
    files = (
        FetchResult(DECISIONS_URL, 0, "text/html; charset=utf-8", decisions, now),  # 0: not fetched over HTTP
        FetchResult(RATES_URL, 0, WORKBOOK_TYPES[0], rates, now),
    )  # fmt: skip
    saved = [artifacts.save(f) for f in files]
    with transaction(conn):
        first, second = (record_artifact(conn, rec) for rec in saved)
        return store_snapshot(conn, snapshot, now, artifacts=(first, second))


def collect_ocr(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    artifacts: ArtifactStore,
    now: datetime,
    *,
    stop: threading.Event | None = None,
) -> OcrCheck:
    """Check, and store a new snapshot when the Bank says something new. Never raises for an upstream failure."""
    requests = 0
    try:
        requests += 1
        page_file = fetcher.get(
            DECISIONS_URL, expect=("text/html",), stop=stop,
            url_check=lambda u: allowed_url(u, "/monetary-policy/monetary-policy-decisions"),
        )  # fmt: skip
        page = parse_decisions_page(page_file.body.decode("utf-8", errors="replace"))
        if not _rates_needed(page, current_ocr(conn), now):
            record_unchanged(conn, now)
            return OcrCheck("unchanged", requests)
        requests += 1
        rate_file = fetcher.get(
            RATES_URL, expect=WORKBOOK_TYPES, stop=stop,
            url_check=lambda u: allowed_url(u, "/-/media/project/sites/rbnz/files/statistics/"),
        )  # fmt: skip
        snapshot = reconcile(page, parse_rate_table(rate_file.body))
        saved = [artifacts.save(f) for f in (page_file, rate_file)]
        with transaction(conn):
            ids = tuple(record_artifact(conn, rec) for rec in saved)
            new = store_snapshot(conn, snapshot, now, artifacts=(ids[0], ids[1]))
        return OcrCheck("stored" if new else "unchanged", requests)
    except OcrSourceError as exc:
        log.warning("OCR check refused: %s", exc.code)
        error = ErrorClass.LAYOUT_CHANGED if exc.code in _LAYOUT else ErrorClass.VALIDATION_FAILED
    except IngestError as exc:
        if stop is not None and stop.is_set():
            raise  # the dashboard is closing: this check did not fail, it did not finish
        log.warning("OCR check failed: %s", exc.error_class.value)
        error = exc.error_class
    record_failure(conn, now, error.value)
    return OcrCheck("failed", requests, error.value)
